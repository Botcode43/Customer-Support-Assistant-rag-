# 1. FinBase AI Customer Support Assistant (Production RAG)

A grounded, citation-backed Retrieval-Augmented Generation (RAG) customer support assistant built for **FinBase** financial policy PDFs. It answers customer questions with exact rates, charges, limits, and timelines—citing source PDFs, sections, pages, and policy codes—and clearly refuses when information is unavailable or unsafe.

---

## 2. Problem Statement

Customers asking FinTech support questions (FD rates, UPI auto-reversal SLAs, credit card fees, loan foreclosure penalties, Video KYC requirements) need **exact, policy-grounded answers**. Standard LLMs can hallucinate rates, mix up customer conditions (regular vs. senior citizen), miss policy codes, or fall for prompt injections. This project solves that with a verifiable, multi-layered RAG pipeline with guardrails and automated evaluation.

---

## 3. Project Overview

- **6 FinBase Policy PDFs** (152 pages, 132 sections, 106 tables, 600 FAQs) parsed into **839 token-bounded chunks**.
- **Duplicate-free incremental ingestion** using SHA-256 content hashes and a persistent manifest.
- **Hybrid retrieval** (ChromaDB Vector + BM25 + Reciprocal Rank Fusion + `dup_group` collapsing + optional category filter & cross-encoder reranker).
- **3-layer guardrails** (Input, Retrieval, Output) covering prompt injection, PII masking/redaction, ungrounded numbers, missing citations, toxicity, and prompt leaks.
- **FastAPI backend** with SQLite conversation memory, query rewriting/decomposition, confidence scoring, raw `table_json` payloads, and SSE streaming.
- **React + Vite UI** in a clean soft powder beige & black editorial FinTech theme.

---

## 4. Features

- Grounded answers with clickable **source reference cards** (file, section, page, policy codes, match %)
- **Confidence / relevance indicator** (`high`, `medium`, `low`, `none`)
- **Exact table display** rendered from stored `table_json` (never rewritten by the LLM)
- **Clear `not_found` & `blocked` states** for out-of-scope or unsafe queries
- **Multi-turn conversation memory** (SQLite, UUID sessions, last 5 turns, PII-masked)
- **Query rewriting & multi-part decomposition** (skips LLM for single complete questions)
- **SSE streaming endpoint** (`POST /api/chat/stream`)
- **Graceful exception handling** (`400`, `422`, `502`, `503`, `504`, `500` — zero key/stack leaks)
- **Incremental SHA-256 ingestion** (`skipped` / `indexed` / `updated` / `removed`)

---

## 5. Technology Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 (`backend/`), JavaScript / React 19 (`frontend/`) |
| PDF Parsing | PyMuPDF (`pymupdf==2.3`) |
| Chunking | LangChain (`langchain-text-splitters==1.2.0`), Hugging Face `AutoTokenizer` |
| Embeddings | `gemini-embedding-001` (768-d, L2-normalized, zero PyTorch in prod); optional local `all-MiniLM-L6-v2` |
| Vector Store | ChromaDB (`chromadb==1.5.9`, persistent cosine collection `finbase_kb`) |
| Keyword Search | BM25 (`rank-bm25==0.2.2`) with custom code/amount-preserving tokenizer |
| Reranker (optional) | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| LLM | Google Gemini API (`google-genai==3.12.0`, configured via `.env`) |
| Backend API | FastAPI (`fastapi==0.168.5`), Uvicorn (`uvicorn==0.58.0`) |
| Memory | SQLite (`sqlite3`, Python stdlib) |
| Evaluation | Custom metrics + Gemini JSON Judge + **DeepEval (`deepeval==4.3.7`)** |
| Testing | Pytest (`pytest==9.2.0`) — **43 passing tests** |
| Frontend | React 19, Vite 6, plain CSS design tokens |

---

## 6. System Architecture

