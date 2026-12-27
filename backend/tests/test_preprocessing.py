"""Tests for preprocessing.py cleaning, table restoration, and FAQ parsing."""

from __future__ import annotations

import json

from app import config
from app.schemas.document import ProcessedDocument
from app.services.preprocessing import clean_text


def test_clean_text_fixes_broken_rupee_and_preserves_codes() -> None:
    raw = "Min deposit **I1,000** up to I50,00,000 (code API-100, item I-2)."
    cleaned, rupee_fixes, black_sq = clean_text(raw)
    assert cleaned == "Min deposit ₹1,000 up to ₹50,00,000 (code API-100, item I-2)."
    assert rupee_fixes == 2
    assert black_sq == 0


def test_processed_documents_clean_and_complete() -> None:
    for pdf_name in config.DOC_CATEGORIES:
        path = config.PROCESSED_DIR / f"{pdf_name.replace('.pdf', '.json')}"
        raw_text = path.read_text(encoding="utf-8")
        assert "**" not in raw_text
        assert "#section-" not in raw_text
        assert "\u25a0" not in raw_text

        doc = ProcessedDocument.model_validate(json.loads(raw_text))
        assert doc.doc_code != ""
        assert doc.effective_date != ""
        assert doc.black_squares_remaining == 0
        assert doc.faq_count == 100

        for sec in doc.sections:
            for faq in sec.faqs:
                assert faq.question.strip() != ""
                assert faq.answer.strip() != ""
                assert faq.policy_reference.strip() != ""
                assert faq.question.count("(") == faq.question.count(")")


def test_continuation_table_headers_restored() -> None:
    path = config.PROCESSED_DIR / "sample_4.json"
    doc = ProcessedDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
    continued = [t for s in doc.sections for t in s.tables if t.continued_from_prev]
    assert len(continued) == 1
    assert continued[0].headers == [
        "Standard Code",
        "Service Type",
        "Daily Limit",
        "Monthly Cap",
        "Fee Beyond Limit",
    ]
    assert continued[0].rows[0][0] == "SAV-OPS-501"
