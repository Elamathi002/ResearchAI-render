import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import get_current_user, rate_limit, utcnow
from backend.db.models import ChatMessage, Conversation, Document, User
from backend.db.session import get_db
from backend.schemas.research import (
    AssistantChatRequest,
    AssistantChatResponse,
    ExtractRequest,
    MultiDocumentRequest,
    RenameConversationRequest,
    SourceCitation,
    SummarizeRequest,
)
from backend.services.llama_service import (
    LlamaConfigError,
    LlamaError,
    cosine_similarity,
    llama_service,
)
from backend.services.rag_service import _lexical_embed, rag_service
from backend.services.scholar_service import ScholarSearchError, scholar_service
from backend.services.usage_service import check_and_increment_usage, record_history

router = APIRouter()


def _classify_request(question: str, has_doc_ids: bool) -> str:
    q = question.lower()
    if has_doc_ids or any(
        kw in q
        for kw in ("uploaded paper", "uploaded pdf", "this document", "this paper", "in my library", "attached pdf", "page ")
    ):
        return "uploaded_document_qa"
    if any(kw in q for kw in ("research gap", "gap ", "gaps ", "underexplored", "future direction", "missing experiment")):
        return "research_gap_inquiry"
    if any(kw in q for kw in ("compare", "versus", " vs ", "difference between", "contrast")):
        return "research_comparison"
    if any(
        kw in q
        for kw in ("find paper", "find recent", "search paper", "recent papers", "literature on", "papers on", "studies on", "recommend papers", "scholarly")
    ):
        return "paper_discovery"
    if any(kw in q for kw in ("explain", "what is", "how does", "simply", "methodology", "concept")):
        return "research_explanation"
    return "general_research_question"


