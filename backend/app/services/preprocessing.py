"""Step 2 of ingestion: clean parsed PDFs and build structured sections, tables, and FAQs."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from app import config
from app.schemas.document import (
    ParsedDocument,
    ProcessedDocument,
    ProcessedFAQ,
    ProcessedSection,
    ProcessedTable,
    TableContent,
)

# Broken rupee glyph extracted by PyMuPDF as ASCII 'I' directly before a digit.
RUPEE_I_PATTERN = re.compile(r"(?<![A-Za-z0-9\-])I(?=\d)")
MARKDOWN_BOLD_PATTERN = re.compile(r"\*\*")
SECTION_HEADING_PATTERN = re.compile(r"^Section\s+(\d+):\s*(.+)$")
FAQ_START_PATTERN = re.compile(r"^(Q\d{3}):\s*(.*)$")
DATA_ROW_CODE_PATTERN = re.compile(r"^[A-Z]{2,}-[A-Z0-9\-]+\d")
POLICY_REF_PATTERN = re.compile(
    r"\[Reference[^\]]*?\b([A-Z]{2,}(?:-[A-Z0-9]+)+)\b[^\]]*\]"
)
POLICY_REF_FALLBACK_PATTERN = re.compile(r"\b([A-Z]{2,}-[A-Z]{2,}-\d{2,}[A-Z0-9]*)\b")
BULLET_PREFIXES = ("•", "-", "*", "–")


def clean_text(text: str) -> tuple[str, int, int]:
    """Normalize unicode, fix broken rupee 'I' glyphs, strip '**', collapse spaces.

    Preserves casing, punctuation, numbers, rates, charges, dates, and policy codes.
    Returns (cleaned_text, rupee_fix_count, black_square_count).
    """
    normalized = unicodedata.normalize("NFKC", text)
    normalized, rupee_fixes = RUPEE_I_PATTERN.subn("₹", normalized)
    normalized = MARKDOWN_BOLD_PATTERN.sub("", normalized)
    # Collapse repeated horizontal spaces per line while preserving line breaks.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in normalized.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    black_squares = cleaned.count("\u25a0")
    return cleaned, rupee_fixes, black_squares


def join_wrapped_lines(lines: list[str]) -> str:
    """Join soft-wrapped lines inside paragraphs while keeping bullets and headings separate."""
    if not lines:
        return ""

    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        is_bullet = line.startswith(BULLET_PREFIXES)
        is_heading = bool(SECTION_HEADING_PATTERN.match(line)) or bool(
            FAQ_START_PATTERN.match(line)
        )
        if not out or is_bullet or is_heading:
            out.append(line)
        else:
            prev = out[-1]
            # Keep line break if previous line ended a sentence and current looks like a label.
            if prev.endswith(":") or prev.endswith((".", "!", "?")) and is_heading:
                out.append(line)
            else:
                out[-1] = f"{prev} {line}"
    return "\n".join(out)


def _is_toc_line(line: str) -> bool:
    """Return True if a line belongs to the markdown-formatted Table of Contents."""
    stripped = line.strip()
    if stripped.lower() == "table of contents":
        return True
    if "#section-" in stripped:
        return True
    return False


def _extract_header_metadata(blocks: list[tuple[int, str, str | TableContent]]) -> tuple[dict[str, str], int]:
    """Read title, document code, effective date, authority, and classification from top of page 1."""
    meta = {
        "doc_title": "",
        "doc_code": "",
        "effective_date": "",
        "issuing_authority": "",
        "classification": "",
    }
    in_toc = False
    start_idx = 0

    for idx, (page_num, btype, content) in enumerate(blocks):
        if btype != "text" or not isinstance(content, str):
            start_idx = idx
            break
        first_line = content.splitlines()[0].strip()
        if SECTION_HEADING_PATTERN.match(first_line) and not _is_toc_line(first_line):
            start_idx = idx
            break
        if page_num > 2:
            start_idx = idx
            break

        if first_line.lower() == "table of contents":
            in_toc = True
            continue
        if in_toc:
            if _is_toc_line(content):
                continue
            # First non-TOC line ends TOC scanning.
            start_idx = idx
            break

        cleaned = content.strip()
        if not meta["doc_title"] and not ":" in cleaned:
            meta["doc_title"] = cleaned
        elif cleaned.lower().startswith("document code:"):
            meta["doc_code"] = cleaned.split(":", 1)[1].strip()
        elif cleaned.lower().startswith("effective date:"):
            meta["effective_date"] = cleaned.split(":", 1)[1].strip()
        elif cleaned.lower().startswith("issuing authority:"):
            meta["issuing_authority"] = cleaned.split(":", 1)[1].strip()
        elif cleaned.lower().startswith("classification:"):
            meta["classification"] = cleaned.split(":", 1)[1].strip()

    return meta, start_idx


def _extract_policy_reference(text: str) -> str:
    """Extract the primary policy reference code from an FAQ answer if present."""
    m = POLICY_REF_PATTERN.search(text)
    if m:
        return m.group(1)
    m2 = POLICY_REF_FALLBACK_PATTERN.search(text)
    if m2:
        return m2.group(1)
    return ""


def _parse_faqs_from_lines(lines: list[tuple[int, str]]) -> tuple[list[ProcessedFAQ], list[str]]:
    """Parse Q001..Q100 FAQ entries from (page, text) lines inside a FAQ section."""
    faqs: list[ProcessedFAQ] = []
    preamble: list[str] = []
    current: dict | None = None

    def _flush() -> None:
        if current is None:
            return
        question = join_wrapped_lines(current["question_lines"]).strip()
        answer = join_wrapped_lines(current["answer_lines"]).strip()
        extra_lines = [line.strip() for line in current["extra_lines"] if line.strip()]
        policy_ref = _extract_policy_reference(answer)
        faqs.append(
            ProcessedFAQ(
                faq_id=current["faq_id"],
                question=question,
                answer=answer,
                policy_reference=policy_ref,
                extra_lines=extra_lines,
                page=current["page"],
                page_end=current["page_end"],
            )
        )

    for page_num, raw_block in lines:
        for line in raw_block.splitlines():
            s = line.strip()
            if not s:
                continue
            m = FAQ_START_PATTERN.match(s)
            if m:
                _flush()
                current = {
                    "faq_id": m.group(1),
                    "question_lines": [m.group(2).strip()] if m.group(2).strip() else [],
                    "answer_lines": [],
                    "extra_lines": [],
                    "page": page_num,
                    "page_end": page_num,
                    "state": "question",
                }
                continue

            if current is None:
                preamble.append(s)
                continue

            current["page_end"] = page_num
            if s.startswith(BULLET_PREFIXES):
                current["extra_lines"].append(s)
                current["state"] = "extra"
            elif current["state"] == "question":
                # Keep appending wrapped question lines until any parenthetical
                # (e.g. "(Payment incident case 1)") closes and '?' has appeared.
                prev_q = " ".join(current["question_lines"])
                parens_balanced = prev_q.count("(") <= prev_q.count(")")
                if parens_balanced and ("?" in prev_q or prev_q.endswith(")")):
                    current["answer_lines"].append(s)
                    current["state"] = "answer"
                else:
                    current["question_lines"].append(s)
            elif current["state"] == "answer":
                current["answer_lines"].append(s)
            else:
                current["extra_lines"].append(s)

    _flush()
    return faqs, preamble


def preprocess_document(parsed_doc: ParsedDocument) -> ProcessedDocument:
    """Clean and structure a ParsedDocument into sections, tables, and FAQs."""
    rupee_fixes_total = 0
    black_squares_total = 0
    continuation_fixed = 0

    # Flatten blocks in reading order while cleaning text and cells.
    flat_blocks: list[tuple[int, str, str | TableContent]] = []
    for pg in parsed_doc.pages:
        for block in pg.blocks:
            if block.type == "text" and isinstance(block.content, str):
                cleaned, rf, bs = clean_text(block.content)
                rupee_fixes_total += rf
                black_squares_total += bs
                if cleaned and not _is_toc_line(cleaned):
                    flat_blocks.append((pg.page, "text", cleaned))
                elif cleaned and _is_toc_line(cleaned):
                    # Keep TOC markers briefly for header boundary detection.
                    flat_blocks.append((pg.page, "text", cleaned))
            elif block.type == "table" and isinstance(block.content, TableContent):
                new_headers: list[str] = []
                for cell in block.content.headers:
                    c, rf, bs = clean_text(cell)
                    rupee_fixes_total += rf
                    black_squares_total += bs
                    new_headers.append(c)
                new_rows: list[list[str]] = []
                for row in block.content.rows:
                    cleaned_row: list[str] = []
                    for cell in row:
                        c, rf, bs = clean_text(cell)
                        rupee_fixes_total += rf
                        black_squares_total += bs
                        cleaned_row.append(c)
                    new_rows.append(cleaned_row)
                flat_blocks.append(
                    (pg.page, "table", TableContent(headers=new_headers, rows=new_rows))
                )

    header_meta, start_idx = _extract_header_metadata(flat_blocks)

    sections: list[ProcessedSection] = []
    current_section: ProcessedSection | None = None
    current_text_lines: list[tuple[int, str]] = []
    last_table_headers: list[str] = []

    def _flush_section() -> None:
        if current_section is None:
            return
        if "faq" in current_section.title.lower():
            faqs, preamble = _parse_faqs_from_lines(current_text_lines)
            current_section.faqs = faqs
            current_section.text = join_wrapped_lines(preamble)
        else:
            current_section.text = join_wrapped_lines(
                [line for _, line in current_text_lines]
            )
        sections.append(current_section)

    for page_num, btype, content in flat_blocks[start_idx:]:
        if btype == "text" and isinstance(content, str):
            if _is_toc_line(content):
                continue
            # A text block may contain a section heading on its first line or inside.
            lines = content.splitlines()
            buffer: list[str] = []
            for line in lines:
                m = SECTION_HEADING_PATTERN.match(line.strip())
                if m:
                    if buffer and current_section is not None:
                        current_text_lines.append((page_num, "\n".join(buffer)))
                        current_section.page_end = max(current_section.page_end, page_num)
                        buffer = []
                    _flush_section()
                    current_section = ProcessedSection(
                        section_number=int(m.group(1)),
                        title=m.group(2).strip(),
                        page=page_num,
                        page_end=page_num,
                    )
                    current_text_lines = []
                else:
                    buffer.append(line)
            if buffer and current_section is not None:
                current_text_lines.append((page_num, "\n".join(buffer)))
                current_section.page_end = max(current_section.page_end, page_num)
        elif btype == "table" and isinstance(content, TableContent):
            if current_section is None:
                continue
            headers = content.headers
            rows = content.rows
            continued = False
            if (
                headers
                and last_table_headers
                and len(headers) == len(last_table_headers)
                and DATA_ROW_CODE_PATTERN.match(headers[0])
            ):
                rows = [headers] + rows
                headers = list(last_table_headers)
                continued = True
                continuation_fixed += 1
            else:
                last_table_headers = list(headers)

            current_section.tables.append(
                ProcessedTable(
                    page=page_num,
                    headers=headers,
                    rows=rows,
                    continued_from_prev=continued,
                )
            )
            current_section.page_end = max(current_section.page_end, page_num)

    _flush_section()

    total_tables = sum(len(s.tables) for s in sections)
    total_faqs = sum(len(s.faqs) for s in sections)

    return ProcessedDocument(
        source=parsed_doc.source,
        category=parsed_doc.category,
        doc_title=header_meta["doc_title"],
        doc_code=header_meta["doc_code"],
        effective_date=header_meta["effective_date"],
        issuing_authority=header_meta["issuing_authority"],
        classification=header_meta["classification"],
        page_count=parsed_doc.page_count,
        section_count=len(sections),
        table_count=total_tables,
        faq_count=total_faqs,
        rupee_fixes=rupee_fixes_total,
        continuation_tables_fixed=continuation_fixed,
        black_squares_remaining=black_squares_total,
        sections=sections,
    )


def preprocess_all(
    parsed_dir: Path | None = None,
    processed_dir: Path | None = None,
) -> list[ProcessedDocument]:
    """Process every parsed JSON in parsed_dir and write to processed_dir."""
    src_dir = parsed_dir or config.PARSED_DIR
    dst_dir = processed_dir or config.PROCESSED_DIR
    dst_dir.mkdir(parents=True, exist_ok=True)

    results: list[ProcessedDocument] = []
    for json_path in sorted(src_dir.glob("*.json")):
        parsed_doc = ParsedDocument.model_validate(
            json.loads(json_path.read_text(encoding="utf-8"))
        )
        processed_doc = preprocess_document(parsed_doc)
        out_path = dst_dir / json_path.name
        out_path.write_text(processed_doc.model_dump_json(indent=2), encoding="utf-8")
        results.append(processed_doc)
    return results


if __name__ == "__main__":
    config.ensure_directories()
    docs = preprocess_all()
    for d in docs:
        print(
            f"{d.source} | {d.doc_code} | eff={d.effective_date} | "
            f"sections={d.section_count} tables={d.table_count} (cont_fixed={d.continuation_tables_fixed}) "
            f"faqs={d.faq_count} rupee_fixes={d.rupee_fixes} black_sq={d.black_squares_remaining}"
        )
