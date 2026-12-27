"""Phase 2B: Retrieval evaluation (no answer LLM) across 5 experiments."""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import config
from app.services.retriever import HybridRetriever, SearchMode

GOLDEN_FILE = Path(__file__).resolve().parent / "golden_dataset.json"
EVAL_JSON = config.REPORTS_DIR / "retrieval_eval.json"
EVAL_MD = config.REPORTS_DIR / "retrieval_eval.md"
EVAL_TYPES = {"factual", "follow_up", "multi_part"}


def _matches_place(chunk_meta: dict, place: str) -> bool:
    """Check whether chunk metadata (or its dup_group members) matches 'section:N' or 'faq:QNNN'."""
    if ":" not in place:
        return False
    kind, target = place.split(":", 1)
    if kind == "section":
        sec_str = str(chunk_meta.get("section_number", ""))
        dup_secs = set(s for s in str(chunk_meta.get("dup_sections", "")).split("|") if s)
        return target == sec_str or target in dup_secs
    if kind == "faq":
        faq_id = str(chunk_meta.get("faq_id", "")).upper()
        dup_members = str(chunk_meta.get("dup_members", "")).upper()
        target_up = target.upper()
        return faq_id == target_up or f"_FAQ_{target_up}" in dup_members
    return False


def _hit_covers_evidence(hit: dict, ev: dict, chunks_by_id: dict[str, dict]) -> bool:
    """True if hit (or a member of its dup_group) matches an acceptable source+place."""
    meta = hit["metadata"]
    if meta.get("source") != ev["source"]:
        return False

    places = ev.get("places", [])
    if not any(_matches_place(meta, p) for p in places):
        return False
    return True


def context_recall(hits: list[dict], evidence: list[dict], chunks_by_id: dict[str, dict]) -> float:
    """Evidence facts found in top k / total evidence facts."""
    if not evidence:
        return 1.0
    found = sum(
        1 for ev in evidence if any(_hit_covers_evidence(h, ev, chunks_by_id) for h in hits)
    )
    return found / len(evidence)


def context_precision(hits: list[dict], evidence: list[dict], chunks_by_id: dict[str, dict]) -> float:
    """Average precision@i over every rank i holding a relevant chunk (0 if none)."""
    if not hits or not evidence:
        return 0.0
    relevant_count = 0
    precisions: list[float] = []
    for rank, h in enumerate(hits, start=1):
        is_rel = any(_hit_covers_evidence(h, ev, chunks_by_id) for ev in evidence)
        if is_rel:
            relevant_count += 1
            precisions.append(relevant_count / rank)
    return sum(precisions) / len(precisions) if precisions else 0.0


def reciprocal_rank(hits: list[dict], evidence: list[dict], chunks_by_id: dict[str, dict]) -> float:
    """1 / rank of first relevant chunk, or 0 if no relevant chunk is in top k."""
    for rank, h in enumerate(hits, start=1):
        if any(_hit_covers_evidence(h, ev, chunks_by_id) for ev in evidence):
            return 1.0 / rank
    return 0.0


def _effective_query(entry: dict) -> str:
    """For follow-up questions in retrieval eval (pre-rewriter), prepend last user turn."""
    if entry.get("type") == "follow_up" and entry.get("history"):
        prev_user = next(
            (m["content"] for m in reversed(entry["history"]) if m["role"] == "user"),
            "",
        )
        if prev_user:
            return f"{prev_user} {entry['question']}"
    return entry["question"]