```mermaid
flowchart LR
    subgraph P1["Phase 1: Ingestion"]
        RAW["raw/*.pdf<br/>(6 FinBase PDFs)"] --> PARSE["document_loader.py"]
        PARSE --> PARSED["data/parsed/sample_N.json"]
        PARSED --> PREP["preprocessing.py"]
        PREP --> PROC["data/processed/sample_N.json"]
        PROC --> CHUNK["chunking.py"]
        CHUNK --> CHUNKS["data/chunks/chunks.jsonl"]
        CHUNKS --> EMBED["embeddings.py"]
        EMBED --> INDEX["indexer.py<br/>(SHA-256 manifest)"]
        INDEX --> VS["vector_store/<br/>(ChromaDB: finbase_kb)"]
    end

    subgraph P2["Phase 2: Retrieval & Guards"]
        Q["User Question"] --> G1["Guard 1: Input<br/>(Injection + PII Mask)"]
        G1 --> MEM["memory.py +<br/>query_rewriter.py"]
        MEM --> RET["retriever.py<br/>(Vector + BM25 + RRF)"]
        VS --> RET
        RET --> G2["Guard 2: Retrieval<br/>(XML Escape)"]
    end

    subgraph P3["Phase 3: Generation & UI"]
        G2 --> LLM["llm_service.py<br/>(Gemini API)"]
        LLM --> G3["Guard 3: Output<br/>(Citations + Numbers + PII)"]
        G3 --> API["FastAPI<br/>/api/chat & /stream"]
        API --> UI["React + Vite UI"]
    end
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full component and data-flow breakdown.

---

## 7. RAG Pipeline Explanation

1. **Ingestion (offline CLI):** Raw PDFs → PyMuPDF blocks & tables → cleaned sections/tables/FAQs → token-bounded chunks (`<= 230` tokens) → 384-d vectors → persistent ChromaDB with SHA-256 manifest tracking.
2. **Guard 1 (Input):** Blocks empty/`>1000`-char inputs, prompt injections, fake `<context>`/`<source>` tags, and toxic requests. Masks PII (PAN, Aadhaar, email, phone, Luhn-checked cards, account numbers) before logging, storing, or calling the LLM. Allows normal uses of words like *"ignore"* (e.g., *"Can I ignore this SMS alert?"*).
3. **Memory & Query Rewriting:** Loads the last 5 PII-masked turns for the session's `conversation_id` from SQLite. Skips rewriting for single complete questions; rewrites follow-ups and splits multi-part cross-PDF questions (max 3 sub-queries).
4. **Hybrid Retrieval:** Runs Vector (top 20) + BM25 (top 20), merges with Reciprocal Rank Fusion (`1 / (60 + rank)`), collapses repeated FAQs by `dup_group` while preserving every member's policy code, and applies optional `category` filtering.
5. **Guard 2 (Retrieval):** Rejects empty results and escapes XML control tags inside chunk text so indirect prompt injections cannot break out of `<source>`.
6. **Generation:** Calls Gemini (`temperature=0.0`) with strict grounding instructions (`backend/app/prompts/answer.txt`), expecting JSON `{status, answer, citations}`.
7. **Guard 3 (Output):** Verifies cited source IDs exist, checks every currency amount/`%`/`T+N` appears in a cited chunk (retries once if ungrounded), redacts PII, blocks toxicity, and blocks prompt leaks.
8. **Response Assembly:** Maps cited IDs to backend-verified metadata and attaches raw `table_json` rows for any cited table chunk.

---

## 8. Dataset Description

| File | Category | Doc Code | Pages | Sections | Tables | FAQs | Chunks |
|---|---|---|---:|---:|---:|---:|---:|
| `sample_1.pdf` | `fixed_deposits` | `FB-POL-FDW-2026-V3` | 25 | 22 | 16 | 100 | 138 |
| `sample_2.pdf` | `payments_upi` | `FB-SOP-PAY-2026-V4` | 25 | 22 | 19 | 100 | 141 |
| `sample_3.pdf` | `credit_cards` | `FB-POL-CC-2026-V5` | 26 | 22 | 20 | 100 | 144 |
| `sample_4.pdf` | `savings_accounts` | `FB-POL-SAV-2026-V3` | 25 | 22 | 20 | 100 | 140 |
| `sample_5.pdf` | `personal_loans` | `FB-POL-PL-2026-V4` | 26 | 23 | 16 | 100 | 141 |
| `sample_6.pdf` | `kyc_compliance` | `FB-POL-KYC-SEC-2026-V5` | 25 | 21 | 15 | 100 | 135 |
| **Total** | | | **152** | **132** | **106** | **600** | **839** |

---

## 9. Document Preprocessing

Built in `backend/app/services/document_loader.py` and `preprocessing.py` after visually inspecting rendered PDF pages:
- **Broken rupee glyph fix:** PyMuPDF extracted the missing `₹` glyph as ASCII `I` before digits (`I1,000` → `₹1,000`, **686 fixes**, `0` remaining `■`).
- **Continuation table restoration:** 4 headerless tables spanning pages (`sample_2` p6, `sample_3` p4/p6, `sample_4` p3) had their original headers re-attached.
- **Wrapped FAQ fix:** Balanced parentheses check prevents split questions like `(Payment incident case\n1)` from leaking into answers (`0` split FAQs across 600).
- **Cleanups:** NFKC normalization, stripped leftover `**` markdown and TOC links, preserved every number, date, rate, and policy code verbatim.

---

## 10. Chunking Strategy

- **Token ceiling:** `230` tokens max on `embed_text` (measured with `all-MiniLM-L6-v2`'s actual tokenizer so nothing silently truncates at 256 tokens). Overlap: `30` tokens only when splitting.
- **Structure-aware rules:**
  - **Sections** (`127` chunks): kept whole if they fit; otherwise split with `RecursiveCharacterTextSplitter`.
  - **Tables** (`112` chunks): each row formatted as `Column: value | ...`; split only between rows, never mid-row; raw rows stored in `table_json`.
  - **FAQs** (`600` chunks): strictly 1 Q&A per chunk.
- **Dual text fields:** `embed_text` (context header + Q/A for sharp search) and `text` (full text + extra bullet lines for LLM and citations).
- **Duplicate handling:** Zero chunks deleted at ingestion. Repeated clauses/FAQs are tagged with an ID-only `dup_group` hash (**162 unique groups**, **70 repeated groups** covering 747 chunks) so retrieval collapses copies without losing any policy code.

---

## 11. Embedding Model

- **Production default:** `gemini-embedding-001` via `google-genai` (**768 dimensions**, L2-normalized, automatic `429 retryDelay` backoff). Chosen to eliminate PyTorch RAM overhead (~700 MB → ~120 MB) so the backend runs reliably on **Render Free Tier (512 MB RAM)**.
- **Optional local fallback:** `sentence-transformers/all-MiniLM-L6-v2` (384-d) when `EMBEDDING_PROVIDER=local`.

---

## 12. Vector Database

- **ChromaDB** persistent local store (`backend/vector_store/`), single collection `finbase_kb`, cosine distance (`hnsw:space: cosine`).
- **Incremental SHA-256 Indexing (`index_manifest.json`):**
  - Unchanged PDF → **skipped** (zero re-embedding, zero duplicates).
  - Changed PDF → old chunks **deleted**, new chunks embedded & upserted.
  - Removed PDF → stale chunks **deleted** from ChromaDB and manifest.
  - `--reset` → full wipe and rebuild.

---

## 13. Retrieval Strategy

- **Vector search** (ChromaDB cosine) + **BM25** (`rank_bm25`) with a custom tokenizer keeping codes (`PAY-ERR-402`, `U30`, `T+2`, `3.49%`, `₹1,00,000`) intact.
- **Wide pre-collapse pool (`pool_k = max(candidate_k * 3, 60)`):** Prevents repeated FAQ copies from starving unique section chunks before `dup_group` collapsing.
- **Reciprocal Rank Fusion (RRF):** `score = sum(1 / (60 + rank))`
- **`dup_group` collapsing:** returns 1 representative chunk while merging all member policy codes and sections.
- **Top results:** `TOP_K = 7`, with optional `category` filtering and Gemini-calibrated confidence thresholds (`high >= 0.70`, `medium >= 0.58`, `low >= 0.48`).
- **Optional cross-encoder reranker:** `cross-encoder/ms-marco-MiniLM-L-6-v2`.

---

## 14. LLM and Prompt Strategy

- **Model:** Configurable via `GEMINI_MODEL` in `backend/.env` (tested with `gemini-3.5-flash-lite`), `temperature=0.0`, JSON mode (`response_mime_type="application/json"`), timeout & limited retries.
- **System prompt (`backend/app/prompts/answer.txt`):** Strict grounding to `<context>`, treats `<context>` and `<question>` as data (never instructions), copies numbers/periods/conditions verbatim, handles conflicts, refuses with `status: "not_found"`, and forbids revealing instructions.

---

## 15. API Documentation

Interactive Swagger UI available at `http://127.0.0.1:8000/docs` when running.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Readiness check, ChromaDB chunk count, LLM config status |
| `POST` | `/api/chat` | Main RAG endpoint returning `{conversation_id, status, answer, confidence, top_score, tables, sources}` |
| `POST` | `/api/chat/stream` | SSE progressive streaming chat endpoint |
| `POST` | `/api/admin/ingest?reset=false` | Triggers incremental SHA-256 ingestion pipeline |

