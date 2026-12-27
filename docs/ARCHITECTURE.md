# Architecture

Status legend: **Built** (exists and verified), **Planned** (not built yet).

## High-Level System Diagram

```mermaid
flowchart LR
    subgraph P1["Phase 1: Ingestion"]
        RAW["raw/*.pdf<br/>(6 FinBase PDFs)"] --> PARSE["1. document_loader.py<br/>[Built]"]
        PARSE --> PARSED["data/parsed/sample_N.json"]
        PARSED --> PREP["2. preprocessing.py<br/>[Built]"]
        PREP --> PROC["data/processed/sample_N.json"]
        PROC --> CHUNK["3. chunking.py<br/>[Built]"]
        CHUNK --> CHUNKS["data/chunks/chunks.jsonl"]
        CHUNKS --> EMBED["4. embeddings.py<br/>[Built]"]
        EMBED --> INDEX["5. indexer.py<br/>(SHA-256 manifest) [Built]"]
        INDEX --> VS["vector_store/<br/>(ChromaDB: finbase_kb + index_manifest.json)"]
        CHUNKS --> VAL["6. scripts/ingest.py<br/>validate [Built]"]
        VAL --> REP["data/reports/ingestion_report.json"]
    end

    subgraph P2["Phase 2: Retrieval [In Progress]"]
        Q["User Question"] --> RET["retriever.py<br/>(Hybrid Vector + BM25 + RRF) [Built]"]
        VS --> RET
    end

    subgraph P3["Phase 3: Generation [Built]"]
        RET --> LLM["llm_service.py<br/>(Gemini API) [Built]"]
        LLM --> API["main.py / routes/chat.py<br/>(FastAPI + SSE) [Built]"]
    end

    subgraph P5["Phase 5: Frontend [Built]"]
        API --> UI["frontend/src/<br/>(React + Vite UI) [Built]"]
    end
```

## Components

