import os
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx
import pymupdf

from backend.core.config import get_settings
from backend.tests.conftest import register_and_login


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _llama_chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"role": "assistant", "content": content}}]},
    )


def test_chat_rejects_blank_questions_and_oversized_history(client: TestClient) -> None:
    user = register_and_login(client, email="invalid-chat@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    blank_question = client.post(
        "/api/v1/assistant/chat",
        headers=headers,
        json={"question": "   "},
    )
    assert blank_question.status_code == 422

    too_many_turns = client.post(
        "/api/v1/assistant/chat",
        headers=headers,
        json={
            "question": "Explain attention mechanisms.",
            "history": [{"role": "user", "content": "Earlier question"}] * 11,
        },
    )
    assert too_many_turns.status_code == 422


def test_missing_llama_endpoint_and_upstream_errors(client: TestClient) -> None:
    user = register_and_login(client, email="nokey@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    # Missing Llama base URL -> 503 clear message
    os.environ["LLAMA_BASE_URL"] = ""
    get_settings.cache_clear()
    res = client.post(
        "/api/v1/assistant/chat",
        headers=headers,
        json={"question": "Explain transformer attention mechanisms."},
    )
    assert res.status_code == 503
    assert "LLAMA_BASE_URL" in res.json()["detail"]

    # Upstream Llama error -> 502
    os.environ["LLAMA_BASE_URL"] = "http://localhost:11434/v1"
    os.environ["LLAMA_API_KEY"] = "test-fake-llama-key"
    get_settings.cache_clear()
    with patch(
        "backend.services.llama_service.httpx.AsyncClient.post",
        new=AsyncMock(return_value=httpx.Response(500, json={"error": "boom"})),
    ):
        err_res = client.post(
            "/api/v1/assistant/chat",
            headers=headers,
            json={"question": "Explain transformer attention mechanisms."},
        )
    assert err_res.status_code == 502
    os.environ["LLAMA_BASE_URL"] = ""
    os.environ["LLAMA_API_KEY"] = ""
    get_settings.cache_clear()


def test_llama_json_extraction_and_auth_header(client: TestClient) -> None:
    user = register_and_login(client, email="llama-auth@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    os.environ["LLAMA_BASE_URL"] = "https://llama.example.test/v1"
    os.environ["LLAMA_API_KEY"] = "gsk_test_mock_token"
    os.environ["LLAMA_MODEL"] = "llama-3.3-70b-versatile"
    get_settings.cache_clear()

    # Model wraps JSON in prose + code fence; LlamaService must still parse cleanly.
    wrapped_json = (
        "Here is your grounded answer:\n```json\n"
        '{"answer": "Self-attention weighs token relevance.", '
        '"scholarly_evidence": [], "suggestions": ["Read Vaswani et al."], "follow_up_question": null}\n```'
    )
    mock_post = AsyncMock(return_value=_llama_chat_response(wrapped_json))
    with patch("backend.services.llama_service.httpx.AsyncClient.post", new=mock_post):
        res = client.post(
            "/api/v1/assistant/chat",
            headers=headers,
            json={"question": "Explain self-attention briefly."},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ai_provider"] == "llama"
    assert "Self-attention" in body["answer"]
    called_url = mock_post.await_args.args[0]
    called_headers = mock_post.await_args.kwargs["headers"]
    called_json = mock_post.await_args.kwargs["json"]
    assert called_url == "https://llama.example.test/v1/chat/completions"
    assert called_headers["Authorization"] == "Bearer gsk_test_mock_token"
    assert called_json["model"] == "llama-3.3-70b-versatile"

    os.environ["LLAMA_BASE_URL"] = ""
    os.environ["LLAMA_API_KEY"] = ""
    get_settings.cache_clear()


def test_ai_agent_discovery_rag_and_analysis_workflows(client: TestClient) -> None:
    user = register_and_login(client, email="agent@uni.edu")
    other = register_and_login(client, email="other@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}

    # Upload 2 PDFs for RAG + comparison + similarity + gap detection
    pdf1 = _make_pdf(
        "Paper One\nAbstract\nTransformer models improve sequence modeling using self-attention on WikiText-103.\nConclusion\nLimited to 512 tokens context."
    )
    pdf2 = _make_pdf(
        "Paper Two\nAbstract\nSparse attention reduces memory complexity for long documents on ArXiv dataset.\nConclusion\nRequires specialized CUDA kernels."
    )

    u1 = client.post("/api/v1/documents/upload", headers=headers, files={"files": ("p1.pdf", pdf1, "application/pdf")})
    u2 = client.post("/api/v1/documents/upload", headers=headers, files={"files": ("p2.pdf", pdf2, "application/pdf")})
    doc1_id = u1.json()["uploaded"][0]["id"]
    doc2_id = u2.json()["uploaded"][0]["id"]

    # Other user cannot query doc1
    assert (
        client.post(
            "/api/v1/assistant/summarize",
            headers=other_headers,
            json={"document_id": doc1_id, "mode": "short"},
        ).status_code
        == 404
    )

    os.environ["LLAMA_BASE_URL"] = "http://localhost:11434/v1"
    get_settings.cache_clear()

    mock_openalex = httpx.Response(
        200,
        json={
            "results": [
                {
                    "id": "https://openalex.org/W99",
                    "title": "Attention Is All You Need",
                    "publication_year": 2017,
                    "cited_by_count": 90000,
                    "doi": "https://doi.org/10.5555/attention",
                    "authorships": [{"author": {"display_name": "Ashish Vaswani"}}],
                    "primary_location": {
                        "landing_page_url": "https://arxiv.org/abs/1706.03762",
                        "source": {"display_name": "NeurIPS"},
                    },
                    "open_access": {"is_oa": True, "oa_url": "https://arxiv.org/pdf/1706.03762.pdf"},
                    "abstract_inverted_index": {"Self": [0], "attention": [1], "replaces": [2], "recurrence.": [3]},
                }
            ]
        },
    )

    # 1. Paper discovery chat
    chat_json = (
        '{"answer": "Recent work introduced self-attention [S1].", '
        '"scholarly_evidence": ["[S1] Vaswani (2017) introduced Transformer self-attention."], '
        '"suggestions": ["Compare sparse attention variants."], '
        '"follow_up_question": "Would you like to compare sparse attention papers?"}'
    )
    with patch(
        "backend.services.scholar_service.httpx.AsyncClient.get",
        new=AsyncMock(return_value=mock_openalex),
    ), patch(
        "backend.services.llama_service.httpx.AsyncClient.post",
        new=AsyncMock(return_value=_llama_chat_response(chat_json)),
    ):
        chat_res = client.post(
            "/api/v1/assistant/chat",
            headers=headers,
            json={"question": "Find recent research papers on attention mechanisms"},
        )
    assert chat_res.status_code == 200, chat_res.text
    chat_body = chat_res.json()
    assert chat_body["request_type"] == "paper_discovery"
    assert chat_body["ai_provider"] == "llama"
    assert len(chat_body["sources"]) == 1
    assert chat_body["sources"][0]["title"] == "Attention Is All You Need"
    conv_id = chat_body["conversation_id"]

    # 2. RAG Document Q&A chat
    rag_json = (
        '{"answer": "Paper One notes a 512-token context limitation [D1].", '
        '"scholarly_evidence": ["[D1] Page 1 states limited to 512 tokens context."], '
        '"suggestions": ["Explore sparse attention in Paper Two."], '
        '"follow_up_question": null}'
    )
    with patch(
        "backend.services.llama_service.httpx.AsyncClient.post",
        new=AsyncMock(return_value=_llama_chat_response(rag_json)),
    ):
        rag_res = client.post(
            "/api/v1/assistant/chat",
            headers=headers,
            json={
                "question": "What context limitation is mentioned in this uploaded PDF?",
                "conversation_id": conv_id,
                "document_ids": [doc1_id],
            },
        )
    assert rag_res.status_code == 200
    rag_body = rag_res.json()
    assert rag_body["request_type"] == "uploaded_document_qa"
    assert any(s["source_type"] == "document" and s["page"] == 1 for s in rag_body["sources"])

    # 3. Semantic similarity (no plagiarism claim, uses Llama embeddings when mocked)
    embed_resp = httpx.Response(
        200,
        json={
            "data": [
                {"embedding": [0.9, 0.1, 0.0]},
                {"embedding": [0.8, 0.2, 0.0]},
            ]
        },
    )
    qual_json = '{"shared_themes": ["attention"], "methodological_similarities": [], "unique_contributions": [], "potential_overlap": []}'
    with patch(
        "backend.services.llama_service.httpx.AsyncClient.post",
        new=AsyncMock(side_effect=[embed_resp, _llama_chat_response(qual_json)]),
    ):
        sim_res = client.post(
            "/api/v1/assistant/similarity",
            headers=headers,
            json={"document_ids": [doc1_id, doc2_id]},
        )
    assert sim_res.status_code == 200
    sim_body = sim_res.json()
    assert sim_body["embedding_method"] == "llama_embeddings"
    assert len(sim_body["pairs"]) == 1
    assert "NOT a plagiarism percentage" in sim_body["measurement_explanation"]

    # 4. Research gaps
    gap_json = (
        '{"author_reported_limitations": [{"document_id": "'
        + doc1_id
        + '", "title": "Paper One", "limitation": "512 token context", "page_references": [1]}], '
        '"conflicting_findings": [], '
        '"dataset_and_method_limitations": ["CUDA kernel dependency"], '
        '"potential_research_gaps": [{"gap_title": "Portable sparse attention", "supporting_evidence": "Paper Two requires custom CUDA kernels", "document_ids": ["'
        + doc2_id
        + '"], "page_references": [1], "why_it_matters": "Improves hardware portability", "hypothesis_research_questions": ["Can hardware-agnostic sparse attention match CUDA speed?"], "hypothesis_objectives": ["Benchmark Triton kernels"], "hypothesis_methodologies": ["Ablation study"]}], '
        '"hypotheses_disclaimer": "AI-generated hypotheses for further investigation."}'
    )
    with patch(
        "backend.services.llama_service.httpx.AsyncClient.post",
        new=AsyncMock(return_value=_llama_chat_response(gap_json)),
    ):
        gap_res = client.post(
            "/api/v1/assistant/research-gaps",
            headers=headers,
            json={"document_ids": [doc1_id, doc2_id]},
        )
    assert gap_res.status_code == 200
    assert "hypotheses" in gap_res.json()["analysis"]["hypotheses_disclaimer"].lower()

    os.environ["LLAMA_BASE_URL"] = ""
    get_settings.cache_clear()
