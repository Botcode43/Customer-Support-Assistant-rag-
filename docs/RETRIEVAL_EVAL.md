# Phase 2B: Retrieval Evaluation (no answer LLM)

File: `app/evaluation/eval_retrieval.py`. Data: `golden_dataset.json`.

## What counts as relevant
Each question has `evidence`: a list of facts needed. Each fact lists acceptable
places (a section or an FAQ), because a FAQ often repeats a section.
A chunk is relevant if it (or a member of its `dup_group`) matches any place
AND contains that fact.

## Metrics at k = 5
- **Context recall** = evidence facts found in top k / total evidence facts
- **Context precision** = average of precision@i over every rank i that holds a
  relevant chunk (0 if none). It rewards relevant chunks ranked high.
- **MRR** = (1/N) x sum of (1 / rank of first relevant chunk). No relevant chunk = 0.

Use only questions of type `factual`, `follow_up` and `multi_part`.
For `out_of_scope`, report how often the relevance check correctly returns nothing.

## Experiments (same questions for each)
1. Vector only
2. BM25 only
3. Hybrid (RRF)
4. Hybrid + metadata filter
5. Hybrid + filter + reranker

Output: `data/reports/retrieval_eval.json` and `.md`, with a comparison table,
scores per PDF, time per query, and every failed question with what was retrieved.
Unit test the three metrics with small hand-made examples.

## Targets (goals, not results)
Recall >= 0.90, MRR >= 0.80, precision >= 0.70.
Never edit the expected evidence just to raise a score.
