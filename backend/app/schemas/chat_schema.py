"""Pydantic schemas for FastAPI chat requests and responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ChatStatus = Literal["answered", "not_found", "conflict", "clarify", "blocked"]
ConfidenceLevel = Literal["high", "medium", "low", "none"]


class ChatRequest(BaseModel):
    """Request body for POST /api/chat and POST /api/chat/stream."""

    conversation_id: str | None = None
    message: str = Field(..., min_length=1, max_length=2000)


class SourceItem(BaseModel):
    """Citation metadata returned for each source used in an answer."""

    id: str
    file: str
    section: str
    page: int
    policy_codes: str = ""
    confidence: ConfidenceLevel = "none"
    score: float = 0.0


class TablePayload(BaseModel):
    """Structured table rows taken verbatim from chunk table_json metadata."""

    source_id: str
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    """Response body for POST /api/chat."""

    conversation_id: str
    status: ChatStatus
    answer: str
    confidence: ConfidenceLevel = "none"
    top_score: float = 0.0
    tables: list[TablePayload] = Field(default_factory=list)
    sources: list[SourceItem] = Field(default_factory=list)
