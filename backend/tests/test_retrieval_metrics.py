"""Unit tests for retrieval evaluation metrics (recall, precision, MRR)."""

from __future__ import annotations

import math

from app.evaluation.eval_retrieval import (
    context_precision,
    context_recall,
    reciprocal_rank,
)


def _hit(chunk_id: str, source: str, section_number: int, faq_id: str = "") -> dict:
    return {
        "chunk_id": chunk_id,
        "metadata": {
            "source": source,
            "section_number": section_number,
            "faq_id": faq_id,
            "dup_sections": str(section_number),
            "dup_members": chunk_id,
        },
    }


def test_metrics_perfect_first_rank() -> None:
    hits = [
        _hit("sample_1_sec_01", "sample_1.pdf", 1),
        _hit("sample_2_sec_02", "sample_2.pdf", 2),
    ]
    ev = [{"source": "sample_1.pdf", "places": ["section:1", "faq:Q001"]}]
    assert context_recall(hits, ev, {}) == 1.0
    assert context_precision(hits, ev, {}) == 1.0
    assert reciprocal_rank(hits, ev, {}) == 1.0


def test_metrics_relevant_at_rank_2_and_4() -> None:
    hits = [
        _hit("bad_1", "sample_3.pdf", 1),
        _hit("good_1", "sample_1.pdf", 1),
        _hit("bad_2", "sample_4.pdf", 2),
        _hit("good_2", "sample_1.pdf", 23, faq_id="Q001"),
    ]
    ev = [{"source": "sample_1.pdf", "places": ["section:1", "faq:Q001"]}]
    assert context_recall(hits, ev, {}) == 1.0
    # Relevant at rank 2 (p@2 = 1/2) and rank 4 (p@4 = 2/4) -> avg = 0.5
    assert math.isclose(context_precision(hits, ev, {}), 0.5)
    assert math.isclose(reciprocal_rank(hits, ev, {}), 0.5)


def test_metrics_no_relevant_chunk() -> None:
    hits = [_hit("bad_1", "sample_3.pdf", 1)]
    ev = [{"source": "sample_1.pdf", "places": ["section:1"]}]
    assert context_recall(hits, ev, {}) == 0.0
    assert context_precision(hits, ev, {}) == 0.0
    assert reciprocal_rank(hits, ev, {}) == 0.0


def test_multi_part_partial_recall() -> None:
    hits = [_hit("sample_3_sec_01", "sample_3.pdf", 1)]
    ev = [
        {"source": "sample_3.pdf", "places": ["section:1"]},
        {"source": "sample_4.pdf", "places": ["section:3"]},
    ]
    assert math.isclose(context_recall(hits, ev, {}), 0.5)
