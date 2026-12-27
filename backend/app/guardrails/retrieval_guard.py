"""Guard 2 (Retrieval): relevance check and safe XML data wrapping."""

from __future__ import annotations

import html

from app.guardrails.models import GuardResult, log_guard_event

# Escape tags that could close or spoof the <context>/<source> blocks.
_DANGEROUS_TAGS = ("</context>", "<context", "</source>", "<source", "</question>", "<question")


def sanitize_chunk_text(text: str) -> str:
    """Escape angle brackets if chunk text contains XML-like control tags."""
    lower = text.lower()
    if any(tag in lower for tag in _DANGEROUS_TAGS):
        return html.escape(text, quote=False)
    return text


def format_context_blocks(hits: list[dict]) -> tuple[str, dict[str, dict]]:
    """Wrap retrieved chunks as labeled <source> XML blocks (Safeguard 3 + 6).

    Returns (context_xml, source_map) where source_map maps 'S1' -> hit dict.
    """
    blocks: list[str] = []
    source_map: dict[str, dict] = {}
    for idx, hit in enumerate(hits, start=1):
        sid = f"S{idx}"
        meta = hit["metadata"]
        source_map[sid] = hit
        safe_text = sanitize_chunk_text(hit["text"])
        blocks.append(
            f'<source id="{sid}" file="{meta.get("source", "")}" '
            f'section="{meta.get("section", "")}" page="{meta.get("page", "")}" '
            f'effective_date="{meta.get("effective_date", "")}" '
            f'policy_codes="{meta.get("policy_codes", "")}">\n{safe_text}\n</source>'
        )
    return "\n\n".join(blocks), source_map


def check_retrieval(hits: list[dict]) -> GuardResult:
    """Verify retrieved chunks exist and wrap them safely as data."""
    if not hits:
        return log_guard_event(
            GuardResult(
                guard="retrieval",
                action="block",
                reason="no_relevant_chunks",
                content="I don't have enough information in the FinBase policy documents to answer that.",
            )
        )
    context_xml, _ = format_context_blocks(hits)
    return GuardResult(
        guard="retrieval",
        action="allow",
        reason="ok",
        content=context_xml,
        details={"chunk_count": len(hits)},
    )
