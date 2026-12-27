"""Query rewriter and multi-part decomposer (skips single complete questions)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from app.services.retriever import CATEGORY_KEYWORDS, infer_category

FOLLOW_UP_PREFIXES = (
    "what about",
    "how about",
    "and what",
    "and how",
    "and if",
    "what if",
    "how do i get that",
    "what about that",
    "is it",
    "does it",
    "can i get it",
)
PRONOUN_REF_RE = re.compile(r"\b(?:it|that|this|those|these|its|they|them|that fee)\b", re.I)
COMPARE_RE = re.compile(r"^\s*compare\s+(.+?)\s+(?:with|and|vs\.?)\s+(.+?)\s*[\?.!]*$", re.I)
TWO_CLAUSE_AND_RE = re.compile(
    r"^\s*(.+?)\s+and\s+(?:the\s+|what\s+is\s+|what\s+are\s+|when\s+are\s+|how\s+long\s+|how\s+much\s+)?(.+?)\s*[\?.!]*$",
    re.I,
)
# Avoid splitting single-topic phrases like "minimum and maximum" or "joining and annual".
SINGLE_TOPIC_PAIRS = (
    "minimum and maximum",
    "joining and annual",
    "joining and renewal",
    "fees and cashback",
    "annual fees and cashback",
    "terms and conditions",
    "rules and regulations",
    "neft and rtgs",
    "limits and validity",
    "limit and fee",
    "limit and max",
    "tds and",
    "keep ready",
    "when are agents",
    "before and after",
)


def _looks_like_follow_up(query: str, history: list[dict[str, str]]) -> bool:
    if not history:
        return False
    q = query.strip().lower()
    if any(q.startswith(p) for p in FOLLOW_UP_PREFIXES):
        return True
    if len(q.split()) <= 8 and PRONOUN_REF_RE.search(q):
        return True
    return False


def _split_multi_part(query: str) -> list[str]:
    """Split obvious 2-part or compare questions into up to 3 sub-queries."""
    q_clean = query.strip().rstrip("?!.")
    lower = q_clean.lower()

    m_cmp = COMPARE_RE.match(q_clean)
    if m_cmp:
        return [m_cmp.group(1).strip(), m_cmp.group(2).strip()]

    # Only split on " and " when the two sides look like distinct topics (e.g., cross-PDF).
    if " and " in lower and not any(pair in lower for pair in SINGLE_TOPIC_PAIRS):
        parts = [p.strip() for p in re.split(r",\s+and\s+|\s+and\s+", q_clean, maxsplit=2) if p.strip()]
        if len(parts) >= 2 and all(len(p.split()) >= 3 for p in parts):
            # Keep only if at least two distinct category keywords appear across the parts,
            # or there is an explicit comma-separated multi-question structure.
            all_cats: set[str] = set()
            for p in parts:
                pl = f" {p.lower()} "
                for cat, kws in CATEGORY_KEYWORDS.items():
                    if any(kw in pl for kw in kws):
                        all_cats.add(cat)
            if len(all_cats) >= 2 or "," in q_clean:
                return parts[:3]
    return []


def _rule_based_follow_up_rewrite(query: str, history: list[dict[str, str]]) -> str:
    """Resolve short follow-up questions using the previous user turn without inventing facts."""
    prev_user = next(
        (m["content"].strip() for m in reversed(history) if m.get("role") == "user" and m.get("content", "").strip()),
        "",
    )
    if not prev_user:
        return query.strip()
    return f"{prev_user} {query.strip()}"


def rewrite_query(
    query: str,
    history: list[dict[str, str]] | None = None,
    llm_json_fn: Callable[[str], str] | None = None,
) -> dict:
    """Return {'queries': [...], 'category': str|None, 'rewritten': bool, 'mode': str}.

    - Single complete question with no history: passthrough (skips LLM call).
    - Follow-up with history: rewrite into standalone query.
    - Multi-part question: split into at most 3 sub-queries.
    - On LLM failure or bad JSON: safe rule-based / original-query fallback.
    """
    clean_q = (query or "").strip()
    hist = history or []
    if not clean_q:
        return {"queries": [], "category": None, "rewritten": False, "mode": "empty"}

    is_follow_up = _looks_like_follow_up(clean_q, hist)
    sub_parts = _split_multi_part(clean_q)

    # Fast path: single, complete question with no history -> skip LLM completely.
    if not is_follow_up and not sub_parts:
        return {
            "queries": [clean_q],
            "category": infer_category(clean_q),
            "rewritten": False,
            "mode": "passthrough",
        }

    # Optional LLM rewrite/decompose when caller provides an LLM function.
    if llm_json_fn is not None:
        prompt = (
            "Rewrite or decompose this customer question for FinBase policy search. "
            "Return ONLY JSON: {\"queries\": [\"...\"], \"category\": null}. "
            "Max 3 queries. Never add numbers, products, or facts not in the input.\n"
            f"History: {json.dumps(hist[-6:], ensure_ascii=False)}\n"
            f"Question: {clean_q}"
        )
        try:
            raw = llm_json_fn(prompt)
            data = json.loads(raw)
            queries = [str(x).strip() for x in data.get("queries", []) if str(x).strip()][:3]
            if queries:
                cat = data.get("category")
                if not isinstance(cat, str):
                    cat = infer_category(queries[0]) if len(queries) == 1 else None
                return {
                    "queries": queries,
                    "category": cat,
                    "rewritten": True,
                    "mode": "llm",
                }
        except Exception:
            # Safe fallback below.
            pass

    # Deterministic fallback.
    if sub_parts:
        return {
            "queries": sub_parts[:3],
            "category": None,
            "rewritten": True,
            "mode": "decompose",
        }
    if is_follow_up:
        standalone = _rule_based_follow_up_rewrite(clean_q, hist)
        return {
            "queries": [standalone],
            "category": infer_category(standalone),
            "rewritten": True,
            "mode": "rewrite",
        }
    return {
        "queries": [clean_q],
        "category": infer_category(clean_q),
        "rewritten": False,
        "mode": "passthrough",
    }
