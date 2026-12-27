"""Tests for document_loader.py parsed outputs."""

from __future__ import annotations

import json

from app import config
from app.schemas.document import ParsedDocument


def test_all_six_parsed_files_exist() -> None:
    expected = [f"sample_{i}.json" for i in range(1, 7)]
    actual = sorted(p.name for p in config.PARSED_DIR.glob("*.json"))
    assert actual == expected


def test_parsed_documents_have_blocks_and_tables_in_order() -> None:
    for pdf_name in config.DOC_CATEGORIES:
        path = config.PARSED_DIR / f"{pdf_name.replace('.pdf', '.json')}"
        doc = ParsedDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
        assert doc.page_count >= 25
        assert doc.total_tables > 0
        for page in doc.pages:
            assert len(page.blocks) > 0
            ys = [b.bbox[1] for b in page.blocks]
            assert ys == sorted(ys), f"Blocks out of reading order on {pdf_name} p{page.page}"


def test_sample_1_page_1_fd_table_extracted() -> None:
    path = config.PARSED_DIR / "sample_1.json"
    doc = ParsedDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
    tables = [b.content for b in doc.pages[0].blocks if b.type == "table"]
    assert len(tables) == 1
    assert tables[0].headers == [
        "Tenure Bucket",
        "Regular Customer Rate (p.a.)",
        "Senior Citizen Rate (60+ yrs)",
        "Compounding Frequency",
    ]
    assert len(tables[0].rows) == 5
    assert tables[0].rows[2][1] == "7.50% p.a."
    assert tables[0].rows[2][2] == "8.00% p.a."
