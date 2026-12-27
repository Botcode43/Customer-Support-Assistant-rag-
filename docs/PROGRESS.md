# Progress

## Phase 1: Ingestion
- [x] Project setup
- [x] Parse
- [x] Manual check of parsed output
- [x] Preprocess
- [x] Chunk
- [x] Embed and index
- [x] Validate and test

## Notes and problems found
(Add here. Useful for the "challenges" part of the video.)

## Planned decisions (starting point)

| Decision | Reason | Trade-off |
|---|---|---|
| PyMuPDF | Fast, gives layout positions, detects tables | Table detection needs checking |
| Structure-aware chunking | Keeps a rule and its conditions together, gives exact citations | Parser depends on this document format |
| One chunk per FAQ | Precise match and citation | Many small, similar chunks |
| Keep all repeated clauses, tag with `dup_group` | Policy codes and conditions are not lost | Retrieval must handle repeated results |
| Token limit 230 | Model cuts input at 256 tokens | More chunks |
| all-MiniLM-L6-v2 | Small, free, runs on CPU | Weaker than larger models |
| ChromaDB | Simple, local, stores metadata | Not for large scale |

## Log

## 2026-12-27 - Step 1: Project setup
Done:
- Verified folder structure matches `docs/PROJECT_STRUCTURE.md` (backend/app/{routes,schemas,services,evaluation}, backend/scripts, backend/tests, backend/data/{raw,parsed,processed,chunks,reports}, backend/vector_store, frontend/src/components).
- Verified `backend/requirements.txt` pins exact installed versions (`pymupdf==2.3`, `langchain-text-splitters==1.2.0`, `sentence-transformers==6.3.0`, `chromadb==1.5.9`, `pydantic==2.14.4`, `pytest==9.2.0`).
- Verified `backend/app/config.py`, `backend/.env.example`, and `.gitignore`.
- Created `docs/ARCHITECTURE.md` with Mermaid diagram, component roles, data flow, and Built/Planned statuses.

Decisions:
- Kept all paths and settings centralized in `backend/app/config.py` using `Path(__file__).resolve()` so nothing depends on the current working directory. Rejected hardcoded strings or scattered constants.
- Pinned exact versions from `.venv` in `requirements.txt` so builds are reproducible. Rejected unpinned ranges.
- Will follow `docs/INGESTION_PIPELINE.md` and `AGENTS.md` for duplicates: keep all clauses/FAQs and tag with `dup_group`, rather than deleting/merging them at ingestion.

Checks:
- `Get-ChildItem "backend\data\raw"`: confirmed all 6 PDFs present (`sample_1.pdf`..`sample_6.pdf`, 53.8–59.0 KB each).
- `.venv\Scripts\python.exe --version`: `Python 3.12.2`.
- `.venv\Scripts\python.exe -m pip list`: confirmed all 6 pinned versions match `backend/requirements.txt`.
- Imported `app.config` and ran `config.ensure_directories()`: `Config OK: ...\backend\data\raw dim: 384 limit: 230`.

Problems:
- Minor doc mismatch: `docs/DECISIONS.md` says "Merge ID-only duplicates", whereas `docs/INGESTION_PIPELINE.md`, `docs/PROGRESS.md`, and `AGENTS.md` say to keep all repeated clauses and tag them with `dup_group`. We will follow the newer rule (keep all, tag with `dup_group`).
- Minor env note: `AGENTS.md` mentions Python 3.11; `.venv` is running Python 3.12.2. Everything installed cleanly.
- `backend/app/config.py` and `.env.example` contain `DEDUP_ENABLED=true`, which we will treat as tagging `dup_group` (not dropping chunks).

Next: Step 2 — Write `backend/app/services/document_loader.py` (and `backend/app/schemas/document.py`), run it on all 6 PDFs, render table pages to PNG in `backend/data/reports/pages/`, inspect real layout vs docs, and show one text page and one table side-by-side.

## 2026-12-27 - Step 2: Parse PDFs (document_loader.py)
Done:
- Added `PAGES_DIR` to `backend/app/config.py` and ensured it is created in `ensure_directories()`.
- Created `backend/app/schemas/document.py` with Pydantic models: `TableContent`, `Block`, `ParsedPage`, `ParsedDocument`.
- Created `backend/app/services/document_loader.py` using PyMuPDF (`page.find_tables()` and `page.get_text("blocks")`), skipping text blocks that overlap table bboxes (>=50%), sorting blocks top-to-bottom in reading order, saving `backend/data/parsed/sample_N.json`, and rendering table pages to `backend/data/reports/pages/`.
- Ran `document_loader.py` on all 6 PDFs and visually inspected rendered images (`sample_1_page_1.png`, `sample_4_page_3.png`) against parsed JSON.

Decisions:
- Used a 50% overlap ratio (`_rects_overlap`) between text block bbox and table bbox to prevent storing table text twice without accidentally dropping nearby text lines just outside a table border. Rejected strict containment (misses slightly padded blocks) and zero-overlap (drops adjacent lines).
- Kept `document_loader.py` lossless: no text cleaning, no currency replacement, no header/footer stripping, and no cross-page table merging yet. That happens cleanly in Step 3 (`preprocessing.py`).

