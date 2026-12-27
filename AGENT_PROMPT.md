# Prompt to paste into your coding agent

```
You are helping me build a RAG customer support assistant for an interview.

First read AGENTS.md and every file in docs/. My PDFs are in backend/data/raw/.

Build Phase 1 (ingestion) only, following docs/INGESTION_PIPELINE.md.
Work in these steps and STOP after each one so I can check it:

1. Create the folders, requirements.txt (pin the versions you install),
   config.py, .gitignore and .env.example.
2. Write document_loader.py and run it on all 6 PDFs. Show me one text page
   and one table from the JSON next to its page image, and tell me any layout that differs from the docs.
3. Write preprocessing.py. Show section and FAQ counts per PDF and a
   before/after example.
4. Write chunking.py. Show chunk counts, duplicate groups (nothing removed),
   the max token count, and one section, table and FAQ chunk.
5. Write embeddings.py, indexer.py, scripts/ingest.py and inspect_chunks.py.
   Run the 6 example questions and show the top 5 results with scores.
6. Add tests, run them, update docs/PROGRESS.md.

Rules:
- After EVERY step, before you stop, update docs/PROGRESS.md (what you did, what you
  decided and why) and docs/ARCHITECTURE.md (architecture and data flow), as described
  in AGENTS.md. Do the same in every later phase.
- Follow the per-document "Must preserve" table in the pipeline doc.
- Explain each step in simple English; I must explain it in my interview.
- If the real PDFs do not match the docs, tell me before changing the design.
- Do not claim something works unless you ran it. Show the output.
```