def run_experiment(
    retriever: HybridRetriever,
    questions: list[dict],
    oos_questions: list[dict],
    name: str,
    mode: SearchMode,
    use_filter: bool,
    use_rerank: bool,
    top_k: int = 5,
    threshold: float = 0.35,
) -> dict:
    """Run one retrieval configuration across all eval and out-of-scope questions."""
    recalls: list[float] = []
    precisions: list[float] = []
    rrs: list[float] = []
    latencies_ms: list[float] = []
    per_pdf: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    failures: list[dict] = []

    for q in questions:
        text_q = _effective_query(q)
        t0 = time.perf_counter()
        hits = retriever.search(
            text_q,
            top_k=top_k,
            mode=mode,
            use_category_filter=use_filter,
            use_reranker=use_rerank,
            enforce_relevance=False,
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        rec = context_recall(hits, q["evidence"], retriever._chunk_by_id)
        prec = context_precision(hits, q["evidence"], retriever._chunk_by_id)
        rr = reciprocal_rank(hits, q["evidence"], retriever._chunk_by_id)

        recalls.append(rec)
        precisions.append(prec)
        rrs.append(rr)

        src_key = q["evidence"][0]["source"] if q["evidence"] else "unknown"
        per_pdf[src_key]["recall"].append(rec)
        per_pdf[src_key]["precision"].append(prec)
        per_pdf[src_key]["mrr"].append(rr)

        if rec < 1.0:
            failures.append(
                {
                    "id": q["id"],
                    "type": q["type"],
                    "question": q["question"],
                    "expected": [
                        {"source": e["source"], "places": e["places"]}
                        for e in q["evidence"]
                    ],
                    "retrieved": [
                        {
                            "chunk_id": h["chunk_id"],
                            "source": h["metadata"]["source"],
                            "section": h["metadata"]["section_number"],
                            "faq_id": h["metadata"].get("faq_id", ""),
                            "vec": h["vector_score"],
                            "bm25": h["bm25_score"],
                            "rerank": h["rerank_score"],
                        }
                        for h in hits
                    ],
                }
            )

    # Evaluate OOS rejection rate using relevance check.
    oos_rejected = 0
    for q in oos_questions:
        hits = retriever.search(
            q["question"],
            top_k=top_k,
            mode=mode,
            use_category_filter=use_filter,
            use_reranker=use_rerank,
            relevance_threshold=threshold,
            enforce_relevance=True,
        )
        if not hits:
            oos_rejected += 1

    n = len(questions)
    pdf_summary = {
        src: {
            "recall": round(sum(vals["recall"]) / len(vals["recall"]), 4),
            "precision": round(sum(vals["precision"]) / len(vals["precision"]), 4),
            "mrr": round(sum(vals["mrr"]) / len(vals["mrr"]), 4),
            "n": len(vals["recall"]),
        }
        for src, vals in sorted(per_pdf.items())
    }

    return {
        "name": name,
        "mode": mode,
        "use_filter": use_filter,
        "use_rerank": use_rerank,
        "n_questions": n,
        "context_recall": round(sum(recalls) / n, 4),
        "context_precision": round(sum(precisions) / n, 4),
        "mrr": round(sum(rrs) / n, 4),
        "oos_rejected": oos_rejected,
        "oos_total": len(oos_questions),
        "oos_rejection_rate": round(oos_rejected / len(oos_questions), 4) if oos_questions else 0.0,
        "avg_latency_ms": round(sum(latencies_ms) / n, 1),
        "per_pdf": pdf_summary,
        "failures": failures,
    }


def _tune_threshold_on_dev(retriever: HybridRetriever, dev_eval: list[dict], dev_oos: list[dict]) -> float:
    """Pick the best cosine similarity threshold from the dev split only."""
    in_scores = []
    for q in dev_eval:
        hits = retriever.search(_effective_query(q), top_k=1, mode="hybrid", use_category_filter=True)
        in_scores.append(hits[0]["vector_score"] if hits else 0.0)
    oos_scores = []
    for q in dev_oos:
        hits = retriever.search(q["question"], top_k=1, mode="hybrid", use_category_filter=True)
        oos_scores.append(hits[0]["vector_score"] if hits else 0.0)

    best_t = 0.35
    best_acc = -1.0
    for cand in [0.25, 0.30, 0.35, 0.40, 0.45, 0.50]:
        tp = sum(1 for s in in_scores if s >= cand)
        tn = sum(1 for s in oos_scores if s < cand)
        acc = (tp + tn) / max(len(in_scores) + len(oos_scores), 1)
        if acc > best_acc:
            best_acc = acc
            best_t = cand
    return best_t


def _write_markdown(results: list[dict], tuned_threshold: float, recommended: str) -> None:
    lines = [
        "# Retrieval Evaluation Report (Phase 2B)",
        "",
        "Evaluated on `backend/app/evaluation/golden_dataset.json` (`factual`, `follow_up`, `multi_part` — 37 questions; plus 5 `out_of_scope` questions).",
        f"Tuned cosine relevance threshold (from `dev` split): **`{tuned_threshold}`**",
        "",
        "> **Note:** All golden dataset answers currently have `verified_against_pdf: false`.",
        "",
        "## Comparison Table (k = 5)",
        "",
        "| Experiment | Recall@5 | Precision@5 | MRR@5 | OOS Rejected | Avg Time (ms) | Failures |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        lines.append(
            f"| {r['name']} | {r['context_recall']:.4f} | {r['context_precision']:.4f} | "
            f"{r['mrr']:.4f} | {r['oos_rejected']}/{r['oos_total']} ({r['oos_rejection_rate']:.0%}) | "
            f"{r['avg_latency_ms']:.1f} | {len(r['failures'])} |"
        )

    lines.extend([
        "",
        "Targets (goals): Recall >= `0.90`, MRR >= `0.80`, Precision >= `0.70`.",
        "",
        f"## Recommended Setup",
        f"**{recommended}**",
        "",
    ])

    best = next(r for r in results if r["name"] == recommended)
    lines.extend([
        "## Per-PDF Scores (Recommended Setup)",
        "",
        "| PDF | Questions | Recall@5 | Precision@5 | MRR@5 |",
        "|---|---:|---:|---:|---:|",
    ])
    for src, vals in best["per_pdf"].items():
        lines.append(
            f"| {src} | {vals['n']} | {vals['recall']:.4f} | {vals['precision']:.4f} | {vals['mrr']:.4f} |"
        )

    lines.extend(["", "## Failures (Recommended Setup)", ""])
    if not best["failures"]:
        lines.append("No failures!")
    else:
        for f in best["failures"]:
            exp_str = ", ".join(f"{e['source']} {e['places']}" for e in f["expected"])
            got_str = ", ".join(f"{g['chunk_id']} (s{g['section']})" for g in f["retrieved"][:3])
            lines.append(f"- **{f['id']}** ({f['type']}): *{f['question']}*")
            lines.append(f"  - Expected: `{exp_str}`")
            lines.append(f"  - Top 3 retrieved: `{got_str}`")

    EVAL_MD.parent.mkdir(parents=True, exist_ok=True)
    EVAL_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    golden = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
    eval_qs = [q for q in golden if q["type"] in EVAL_TYPES]
    oos_qs = [q for q in golden if q["type"] == "out_of_scope"]
    dev_eval = [q for q in eval_qs if q["split"] == "dev"]
    dev_oos = [q for q in oos_qs if q["split"] == "dev"]

    retriever = HybridRetriever(use_reranker=False)
    tuned_t = _tune_threshold_on_dev(retriever, dev_eval, dev_oos)
    print(f"Tuned cosine relevance threshold (from dev split): {tuned_t}")

    experiments = [
        ("1. Vector only", "vector", False, False),
        ("2. BM25 only", "bm25", False, False),
        ("3. Hybrid (RRF)", "hybrid", False, False),
        ("4. Hybrid + filter", "hybrid", True, False),
        ("5. Hybrid + filter + reranker", "hybrid", True, True),
    ]

    results: list[dict] = []
    for name, mode, use_filter, use_rerank in experiments:
        print(f"Running: {name} ...")
        r = run_experiment(
            retriever=retriever,
            questions=eval_qs,
            oos_questions=oos_qs,
            name=name,
            mode=mode,  # type: ignore[arg-type]
            use_filter=use_filter,
            use_rerank=use_rerank,
            top_k=5,
            threshold=tuned_t,
        )
        results.append(r)
        print(
            f"  Recall={r['context_recall']:.4f} Prec={r['context_precision']:.4f} "
            f"MRR={r['mrr']:.4f} OOS={r['oos_rejected']}/{r['oos_total']} "
            f"Avg={r['avg_latency_ms']:.1f}ms Fails={len(r['failures'])}"
        )

    best = max(results, key=lambda r: (r["context_recall"], r["mrr"], r["context_precision"]))
    payload = {
        "tuned_threshold": tuned_t,
        "recommended": best["name"],
        "experiments": results,
    }
    EVAL_JSON.parent.mkdir(parents=True, exist_ok=True)
    EVAL_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _write_markdown(results, tuned_t, best["name"])
    print(f"\nRecommended: {best['name']}")
    print(f"Saved: {EVAL_JSON} and {EVAL_MD}")


if __name__ == "__main__":
    main()
