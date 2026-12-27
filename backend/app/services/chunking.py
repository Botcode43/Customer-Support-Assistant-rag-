"""Step 3 of ingestion: structure-aware, token-bounded chunking for FinBase docs."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app import config
from app.schemas.document import (
    Chunk,
    ProcessedDocument,
    ProcessedFAQ,
    ProcessedSection,
    ProcessedTable,
)

# Policy / clause / rule / batch / error code extractor (preserves every code).
POLICY_CODE_PATTERN = re.compile(
    r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b|\bU\d{2}\b|\bE\d{2,}\b"
)

# Human-readable category label prefix for context lines.
CATEGORY_LABELS: dict[str, str] = {
    "fixed_deposits": "Fixed Deposits & Wealth",
    "payments_upi": "Payments, UPI & Refunds",
    "credit_cards": "Credit Cards",
    "savings_accounts": "Savings & Banking Ops",
    "personal_loans": "Personal Loans",
    "kyc_compliance": "KYC, Compliance & Security",
}

# ID-only masking patterns for dup_group. Amounts, rates, days, limits, and
# conditions are intentionally NEVER masked.
DUP_MASK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bQ\d{3}\b"), "<FAQ_ID>"),
    (
        re.compile(
            r"\b(incident case|product query|operational inquiry|operational case|security case|"
            r"card operational case|case|query|inquiry|node|clause|batch job|batch|job)\s+#?\d+\b",
            re.I,
        ),
        r"\1 <NUM>",
    ),
    (re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b"), "<CODE>"),
    (re.compile(r"\b(Rule|Standard)\s+\d+\.\d+\b", re.I), r"\1 <NUM>"),
    (re.compile(r"\bSection\s+\d+\b", re.I), "Section <NUM>"),
]

_TOKENIZER = None
_TOKENIZER_TRIED = False


def get_tokenizer():
    """Load and cache Hugging Face tokenizer if installed (fallback to None on lean prod)."""
    global _TOKENIZER, _TOKENIZER_TRIED
    if not _TOKENIZER_TRIED:
        _TOKENIZER_TRIED = True
        try:
            from transformers import AutoTokenizer

            _TOKENIZER = AutoTokenizer.from_pretrained("sentence-transformers/all-MiniLM-L6-v2")
        except Exception:
            _TOKENIZER = None
    return _TOKENIZER


def count_tokens(text: str) -> int:
    """Count tokens via HF tokenizer when installed, or lightweight estimate in lean prod."""
    tokenizer = get_tokenizer()
    if tokenizer is not None:
        return len(tokenizer.encode(text, add_special_tokens=True))
    return max(1, int(len(text.split()) * 1.4) + 2)


def extract_policy_codes(text: str) -> list[str]:
    """Return sorted unique policy/protocol/error codes found in text."""
    seen: dict[str, None] = {}
    for m in POLICY_CODE_PATTERN.finditer(text):
        code = m.group(0)
        # Skip short English hyphenated words if uppercase rule somehow matched.
        if any(ch.isdigit() for ch in code) or code.count("-") >= 2:
            seen[code] = None
    return list(seen.keys())


def compute_dup_group(text: str) -> str:
    """Compute a short stable key after masking IDs only (never amounts/rates/conditions)."""
    masked = text
    for pattern, repl in DUP_MASK_PATTERNS:
        masked = pattern.sub(repl, masked)
    masked = " ".join(masked.lower().split())
    return hashlib.sha1(masked.encode("utf-8")).hexdigest()[:10]


def _context_line(category: str, section: ProcessedSection) -> str:
    """Build the short context header prepended to every chunk's embed_text."""
    cat_label = CATEGORY_LABELS.get(category, category.replace("_", " ").title())
    return f"{cat_label} > Section {section.section_number}: {section.title}"


def _format_table_row(headers: list[str], row: list[str]) -> str:
    """Serialize one table row as `Column: value` pairs joined by ' | '."""
    parts: list[str] = []
    for i, cell in enumerate(row):
        header = headers[i].strip() if i < len(headers) and headers[i].strip() else f"Col {i + 1}"
        value = cell.strip()
        parts.append(f"{header}: {value}")
    return " | ".join(parts)