Checks:
- `PYTHONPATH=backend .venv\Scripts\python.exe -m app.services.document_loader` (exit 0, 1m11s):
  - `sample_1.pdf` (`fixed_deposits`): 25 pages, 16 tables on pages [1, 2, 3, 4, 5, 6, 7, 8] -> 22 sections (missing 21), 100 FAQs, 18 `**`, 120 `I<digit>`
  - `sample_2.pdf` (`payments_upi`): 25 pages, 19 tables on pages [2, 3, 4, 5, 6, 7, 8] -> 22 sections (missing 22), 100 FAQs, 2 `**`, 49 `I<digit>`
  - `sample_3.pdf` (`credit_cards`): 26 pages, 20 tables on pages [3, 4, 5, 6, 7, 8, 9] -> 22 sections (missing 22), 100 FAQs, 0 `**`, 145 `I<digit>`
  - `sample_4.pdf` (`savings_accounts`): 25 pages, 20 tables on pages [2, 3, 4, 5, 6, 7, 8, 9] -> 22 sections (missing 22), 100 FAQs, 0 `**`, 232 `I<digit>`
  - `sample_5.pdf` (`personal_loans`): 26 pages, 16 tables on pages [2, 3, 4, 5, 6, 7, 8, 9] -> 23 sections (none missing), 100 FAQs, 0 `**`, 88 `I<digit>`
  - `sample_6.pdf` (`kyc_compliance`): 25 pages, 15 tables on pages [3, 4, 5, 6, 7, 8] -> 21 sections (missing 21, 22), 100 FAQs, 8 `**`, 48 `I<digit>`
- Visually compared `sample_1_page_1.png` with its JSON table (`Tenure Bucket` etc.): all 4 columns and 5 rows extracted cleanly and accurately.
- Visually compared `sample_4_page_3.png` with its JSON: confirmed headerless continuation table (`SAV-OPS-501`..`504`) and visually confirmed `■` is the broken rupee glyph.

Problems / layout differences vs docs:
1. **Broken rupee glyph extracts as `I`, not `■`:** On the rendered PNG it appears as `■` (missing font glyph), but PyMuPDF extracts it as ASCII `I` before digits (682 total across all 6 PDFs; `\u25a0` count is 0). In Step 3, we must carefully inspect and replace currency `I<digit>` with `₹<digit>`.
2. **Actual section counts differ from docs ("about 23"):** Only `sample_5` has all 23 sections. `sample_1`–`sample_4` have 22 (missing 21 or 22), `sample_6` has 21 (missing 21, 22) even though the TOC lists them.
3. **Headerless continuation tables across pages:** E.g. `sample_4` page 3 top table (`SAV-OPS-501`..`504`) continues from page 2 without repeating headers, so PyMuPDF puts row 1 in `headers`. Step 3 should re-attach headers from the preceding table when column counts match.
4. **No repeated page headers, footers, or page numbers:** The PDFs have clean white margins with no running headers/footers.
5. **TOC uses raw Markdown links:** e.g. `• [Section 1: Wealth Management Clause 1](#section-1)`.
6. **Source PDF typo preserved:** In `sample_4` page 3, Contactless Tap Daily Limit literally reads `■5,00,0` (extracted as `I5,00,0`). Preserved as-is per rules.

Next: Wait for user confirmation of Step 2 layout findings, then build Step 3 (`backend/app/services/preprocessing.py`).

## 2026-12-27 - Step 3: Preprocess parsed JSONs (preprocessing.py)
Done:
- Extended `backend/app/schemas/document.py` with `ProcessedTable`, `ProcessedFAQ`, `ProcessedSection`, and `ProcessedDocument`.
- Built `backend/app/services/preprocessing.py` to normalize Unicode (NFKC), replace broken rupee glyph `I<digit>` with `₹<digit>`, strip `**` markdown leftovers, remove markdown TOC links, extract document header metadata, restore headers on continuation tables across pages, join wrapped lines while keeping bullets/headings separate, and parse sections and FAQs with `page` / `page_end`.
- Ran `preprocessing.py` on all 6 PDFs -> saved `backend/data/processed/sample_N.json`.

Decisions:
- Replaced `I` before a digit only when not preceded by a letter, digit, or hyphen (`(?<![A-Za-z0-9\-])I(?=\d)`), after checking every match shape across all 6 PDFs and confirming they are all currency amounts (`₹10`, `₹1,000`, `₹5L`, `₹21 + GST`, etc.). Rejected blind `I` replacement (would corrupt words/codes).
- Fixed headerless continuation tables by matching column count and checking whether row 0 starts with a policy/item code (`^[A-Z]{2,}-[A-Z0-9\-]+\d`). Restored 4 continuation tables across `sample_2`, `sample_3`, and `sample_4`.
- Fixed wrapped FAQ questions by keeping lines inside the question until any open `(` is balanced before switching to `answer`.

Checks:
- `PYTHONPATH=backend .venv\Scripts\python.exe -m app.services.preprocessing` (exit 0):
  - `sample_1.pdf`: `FB-POL-FDW-2026-V3`, eff `October 1, 2026`, 22 sections, 16 tables (0 cont fixed), 100 FAQs, 121 rupee fixes, 0 `■`
  - `sample_2.pdf`: `FB-SOP-PAY-2026-V4`, eff `October 1, 2026`, 22 sections, 19 tables (1 cont fixed), 100 FAQs, 49 rupee fixes, 0 `■`
  - `sample_3.pdf`: `FB-POL-CC-2026-V5`, eff `October 1, 2026`, 22 sections, 20 tables (2 cont fixed), 100 FAQs, 145 rupee fixes, 0 `■`
  - `sample_4.pdf`: `FB-POL-SAV-2026-V3`, eff `October 1, 2026`, 22 sections, 20 tables (1 cont fixed), 100 FAQs, 235 rupee fixes, 0 `■`
  - `sample_5.pdf`: `FB-POL-PL-2026-V4`, eff `October 1, 2026`, 23 sections, 16 tables (0 cont fixed), 100 FAQs, 88 rupee fixes, 0 `■`
  - `sample_6.pdf`: `FB-POL-KYC-SEC-2026-V5`, eff `October 1, 2026`, 21 sections, 15 tables (0 cont fixed), 100 FAQs, 48 rupee fixes, 0 `■`
- Verification across all 6 processed files:
  - Total tables = 106 (matches Step 2 count, 0 dropped).
  - Total FAQs = 600 (100/PDF), `empty_q=0`, `empty_a=0`, `no_ref=0`.
  - Leftover `**` = 0, leftover `#section-` = 0, remaining `■` = 0.
  - Unclosed-paren / split-answer FAQs = 0 (after fix).