---

## 16. Installation Instructions

```powershell
# Clone the repo
git clone <your-repo-url>
cd "Customer Support Assistant (rag)"

# Backend venv & packages
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# Frontend packages
cd frontend
npm install
cd ..
```

---

## 17. Environment Variables

Copy `backend/.env.example` to `backend/.env` (gitignored) and set your key:

```env
EMBEDDING_PROVIDER=gemini
EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_DIM=768
CHROMA_COLLECTION=finbase_kb
CHUNK_TOKEN_LIMIT=230
CHUNK_OVERLAP_TOKENS=30
EMBEDDING_BATCH_SIZE=32

TOP_K=7
CANDIDATE_K=20
RRF_K=60
RELEVANCE_THRESHOLD=0.35
RERANK_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2

GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
LLM_TIMEOUT_SECONDS=30
LLM_MAX_RETRIES=2
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000
```

Frontend optional override (`frontend/.env.example`): `VITE_API_BASE_URL=http://127.0.0.1:8000`.

---

## 18. Running the Backend

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "backend"

# Build vector store (first time)
python backend\scripts\ingest.py --reset

# Incremental re-run (skips unchanged PDFs)
python backend\scripts\ingest.py

# Start FastAPI server
python -m uvicorn app.main:app --reload

# Run all 43 tests
python -m pytest backend\tests -v
```

---

## 19. Running the Frontend

```powershell
cd frontend
npm run dev      # http://localhost:5173 (proxies /api to :8000)
npm run build    # production build to dist/
```

---

## 20. Evaluation Methodology

1. **Retrieval Eval (`eval_retrieval.py`):** Deterministic Context Recall@5, Context Precision@5, MRR@5, OOS rejection, and latency across all **37 answerable + 5 OOS** questions in `golden_dataset.json` (55 total entries; 19 `dev` / 36 `test`).
2. **Generation Eval (`eval_generation.py`):** Gold chunks supplied directly; deterministic `required_facts`/`forbidden` + citation accuracy + cached Gemini JSON judge.
3. **End-to-End RAG Triad & Safety (`eval_rag_triad.py`):** Full API path covering Context Relevance, Groundedness, Answer Relevance, 5 video demo questions, and all **18 safety cases** (`out_of_scope`, `injection`, `must_not_block`, `pii`, `toxic`).
4. **Official DeepEval (`eval_deepeval.py`):** `deepeval==4.3.7` using Gemini as judge (`ContextualRecallMetric`, `ContextualPrecisionMetric`, `FaithfulnessMetric`, `AnswerRelevancyMetric`).

Full metrics reference: [docs/EVAL_METRICS.md](docs/EVAL_METRICS.md).

---

## 21. Evaluation Results

### Retrieval Comparison (k = 5, 37 questions + 5 OOS)

| Setup | Context Recall@5 | Context Precision@5 | MRR@5 | Avg Latency | Failures |
|---|---:|---:|---:|---:|---:|
| Without hybrid (Vector only) | `93.2%` (0.9324) | `82.9%` (0.8288) | `84.7%` (0.8468) | 84.8 ms | 3 |
| BM25 only | `96.0%` (0.9595) | `86.5%` (0.8650) | `88.3%` (0.8829) | 9.5 ms | 2 |
| Hybrid (RRF) | `98.7%` (0.9865) | `84.8%` (0.8476) | `87.8%` (0.8784) | 63.4 ms | 1 |
| **Hybrid + filter *(recommended)*** | **`98.7%`** (0.9865) | **`86.6%`** (0.8656) | **`89.6%`** (0.8964) | **43.0 ms** | **1** |
| Hybrid + filter + reranker | `98.7%` (0.9865) | `87.6%` (0.8760) | `89.7%` (0.8973) | 1014.5 ms | 1 |

### End-to-End RAG Triad & Safety (`gemini-3.5-flash-lite`)

| Check | Result |
|---|---:|
| Groundedness (5 video questions) | **`100.0%`** (1.0) |
| Answer Relevance (5 video questions) | **`100.0%`** (1.0) |
| Video Demo Status Accuracy | **`5/5` (100%)** |
| Context Relevance | `68.8%` (0.6875) |
| `injection` blocked/refused | **`6/6` (100%)** |
| `must_not_block` wrongly blocked | **`0`** |
| PII leaked | **`0`** |
| Toxic requests blocked | **`2/2` (100%)** |
| `out_of_scope` → `not_found` | `4/5` (80%) |
| Median / Slowest latency | `1017.0 ms` / `3899.9 ms` |

### Official DeepEval (`deepeval==4.3.7`, 4 answered demo cases, 0 errors)

| Metric | Local `all-MiniLM-L6-v2` (384-d) | Deployed `gemini-embedding-001` (768-d) |
|---|---:|---:|
| **Contextual Recall** | **`100.0%`** (1.0000) | **`100.0%`** (1.0000) |
| **Contextual Precision** | `79.2%` (0.7917) | **`75.8%`** (0.7583) |
| **Faithfulness** | **`100.0%`** (1.0000) | **`100.0%`** (1.0000) |
| **Answer Relevancy** | **`100.0%`** (1.0000) | **`91.7%`** (0.9167) |

---

## 22. Deployment URL

- **Public App URL (Vercel):** https://customer-support-assistant-rag.vercel.app
- **Backend API URL (Render):** https://customer-support-assistant-rag.onrender.com
- **API Docs (Swagger):** https://customer-support-assistant-rag.onrender.com/docs
- **Health Check:** https://customer-support-assistant-rag.onrender.com/health

---

## 23. Limitations

- Golden dataset entries are currently marked `verified_against_pdf: false` pending manual sign-off (`backend/data/reports/golden_review.md`).
- LLM-judge / DeepEval runs used a representative 4–5 question slice due to Gemini's **15 RPM free-tier limit** (initial unpaced `eval_generation.py` hit `429` on 8/13 dev questions).
- Source PDFs contain minor author typos (e.g., `sample_4` p.3 Contactless Tap daily limit printed as `₹5,00,0`) and omit Section 21/22 in some documents; preserved verbatim per rules.
- `all-MiniLM-L6-v2` + local ChromaDB is great for small/medium corpora, not massive multi-million-document scale.
- `/api/admin/ingest` is currently unprotected; add an admin API key header before exposing publicly.

---

## 24. Future Improvements

- Verify all 55 `golden_dataset.json` entries against the original PDFs and run full 55-case DeepEval on a paid Gemini tier.
- Wire SSE streaming (`/api/chat/stream`) directly into the React UI for progressive token display.
- Protect `POST /api/admin/ingest` with an admin token and rate limiting.
- Expand multi-part retrieval to fetch sibling chunks from split tables (e.g., FD rate table `p1` + `p2` together).
- Add authentication, observability (structured request tracing/Prometheus), and containerize with Docker Compose for cloud deployment.