def _split_text_to_fit(body: str, context: str, limit: int, overlap: int) -> list[str]:
    """Split body text so `context + '\\n' + piece` never exceeds `limit` tokens."""
    if not body.strip():
        return []
    full_candidate = f"{context}\n{body}"
    if count_tokens(full_candidate) <= limit:
        return [body.strip()]

    # Reserve tokens for context line and newline.
    available = max(40, limit - count_tokens(context) - 2)
    effective_overlap = min(overlap, max(0, available // 4))

    splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n", "\n• ", "\n- ", "\n", ". ", " ", ""],
        chunk_size=available,
        chunk_overlap=effective_overlap,
        length_function=count_tokens,
        keep_separator=True,
    )
    pieces = [p.strip() for p in splitter.split_text(body) if p.strip()]

    # Guarantee hard ceiling even if tokenizer counts boundary tokens differently.
    verified: list[str] = []
    for piece in pieces:
        if count_tokens(f"{context}\n{piece}") <= limit:
            verified.append(piece)
        else:
            words = piece.split()
            cur: list[str] = []
            for w in words:
                trial = " ".join(cur + [w])
                if cur and count_tokens(f"{context}\n{trial}") > limit:
                    verified.append(" ".join(cur))
                    cur = [w]
                else:
                    cur.append(w)
            if cur:
                verified.append(" ".join(cur))
    return verified


def _chunk_section_text(
    doc: ProcessedDocument,
    section: ProcessedSection,
    context: str,
) -> list[Chunk]:
    """Create one or more chunks for a section's prose/bullet text."""
    if not section.text.strip():
        return []

    pieces = _split_text_to_fit(
        section.text,
        context,
        limit=config.CHUNK_TOKEN_LIMIT,
        overlap=config.CHUNK_OVERLAP_TOKENS,
    )
    chunks: list[Chunk] = []
    stem = Path(doc.source).stem

    for idx, piece in enumerate(pieces):
        embed_text = f"{context}\n{piece}"
        tok_count = count_tokens(embed_text)
        codes = extract_policy_codes(piece)
        chunk_id = (
            f"{stem}_sec_{section.section_number:02d}"
            if len(pieces) == 1
            else f"{stem}_sec_{section.section_number:02d}_p{idx + 1}"
        )
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                source=doc.source,
                doc_title=doc.doc_title,
                doc_code=doc.doc_code,
                effective_date=doc.effective_date,
                category=doc.category,
                chunk_type="section",
                section_number=section.section_number,
                section=section.title,
                page=section.page,
                page_end=section.page_end,
                policy_codes="|".join(codes),
                dup_group=compute_dup_group(piece),
                token_count=tok_count,
                embed_text=embed_text,
                text=piece,
            )
        )
    return chunks


def _chunk_table(
    doc: ProcessedDocument,
    section: ProcessedSection,
    table: ProcessedTable,
    table_idx: int,
    context: str,
) -> list[Chunk]:
    """Create one or more table chunks formatted as `Column: value`, never splitting a row."""
    if not table.rows:
        return []

    row_lines = [_format_table_row(table.headers, row) for row in table.rows]
    limit = config.CHUNK_TOKEN_LIMIT
    groups: list[list[tuple[str, list[str]]]] = []
    current_group: list[tuple[str, list[str]]] = []

    for row_line, raw_row in zip(row_lines, table.rows):
        trial_body = "\n".join([g[0] for g in current_group] + [row_line])
        if current_group and count_tokens(f"{context}\n{trial_body}") > limit:
            groups.append(current_group)
            current_group = [(row_line, raw_row)]
        else:
            current_group.append((row_line, raw_row))
    if current_group:
        groups.append(current_group)

    chunks: list[Chunk] = []
    stem = Path(doc.source).stem
    for part_idx, group in enumerate(groups):
        body = "\n".join(g[0] for g in group)
        raw_rows_part = [g[1] for g in group]
        table_payload = json.dumps(
            {"columns": table.headers, "rows": raw_rows_part},
            ensure_ascii=False,
        )
        embed_text = f"{context}\n{body}"
        tok_count = count_tokens(embed_text)
        codes = extract_policy_codes(body)
        chunk_id = (
            f"{stem}_sec_{section.section_number:02d}_tbl_{table_idx}"
            if len(groups) == 1
            else f"{stem}_sec_{section.section_number:02d}_tbl_{table_idx}_p{part_idx + 1}"
        )
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                source=doc.source,
                doc_title=doc.doc_title,
                doc_code=doc.doc_code,
                effective_date=doc.effective_date,
                category=doc.category,
                chunk_type="table",
                section_number=section.section_number,
                section=section.title,
                page=table.page,
                page_end=table.page,
                policy_codes="|".join(codes),
                dup_group=compute_dup_group(body),
                table_json=table_payload,
                token_count=tok_count,
                embed_text=embed_text,
                text=body,
            )
        )
    return chunks


