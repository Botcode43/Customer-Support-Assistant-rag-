# Phase 1 Summary — Ingestion Pipeline

This document summarizes everything built and verified in **Phase 1 (Ingestion)**, how to run it, and key notes to reuse in the final `README.md` and interview.

> **Status:** Complete & verified (`12/12` pytest tests passing, `6/6` example queries passing).  
> **Not built yet:** FastAPI app (`main.py`), retrieval API, LLM generation, and React UI (Phases 2–5).

---

## 1. Pipeline Overview

```text
backend/data/raw/*.pdf (6 FinBase PDFs)
  -> 1. document_loader.py  -> backend/data/parsed/sample_N.json (+ table PNGs)
  -> 2. preprocessing.py    -> backend/data/processed/sample_N.json
  -> 3. chunking.py         -> backend/data/chunks/chunks.jsonl
  -> 4. embeddings.py       -> 384-d L2-normalized vectors (all-MiniLM-L6-v2)
  -> 5. indexer.py          -> backend/vector_store/ (ChromaDB + index_manifest.json)
  -> 6. scripts/ingest.py   -> backend/data/reports/ingestion_report.json
```

---

## 2. Files Built

| File | Single Responsibility |
|---|---|
| `backend/app/config.py` | Centralizes all paths, model names, token limits (`230`/`30`), batch size (`32`), ChromaDB collection (`finbase_kb`), and `ensure_directories()`. |
| `backend/app/schemas/document.py` | Pydantic models: `TableContent`, `Block`, `ParsedPage`, `ParsedDocument`, `ProcessedTable`, `ProcessedFAQ`, `ProcessedSection`, `ProcessedDocument`, `Chunk`. |
| `backend/app/services/document_loader.py` | Parses PDFs page-by-page with PyMuPDF (`find_tables()` + `get_text("blocks")`), skips text overlapping table bboxes (>=50%), sorts top-to-bottom, and renders table pages to PNG. |
| `backend/app/services/preprocessing.py` | Normalizes Unicode (NFKC), fixes broken rupee glyph (`I<digit>` → `₹<digit>`), strips `**` and markdown TOC, restores headers on continuation tables across pages, parses sections and FAQs with `page`/`page_end`. |
| `backend/app/services/chunking.py` | Builds `<= 230`-token chunks using `all-MiniLM-L6-v2`'s actual tokenizer. Tables formatted as `Column: value` (never split mid-row). One chunk per FAQ. Tags every chunk with ID-only `dup_group` hash (no chunks deleted). |
| `backend/app/services/embeddings.py` | Loads `sentence-transformers/all-MiniLM-L6-v2` once and encodes texts in batches (`normalize_embeddings=True`, 384-d). |
| `backend/app/services/indexer.py` | Persistent ChromaDB (`finbase_kb`, cosine distance) with **SHA-256 incremental indexing** via `index_manifest.json`. |
| `backend/scripts/ingest.py` | End-to-end CLI runner (`--reset`, `--render-pages`) that validates outputs and writes `ingestion_report.json`. |
| `backend/scripts/inspect_chunks.py` | CLI to check collection count and run custom queries or the 6 example questions. |
| `backend/tests/test_loader.py` | 3 tests for parsed JSONs, reading order, and table extraction. |
| `backend/tests/test_preprocessing.py` | 3 tests for cleaning, rupee fix, FAQ completeness, and continuation tables. |
| `backend/tests/test_chunking.py` | 5 tests for chunk integrity, token cap, `dup_group`, and zero missing policy codes. |
| `backend/tests/test_indexer.py` | 1 test for incremental `indexed` → `skipped` → `updated` → `removed` behavior. |

---

## 3. Dataset Summary (Verified)

| File | Category | Doc Code | Pages | Sections | Tables | Cont. Fixed | FAQs | Rupee Fixes | Chunks |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `sample_1.pdf` | `fixed_deposits` | `FB-POL-FDW-2026-V3` | 25 | 22 (no Sec 21) | 16 | 0 | 100 | 121 | 138 |
| `sample_2.pdf` | `payments_upi` | `FB-SOP-PAY-2026-V4` | 25 | 22 (no Sec 22) | 19 | 1 | 100 | 49 | 141 |
| `sample_3.pdf` | `credit_cards` | `FB-POL-CC-2026-V5` | 26 | 22 (no Sec 22) | 20 | 2 | 100 | 145 | 144 |
| `sample_4.pdf` | `savings_accounts` | `FB-POL-SAV-2026-V3` | 25 | 22 (no Sec 22) | 20 | 1 | 100 | 235 | 140 |
| `sample_5.pdf` | `personal_loans` | `FB-POL-PL-2026-V4` | 26 | 23 | 16 | 0 | 100 | 88 | 141 |
| `sample_6.pdf` | `kyc_compliance` | `FB-POL-KYC-SEC-2026-V5` | 25 | 21 (no Sec 21–22) | 15 | 0 | 100 | 48 | 135 |
| **Total** | | | **152** | **132** | **106** | **4** | **600** | **686** | **839** |

- **Chunk types:** `127` section, `112` table, `600` FAQ (`839` total)
- **Duplicate groups (nothing deleted):** `342` unique groups, `50` repeated groups covering `547` chunks
- **Token ceiling:** max `embed_text` token count = `230` (`0` chunks over limit)
- **Integrity:** `0` empty chunks, `0` duplicate `chunk_id`s, `0` missing policy codes, `0` unexplained `■`

