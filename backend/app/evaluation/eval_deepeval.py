"""Official DeepEval evaluation using Gemini as judge (rate-limit paced for free tier)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from deepeval.metrics import (
    AnswerRelevancyMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
    FaithfulnessMetric,
)
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase

from app import config
from app.routes.chat import run_chat_pipeline
from app.services.llm_service import GeminiLLMService
from app.services.memory import ConversationMemory
from app.services.retriever import HybridRetriever

OUT_JSON = config.REPORTS_DIR / "deepeval_results.json"
OUT_MD = config.REPORTS_DIR / "deepeval_results.md"

# 4 representative answered questions across FD, UPI, Loans, and KYC (video demo set).
DEMO_CASES = [
    (
        "What is the minimum fixed deposit amount?",
        "FinBase offers digital Fixed Deposits starting with a minimum deposit of ₹1,000 up to ₹50,00,000 per booking.",
    ),
    (
        "What happens when a UPI payment fails after the amount is debited?",
        "Failed UPI debits are automatically reversed within T+2 business days. If delayed longer than T+2 business days, FinBase compensates ₹100 per calendar day.",
    ),
    (
        "What are the foreclosure charges for a personal loan?",
        "Before completing 24 months, the foreclosure charge is 3% of the outstanding principal plus 18% GST. After 24 months, it is 1.5% of the outstanding principal plus 18% GST.",
    ),
    (
        "What documents are required for Video KYC?",
        "Original physical PAN card, a blank white sheet of paper, a blue/black pen for live signature capture, and GPS enabled in India.",
    ),
]


class GeminiDeepEvalModel(DeepEvalBaseLLM):
    """Wraps our GeminiLLMService so DeepEval can use Gemini as its judge LLM."""

    def __init__(self, llm: GeminiLLMService, delay_seconds: float = 4.2) -> None:
        self.llm = llm
        self.delay_seconds = delay_seconds
        super().__init__(model=llm.model)

    def load_model(self):
        return self.llm

    def generate(self, prompt: str) -> str:
        text = self.llm.generate_json_text(
            prompt,
            system_prompt="You are an evaluation judge. Respond with valid JSON matching the requested schema.",
        )
        if self.delay_seconds > 0:
            time.sleep(self.delay_seconds)
        return text

    async def a_generate(self, prompt: str) -> str:
        return self.generate(prompt)

    def get_model_name(self) -> str:
        return self.llm.model


def main() -> None:
    llm = GeminiLLMService()
    judge_model = GeminiDeepEvalModel(llm=llm, delay_seconds=4.2)
    retriever = HybridRetriever(use_reranker=False)

    metrics = {
        "contextual_recall": ContextualRecallMetric(threshold=0.7, model=judge_model, include_reason=True),
        "contextual_precision": ContextualPrecisionMetric(threshold=0.7, model=judge_model, include_reason=True),
        "faithfulness": FaithfulnessMetric(threshold=0.7, model=judge_model, include_reason=True),
        "answer_relevancy": AnswerRelevancyMetric(threshold=0.7, model=judge_model, include_reason=True),
    }

    per_case: list[dict] = []
    agg: dict[str, list[float]] = {k: [] for k in metrics}
    errors = 0

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        mem = ConversationMemory(db_path=Path(tmp) / "deepeval_mem.sqlite", max_turns=5)

        for question, expected in DEMO_CASES:
            print(f"\nDeepEval case: {question}")
            resp = run_chat_pipeline(question, retriever=retriever, memory=mem, llm=llm)
            hits = retriever.search(question, mode="hybrid", use_category_filter=True)
            retrieval_context = [h["text"] for h in hits]
            time.sleep(4.2)

            tc = LLMTestCase(
                input=question,
                actual_output=resp.answer,
                expected_output=expected,
                retrieval_context=retrieval_context,
            )
            case_scores: dict[str, float | None] = {}
            for m_name, metric in metrics.items():
                try:
                    metric.measure(tc)
                    score = round(float(metric.score), 4) if metric.score is not None else None
                    case_scores[m_name] = score
                    if score is not None:
                        agg[m_name].append(score)
                    print(f"  {m_name}: {score}")
                except Exception as exc:
                    errors += 1
                    case_scores[m_name] = None
                    print(f"  {m_name}: ERROR ({exc})")

            per_case.append(
                {
                    "question": question,
                    "expected_output": expected,
                    "actual_output": resp.answer,
                    "scores": case_scores,
                }
            )

    averages = {
        k: round(sum(v) / len(v), 4) if v else None
        for k, v in agg.items()
    }
    payload = {
        "framework": "deepeval",
        "model": llm.model,
        "cases_evaluated": len(per_case),
        "metric_errors": errors,
        "averages": averages,
        "cases": per_case,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# DeepEval Evaluation Report",
        "",
        f"Framework: `deepeval` | Judge & Generator Model: `{llm.model}` | Cases: `{len(per_case)}` | Errors: `{errors}`",
        "",
        "| Metric | Average Score | In % | Target |",
        "|---|---:|---:|---:|",
    ]
    for k, v in averages.items():
        pct = f"{v * 100:.1f}%" if v is not None else "ERROR"
        lines.append(f"| {k} | {v} | {pct} | >= 70% |")

    lines.extend(["", "## Per-Case Scores", ""])
    for c in per_case:
        lines.append(f"- **{c['question']}** -> `{c['scores']}`")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved: {OUT_JSON} and {OUT_MD}")
    print(json.dumps({"averages": averages, "metric_errors": errors}, indent=2))


if __name__ == "__main__":
    main()
