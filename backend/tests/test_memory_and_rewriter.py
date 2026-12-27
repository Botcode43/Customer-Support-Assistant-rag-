"""Tests for SQLite conversation memory and query rewriting / decomposition."""

from __future__ import annotations

from pathlib import Path

from app.services.memory import ConversationMemory
from app.services.query_rewriter import rewrite_query


def test_memory_masks_pii_isolates_sessions_and_caps_turns(tmp_path: Path) -> None:
    mem = ConversationMemory(db_path=tmp_path / "mem.sqlite", max_turns=5)
    cid1 = mem.ensure_conversation_id()
    cid2 = mem.ensure_conversation_id()
    assert cid1 != cid2

    # PII must be masked before storing
    mem.add_turn(cid1, "My PAN is ABCDE1234F. FD rate?", "Rate is 7.50% p.a.")
    hist1 = mem.get_history(cid1)
    assert len(hist1) == 2
    assert "ABCDE1234F" not in hist1[0]["content"]
    assert "[REDACTED_PAN]" in hist1[0]["content"]

    # Sessions are isolated
    assert mem.get_history(cid2) == []

    # Add 6 more turns -> only last 5 turns (10 messages) returned
    for i in range(6):
        mem.add_turn(cid1, f"Q{i}", f"A{i}")
    capped = mem.get_history(cid1)
    assert len(capped) == 10
    assert capped[0]["content"] == "Q1"
    assert capped[-1]["content"] == "A5"


def test_rewriter_skips_single_complete_question() -> None:
    res = rewrite_query("What is the minimum fixed deposit amount?", history=[])
    assert res["mode"] == "passthrough"
    assert res["rewritten"] is False
    assert res["queries"] == ["What is the minimum fixed deposit amount?"]
    assert res["category"] == "fixed_deposits"


def test_rewriter_decomposes_cross_pdf_multipart_question() -> None:
    q = "What is the annual fee on the FinBase Neo card and the daily UPI limit on my savings account?"
    res = rewrite_query(q, history=[])
    assert res["rewritten"] is True
    assert res["mode"] == "decompose"
    assert len(res["queries"]) == 2
    assert "Neo card" in res["queries"][0]
    assert "UPI limit" in res["queries"][1]


def test_rewriter_rewrites_follow_up_with_history() -> None:
    history = [
        {"role": "user", "content": "What is the TDS threshold on FD interest?"},
        {"role": "assistant", "content": "TDS is 10% above ₹40,000."},
    ]
    res = rewrite_query("What about for senior citizens?", history=history)
    assert res["rewritten"] is True
    assert res["mode"] == "rewrite"
    assert "TDS threshold" in res["queries"][0]
    assert "senior citizens" in res["queries"][0]


def test_rewriter_falls_back_on_bad_llm_json() -> None:
    def _bad_llm(_prompt: str) -> str:
        return "not valid json"

    res = rewrite_query(
        "What about for senior citizens?",
        history=[{"role": "user", "content": "FD interest rate?"}],
        llm_json_fn=_bad_llm,
    )
    assert res["mode"] == "rewrite"
    assert "FD interest rate?" in res["queries"][0]
