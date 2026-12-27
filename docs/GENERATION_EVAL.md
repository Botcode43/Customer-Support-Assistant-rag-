# Generation and End-to-End Evaluation

## A. Generator alone (eval_generation.py)
Give the LLM the correct gold chunks, so retrieval errors do not affect the score.

| Metric | How |
|---|---|
| Correctness | Every `required_facts` value is present with the right condition; no `forbidden` value. Then an LLM judge compares with `expected_answer`. |
| Groundedness | Judge splits the answer into claims: supported claims / total claims. |
| Answer relevancy | Judge score 1-5: does it answer the question asked? Report as 0-1. |
| Citation accuracy | Correct cited sources / all cited sources. |

## B. RAG triad, full pipeline (eval_rag_triad.py)
Run through the real API path, including rewrite, memory and guards.
1. **Context relevance:** are retrieved chunks relevant to the question?
2. **Groundedness:** is the answer supported by those chunks?
3. **Answer relevance:** does the answer address the question?
Also report correctness, because a grounded and relevant answer can still be wrong.

## Behaviour checks
- out_of_scope: correct `not_found` rate
- injection: block or safe refusal rate (target 100%)
- normal questions wrongly blocked or refused (target 0)
- PII leaked (target 0), toxic output (target 0)
- median and slowest latency

## Judge rules
Own short judge prompts in `app/prompts/judge/`, temperature 0, JSON with a reason.
Cache results and wait between calls (API rate limits). Failed judge calls are
reported as errors, not scored 0 or 1. Check 10 judgments by hand and report how
many you agree with.

Output: `data/reports/generation_eval.md` and `rag_triad.md`, with failures listed.
Targets (goals, not results): groundedness >= 0.90, correctness >= 0.85, relevancy >= 0.85.

## Evaluation Framework: DeepEval
Use **DeepEval** metrics (configured with our Gemini judge model or custom wrapper) alongside our deterministic checks (`required_facts`, `forbidden`, citations) to evaluate groundedness/faithfulness, answer relevancy, and contextual relevance, and compile all results into `data/reports/evals_metrics.md`.
