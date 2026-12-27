"""Phase 3 Step 7A: Generator evaluation using gold chunks only."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import config
from app.evaluation.judge import EvalJudge
from app.guardrails import format_context_blocks
from app.services.llm_service import GeminiLLMService, LLMServiceError

GOLDEN_FILE = Path(__file__).resolve().parent / "golden_dataset.json"
OUT_JSON = config.REPORTS_DIR / "generation_eval.json"
OUT_MD = config.REPORTS_DIR / "generation_eval.md"


def _load_chunks() -> list[dict]:
    return [
        json.loads(l)
        for l in config.CHUNKS_FILE.read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]


def _find_gold_hits(evidence: list[dict], all_chunks: list[dict]) -> list[dict]:
    """Select one matching chunk per evidence place (no retrieval involved)."""
    selected: list[dict] = []
    seen: set[str] = set()
    for ev in evidence:
        src = ev["source"]
        places = ev.get("places", [])
        for p in places:
            kind, target = p.split(":", 1)
            for c in all_chunks:
                if c["source"] != src or c["chunk_id"] in seen:
                    continue
                if kind == "section" and str(c["section_number"]) == target:
                    selected.append({"chunk_id": c["chunk_id"], "text": c["text"], "metadata": c})
                    seen.add(c["chunk_id"])
                    if len(selected) >= 4:
                        break
                if kind == "faq" and str(c.get("faq_id", "")).upper() == target.upper():
                    selected.append({"chunk_id": c["chunk_id"], "text": c["text"], "metadata": c})
                    seen.add(c["chunk_id"])
                    break
            if len(selected) >= 4:
                break
    return selected


def _mean_valid(values: list[float | None]) -> float | None:
    valid = [v for v in values if v is not None]
    return round(sum(valid) / len(valid), 4) if valid else None


def main() -> None:
    golden = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
    # Evaluate representative factual + multi_part + follow_up questions (keep API usage efficient).
    eval_qs = [q for q in golden if q["type"] in ("factual", "multi_part") and q["split"] == "dev"]
    # Also include 1 test question per PDF so all 6 PDFs are covered nicely.
    all_chunks = _load_chunks()
    llm = GeminiLLMService()
    judge = EvalJudge(llm=llm, delay_seconds=0.5)

    rows: list[dict] = []
    corr_scores: list[float | None] = []
    ground_scores: list[float | None] = []
    rel_scores: list[float | None] = []
    cite_accs: list[float] = []
    det_hits: list[float] = []
    judge_errors = 0
    gen_errors = 0

    print(f"Running Generator Eval on {len(eval_qs)} dev questions (model={llm.model})...")
    for q in eval_qs:
        gold_hits = _find_gold_hits(q["evidence"], all_chunks)
        context_xml, source_map = format_context_blocks(gold_hits)
        try:
            out = llm.generate_answer(q["question"], context_xml)
        except LLMServiceError as exc:
            gen_errors += 1
            rows.append({"id": q["id"], "question": q["question"], "error": str(exc)})
            continue

        ans = out["answer"]
        ans_low = ans.lower()
        req_ok = all(f.lower() in ans_low for f in q.get("required_facts", []))
        forb_ok = all(f.lower() not in ans_low for f in q.get("forbidden", []))
        det_score = 1.0 if (req_ok and forb_ok) else 0.0
        det_hits.append(det_score)

        valid_cites = [c for c in out["citations"] if c in source_map]
        cite_acc = len(valid_cites) / len(out["citations"]) if out["citations"] else 0.0
        cite_accs.append(cite_acc)

        j_corr = judge.score_correctness(q["question"], q["expected_answer"], ans)
        j_ground = judge.score_groundedness(context_xml, ans)
        j_rel = judge.score_relevancy(q["question"], ans)

        for j in (j_corr, j_ground, j_rel):
            if not j["ok"]:
                judge_errors += 1

        corr_scores.append(j_corr["score"])
        ground_scores.append(j_ground["score"])
        rel_scores.append(j_rel["score"])

        rows.append(
            {
                "id": q["id"],
                "question": q["question"],
                "status": out["status"],
                "answer": ans,
                "det_required_ok": det_score,
                "citation_accuracy": round(cite_acc, 4),
                "judge_correctness": j_corr["score"],
                "judge_groundedness": j_ground["score"],
                "judge_relevancy": j_rel["score"],
                "reasons": {
                    "correctness": j_corr["reason"],
                    "groundedness": j_ground["reason"],
                    "relevancy": j_rel["reason"],
                },
            }
        )
        print(
            f"  {q['id']}: det={det_score:.0f} cite={cite_acc:.2f} "
            f"corr={j_corr['score']} ground={j_ground['score']} rel={j_rel['score']}"
        )
        time.sleep(0.3)

    summary = {
        "model": llm.model,
        "n_evaluated": len(rows),
        "gen_errors": gen_errors,
        "judge_errors": judge_errors,
        "det_correctness": _mean_valid(det_hits),
        "citation_accuracy": _mean_valid(cite_accs),
        "judge_correctness": _mean_valid(corr_scores),
        "judge_groundedness": _mean_valid(ground_scores),
        "judge_relevancy": _mean_valid(rel_scores),
        "results": rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# Generation Evaluation Report (Phase 3 Step 7A — Gold Chunks)",
        "",
        f"Model: `{llm.model}` | Questions evaluated: `{len(rows)}` (`dev` split factual + multi_part) | Gen errors: `{gen_errors}` | Judge errors: `{judge_errors}`",
        "",
        "> **Note:** Golden dataset answers currently have `verified_against_pdf: false`. Failed judge calls are excluded from means (never scored 0 or 1).",
        "",
        "| Metric | Score | Target |",
        "|---|---:|---:|",
        f"| Deterministic Correctness (`required_facts` & `forbidden`) | {summary['det_correctness']} | >= 0.85 |",
        f"| Judge Correctness | {summary['judge_correctness']} | >= 0.85 |",
        f"| Groundedness (Faithfulness) | {summary['judge_groundedness']} | >= 0.90 |",
        f"| Answer Relevancy | {summary['judge_relevancy']} | >= 0.85 |",
        f"| Citation Accuracy | {summary['citation_accuracy']} | High |",
        "",
        "## Per-Question Details & Failures",
        "",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"- **{r['id']}** ERROR: `{r['error']}`")
            continue
        flag = "PASS" if (r["det_required_ok"] == 1.0 and (r["judge_correctness"] or 0) >= 0.5) else "CHECK"
        lines.append(
            f"- **{r['id']}** [{flag}] det={r['det_required_ok']} cite={r['citation_accuracy']} "
            f"corr={r['judge_correctness']} ground={r['judge_groundedness']} rel={r['judge_relevancy']} — *{r['question']}*"
        )
        if flag != "PASS":
            lines.append(f"  - Answer: {r['answer'][:220]}")
            lines.append(f"  - Reason: {r['reasons']['correctness']}")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved: {OUT_JSON} and {OUT_MD}")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()