def _chunk_faq(
    doc: ProcessedDocument,
    section: ProcessedSection,
    faq: ProcessedFAQ,
    context: str,
) -> Chunk:
    """Create exactly one chunk per FAQ: embed_text = context + Q + A; text adds extra lines."""
    qa_text = f"{faq.faq_id}: {faq.question}\n{faq.answer}".strip()
    embed_text = f"{context}\n{qa_text}"
    if count_tokens(embed_text) > config.CHUNK_TOKEN_LIMIT:
        # Trim only trailing excess if a single FAQ somehow exceeds limit (rare).
        qa_pieces = _split_text_to_fit(
            qa_text, context, limit=config.CHUNK_TOKEN_LIMIT, overlap=0
        )
        embed_text = f"{context}\n{qa_pieces[0]}"

    full_lines = [qa_text]
    if faq.extra_lines:
        full_lines.extend(faq.extra_lines)
    full_text = "\n".join(full_lines)

    codes = extract_policy_codes(full_text)
    if faq.policy_reference and faq.policy_reference not in codes:
        codes.insert(0, faq.policy_reference)

    stem = Path(doc.source).stem
    return Chunk(
        chunk_id=f"{stem}_faq_{faq.faq_id.lower()}",
        source=doc.source,
        doc_title=doc.doc_title,
        doc_code=doc.doc_code,
        effective_date=doc.effective_date,
        category=doc.category,
        chunk_type="faq",
        section_number=section.section_number,
        section=section.title,
        page=faq.page,
        page_end=faq.page_end,
        faq_id=faq.faq_id,
        policy_reference=faq.policy_reference,
        policy_codes="|".join(codes),
        dup_group=compute_dup_group(qa_text),
        token_count=count_tokens(embed_text),
        embed_text=embed_text,
        text=full_text,
    )


def chunk_document(doc: ProcessedDocument) -> list[Chunk]:
    """Chunk a single ProcessedDocument into section, table, and FAQ chunks."""
    chunks: list[Chunk] = []
    for section in doc.sections:
        context = _context_line(doc.category, section)
        chunks.extend(_chunk_section_text(doc, section, context))
        for t_idx, table in enumerate(section.tables, start=1):
            chunks.extend(_chunk_table(doc, section, table, t_idx, context))
        for faq in section.faqs:
            chunks.append(_chunk_faq(doc, section, faq, context))
    return chunks


def summarize_chunks(chunks: list[Chunk]) -> dict:
    """Compute counts, duplicate group stats, and max token count for reporting."""
    by_type = Counter(c.chunk_type for c in chunks)
    by_source = Counter(c.source for c in chunks)
    dup_counts = Counter(c.dup_group for c in chunks)
    repeated_groups = {g: n for g, n in dup_counts.items() if n > 1}
    max_tokens = max((c.token_count for c in chunks), default=0)
    return {
        "total_chunks": len(chunks),
        "by_type": dict(by_type),
        "by_source": dict(sorted(by_source.items())),
        "unique_dup_groups": len(dup_counts),
        "repeated_dup_groups": len(repeated_groups),
        "repeated_chunks_total": sum(repeated_groups.values()),
        "top_repeated_groups": sorted(
            repeated_groups.items(), key=lambda x: x[1], reverse=True
        )[:10],
        "max_tokens": max_tokens,
    }


def chunk_all(
    processed_dir: Path | None = None,
    chunks_file: Path | None = None,
) -> list[Chunk]:
    """Chunk all processed JSONs and write JSONL output to chunks_file."""
    src_dir = processed_dir or config.PROCESSED_DIR
    out_file = chunks_file or config.CHUNKS_FILE
    out_file.parent.mkdir(parents=True, exist_ok=True)

    all_chunks: list[Chunk] = []
    for json_path in sorted(src_dir.glob("*.json")):
        doc = ProcessedDocument.model_validate(
            json.loads(json_path.read_text(encoding="utf-8"))
        )
        all_chunks.extend(chunk_document(doc))

    with out_file.open("w", encoding="utf-8") as f:
        for chunk in all_chunks:
            f.write(chunk.model_dump_json() + "\n")

    return all_chunks


if __name__ == "__main__":
    config.ensure_directories()
    all_chunks = chunk_all()
    stats = summarize_chunks(all_chunks)
    print(json.dumps(stats, indent=2))