def _build_openalex_query(question: str) -> str:
    cleaned = re.sub(
        r"\b(find|search|recent|latest|academic|scholarly|research|papers?|studies|articles?|about|on|for|me|please|recommend|suggest|what are|tell me)\b",
        " ",
        question,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[^\w\s-]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or question.strip()[:120]


def _get_owned_documents(db: Session, user_id: str, document_ids: list[str]) -> list[Document]:
    if not document_ids:
        return []
    docs = db.scalars(
        select(Document).where(Document.user_id == user_id, Document.id.in_(document_ids))
    ).all()
    if len(docs) != len(set(document_ids)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more requested documents were not found in your workspace.",
        )
    return list(docs)


def _doc_excerpt_block(doc: Document, max_chars: int = 9000) -> str:
    meta = doc.doc_metadata
    title = meta.title if meta and meta.title else doc.original_filename
    text = (meta.extracted_text if meta else "") or ""
    if not text.strip():
        return f"Document ID: {doc.id}\nTitle: {title}\n[No extractable text available - possibly scanned PDF]"
    return (
        f"Document ID: {doc.id}\n"
        f"Title: {title}\n"
        f"Authors: {', '.join(meta.authors_json or []) if meta else 'Unknown'}\n"
        f"Year: {meta.year if meta else 'Unknown'}\n"
        f"Content:\n{text[:max_chars]}"
    )


def _handle_llama_error(exc: LlamaError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/provider/status")
def get_provider_status(user: User = Depends(get_current_user)) -> dict:
    return llama_service.provider_metadata()


@router.post("/provider/test")
async def test_provider_connection(user: User = Depends(get_current_user)) -> dict:
    try:
        return await llama_service.test_connection()
    except LlamaConfigError as exc:
        _handle_llama_error(exc)
    except LlamaError as exc:
        _handle_llama_error(exc)


@router.post("/chat/stream")
async def assistant_chat_stream(
    payload: AssistantChatRequest,
    _: None = Depends(rate_limit("assistant_chat_stream", limit=30)),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    if not llama_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "LLM provider is not configured. Set LLM_PROVIDER / LLM_BASE_URL "
                "(or LLAMA_BASE_URL) and LLM_MODEL in your .env file."
            ),
        )
    check_and_increment_usage(db, user.id, "ai_questions", "ai_questions_per_month")
    db.commit()

    history_turns = [{"role": t.role, "content": t.content} for t in payload.history[-10:]]
    system_instruction = (
        "You are ResearchAI, a rigorous academic research assistant. "
        "Never invent citations, DOIs, authors, or URLs. Provide clear, grounded markdown answers."
    )

    async def event_gen():
        try:
            async for chunk in llama_service.stream_text(
                payload.question,
                system_instruction=system_instruction,
                history=history_turns,
            ):
                yield f"data: {chunk}\n\n"
            yield "data: [DONE]\n\n"
        except LlamaError as exc:
            yield f"event: error\ndata: {exc.message}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.post("/chat", response_model=AssistantChatResponse)
async def assistant_chat(
    payload: AssistantChatRequest,
    _: None = Depends(rate_limit("assistant_chat", limit=40)),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantChatResponse:
    check_and_increment_usage(db, user.id, "ai_questions", "ai_questions_per_month")

    # Resolve or create conversation owned by user
    conversation = None
    if payload.conversation_id:
        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id == payload.conversation_id,
                Conversation.user_id == user.id,
            )
        )
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    else:
        title = payload.question.strip()[:72]
        conversation = Conversation(user_id=user.id, title=title, mode=payload.mode)
        db.add(conversation)
        db.flush()

    owned_docs = _get_owned_documents(db, user.id, payload.document_ids)
    request_type = _classify_request(payload.question, bool(owned_docs))

    # Build validated history from DB if continuing conversation, else from payload
    if payload.conversation_id and conversation.messages:
        history_turns = [
            {"role": m.role, "content": m.content}
            for m in conversation.messages[-10:]
            if m.role in ("user", "assistant")
        ]
    else:
        history_turns = [{"role": t.role, "content": t.content} for t in payload.history[-10:]]

    sources: list[SourceCitation] = []
    scholarly_context_lines: list[str] = []
    rag_context_lines: list[str] = []
    search_note = ""

    # STEP 3 & 4: Query OpenAlex when scholarly discovery or scholarly grounding is relevant
    if request_type in ("paper_discovery", "research_comparison", "research_gap_inquiry", "research_explanation"):
        oa_query = _build_openalex_query(payload.question)
        try:
            papers = await scholar_service.search_openalex(oa_query, limit=5)
            if papers:
                for idx, p in enumerate(papers, 1):
                    sources.append(
                        SourceCitation(
                            title=p["title"],
                            source_type="openalex",
                            authors=p["authors"][:5],
                            year=p.get("publication_year"),
                            doi=p.get("doi"),
                            venue=p.get("venue"),
                            url=p.get("official_url"),
                            is_open_access=bool(p.get("is_open_access")),
                            excerpt=(p.get("abstract") or "")[:360] or None,
                        )
                    )
                    scholarly_context_lines.append(
                        f"[S{idx}] Title: {p['title']} | Authors: {', '.join(p['authors'][:4]) or 'N/A'} "
                        f"| Year: {p.get('publication_year') or 'N/A'} | Venue: {p.get('venue') or 'N/A'} "
                        f"| DOI: {p.get('doi') or 'N/A'} | URL: {p.get('official_url') or 'N/A'}\n"
                        f"Abstract: {(p.get('abstract') or 'No abstract available in OpenAlex.')[:700]}"
                    )
            else:
                search_note = "OpenAlex returned no matching papers for this query."
        except ScholarSearchError as exc:
            search_note = f"Scholarly search warning: {exc.message}"

    # RAG retrieval when documents are selected or question references uploaded PDFs
    if owned_docs or request_type == "uploaded_document_qa":
        rag_hits = await rag_service.query_documents(
            user_id=user.id,
            query=payload.question,
            document_ids=[d.id for d in owned_docs] if owned_docs else None,
            top_k=payload.top_k,
        )
        for idx, hit in enumerate(rag_hits, 1):
            sources.append(
                SourceCitation(
                    title=hit.get("title") or "Uploaded PDF",
                    source_type="document",
                    document_id=hit.get("document_id"),
                    page=hit.get("page"),
                    excerpt=hit.get("text", "")[:320],
                )
            )
            rag_context_lines.append(
                f"[D{idx}] Document: {hit.get('title')} (ID: {hit.get('document_id')}, Page {hit.get('page')})\n"
                f"Excerpt: {hit.get('text')}"
            )
        if not rag_hits:
            search_note = (search_note + " No matching passages were retrieved from your uploaded PDFs.").strip()

    # STEP 5 & 6: Grounded generation via Llama
    system_instruction = (
        "You are ResearchAI, a rigorous academic research assistant. "
        "STRICT GROUNDING RULES: "
        "1) Never invent or fabricate academic papers, authors, publication years, DOIs, findings, or URLs. "
        "2) Cite only sources explicitly provided in the Scholarly Context ([S1], [S2], ...) or Document Context ([D1], [D2], ...). "
        "3) If no papers or insufficient document passages were retrieved, state that clearly. "
        "4) Return valid JSON matching this schema: "
        '{"answer": "string (clear markdown explanation)", '
        '"scholarly_evidence": ["string bullet summarizing grounded evidence with [S#] or [D#] refs"], '
        '"suggestions": ["string suggested next step or hypothesis clearly labeled as suggestion"], '
        '"follow_up_question": "string or null"}'
    )

    prompt_parts = [
        f"Classified Request Type: {request_type}",
        f"User Question: {payload.question}",
    ]
    if search_note:
        prompt_parts.append(f"Retrieval Status Note: {search_note}")
    if scholarly_context_lines:
        prompt_parts.append("Verified OpenAlex Scholarly Context:\n" + "\n\n".join(scholarly_context_lines))
    if rag_context_lines:
        prompt_parts.append("Retrieved Uploaded Document Excerpts:\n" + "\n\n".join(rag_context_lines))
    if not scholarly_context_lines and not rag_context_lines:
        prompt_parts.append(
            "No external papers or document chunks were retrieved for this query. Provide conceptual academic guidance without fabricating any citations."
        )

    prompt = "\n\n".join(prompt_parts)

    try:
        if history_turns:
            # Include prior turns as readable dialogue summary inside prompt if using JSON mode cleanly
            history_text = "\n".join(f"{t['role'].upper()}: {t['content'][:500]}" for t in history_turns[-6:])
            prompt = f"Recent Conversation Context:\n{history_text}\n\n{prompt}"

        ai_payload = await llama_service.generate_json(
            prompt,
            system_instruction=system_instruction,
            temperature=0.2,
        )
    except LlamaConfigError as exc:
        _handle_llama_error(exc)
    except LlamaError as exc:
        _handle_llama_error(exc)

    answer = str(ai_payload.get("answer") or "Unable to formulate a response.").strip()
    evidence = [str(e) for e in (ai_payload.get("scholarly_evidence") or []) if str(e).strip()]
    suggestions = [str(s) for s in (ai_payload.get("suggestions") or []) if str(s).strip()]
    follow_up = ai_payload.get("follow_up_question")
    if follow_up is not None:
        follow_up = str(follow_up).strip() or None

    agent_status = "completed_with_sources" if sources else "completed_general"
    if request_type == "uploaded_document_qa" and not rag_context_lines:
        agent_status = "insufficient_document_evidence"

    # Persist messages
    user_msg = ChatMessage(
        conversation_id=conversation.id,
        role="user",
        content=payload.question.strip(),
    )
    assistant_msg = ChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=answer,
        sources_json=[s.model_dump() for s in sources],
        suggestions_json=suggestions,
        agent_status=agent_status,
    )
    conversation.updated_at = utcnow()
    db.add_all([user_msg, assistant_msg])

    record_history(
        db,
        user_id=user.id,
        action_type=f"assistant_{payload.mode}",
        title=f"AI Chat: {payload.question.strip()[:160]}",
        query_or_target=payload.question.strip(),
        document_ids=[d.id for d in owned_docs],
        result={"request_type": request_type, "source_count": len(sources)},
    )
    db.commit()

    return AssistantChatResponse(
        conversation_id=conversation.id,
        request_type=request_type,
        answer=answer,
        scholarly_evidence=evidence,
        sources=sources,
        suggestions=suggestions,
        follow_up_question=follow_up,
        agent_status=agent_status,
        ai_provider="llama",
        created_at=assistant_msg.created_at,
    )