---

## 4. Real PDF Layout Challenges Caught & Fixed

1. **Broken rupee symbol (`I<digit>` instead of `■`):** Renders visually as `■` on PNGs, but PyMuPDF extracts it as ASCII `I` before digits (686 total). Fixed with `(?<![A-Za-z0-9\-])I(?=\d)` → `₹` after checking all match patterns.
2. **Headerless continuation tables across pages:** 4 tables (`sample_2` p6, `sample_3` p4 & p6, `sample_4` p3) continued across pages without repeating headers. Fixed by restoring headers from the previous table when column counts match and row 0 starts with a code.
3. **Wrapped FAQ questions:** Parentheticals like `(Payment incident case\n1)` wrapped across lines. Fixed by requiring balanced parentheses before switching from question to answer (`0` split FAQs across all 600).
4. **Source section counts differ from TOC:** Only `sample_5` has all 23 sections in the body; the others omit Section 21 and/or 22.
5. **Source PDF typo preserved:** `sample_4` page 3 Contactless Tap Daily Limit literally prints `■5,00,0` (extracted as `₹5,00,0`). Preserved unchanged per rules.
6. **No running headers/footers/page numbers** in the PDFs; **TOC uses raw Markdown links** (`[Section 1: ...](#section-1)`), which are stripped cleanly.

---

## 5. Duplicate-Free Incremental Indexing Strategy

To avoid blindly re-embedding and re-inserting all 6 PDFs on every run:
- Each PDF's **SHA-256 `file_hash`** is stored in `backend/vector_store/index_manifest.json` (along with `doc_code`, `effective_date`, `chunk_count`, and `indexed_at`) and in every chunk's ChromaDB metadata.
- **Unchanged** (same hash & chunk count): **skipped** (no embedding model loaded, no duplicates).
- **Changed** (hash differs): **deletes old chunks** for that `source`, then embeds and upserts the new ones.
- **Removed** (missing from `backend/data/raw/`): **deletes stale chunks** and removes it from the manifest.
- **`--reset`**: deletes and rebuilds the entire collection and manifest.

Verified:
- First run (`--reset`): `actions={'indexed': 6}`, ChromaDB count = `839`.
- Second run (no `--reset`): `actions={'skipped': 6}`, ChromaDB count = `839`.

---

## 6. How to Run (Windows PowerShell)

Run from the repository root:

```powershell
# 1. Activate venv (or call .venv\Scripts\python.exe directly)
.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "backend"

# 2. Full rebuild from scratch (deletes & rebuilds ChromaDB + manifest)
python backend\scripts\ingest.py --reset

# 3. Incremental run (skips unchanged PDFs)
python backend\scripts\ingest.py

# 4. Also render table pages to PNG in backend/data/reports/pages/
python backend\scripts\ingest.py --reset --render-pages

# 5. Inspect collection count
python backend\scripts\inspect_chunks.py --stats

# 6. Run the 6 example questions (top 5 with cosine similarity scores)
python backend\scripts\inspect_chunks.py --examples --top-k 5

# 7. Run a single custom question
python backend\scripts\inspect_chunks.py --query "What is the foreclosure charge?" --top-k 5

# 8. Run all Phase 1 tests
python -m pytest backend\tests -v
```

*(Optional: run individual stages directly)*
```powershell
python -m app.services.document_loader
python -m app.services.preprocessing
python -m app.services.chunking
```

---

## 7. Baseline Vector Search Results (6/6 Passed)

| Question | Expected PDF | Top Hit | Top Score | Result |
|---|---|---|---:|---|
| FD rate for senior citizens? | `sample_1.pdf` | #1 `sample_1_faq_q071` | `0.5786` | PASS |
| When is a failed UPI payment reversed? | `sample_2.pdf` | #1 `sample_2_faq_q061` | `0.7380` | PASS |
| Annual fees and cashback? | `sample_3.pdf` | #2 `sample_3_faq_q019` | `0.4332` | PASS |
| Savings interest rate? | `sample_4.pdf` | #1 `sample_4_faq_q053` | `0.6250` | PASS |
| Foreclosure charges? | `sample_5.pdf` | #1 `sample_5_sec_06_p1` | `0.5861` | PASS |
| Accepted KYC documents? | `sample_6.pdf` | #1 `sample_6_faq_q026` | `0.6511` | PASS |

**Why Phase 2 is needed:** Because all repeated FAQs are kept in ChromaDB (so no policy code is lost), raw vector search fills the top 5 with copies of the same FAQ. Phase 2 will collapse by `dup_group` (keeping all policy codes) and add **hybrid BM25 + reranking**.

---

## 8. FastAPI Ingestion Endpoint (Planned for Phase 3)

There is **no FastAPI server or HTTP endpoint yet** — Phase 1 is CLI/script only.

When we build `backend/app/main.py` in Phase 3:
- We **can** expose an ingestion endpoint (e.g. `POST /admin/ingest` calling `run_pipeline(reset=False)`).
- Because of the SHA-256 `index_manifest.json`, calling it will safely skip unchanged PDFs and only re-index modified/new ones.
- Best practice for production/interviews: protect it with an API key or run ingestion as a CLI/build step rather than exposing heavy PDF processing to public users.