| Component | Path | Job | Status |
|---|---|---|---|
| Config | `backend/app/config.py` | Centralizes all paths, model names, chunk token limits, and ChromaDB settings. Provides `ensure_directories()`. | Built |
| Dependencies | `backend/requirements.txt` | Pins Phase 1 Python packages (`pymupdf`, `langchain-text-splitters`, `sentence-transformers`, `chromadb`, `pydantic`, `pytest`). | Built |
| Env Template | `backend/.env.example` | Documents configurable environment variables without secrets. | Built |
| Git Ignore | `.gitignore` | Excludes `.env`, `.venv/`, caches, `vector_store/`, and generated data folders. | Built |
| Document Models | `backend/app/schemas/document.py` | Pydantic models for parsed documents, processed documents, and `Chunk`. | Built |
| PDF Parser | `backend/app/services/document_loader.py` | Extracts text blocks and tables page by page from PDFs using PyMuPDF and renders table pages to PNG. | Built |
| Preprocessor | `backend/app/services/preprocessing.py` | Cleans text (fixes rupee `I`->`₹`, strips `**` and TOC), restores continuation table headers, parses sections/tables/FAQs. | Built |
| Chunker | `backend/app/services/chunking.py` | Builds ≤230-token chunks (`all-MiniLM-L6-v2` tokenizer) with `embed_text`, `text`, metadata, `policy_codes`, and `dup_group`. | Built |
| Embedder | `backend/app/services/embeddings.py` | Default: Gemini Embedding API (`gemini-embedding-001`, 768-d, L2-normalized, `429` retryDelay backoff, zero PyTorch). Optional local fallback: `all-MiniLM-L6-v2` (384-d). | Built |
| Indexer | `backend/app/services/indexer.py` | Incremental ChromaDB (`finbase_kb`) indexer using SHA-256 `file_hash` manifest to skip unchanged PDFs, replace changed ones, and delete removed ones. Lazy-loads embeddings. | Built |
| Ingest CLI | `backend/scripts/ingest.py` | Runs the full ingestion pipeline end-to-end (`--reset`, `--render-pages`) and writes `ingestion_report.json`. | Built |
| Inspector CLI | `backend/scripts/inspect_chunks.py` | Inspects collection count and runs test queries / the 6 example questions against ChromaDB. | Built |
| Phase 1 Tests | `backend/tests/test_*.py` | 12 pytest tests covering loader, preprocessing, chunking, policy codes, and incremental indexing. | Built |
| Golden Dataset | `backend/app/evaluation/golden_dataset.json` | 55 labeled evaluation cases (30 factual, 4 follow-up, 3 multi-part, 5 OOS, 6 injection, 2 PII, 2 toxic, 3 must-not-block; 19 dev / 36 test) + `data/reports/golden_review.md`. | Built (unverified) |
| Retriever | `backend/app/services/retriever.py` | Hybrid Vector (ChromaDB) + BM25 (`rank-bm25`) + RRF + wide pre-collapse pool (`pool_k=max(candidate_k*3, 60)`) + `dup_group` collapsing + category filter + `TOP_K=7` + Gemini-calibrated confidence indicator. | Built |
| Search CLI | `backend/scripts/search.py` | Runs single or 6 example searches and prints a score/confidence table. | Built |
| Retrieval Eval | `backend/app/evaluation/eval_retrieval.py` | Compares 5 retrieval setups (Recall@5, Precision@5, MRR@5, OOS, latency) -> `data/reports/retrieval_eval.{json,md}`. | Built |
| Guardrails | `backend/app/guardrails/` | Guard 1 (input/injection/PII), Guard 2 (relevance + XML escaping), Guard 3 (citations/numbers/PII/toxicity/prompt leak). | Built |
| Memory | `backend/app/services/memory.py` | SQLite conversation store (UUID sessions, last 5 turns, PII-masked before saving). | Built |
| Query Rewriter | `backend/app/services/query_rewriter.py` | Passthrough for simple questions, follow-up rewriting, multi-part decomposition (max 3), safe LLM fallback. | Built |
| Eval Metrics Doc | `docs/EVAL_METRICS.md` | Living reference of Retrieval, Generation, and RAG Triad metrics, DeepEval mapping, and actual results. | Built |
| Gen & Triad Evals | `backend/app/evaluation/{judge,eval_generation,eval_rag_triad,eval_deepeval}.py` | Cached Gemini JSON judge + gold-chunk generation eval + end-to-end RAG Triad, safety checks, and official DeepEval (`deepeval==4.3.7`). | Built |
| LLM Service | `backend/app/services/llm_service.py` | Gemini API (`google-genai`), temperature 0, timeout, retries, JSON parsing, SSE streaming. | Built |
| FastAPI App | `backend/app/main.py`, `routes/chat.py` | Serves `POST /api/chat`, `POST /api/chat/stream`, `GET /health`, `POST /api/admin/ingest`, global exception handlers, best-vector confidence scoring, merged `table_json` payloads, and lazy ML imports. | Built |
| Frontend | `frontend/src/` | React + Vite customer support UI (powder beige & black theme, category cards, chat, merged tables, clickable source cards with `Keyword match` fallback, confidence badges, follow-ups, reset). | Built |
| Deployment Configs | `render.yaml`, `backend/requirements-prod.txt`, `frontend/vercel.json` | Render Free Tier (512 MB RAM, lean deps without PyTorch, builds index during deploy) + Vercel SPA rewrite. | Built |

## Data Flow (Phase 1)

| Step | Input | Output | Format | Status |
|---|---|---|---|---|
| 0. Raw PDFs | — | `backend/data/raw/sample_1.pdf` .. `sample_6.pdf` | Binary PDF (53–59 KB each) | Built |
| 1. Parse | `backend/data/raw/sample_N.pdf` | `backend/data/parsed/sample_N.json` | JSON (`ParsedDocument`: `source`, `category`, `page_count`, `total_tables`, `pages[].blocks[]` with `page`, `type`, `bbox`, `content`) + PNGs in `data/reports/pages/` | Built |
| 2. Preprocess | `backend/data/parsed/sample_N.json` | `backend/data/processed/sample_N.json` | JSON (`ProcessedDocument`: header metadata, counts, `sections[]` with cleaned text, `tables[]`, `faqs[]`) | Built |
| 3. Chunk | `backend/data/processed/sample_N.json` | `backend/data/chunks/chunks.jsonl` | JSONL, 839 `Chunk` records (127 section, 112 table, 600 faq; max 230 tokens; 162 unique `dup_group`s) | Built |
| 4. Embed | `backend/data/chunks/chunks.jsonl` | In-memory float vectors | `float[N, 768]`, L2-normalized (`gemini-embedding-001`; optional local 384-d `all-MiniLM-L6-v2`) | Built |
| 5. Index | Vectors + chunks + SHA-256 hashes | `backend/vector_store/` | Persistent ChromaDB (`finbase_kb`, cosine) + `index_manifest.json` | Built |
| 6. Validate | All stage outputs | `backend/data/reports/ingestion_report.json` | JSON summary per PDF (counts, dup groups, max tokens, missing codes, actions, warnings) | Built |