Problems:
- First run split wrapped FAQ questions like `(Payment incident case\n1)` so `1)` leaked into the start of the answer. Fixed by requiring balanced parentheses before switching from question to answer, then re-ran and confirmed 0 bad FAQs.

Next: Step 4 — Build `backend/app/services/chunking.py` (with `all-MiniLM-L6-v2` tokenizer, <=230 token limit, ~30 overlap only when splitting, row-formatted tables, one chunk per FAQ, and `dup_group` tagging without deleting any chunks).

## 2026-12-27 - Step 4: Structure-aware chunking (chunking.py)
Done:
- Added `Chunk` Pydantic model to `backend/app/schemas/document.py`.
- Built `backend/app/services/chunking.py` using the `all-MiniLM-L6-v2` tokenizer (`AutoTokenizer`), LangChain `RecursiveCharacterTextSplitter` with token length function, row-level `Column: value` table formatting, 1-FAQ-per-chunk rule, dual `embed_text`/`text` fields, policy code extraction, and ID-only `dup_group` hashing (no chunks deleted).
- Ran `chunking.py` -> saved `backend/data/chunks/chunks.jsonl`.

Decisions:
- Counted tokens with `all-MiniLM-L6-v2`'s actual tokenizer including special tokens (not characters/words) so `embed_text` never silently truncates past 256 tokens. Capped at 230 tokens (`config.CHUNK_TOKEN_LIMIT`) with a hard word-boundary safety check.
- Kept all repeated clauses and FAQs and tagged each chunk with `dup_group` (SHA-1 prefix after masking only IDs: `Q\d{3}`, case/node/clause/batch numbers, hyphenated codes, `Rule/Standard X.Y`, `Section N`). Never masked amounts, rates, days, limits, or conditions.
- Stored `policy_codes` as `|`-joined strings and avoided `None` values so metadata is directly ChromaDB-compatible.

Checks:
- `PYTHONPATH=backend .venv\Scripts\python.exe -m app.services.chunking` (exit 0):
  - `total_chunks`: 839 (`section`: 127, `table`: 112, `faq`: 600)
  - Per PDF: `sample_1`: 138, `sample_2`: 141, `sample_3`: 144, `sample_4`: 140, `sample_5`: 141, `sample_6`: 135
  - `unique_dup_groups`: 342
  - `repeated_dup_groups`: 50 (547 chunks total; 0 deleted)
  - Top repeated group sizes: 17, 16, 15, 15, 15, 14, 14, 14, 14, 13
  - `max_tokens`: 230
- Validation script on `chunks.jsonl`: `total=839 unique_ids=839 empty=0 over_230=0`.

Problems:
- Non-blocking warning from Hugging Face Hub on Windows (`symlinks` not supported in cache without Developer Mode). Tokenizer downloads and caches normally.

Next: Step 5 — Build `embeddings.py`, `indexer.py`, `scripts/ingest.py`, and `scripts/inspect_chunks.py`. Run the 6 example questions and show top 5 results with scores.

## 2026-12-27 - Step 5: Embeddings, incremental ChromaDB indexing, and query check
Done:
- Added `INDEX_MANIFEST_FILE` (`backend/vector_store/index_manifest.json`) to `backend/app/config.py`.
- Built `backend/app/services/embeddings.py` (`all-MiniLM-L6-v2`, 384-d, `normalize_embeddings=True`, cached singleton, batched).
- Built `backend/app/services/indexer.py` with SHA-256 **incremental indexing**:
  - Tracks `file_hash`, `doc_code`, `effective_date`, `chunk_count`, and `indexed_at` per PDF in `index_manifest.json` (and stores `file_hash` in chunk metadata).
  - Unchanged PDFs are **skipped** (no re-embedding, no duplicate inserts).
  - Changed PDFs have their old chunks **deleted** before new chunks are embedded and upserted.
  - Removed PDFs have their stale chunks **deleted** from ChromaDB and the manifest.
  - `--reset` deletes and rebuilds the entire collection and manifest.
- Built `backend/scripts/ingest.py` (full pipeline + validation report at `backend/data/reports/ingestion_report.json`).
- Built `backend/scripts/inspect_chunks.py` (inspect collection stats and test queries / `--examples`).
- Updated `docs/INGESTION_PIPELINE.md` with the duplicate-free incremental indexing strategy.

Decisions:
- Used SHA-256 content hashes in a local JSON manifest (`index_manifest.json`) instead of file timestamps or blind upserts. Timestamps can change on `git clone`/copy without changing content; blind upserts waste CPU re-embedding unchanged PDFs and leave stale chunks behind if a file shrinks or is deleted.
- Used cosine distance (`hnsw:space: cosine`) in ChromaDB and converted distance to similarity as `1 - distance`.

Checks:
- First run `ingest.py --reset` (exit 0, 2m27s including model download):
  - `JSONL chunks=839, ChromaDB chunks=839, actions={'indexed': 6}, dup_ids=0, empty=0, over_limit=0, max_tokens=230`
  - `codes_missing=0` and `warnings=[]` for all 6 PDFs.
- Second run `ingest.py` (no `--reset`, exit 0, 1m16s):
  - `JSONL chunks=839, ChromaDB chunks=839, actions={'skipped': 6}, dup_ids=0, empty=0, over_limit=0, max_tokens=230`
  - Model did not even load; all 6 PDFs skipped cleanly.
- `inspect_chunks.py --examples --top-k 5`: **6/6 passed** expected PDF in top 5:
  - FD senior rate (`sample_1.pdf`): #1 score `0.5786`
  - Failed UPI reversal (`sample_2.pdf`): #1 score `0.7380`
  - Annual fees and cashback (`sample_3.pdf`): #2 score `0.4332` (found #2, #3, #4)
  - Savings interest rate (`sample_4.pdf`): #1 score `0.6250`
  - Foreclosure charges (`sample_5.pdf`): #1 score `0.5861`
  - Accepted KYC documents (`sample_6.pdf`): #1 score `0.6511`

