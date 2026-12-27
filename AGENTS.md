# AGENTS.md

Rules for any coding agent working in this repo.

## Project
FinTech Customer Support Assistant using RAG. Interview assignment.
Flow: PDFs -> parse -> preprocess -> chunk -> embed -> ChromaDB -> retrieve -> LLM -> answer with sources.

## Read first
1. docs/PROJECT_OVERVIEW.md
2. docs/PROJECT_STRUCTURE.md
3. docs/INGESTION_PIPELINE.md
4. docs/PROGRESS.md
5. docs/ARCHITECTURE.md (you create it)

## Current phase
Phase 1: ingestion only. Do NOT build retrieval API, LLM calls or frontend yet.

## Stack
Python 3.11, FastAPI, PyMuPDF, LangChain (text splitters), Sentence Transformers
(all-MiniLM-L6-v2), ChromaDB, Pytest. Later: Gemini API, React.

## Rules
- Follow the folder structure. Ask before adding a top-level folder or a new library.
- Keep code simple. One file, one job. Type hints and short docstrings.
- All paths and settings live in `app/config.py`. No hardcoded paths.
- Never commit `.env` or API keys.
- Never change a number, rate, charge or date from the source PDFs.
- Never guess the PDF layout. Inspect the parsed output first.
- Each stage saves its output to disk so it can be checked.
- Write tests with each stage. Run them before saying it is done.
- Never drop a policy code or applicability condition, even if wording repeats.

## Documentation (required, a step is not done without it)
After EVERY pipeline step:
1. Add an entry to `docs/PROGRESS.md`. Never delete old entries.
   ```
   ## <date> - <step name>
   Done: what you built, files changed
   Decisions: each decision, why, and what other option you rejected
   Checks: commands run and real results
   Problems: issues found and how they were fixed
   Next: next step
   ```
2. Create (first time) or update `docs/ARCHITECTURE.md`:
   - architecture diagram (Mermaid) and the job of each component
   - data flow: input, output, file path and data format of each step, with a small real example
   - mark each part as Built or Planned