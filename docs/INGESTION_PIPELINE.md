# Ingestion and Chunking Pipeline

```
data/raw/*.pdf
  -> 1. parse      -> data/parsed/sample_N.json
  -> 2. preprocess -> data/processed/sample_N.json
  -> 3. chunk      -> data/chunks/chunks.jsonl
  -> 4. embed
  -> 5. index      -> vector_store/
  -> 6. validate   -> data/reports/ingestion_report.json
```

## 1. Parse (document_loader.py)
Use PyMuPDF, page by page.
- Detect tables with `page.find_tables()`. Save header and rows.
- Extract text blocks. Skip blocks inside a table area, so table text is not stored twice.
- Keep blocks and tables in reading order (top to bottom).
- Save for each block: page number, type (text/table), bbox, content.

Validation before step 2: render pages that contain important tables to PNG
(`page.get_pixmap()`) in `data/reports/pages/`, and compare them with the extracted rows:
column alignment, headers, merged cells and tables that cross pages.
`find_tables()` can miss tables without borders. The user confirms this check.

## 2. Preprocess (preprocessing.py)
Cleaning:
- Unicode NFKC, collapse repeated spaces and blank lines.
- `■` may be a broken rupee sign. First check the original PDF page. If it is one, replace
  `■` before a digit with `₹` and leave the amount unchanged. Report any other `■`.
- Remove markdown leftovers such as `**`.
- Remove repeated page headers, footers and page numbers.
- Remove the table of contents.
- Join wrapped lines. Keep bullets and headings on their own lines.
- Do not lowercase. Do not remove punctuation. Do not change any number.
- Do not strip a number at the end of a section title ("Standards 4") unless
  it is confirmed to be a page number.

Structure:
- Header block: title, document code, effective date.
- Section heading: `^Section (\d+):\s*(.+)`
- FAQ start: `^Q(\d{3}):`
- A section or FAQ may cross pages. Store `page` and `page_end`.
- For each FAQ store: faq_id, question, answer, policy_reference, extra lines.

## 3. Chunk (chunking.py)
**Important:** all-MiniLM-L6-v2 reads only 256 tokens. Longer text is silently
cut off. Count tokens with the model's tokenizer, not characters.

Limit: `embed_text` at most 230 tokens. Overlap about 30 tokens, only when
one block must be split.

| Content | Rule |
|---|---|
| Section | One chunk if it fits. Else split by subsection, then bullet, then sentence (LangChain `RecursiveCharacterTextSplitter` with token length function). |
| Table | Separate chunk. Write each row as `Column: value`. If too big, split by rows. Never split a row. |
| FAQ | One Q&A = one chunk. Never combine different FAQs. |

Never cross a section boundary.

Each chunk has two texts:
- `embed_text`: used for the vector. Starts with a context line:
  `Payments, UPI & Refunds > Section 2: Failed Transactions and Auto-Reversal`
  For FAQs: context line + question + answer only.
- `text`: full content given to the LLM and shown as the source.

### Repeated clauses and FAQs: keep all of them
Similar wording can carry different policy codes or applicability conditions.
- Never delete or merge chunks at ingestion. Every clause and FAQ is indexed.
- Store `dup_group`: a key made from the text with only IDs masked (FAQ id, case number,
  clause, batch, node, protocol and error codes). Amounts, rates, days, limits and
  conditions are never masked.
- Phase 2: retrieval may show one result per `dup_group`, but must keep every member's
  policy code and section, so no code is lost.
- Report the number of groups and their sizes.

### Metadata
```json
{
  "chunk_id": "sample_2_faq_q001",
  "source": "sample_2.pdf",
  "doc_title": "FinBase Payments, UPI & Refund Settlement SOP",
  "doc_code": "FB-SOP-PAY-2026-V4",
  "effective_date": "2026-10-01",
  "category": "payments_upi",
  "chunk_type": "faq",
  "section_number": 23,
  "section": "Payments & UPI FAQ Directory",
  "page": 21,
  "page_end": 21,
  "faq_id": "Q001",
  "policy_reference": "PAY-SOP-001",
  "policy_codes": "PAY-SOP-001",
  "dup_group": "a1b2c3",
  "token_count": 96
}
```
Page numbers above are examples. Count pages from 1.
ChromaDB: no null values; join lists with `|`.

## 4. Embed (embeddings.py)
`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions,
`normalize_embeddings=True`, batched. Load the model once.

## 5. Index (indexer.py)
- Persistent ChromaDB, one collection `finbase_kb`, cosine distance.
- Pass our own vectors (from `embed_text`); store `text` as the document.
- Stable chunk IDs and `upsert`. `--reset` deletes and rebuilds.
- **Avoid duplicate indexing (incremental strategy):**
  - Compute a SHA-256 `file_hash` for each source PDF and store it in `vector_store/index_manifest.json` (with `doc_code`, `effective_date`, `chunk_count`, `indexed_at`) and in each chunk's metadata.
  - On re-run:
    - **Unchanged** (`file_hash` and `chunk_count` match manifest and ChromaDB): **skip** (no re-embedding, no re-inserting).
    - **Changed** (`file_hash` differs): **delete** old chunks for that `source`, then embed and upsert the new chunks.
    - **Removed** (in manifest, missing from `data/raw/`): **delete** stale chunks and remove from manifest.
  - Never blindly re-insert all 6 PDFs on startup.

## Must preserve, per document
| File | Check that these survive extraction and chunking |
|---|---|
| sample_1 | FD tenure, regular and senior rates, compounding frequency, premature withdrawal conditions |
| sample_2 | UPI limits, reversal timelines, compensation rules, payment error codes |
| sample_3 | Card variants, joining and annual fees, cashback rates, reward exclusions, eligibility |
| sample_4 | Savings interest slabs, transfer limits, ATM charges, banking conditions |
| sample_5 | Loan eligibility, CIBIL slabs, APR, processing fees, repayment rules, foreclosure charges |
| sample_6 | KYC tiers, accepted documents, Video KYC, fraud reporting timelines, security policies |

A value must stay with its label and condition (for example, a rate with its tenure and
customer type). For each row, add test questions with expected values to
`app/evaluation/test_questions.json`, verified against the PDF.

## 6. Validate
The report lists per document: pages, sections, tables, FAQs, chunks,
duplicate groups, max tokens, warnings.

Done when:
- [ ] All 6 PDFs processed
- [ ] Section and FAQ counts match the PDFs (expected about 23 and 100; check, do not assume)
- [ ] No `embed_text` above 230 tokens
- [ ] No unexplained `■`
- [ ] Important tables checked against the PDF pages
- [ ] Every per-document item above is found in the chunks
- [ ] All policy codes in the parsed text are still in the chunks
- [ ] No empty chunks, no repeated IDs
- [ ] Running twice gives the same chunk count
- [ ] The 6 example questions return the correct PDF in the top 5
- [ ] Tests pass