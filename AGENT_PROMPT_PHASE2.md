# Prompt for the next phase

```
Phase 1 (ingestion) is finished. First confirm its checklist passes; if not, say what fails.

Read AGENTS.md and all files in docs/. Build in this order and STOP after each step:

1. Golden dataset: create it yourself from data/processed/ and data/chunks/ for all
   six PDFs, following GOLDEN_DATASET.md. Give me golden_review.md to verify.
2. Retriever: hybrid search and metadata filter (RETRIEVAL.md). Show 6 example searches.
3. Retrieval eval (RETRIEVAL_EVAL.md). Show the comparison table and failures,
   then recommend a setup.
4. Guardrails (GUARDRAILS.md) with tests.
5. Query rewriting and memory (RETRIEVAL.md, MEMORY.md).
6. Generator and API (GENERATION.md), including table_json in ingestion and re-indexing.
7. Generator eval, then RAG triad (GENERATION_EVAL.md).
8.create a evals matric md where result of every evels is present

Do not build the React app yet. Report only scores you actually ran, and say if they use unverified answers.
After every step update docs/PROGRESS.md and docs/ARCHITECTURE.md.
```

Rules:
- After EVERY step, before you stop, update docs/PROGRESS.md (what you did, what you
  decided and why) and docs/ARCHITECTURE.md (architecture and data flow), as described
  in AGENTS.md. Do the same in every later phase.
- Follow the per-document "Must preserve" table in the pipeline doc.
- Explain each step in simple English; I must explain it in my interview.
- If the real PDFs do not match the docs, tell me before changing the design.
- Do not claim something works unless you ran it. Show the output.
```