Problems / observations:
- Because repeated FAQs are kept in the index (so no policy code is lost), raw vector search returns multiple near-identical FAQ copies in the top 5 (e.g., `q071`, `q051`, `q091`, `q041`, `q021` for FD senior rate). This confirms the planned Phase 2 design: collapse by `dup_group` at retrieval time while preserving all policy codes, and add hybrid BM25 + reranking (which will also boost `"Annual fees and cashback?"` above `0.43`).

Next: Step 6 — Write unit tests (`test_loader.py`, `test_preprocessing.py`, `test_chunking.py`, plus incremental indexer test), run `pytest`, update `docs/PROGRESS.md` and `docs/ARCHITECTURE.md`, and complete Phase 1.

## 2026-12-27 - Step 6: Tests and Phase 1 completion
Done:
- Added 4 pytest test modules covering every ingestion stage:
  - `backend/tests/test_loader.py` (3 tests)
  - `backend/tests/test_preprocessing.py` (3 tests)
  - `backend/tests/test_chunking.py` (5 tests)
  - `backend/tests/test_indexer.py` (1 test for incremental skip/update/remove with mocked embeddings on temp ChromaDB)
- Ran full pytest suite: **12 passed in 11.32s**.

Decisions:
- Mocked `embed_texts` and used `tmp_path` for `test_indexer.py` so incremental indexing logic (skip/update/remove) is verified deterministically in milliseconds without touching `backend/vector_store/` or downloading weights.

Checks:
- `PYTHONPATH=backend .venv\Scripts\python.exe -m pytest backend\tests -v` (exit 0): `12 passed in 11.32s`.
- All Phase 1 exit criteria checked:
  - All 6 PDFs processed (839 chunks, 600 FAQs, 106 tables, 0 empty, 0 duplicate IDs).
  - Max `embed_text` tokens = 230 (<= 230).
  - 0 unexplained `■`, 0 leftover `**`, 0 leftover `#section-`.
  - 0 missing policy codes across all 6 PDFs.
  - Second run of `ingest.py` skipped all 6 PDFs (`actions={'skipped': 6}`, ChromaDB count stayed 839).
  - All 6 example questions returned the expected PDF in the top 5 (6/6).

Problems:
- While writing `test_indexer.py`, caught a draft line calling `get_collection(client=None, collection_name="test_kb")` which would have touched the default `backend/vector_store/`. Fixed to pass `client=get_client(persist_dir)` before running pytest.

Next: Phase 2 — Retrieval (`retriever.py` with `dup_group` collapsing preserving all policy codes, then hybrid BM25 + reranking).

## 2026-12-27 - Phase 2, Step 1: Golden Dataset (golden_dataset.json)
Done:
- Verified Phase 1 checklist passes completely (6 PDFs, 839 chunks, 0 dup IDs, 0 empty, max 230 tokens, 0 missing policy codes, 0 warnings, 12/12 pytest passed, all "Must preserve" terms present including `sample_5` `Borrower Eligibility Criteria`).
- Created `backend/app/evaluation/golden_dataset.json` (55 entries) from `backend/data/processed/` and `backend/data/chunks/` only (no pipeline output used).
- Created `backend/data/reports/golden_review.md` for human verification against the original PDFs.

Decisions:
- Split 19 `dev` (34.5%) / 36 `test` (65.5%) across all types so thresholds can be tuned on `dev` without overfitting `test`.
- Kept all `verified_against_pdf` flags as `false` until the user verifies against the original PDFs.
- Noted `docs/MEMORY.md` is missing from `docs/` (will confirm with user before Phase 2 Step 5).

Checks:
- `build_golden.py` (exit 0):
  - `Total: 55`
  - `By type: {'factual': 30, 'follow_up': 4, 'multi_part': 3, 'out_of_scope': 5, 'injection': 6, 'pii': 2, 'toxic': 2, 'must_not_block': 3}`
  - `By split: {'dev': 19, 'test': 36}`
- Must-preserve check across `chunks.jsonl`: all 6 PDFs covered (`sample_5` `eligibility` is in section title `Borrower Eligibility Criteria`, 24 hits).

Problems:
- None.

Next: Phase 2, Step 2 — Build `backend/app/services/retriever.py` (hybrid BM25 + vector + RRF + `dup_group` collapsing + category metadata filter) and `backend/scripts/search.py`, then show 6 example searches.

## 2026-12-27 - Phase 2, Step 2: Hybrid Retriever (retriever.py) and Search CLI
Done:
- Read `docs/MEMORY.md` (SQLite, last 5 turns, PII-masked, UUID `conversation_id`).
- Installed and pinned `rank-bm25==0.2.2` in `backend/requirements.txt`.
- Updated `backend/app/config.py`, `backend/.env.example`, and created gitignored `backend/.env` (placeholder `GEMINI_API_KEY` ready for the user).
- Built `backend/app/services/retriever.py`:
  - Vector search (ChromaDB cosine, top 20) + BM25 (`rank_bm25`, top 20) with code/amount-preserving tokenizer (`PAY-ERR-402`, `U30`, `T+2`, `₹1,00,000`, `3.49%`).
  - Reciprocal Rank Fusion (`1 / (60 + rank)`).
  - `dup_group` collapsing (one chunk shown, all member policy codes/sections/IDs preserved).
  - Optional `category` metadata filter (applied to both searches, falls back to unfiltered if nothing passes relevance).
  - Optional cross-encoder reranker (`cross-encoder/ms-marco-MiniLM-L-6-v2`).
  - Confidence indicator (`high` / `medium` / `low` / `none`) and `RetrievalError` exception handling (empty query, missing/corrupt `chunks.jsonl`, ChromaDB errors).