@router.get("/conversations")
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return {
        "conversations": [
            {
                "id": c.id,
                "title": c.title,
                "mode": c.mode,
                "message_count": len(c.messages),
                "created_at": c.created_at,
                "updated_at": c.updated_at,
            }
            for c in convs
        ]
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return {
        "conversation": {
            "id": conv.id,
            "title": conv.title,
            "mode": conv.mode,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "sources": m.sources_json or [],
                    "suggestions": m.suggestions_json or [],
                    "agent_status": m.agent_status,
                    "created_at": m.created_at,
                }
                for m in conv.messages
            ],
        }
    }


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: str,
    payload: RenameConversationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    conv.title = payload.title.strip()
    db.commit()
    return {"id": conv.id, "title": conv.title}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.delete(conv)
    db.commit()
    return {"deleted": True}


@router.post("/summarize")
async def summarize_paper(
    payload: SummarizeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = _get_owned_documents(db, user.id, [payload.document_id])
    doc = docs[0]
    check_and_increment_usage(db, user.id, "ai_questions", "ai_questions_per_month")

    mode_guidance = {
        "short": "Keep each section concise (1-2 sentences).",
        "detailed": "Provide thorough academic detail for every section.",
        "beginner": "Explain technical terms plainly for a newcomer to the domain.",
        "technical": "Focus on mathematical formulations, architectures, hyperparameters, and protocols.",
        "section": "Align closely with the original paper's section-by-section structure.",
    }[payload.mode]

    prompt = (
        f"Summary Mode: {payload.mode} ({mode_guidance})\n\n"
        f"{_doc_excerpt_block(doc, max_chars=18000)}\n\n"
        "Generate a JSON object strictly grounded in the document text above. "
        "For any field not explicitly present in the document, set the value to 'Not specified in document'. "
        "Required JSON keys:\n"
        "paper_title, research_problem, objectives, background, methodology, dataset, "
        "tools_and_technologies, algorithms, findings, results, limitations, future_scope, conclusion, missing_information (list of strings)."
    )
    try:
        summary_data = await llama_service.generate_json(
            prompt,
            system_instruction="You summarize academic PDFs strictly from provided text. Never invent facts.",
        )
    except LlamaError as exc:
        _handle_llama_error(exc)

    record_history(
        db,
        user_id=user.id,
        action_type="summarization",
        title=f"Summary ({payload.mode}): {(doc.doc_metadata.title if doc.doc_metadata else doc.original_filename)[:140]}",
        document_ids=[doc.id],
        result={"mode": payload.mode, "summary": summary_data},
    )
    db.commit()
    return {"document_id": doc.id, "mode": payload.mode, "summary": summary_data}


@router.post("/extract")
async def extract_information(
    payload: ExtractRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = _get_owned_documents(db, user.id, [payload.document_id])
    doc = docs[0]
    check_and_increment_usage(db, user.id, "ai_questions", "ai_questions_per_month")

    prompt = (
        f"{_doc_excerpt_block(doc, max_chars=18000)}\n\n"
        "Extract structured academic information grounded strictly in the document. "
        "If a field is absent, return 'Not specified in document' or an empty list. "
        "Required JSON keys:\n"
        "research_objectives, research_questions, hypotheses, methods, algorithms, datasets, "
        "experimental_setup, performance_metrics, results, advantages, limitations, contributions, future_scope."
    )
    try:
        extracted = await llama_service.generate_json(
            prompt,
            system_instruction="You extract structured academic metadata strictly from the given paper text.",
        )
    except LlamaError as exc:
        _handle_llama_error(exc)

    record_history(
        db,
        user_id=user.id,
        action_type="extraction",
        title=f"Info Extraction: {(doc.doc_metadata.title if doc.doc_metadata else doc.original_filename)[:140]}",
        document_ids=[doc.id],
        result={"extraction": extracted},
    )
    db.commit()
    return {"document_id": doc.id, "extraction": extracted}


@router.post("/compare")
async def compare_papers(
    payload: MultiDocumentRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = _get_owned_documents(db, user.id, payload.document_ids)
    check_and_increment_usage(db, user.id, "ai_questions", "ai_questions_per_month")

    combined = "\n\n---\n\n".join(_doc_excerpt_block(d, max_chars=9000) for d in docs)
    prompt = (
        f"{combined}\n\n"
        "Compare all provided papers strictly based on the text above. Include document IDs and [Page X] citations where available. "
        "Return JSON with keys:\n"
        "papers (array of objects with keys: document_id, title, authors, year, research_problem, objectives, methodology, "
        "dataset, algorithms, tools, results, metrics, strengths, limitations, contributions, future_scope, page_references), "
        "similarities (list of strings), differences (list of strings), conflicting_findings (list of strings), "
        "methodological_differences (list of strings), synthesis_summary (string)."
    )
    try:
        comparison = await llama_service.generate_json(
            prompt,
            system_instruction="You perform evidence-grounded comparative academic reviews without fabricating data.",
        )
    except LlamaError as exc:
        _handle_llama_error(exc)

    record_history(
        db,
        user_id=user.id,
        action_type="comparison",
        title=f"Compared {len(docs)} papers",
        document_ids=[d.id for d in docs],
        result={"comparison": comparison},
    )
    db.commit()
    return {"document_ids": [d.id for d in docs], "comparison": comparison}


@router.post("/similarity")
async def semantic_similarity(
    payload: MultiDocumentRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = _get_owned_documents(db, user.id, payload.document_ids)
    dimensions = ["abstract", "methodology", "results", "conclusion"]

    doc_texts: list[str] = []
    doc_labels: list[dict[str, Any]] = []
    for doc in docs:
        meta = doc.doc_metadata
        title = meta.title if meta and meta.title else doc.original_filename
        sections = (meta.sections_json or {}) if meta else {}
        combined_text = (
            (meta.abstract or "")
            + "\n"
            + sections.get("methodology", "")
            + "\n"
            + (meta.extracted_text or "")[:3000]
        ).strip()
        doc_texts.append(combined_text or title)
        doc_labels.append({"id": doc.id, "title": title, "sections": sections, "abstract": meta.abstract if meta else ""})

    embedding_method = "llama_embeddings"
    if llama_service.is_configured():
        try:
            vectors, _ = await llama_service.embed_texts(doc_texts)
        except LlamaError:
            vectors = [_lexical_embed(t) for t in doc_texts]
            embedding_method = "lexical_cosine_fallback"
    else:
        vectors = [_lexical_embed(t) for t in doc_texts]
        embedding_method = "lexical_cosine_fallback"

    pairs: list[dict[str, Any]] = []
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            overall = round(max(0.0, cosine_similarity(vectors[i], vectors[j])) * 100, 1)
            sec_scores = {}
            for dim in dimensions:
                t_a = (doc_labels[i]["sections"].get(dim) or doc_labels[i]["abstract"] or doc_labels[i]["title"])[:1500]
                t_b = (doc_labels[j]["sections"].get(dim) or doc_labels[j]["abstract"] or doc_labels[j]["title"])[:1500]
                sec_scores[dim] = round(max(0.0, cosine_similarity(_lexical_embed(t_a), _lexical_embed(t_b))) * 100, 1)
            pairs.append(
                {
                    "document_a_id": doc_labels[i]["id"],
                    "document_a_title": doc_labels[i]["title"],
                    "document_b_id": doc_labels[j]["id"],
                    "document_b_title": doc_labels[j]["title"],
                    "overall_similarity_score": overall,
                    "dimension_scores": sec_scores,
                }
            )

    qualitative = {
        "shared_themes": [],
        "methodological_similarities": [],
        "unique_contributions": [],
        "potential_overlap": [],
    }
    if llama_service.is_configured():
        try:
            combined = "\n\n---\n\n".join(_doc_excerpt_block(d, max_chars=7000) for d in docs)
            qualitative = await llama_service.generate_json(
                f"{combined}\n\nAnalyze semantic overlap across abstracts, objectives, methodologies, datasets, algorithms, and contributions. "
                "Return JSON with keys: shared_themes (list), methodological_similarities (list), unique_contributions (list), potential_overlap (list).",
                system_instruction="Analyze thematic and methodological similarity accurately. Never frame similarity as plagiarism.",
            )
        except LlamaError:
            pass

    result_payload = {
        "embedding_method": embedding_method,
        "measurement_explanation": (
            "Semantic similarity scores measure vector cosine proximity across abstracts, methodologies, and text themes (0-100 scale). "
            "High similarity indicates shared topical or methodological focus; it is NOT a plagiarism percentage or originality verdict."
        ),
        "pairs": pairs,
        "qualitative_analysis": qualitative,
    }
    record_history(
        db,
        user_id=user.id,
        action_type="similarity",
        title=f"Similarity analysis ({len(docs)} papers)",
        document_ids=[d.id for d in docs],
        result=result_payload,
    )
    db.commit()
    return result_payload


@router.post("/research-gaps")
async def detect_research_gaps(
    payload: MultiDocumentRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = _get_owned_documents(db, user.id, payload.document_ids)
    check_and_increment_usage(db, user.id, "ai_questions", "ai_questions_per_month")

    combined = "\n\n---\n\n".join(_doc_excerpt_block(d, max_chars=9000) for d in docs)
    prompt = (
        f"{combined}\n\n"
        "Identify research gaps across the provided papers. Every evidence-backed gap must cite document_id and page_references from the [Page X] markers. "
        "Clearly label generated research directions as hypotheses for further investigation. "
        "Return JSON with keys:\n"
        "author_reported_limitations (list of {document_id, title, limitation, page_references}), "
        "conflicting_findings (list of string), "
        "dataset_and_method_limitations (list of string), "
        "potential_research_gaps (list of {gap_title, supporting_evidence, document_ids, page_references, why_it_matters, "
        "hypothesis_research_questions, hypothesis_objectives, hypothesis_methodologies}), "
        "hypotheses_disclaimer (string)."
    )
    try:
        gaps = await llama_service.generate_json(
            prompt,
            system_instruction="Identify grounded research gaps from the provided documents and clearly mark AI-generated directions as hypotheses.",
        )
    except LlamaError as exc:
        _handle_llama_error(exc)

    if "hypotheses_disclaimer" not in gaps:
        gaps["hypotheses_disclaimer"] = (
            "Suggested research questions, objectives, and methodologies are AI-generated hypotheses for further scholarly investigation."
        )

    record_history(
        db,
        user_id=user.id,
        action_type="research_gaps",
        title=f"Research gap detection ({len(docs)} papers)",
        document_ids=[d.id for d in docs],
        result=gaps,
    )
    db.commit()
    return {"document_ids": [d.id for d in docs], "analysis": gaps}
