from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


class PaperItem(BaseModel):
    external_id: str
    source: str
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str | None = None
    publication_year: int | None = None
    venue: str | None = None
    doi: str | None = None
    citation_count: int | None = None
    is_open_access: bool = False
    official_url: str | None = None
    pdf_url: str | None = None
    topics: list[str] = Field(default_factory=list)


class PaperSaveRequest(PaperItem):
    folder: str = Field(default="General", max_length=100)
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None
    project_id: str | None = None


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    folder: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = None
    project_id: str | None = None


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None


class ChatHistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class AssistantChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    history: list[ChatHistoryTurn] = Field(default_factory=list, max_length=10)
    document_ids: list[str] = Field(default_factory=list)
    mode: Literal["chat", "voice"] = "chat"
    top_k: int | None = Field(default=None, ge=1, le=12)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        question = value.strip()
        if not question:
            raise ValueError("Question must not be blank.")
        return question


class RenameConversationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SummarizeRequest(BaseModel):
    document_id: str
    mode: Literal["short", "detailed", "beginner", "technical", "section"] = "detailed"


class ExtractRequest(BaseModel):
    document_id: str


class MultiDocumentRequest(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=15)


class ReportGenerateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=255)
    topic: str = Field(min_length=2, max_length=255)
    document_ids: list[str] = Field(default_factory=list)
    format: Literal["pdf", "docx", "csv", "xlsx"] = "pdf"
    include_sections: list[str] = Field(
        default_factory=lambda: [
            "selected_papers",
            "summaries",
            "extraction",
            "comparison",
            "similarity",
            "research_gaps",
            "findings",
            "future_suggestions",
            "references",
        ]
    )


class UserTemplateSaveRequest(BaseModel):
    template_id: str | None = None
    title: str = Field(min_length=2, max_length=200)
    sections: list[dict[str, Any]]


class CheckoutRequest(BaseModel):
    plan: Literal["free", "student", "researcher", "institutional"]


class SavedPaperUpdateRequest(BaseModel):
    folder: str | None = None
    tags: list[str] | None = None
    notes: str | None = None


class SourceCitation(BaseModel):
    title: str
    source_type: Literal["openalex", "document", "crossref", "arxiv", "pubmed", "semantic_scholar"]
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    venue: str | None = None
    url: str | None = None
    is_open_access: bool = False
    document_id: str | None = None
    page: int | None = None
    excerpt: str | None = None


class AssistantChatResponse(BaseModel):
    conversation_id: str
    request_type: str
    answer: str
    scholarly_evidence: list[str] = Field(default_factory=list)
    sources: list[SourceCitation] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    follow_up_question: str | None = None
    agent_status: str
    ai_provider: str = "llama"
    created_at: datetime