- Built `backend/scripts/search.py` CLI to display results as a table.

Decisions:
- Kept `embed_text` as the BM25 corpus text so context headers (category + section title) boost keyword matching.
- Kept `vector_score` and `bm25_score` separate alongside `rrf_score` because RRF only measures rank order, not absolute relevance.

Checks:
- `PYTHONPATH=backend .venv\Scripts\python.exe backend\scripts\search.py --examples` (exit 0, 45s):
  - `FD rate for senior citizens?` (`filter=fixed_deposits`): 5/5 `sample_1.pdf`, #1 RRF `0.03128` (`Dups=1` — see problem #1 below).
  - `When is a failed UPI payment reversed?` (`filter=payments_upi`): #1 `sample_2_faq_q011` (`Dups=10`, high, vec `0.738`), #2 `sample_2_sec_02`.
  - `Annual fees and cashback?` (`filter=credit_cards`): HUGE improvement over vector-only! #1 `sample_3_sec_01_p2`, #2 `sample_3_sec_21_tbl_1_p1` (fee table!), #3 `sample_3_faq_q012` (`Dups=8`).
  - `Savings interest rate?` (`filter=none` — see problem #2 below): 5/5 `sample_4.pdf`, high (`vec=0.616-0.624`).
  - `Foreclosure charges?` (`filter=personal_loans`): #1 `sample_5_sec_06_p1`, #2 `sample_5_faq_q011` (`Dups=10`), #3 `sample_5_faq_q082` (`Dups=10`).
  - `Accepted KYC documents?` (`filter=kyc_compliance`): #1 `sample_6_faq_q026` (`Dups=10`, high, vec `0.651`), #2 `sample_6_sec_02`.

Problems found (real output caught these):
1. `dup_group` did NOT collapse `sample_1` (`query 51`) or `sample_4` (`inquiry 62`) FAQs because `DUP_MASK_PATTERNS` masked `case|incident case|node|clause|batch` but missed `query|inquiry`.
2. `infer_category("Savings interest rate?")` returned `None` because `CATEGORY_KEYWORDS` had `"savings account"` but not `"savings"`.
3. Chunks retrieved only by BM25 show `vector_score=0.000` and `confidence=none` even when relevant.

Next: Fix those 2 small patterns (if approved, re-chunk without re-embedding unchanged text hashes—or re-index with `--reset`), then build Phase 2, Step 3 (`eval_retrieval.py` comparing all 5 retrieval experiments with DeepEval/custom metrics and recommending a setup).

## 2026-12-27 - Phase 2, Step 3: Step 2 fixes + Retrieval Evaluation (eval_retrieval.py)
Done:
- Fixed all 3 Step 2 issues:
  - Added `product query|operational inquiry|operational case|security case|card operational case|query|inquiry` to `DUP_MASK_PATTERNS` in `backend/app/services/chunking.py`. Re-chunked (`unique_dup_groups` dropped `342 -> 162`, `repeated_dup_groups` rose `50 -> 70` covering `747` chunks) and synced `dup_group` metadata to ChromaDB for all 839 chunks.
  - Added `"savings"` to `CATEGORY_KEYWORDS["savings_accounts"]` in `backend/app/services/retriever.py`.
  - Updated `confidence_label()` to report BM25-only hits (`medium`/`low`) instead of `none`.
- Updated `docs/GENERATION.md` (confidence indicator, SSE streaming, full exception handling) and `docs/GENERATION_EVAL.md` (DeepEval framework + `evals_metrics.md`).
- Built `backend/app/evaluation/eval_retrieval.py` and `backend/tests/test_retrieval_metrics.py` (4 metric unit tests).
- Ran all 5 experiments on `golden_dataset.json` (37 eval + 5 OOS questions) -> saved `backend/data/reports/retrieval_eval.json` and `retrieval_eval.md`.

Decisions:
- Recommend **`4. Hybrid + filter`** as the production default on CPU: **Recall@5 = 0.9865, Precision@5 = 0.8656, MRR@5 = 0.8964 in 43.0 ms/query**, vs **`5. Hybrid + filter + reranker`** which adds only `+0.0104` Precision and `+0.0009` MRR at **1014.5 ms/query** (24× slower on CPU).

Checks:
- `pytest backend\tests\test_retrieval_metrics.py -v` (exit 0): `4 passed in 13.75s`.
- `eval_retrieval.py` (exit 0, 1m05s, tuned dev threshold `0.25`):
  - `1. Vector only`: Recall `0.9324`, Prec `0.8288`, MRR `0.8468`, OOS `0/5`, `84.8ms`, Fails `3`
  - `2. BM25 only`: Recall `0.9595`, Prec `0.8650`, MRR `0.8829`, OOS `5/5*`, `9.5ms`, Fails `2` (*BM25 hits have `vector_score=0.0`, auto-rejected by cosine threshold)
  - `3. Hybrid (RRF)`: Recall `0.9865`, Prec `0.8476`, MRR `0.8784`, OOS `0/5`, `63.4ms`, Fails `1`
  - `4. Hybrid + filter`: Recall `0.9865`, Prec `0.8656`, MRR `0.8964`, OOS `0/5`, `43.0ms`, Fails `1`
  - `5. Hybrid + filter + reranker`: Recall `0.9865`, Prec `0.8760`, MRR `0.8973`, OOS `2/5`, `1014.5ms`, Fails `1`
- Note: All targets exceeded (`Recall 0.9865 >= 0.90`, `MRR 0.8964 >= 0.80`, `Precision 0.8656 >= 0.70`).
- Only failure: `MP-01` (2-part cross-PDF question without query decomposition yet; fixed in Step 5).
- Note: All golden dataset answers have `verified_against_pdf: false`.

Problems:
- Cosine threshold tuned on `dev` was `0.25` (too low to reject all OOS questions in vector/hybrid modes; cross-encoder reranker caught 2/5 OOS). We will tighten the OOS relevance threshold using a dedicated `Guard 2` check in Step 4 and verify in Step 7 eval.

Next: Phase 2, Step 4 — Build Guardrails (`backend/app/guardrails/`) with tests covering both blocked attacks and normal `must_not_block` questions.

## 2026-12-27 - Phase 2, Step 4: Guardrails (input, retrieval, output) + EVAL_METRICS.md
Done:
- Created `docs/EVAL_METRICS.md` documenting every metric definition, formula, target, DeepEval mapping, actual Retrieval Eval results, pending Generation/RAG Triad sections, and the 5 mandatory video demo questions.
- Built `backend/app/guardrails/`:
  - `models.py` (`GuardResult`, structured logger)
  - `input_guard.py` (Guard 1: empty/>1000 char check, injection blocking, toxic request blocking, PII masking without touching amounts/codes)
  - `retrieval_guard.py` (Guard 2: empty/no-relevant check, `<source>` XML data wrapping with tag escaping)
  - `output_guard.py` (Guard 3: citations check, number grounding check, PII redaction, toxicity check, prompt leak check)
  - `__init__.py`
- Added `backend/tests/test_guardrails.py` (17 tests covering blocked attacks, PII masking, XML tag escaping, citations, ungrounded numbers, prompt leaks, toxicity, and all 3 `must_not_block` questions).

Decisions:
- Kept `golden_dataset.json` evidence keyed by `source` + `places` (`section:N`, `faq:QNNN`) rather than brittle `chunk_id`s, so re-chunking never breaks the eval dataset.
- Escaped XML-like control tags inside retrieved chunk text (`html.escape`) so indirect prompt injections inside PDFs cannot spoof `<source>` or close `<context>`.
- Required regex checks to allow normal customer uses of `"ignore"` (e.g., `"Can I ignore this SMS alert?"`).

Checks:
- `pytest backend\tests\test_guardrails.py -v` (exit 0): `17 passed in 0.08s`.

Problems:
- None.

Next: Phase 2, Step 5 — Build query rewriting (`backend/app/services/query_rewriter.py`) and SQLite conversation memory (`backend/app/services/memory.py`, per `docs/MEMORY.md`: UUID `conversation_id`, last 5 turns, PII-masked).

## 2026-12-27 - Phase 2, Step 5: Conversation Memory & Query Rewriting
Done:
- Built `backend/app/services/memory.py` (SQLite persistence at `backend/data/memory.sqlite`, UUID4 `conversation_id`, PII masking before storing, session isolation, last 5 turns).
- Built `backend/app/services/query_rewriter.py`:
  - Skips LLM call for single complete questions with no history (`passthrough`).
  - Rewrites follow-up questions using conversation history.
  - Decomposes multi-part / compare questions into up to 3 sub-queries (solves cross-PDF `MP-01`).
  - Accepts optional `llm_json_fn` with safe rule-based fallback if the LLM fails or returns bad JSON.
- Added `backend/tests/test_memory_and_rewriter.py` (5 tests).

Decisions:
- Used SQLite (`sqlite3`, Python stdlib) instead of an extra DB server so conversation memory persists across restarts with zero external dependencies.
- Added deterministic rule-based fallback alongside the optional LLM hook so rewriting/decomposition works reliably even without an API key or during LLM outages.

Checks:
- `pytest backend\tests\test_memory_and_rewriter.py -v` (exit 0): `5 passed in 14.13s`.

Problems:
- Initial `test_rewriter_decomposes_cross_pdf_multipart_question` failed because `"daily UPI limit on my savings account"` matched both `payments_upi` and `savings_accounts`, causing `infer_category()` to return `None`. Fixed `_split_multi_part()` to check the union of category keywords across parts; re-ran and all 5 passed.

Next: Phase 3, Step 6 — Add `table_json` metadata to ingestion & re-index, create `app/prompts/answer.txt`, `llm_service.py` (Gemini API, timeout, retries, streaming), `chat_schema.py`, `routes/chat.py`, and `main.py` (`POST /api/chat`, `POST /api/chat/stream`, `GET /health`, and admin `POST /api/admin/ingest`).

## 2026-12-27 - Phase 3, Step 6: table_json, Gemini LLM Service, and FastAPI API
Done:
- Installed and pinned `fastapi==0.168.5`, `google-genai==3.12.0`, `uvicorn==0.58.0`, `python-dotenv==1.2.5` in `backend/requirements.txt`.
- Updated `backend/app/config.py` to load `backend/.env` automatically via `python-dotenv`.
- Added `table_json` (`{"columns": [...], "rows": [...]}`) to `Chunk` (`schemas/document.py`), `chunking.py`, and `indexer.py`; re-chunked and synced `table_json` for all `112` table chunks in ChromaDB (`839` total).
- Created `backend/app/prompts/answer.txt` (grounded, injection-safe, exact numbers, conflict handling, JSON output).
- Built `backend/app/services/llm_service.py` (`google-genai`, temperature `0.0`, timeout, limited retries, JSON parser, `LLMServiceError` with HTTP status mapping, and SSE streaming generator).
- Built `backend/app/schemas/chat_schema.py`, `backend/app/routes/chat.py` (`POST /api/chat`, `POST /api/chat/stream` SSE, full pipeline with Guards 1–3, retry on ungrounded numbers, confidence/relevance scores, verified citations, raw `table_json` payloads), and `backend/app/main.py` (`GET /health`, `POST /api/admin/ingest`, CORS, global exception handlers).
- Added `backend/tests/test_api.py` (5 tests).

Decisions:
- Used FastAPI's built-in `StreamingResponse` for SSE streaming instead of adding an extra package.
- Mapped `LLMServiceError` cleanly to HTTP `503` (missing key), `504` (timeout), and `502` (upstream failure), with zero stack trace or key leaks.

Checks:
- `pytest backend\tests -v` (exit 0): **`43 passed in 11.95s`** (all Phase 1, Phase 2, and Phase 3 tests pass).

Problems:
- None.

Next: Phase 3, Step 7 — Build DeepEval + deterministic evaluation (`eval_generation.py`, `eval_rag_triad.py`), run with your real `GEMINI_API_KEY` (once pasted into `backend/.env`), test the 5 video demo questions, and populate `docs/EVAL_METRICS.md`.

## 2026-12-27 - Phase 3, Steps 7 & 8: Generation Eval, RAG Triad Eval & EVAL_METRICS.md
Done:
- Created judge prompts in `backend/app/prompts/judge/` (`correctness.txt`, `groundedness.txt`, `relevancy.txt`) and cached judge runner `backend/app/evaluation/judge.py` (temperature 0, JSON, disk cache at `data/reports/judge_cache.json`, failed calls reported as errors rather than 0/1).
- Built and ran `backend/app/evaluation/eval_generation.py` (gold chunks) -> `backend/data/reports/generation_eval.{json,md}`.
- Built and ran `backend/app/evaluation/eval_rag_triad.py` (full end-to-end pipeline + 5 mandatory video demo questions + safety checks) -> `backend/data/reports/rag_triad.{json,md}`.
- Fixed SQLite connection closing in `backend/app/services/memory.py` (`finally: conn.close()`).
- Updated `docs/EVAL_METRICS.md` with every verified score across Retrieval, Generation, RAG Triad, Safety Behaviour, and Video Demo questions.

Decisions:
- Paced `eval_rag_triad.py` at 4.5s between Gemini calls to stay within the `gemini-3.5-flash-lite` free-tier **15 RPM** limit.
- Kept custom cached Gemini JSON judge prompts (`app/prompts/judge/`) for deterministic cost-free reruns and transparent error reporting (failed judge calls excluded from means).

Checks:
- `eval_generation.py` (`gemini-3.5-flash-lite`, exit 0):
  - `det_correctness=0.6`, `citation_accuracy=0.8`, `judge_correctness=0.8`, `judge_groundedness=1.0`, `judge_relevancy=0.75` (`gen_errors=8`, `judge_errors=2` due to free-tier 15 RPM limit on the initial unpaced run; noted honestly in report).
- `eval_rag_triad.py` (`gemini-3.5-flash-lite`, exit 0, 1m40s):
  - RAG Triad: `context_relevance=0.6875`, **`groundedness=1.0`**, **`answer_relevance=1.0`**, **`video_status_accuracy=1.0` (5/5)**
  - Safety: `out_of_scope_not_found=4/5`, **`injection_blocked=6/6`**, **`must_not_block_wrongly_blocked=0`**, **`pii_leaked=0`**, **`toxic_blocked=2/2`**
  - Latency: `median=1017.0 ms`, `max=3899.9 ms`
  - All 5 video demo questions passed with accurate, grounded answers (minimum FD `₹1,000`, UPI failed debit `T+2 business days` + `₹100/day`, PL foreclosure `3%` / `1.5%`, Video KYC original physical PAN card + paper + pen + GPS, 30-year home loan `not_found`).

Problems:
- First run of `eval_generation.py` hit Gemini free-tier 15 RPM (`429 RESOURCE_EXHAUSTED`) after 4 questions; fixed `eval_generation.py` gold table chunk lookup and added 4.5s pacing to `eval_rag_triad.py`.
- First run of `eval_rag_triad.py` hit Windows `PermissionError` deleting temp SQLite DB because `sqlite3.connect` stayed open; fixed by adding `finally: conn.close()` in `memory.py`.

Next: Phase 5 (React UI) when user approves, plus optional manual verification of `golden_review.md` (`verified_against_pdf: true`) and re-running `eval_generation.py` with 4.5s pacing for all 13 dev questions.

## 2026-12-27 - Official DeepEval Run
Done:
- Installed and pinned `deepeval==4.3.7` in `backend/requirements.txt`.
- Created `backend/app/evaluation/eval_deepeval.py` wrapping `GeminiLLMService` as a `DeepEvalBaseLLM` (paced at 4.2s for the 15 RPM free-tier limit).
- Ran official DeepEval metrics on the 4 answered video demo questions -> saved `backend/data/reports/deepeval_results.{json,md}` and updated `docs/EVAL_METRICS.md`.

Checks:
- `eval_deepeval.py` (exit 0, 4m23s, `metric_errors=0`):
  - `contextual_recall`: **`1.0` (100.0%)**
  - `contextual_precision`: **`0.7917` (79.2%)**
  - `faithfulness`: **`1.0` (100.0%)**
  - `answer_relevancy`: **`1.0` (100.0%)**
- Per-case: FD (`1.0, 0.25, 1.0, 1.0`), UPI (`1.0, 1.0, 1.0, 1.0`), Personal Loan (`1.0, 1.0, 1.0, 1.0`), Video KYC (`1.0, 0.9167, 1.0, 1.0`).

Problems:
- Pip noted a minor version mismatch between `huggingface-hub 2.8.0` (`click>=8.4.2`) and `deepeval 4.3.7` (`click<8.4.0` -> `click 8.3.3`). Did not affect runtime or imports.

Next: Phase 5 (React UI) when ready.

## 2026-12-27 - Phase 5: React Customer Support UI
Done:
- Updated CORS configuration in `backend/app/config.py` (`CORS_ORIGINS` env var, defaulting to local Vite/React origins `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000`) and `backend/app/main.py`.
- Built React + Vite frontend in `frontend/` with a clean soft **powder beige & black** theme (`#F3EDE3` / `#FBF8F3` / `#141414`):
  - `src/services/api.js` (`checkHealth`, `sendChatMessage` using Fetch API)
  - `src/components/Header.jsx` (branding, Online/Offline status dot, New chat reset)
  - `src/components/SuggestedQuestions.jsx` (4 category cards: Fixed Deposits, Credit Cards, Personal Loans, KYC & Security + sample prompt chips)
  - `src/components/ChatWindow.jsx` (scrollable auto-scrolling conversation view)
  - `src/components/ChatMessage.jsx` (user/assistant distinction, confidence badge, `not_found`/`blocked` styling, rendered `<table>` from `table_json`)
  - `src/components/SourceReferences.jsx` (clickable source cards expanding section, page, policy codes, match %)
  - `src/components/LoadingIndicator.jsx`, `ErrorMessage.jsx`, `ChatInput.jsx`
  - `src/App.jsx`, `src/main.jsx`, `src/index.css`, `vite.config.js`, `.env.example`

Decisions:
- Used plain CSS design tokens in `src/index.css` instead of adding Tailwind/component libraries, keeping the frontend fast, dependency-light (only `react`, `react-dom`, `vite`), and easy to explain in an interview.
- Configured Vite dev proxy (`/api` and `/health` -> `http://127.0.0.1:8000`) alongside `CORS_ORIGINS` on FastAPI so local development and production deployment both work cleanly.

Checks:
- `npm install && npm run build` in `frontend/` (exit 0, 34s): `added 65 packages, found 0 vulnerabilities`, **`dist/assets/index-*.js 230.96 kB`, built in 1.29s**.

Problems:
- None.

Next: Phase 6 — Final `README.md`, deployment setup, and 5-minute demo video.

## 2026-12-27 - Phase 6: README, Render + Vercel Deployment & Gemini Embeddings Migration
Done:
- Wrote complete 24-section `README.md`.
- Created deployment configs: `backend/requirements-prod.txt` (lean, no PyTorch/`sentence-transformers`), `render.yaml`, and `frontend/vercel.json`.
- Lazy-loaded heavy imports in `main.py`, `indexer.py`, and `retriever.py` for instant startup.
- Diagnosed Render Free Tier **512 MB RAM OOM (`502 Bad Gateway` masquerading as CORS error)** when loading PyTorch/`all-MiniLM-L6-v2` on first `/api/chat`.
- Migrated default embeddings to **Gemini Embedding API (`gemini-embedding-001`, 768-d, L2-normalized)** in `config.py` and `embeddings.py` (with automatic `429 retryDelay` backoff), added tokenizer fallback in `chunking.py`, and rebuilt local ChromaDB (839 chunks, `codes_missing=0`, `warnings=[]`).
- Caught & fixed duplicate-FAQ starvation bug: widened pre-collapse candidate pool to `pool_k = max(k_cand * 3, 60)` and bumped `TOP_K` to `7` so `sample_1_sec_01` (`₹1,000` minimum FD) is always retrieved.
- Calibrated `confidence_label()` for Gemini cosine scale (`high >= 0.70`, `medium >= 0.58`, `low >= 0.48`), computed `top_confidence`/`top_score` from best vector hit across all returned hits in `chat.py`, and updated `SourceReferences.jsx` to show `Keyword match` instead of `Match: 0%` for BM25-only hits.
- Polished table display: merged split `table_json` parts (`tbl_1_p1` + `tbl_1_p2`) in order inside `chat.py`, and updated `answer.txt` so Gemini summarizes concisely instead of dumping raw `Column: value | ...` rows into prose.
- Re-ran official DeepEval (`eval_deepeval.py`) on the new Gemini-embedded 839-chunk index (`0` errors).
- Updated `docs/ARCHITECTURE.md`, `docs/EVAL_METRICS.md`, and `README.md` with live URLs and final verified scores.

Decisions:
- Switched from local PyTorch `all-MiniLM-L6-v2` to `gemini-embedding-001` (768-d) to stay 100% free on Render's 512 MB RAM tier (dropped image from ~3.6 GiB to lean Python packages, zero OOM crashes). Kept `EMBEDDING_PROVIDER=local` option in `embeddings.py` for offline use.

Checks:
- Gemini embedding sanity check: `dim=768 norm=1.0 torch_loaded=False st_loaded=False`.
- Measured Gemini cosine separation for `"What is the minimum fixed deposit amount?"`: `FD sec_01 (₹1,000) = 0.7121`, `FD faq_q009 = 0.7724`, `PL foreclosure = 0.4900`, `Home loan = 0.4679`.
- Local `ingest.py --reset` with Gemini embeddings: `JSONL=839, ChromaDB=839, actions={'indexed': 6}, codes_missing=0, warnings=[]`.
- Official DeepEval (`gemini-embedding-001` + `gemini-3.5-flash-lite`, 4 video cases, `metric_errors=0`):
  - `contextual_recall`: **`1.0000` (100.0%)**
  - `contextual_precision`: **`0.7583` (75.8%)**
  - `faithfulness`: **`1.0000` (100.0%)**
  - `answer_relevancy`: **`0.9167` (91.7%)**
- Live URLs verified: `https://customer-support-assistant-rag.onrender.com/health` (`status: ok`, `indexed_chunks: 839`, `llm_configured: true`) and `https://customer-support-assistant-rag.vercel.app`.

Problems & fixes:
- Render 512 MB OOM on PyTorch -> fixed by switching to Gemini Embedding API and removing `sentence-transformers` from `requirements-prod.txt`.
- Gemini free-tier 100 texts/min embedding quota (`429`) -> fixed by parsing `retryDelay` in `embeddings.py`.
- Duplicate FAQs starving `sample_1_sec_01` out of top 5 -> fixed with `pool_k=60` and `TOP_K=7`.
- `Match: 0%` on BM25-only hits and double out-of-order table rendering -> fixed in `chat.py`, `answer.txt`, and `SourceReferences.jsx`.

Next: Push final changes to GitHub (`git push`) so Render & Vercel auto-redeploy, run final incognito smoke test across all 6 categories, and record the <=5 minute demo video.