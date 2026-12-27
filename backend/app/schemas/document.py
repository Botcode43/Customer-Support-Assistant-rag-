"""Pydantic models for parsed and processed documents (extended in Step 4 for chunks)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TableContent(BaseModel):
    """Structured content extracted from a PDF table."""

    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class Block(BaseModel):
    """Single text or table block extracted from one PDF page."""

    page: int
    type: Literal["text", "table"]
    bbox: tuple[float, float, float, float]
    content: str | TableContent


class ParsedPage(BaseModel):
    """All extracted blocks for a single PDF page in reading order."""

    page: int
    width: float
    height: float
    blocks: list[Block] = Field(default_factory=list)
    table_count: int = 0


class ParsedDocument(BaseModel):
    """Raw parsed output saved to data/parsed/sample_N.json."""

    source: str
    category: str
    page_count: int
    total_tables: int
    pages: list[ParsedPage] = Field(default_factory=list)


class ProcessedTable(BaseModel):
    """Cleaned table attached to a section, with continuation headers restored."""

    page: int
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    continued_from_prev: bool = False


class ProcessedFAQ(BaseModel):
    """Structured FAQ entry parsed from the FAQ Directory section."""

    faq_id: str
    question: str
    answer: str
    policy_reference: str = ""
    extra_lines: list[str] = Field(default_factory=list)
    page: int
    page_end: int


class ProcessedSection(BaseModel):
    """Structured document section with cleaned text, tables, and optional FAQs."""

    section_number: int
    title: str
    page: int
    page_end: int
    text: str = ""
    tables: list[ProcessedTable] = Field(default_factory=list)
    faqs: list[ProcessedFAQ] = Field(default_factory=list)


class ProcessedDocument(BaseModel):
    """Cleaned and structured document saved to data/processed/sample_N.json."""

    source: str
    category: str
    doc_title: str = ""
    doc_code: str = ""
    effective_date: str = ""
    issuing_authority: str = ""
    classification: str = ""
    page_count: int = 0
    section_count: int = 0
    table_count: int = 0
    faq_count: int = 0
    rupee_fixes: int = 0
    continuation_tables_fixed: int = 0
    black_squares_remaining: int = 0
    sections: list[ProcessedSection] = Field(default_factory=list)


class Chunk(BaseModel):
    """Single retrievable chunk saved to data/chunks/chunks.jsonl."""

    chunk_id: str
    source: str
    doc_title: str
    doc_code: str
    effective_date: str
    category: str
    chunk_type: Literal["section", "table", "faq"]
    section_number: int
    section: str
    page: int
    page_end: int
    faq_id: str = ""
    policy_reference: str = ""
    policy_codes: str = ""
    dup_group: str = ""
    table_json: str = ""
    token_count: int
    embed_text: str
    text: str

