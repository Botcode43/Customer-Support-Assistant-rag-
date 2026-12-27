"""Tests for chunking.py token limits, dup_group masking, and policy code preservation."""

from __future__ import annotations

import json

from app import config
from app.services.chunking import compute_dup_group


def _load_chunks() -> list[dict]:
    return [
        json.loads(line)
        for line in config.CHUNKS_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_chunks_jsonl_integrity_and_token_limit() -> None:
    chunks = _load_chunks()
    assert len(chunks) > 0
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "Duplicate chunk_id found"

    for c in chunks:
        assert c["text"].strip() != ""
        assert c["embed_text"].strip() != ""
        assert 0 < c["token_count"] <= config.CHUNK_TOKEN_LIMIT
        assert c["dup_group"] != ""
        for key, val in c.items():
            assert val is not None, f"Null value in metadata field {key}"


def test_faq_count_matches_all_six_pdfs() -> None:
    chunks = _load_chunks()
    faq_chunks = [c for c in chunks if c["chunk_type"] == "faq"]
    assert len(faq_chunks) == 600


def test_table_chunks_keep_column_value_labels() -> None:
    chunks = _load_chunks()
    table_chunks = [c for c in chunks if c["chunk_type"] == "table"]
    assert len(table_chunks) > 0
    for c in table_chunks:
        assert ":" in c["text"]


def test_dup_group_masks_ids_only_not_amounts_or_rates() -> None:
    a = "Q001: Rate is 7.50% p.a. on ₹1,000 FD. [Clause WLTH-POL-001]"
    b = "Q051: Rate is 7.50% p.a. on ₹1,000 FD. [Clause WLTH-POL-051]"
    c = "Q051: Rate is 8.00% p.a. on ₹1,000 FD. [Clause WLTH-POL-051]"
    assert compute_dup_group(a) == compute_dup_group(b)
    assert compute_dup_group(a) != compute_dup_group(c)


def test_report_shows_zero_missing_policy_codes() -> None:
    report = json.loads(config.INGESTION_REPORT_FILE.read_text(encoding="utf-8"))
    assert report["duplicate_chunk_ids"] == 0
    assert report["empty_chunks"] == 0
    assert report["over_token_limit_chunks"] == 0
    assert report["total_chunks_jsonl"] == report["total_chunks_chromadb"]
    for doc in report["documents"]:
        assert doc["policy_codes_missing"] == []
        assert doc["warnings"] == []
