"""Step 1 of ingestion: parse PDFs page by page into structured JSON using PyMuPDF."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app import config
from app.schemas.document import Block, ParsedDocument, ParsedPage, TableContent


def _rects_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    min_ratio: float = 0.5,
) -> bool:
    """Return True if block `a` is mostly inside table rect `b`."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0 = max(ax0, bx0)
    iy0 = max(ay0, by0)
    ix1 = min(ax1, bx1)
    iy1 = min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    inter_area = (ix1 - ix0) * (iy1 - iy0)
    block_area = max((ax1 - ax0) * (ay1 - ay0), 1e-6)
    return (inter_area / block_area) >= min_ratio


def _clean_cell(value: str | None) -> str:
    """Normalize None and line breaks inside a table cell without altering values."""
    if value is None:
        return ""
    return " ".join(str(value).split())


def _extract_tables(page: pymupdf.Page) -> tuple[list[Block], list[tuple[float, float, float, float]]]:
    """Detect tables on a page using PyMuPDF and return table blocks and their bboxes."""
    table_blocks: list[Block] = []
    table_bboxes: list[tuple[float, float, float, float]] = []

    finder = page.find_tables()
    for table in finder.tables:
        raw_rows = table.extract()
        if not raw_rows:
            continue

        cleaned_rows = [[_clean_cell(cell) for cell in row] for row in raw_rows]
        # Skip completely empty tables.
        if not any(any(cell for cell in row) for row in cleaned_rows):
            continue

        headers = cleaned_rows[0]
        rows = cleaned_rows[1:]
        bbox = tuple(round(float(v), 2) for v in table.bbox)
        table_bboxes.append(bbox)
        table_blocks.append(
            Block(
                page=page.number + 1,
                type="table",
                bbox=bbox,
                content=TableContent(headers=headers, rows=rows),
            )
        )

    return table_blocks, table_bboxes


def _extract_text_blocks(
    page: pymupdf.Page,
    table_bboxes: list[tuple[float, float, float, float]],
) -> list[Block]:
    """Extract text blocks that do not fall inside any detected table bbox."""
    text_blocks: list[Block] = []
    for raw_block in page.get_text("blocks"):
        x0, y0, x1, y1, text, _block_no, block_type = raw_block
        if block_type != 0:  # skip non-text blocks (e.g. images)
            continue
        cleaned_text = text.strip()
        if not cleaned_text:
            continue
        bbox = (round(float(x0), 2), round(float(y0), 2), round(float(x1), 2), round(float(y1), 2))
        if any(_rects_overlap(bbox, tb) for tb in table_bboxes):
            continue
        text_blocks.append(
            Block(
                page=page.number + 1,
                type="text",
                bbox=bbox,
                content=cleaned_text,
            )
        )
    return text_blocks


def parse_pdf(pdf_path: Path, category: str | None = None) -> ParsedDocument:
    """Parse a single PDF file into a ParsedDocument with blocks in reading order."""
    source_name = pdf_path.name
    doc_category = category or config.DOC_CATEGORIES.get(source_name, "unknown")

    pages: list[ParsedPage] = []
    total_tables = 0

    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            table_blocks, table_bboxes = _extract_tables(page)
            text_blocks = _extract_text_blocks(page, table_bboxes)
            combined = sorted(
                table_blocks + text_blocks,
                key=lambda b: (b.bbox[1], b.bbox[0]),
            )
            total_tables += len(table_blocks)
            pages.append(
                ParsedPage(
                    page=page.number + 1,
                    width=round(float(page.rect.width), 2),
                    height=round(float(page.rect.height), 2),
                    blocks=combined,
                    table_count=len(table_blocks),
                )
            )

    return ParsedDocument(
        source=source_name,
        category=doc_category,
        page_count=len(pages),
        total_tables=total_tables,
        pages=pages,
    )


def render_table_pages(
    pdf_path: Path,
    parsed_doc: ParsedDocument,
    output_dir: Path | None = None,
    dpi: int = 150,
) -> list[Path]:
    """Render pages containing detected tables to PNG for manual visual inspection."""
    target_dir = output_dir or config.PAGES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    rendered: list[Path] = []
    stem = pdf_path.stem
    table_page_numbers = [p.page for p in parsed_doc.pages if p.table_count > 0]
    if not table_page_numbers:
        return rendered

    with pymupdf.open(pdf_path) as doc:
        for page_num in table_page_numbers:
            page = doc[page_num - 1]
            pix = page.get_pixmap(dpi=dpi)
            out_path = target_dir / f"{stem}_page_{page_num}.png"
            pix.save(out_path)
            rendered.append(out_path)
    return rendered


def parse_all_pdfs(
    raw_dir: Path | None = None,
    parsed_dir: Path | None = None,
    render_tables: bool = True,
) -> list[ParsedDocument]:
    """Parse every PDF in raw_dir and save each result to parsed_dir/sample_N.json."""
    src_dir = raw_dir or config.RAW_DIR
    dst_dir = parsed_dir or config.PARSED_DIR
    dst_dir.mkdir(parents=True, exist_ok=True)

    pdf_files = sorted(src_dir.glob("*.pdf"))
    parsed_docs: list[ParsedDocument] = []

    for pdf_path in pdf_files:
        parsed_doc = parse_pdf(pdf_path)
        out_path = dst_dir / f"{pdf_path.stem}.json"
        out_path.write_text(parsed_doc.model_dump_json(indent=2), encoding="utf-8")
        if render_tables:
            render_table_pages(pdf_path, parsed_doc)
        parsed_docs.append(parsed_doc)

    return parsed_docs


if __name__ == "__main__":
    config.ensure_directories()
    docs = parse_all_pdfs(render_tables=True)
    for d in docs:
        table_pages = [p.page for p in d.pages if p.table_count > 0]
        print(
            f"{d.source} ({d.category}): {d.page_count} pages, "
            f"{d.total_tables} tables on pages {table_pages}"
        )
