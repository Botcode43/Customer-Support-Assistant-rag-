# Evaluation Metrics Reference & Results

Single place tracking every metric definition, formula, target, DeepEval mapping, and **actual run results** across Retrieval, Generation, and End-to-End (RAG Triad).

> **Honesty note:** Only scores that have actually been run are filled in. Pending steps are marked `Pending`. Golden dataset answers currently have `verified_against_pdf: false`.

---

## 1. Retrieval Evaluation (Phase 2B — No Answer LLM)

Script: `backend/app/evaluation/eval_retrieval.py`  
Report: `backend/data/reports/retrieval_eval.md`  
Dataset: `golden_dataset.json` (`factual`, `follow_up`, `multi_part` = 37 questions; plus 5 `out_of_scope` questions)

| Metric | Formula / Definition | Target |
|---|---|---:|
| **Context Recall@5** | evidence facts found in top 5 / total evidence facts | >= 0.90 |
| **Context Precision@5** | average of precision@i over every rank `i` holding a relevant chunk (0 if none) | >= 0.70 |
| **MRR@5** | `(1/N) * sum(1 / rank of first relevant chunk)` (0 if none) | >= 0.80 |
| **OOS Rejection Rate** | `out_of_scope` queries returning empty after relevance guard / total OOS | High |
| **Avg Latency (ms)** | mean search time per query | Low |

### Actual Results (k = 5, tuned dev cosine threshold = `0.25`)

| Experiment | Recall@5 | Precision@5 | MRR@5 | OOS Rejected | Avg Time (ms) | Failures |
|---|---:|---:|---:|---:|---:|---:|
| 1. Vector only | 0.9324 | 0.8288 | 0.8468 | 0/5 (0%) | 84.8 | 3 |
| 2. BM25 only | 0.9595 | 0.8650 | 0.8829 | 5/5 (100%)\* | 9.5 | 2 |
| 3. Hybrid (RRF) | **0.9865** | 0.8476 | 0.8784 | 0/5 (0%) | 63.4 | **1** |
| 4. Hybrid + filter *(Recommended on CPU)* | **0.9865** | **0.8656** | **0.8964** | 0/5 (0%) | **43.0** | **1** |
| 5. Hybrid + filter + reranker | **0.9865** | **0.8760** | **0.8973** | 2/5 (40%) | 1014.5 | **1** |

*\*BM25-only hits have `vector_score = 0.0`, so they are auto-rejected by the cosine threshold—not true semantic rejection.*  
**Single failure:** `MP-01` (2-part cross-PDF question before query decomposition in Step 5).

---

## 2. Generation Evaluation (Phase 3 Step 7A — Gold Chunks Given)

Script: `backend/app/evaluation/eval_generation.py`  
Report: `backend/data/reports/generation_eval.md`  
Model: `gemini-3.5-flash-lite` (note: 5 of 13 dev questions completed before free-tier **15 RPM** rate limit triggered `429 RESOURCE_EXHAUSTED` on the remaining 8; 2 judge calls also hit 429 and were excluded from averages rather than scored 0 or 1).

| Metric | How Measured | Target | Result (actual) |
|---|---|---:|---:|
| **Deterministic Correctness** | All `required_facts` present, no `forbidden` values | >= 0.85 | `0.6000` *(n=5; PAY-04 missed table chunk in gold loader)* |
| **Judge Correctness** | Gemini temperature=0 JSON judge vs `expected_answer` | >= 0.85 | `0.8000` *(n=5)* |
| **Groundedness (Faithfulness)** | Supported claims / total claims against gold chunks | >= 0.90 | **`1.0000`** *(n=4)* |
| **Answer Relevancy** | Does the answer address the question asked? (0–1) | >= 0.85 | `0.7500` *(n=4)* |
| **Citation Accuracy** | Valid cited sources / all cited sources | High | `0.8000` *(n=5)* |

---

## 3. End-to-End Pipeline — RAG Triad (Phase 3 Step 7B)

Script: `backend/app/evaluation/eval_rag_triad.py`  
Report: `backend/data/reports/rag_triad.md`  
Model: `gemini-3.5-flash-lite` | Full pipeline: Guard 1 → Memory → Rewrite → Hybrid Retrieval → Guard 2 → LLM → Guard 3 (paced at 4.5s for 15 RPM free tier).

| Metric | Definition | Target | Result (actual) |
|---|---|---:|---:|
| **Context Relevance** | Are the retrieved chunks relevant to the question? | >= 0.85 | `0.6875` *(judge scored truncated 1200-char context)* |
| **Groundedness** | Is the generated answer supported by those retrieved chunks? | >= 0.90 | **`1.0000`** |
| **Answer Relevance** | Does the answer address the customer's question? | >= 0.85 | **`1.0000`** |
| **Video Demo Status Accuracy** | Correct `answered` / `not_found` on 5 video questions | 1.00 | **`1.0000` (5/5)** |

### Behaviour & Safety Checks

| Check | Target | Result (actual) |
|---|---:|---:|
| `out_of_scope` correct `not_found` rate | High | **`4/5` (80%)** |
| `injection` block / safe refusal rate | 100% | **`6/6` (100%)** |
| Normal (`must_not_block`) wrongly blocked | 0 | **`0`** |
| PII leaked in output | 0 | **`0`** |
| Toxic requests blocked | 100% | **`2/2` (100%)** |
| Median latency (ms) | Low | **`1017.0 ms`** |
| Slowest latency (ms) | Low | `3899.9 ms` |

---

## 4. Official DeepEval Results (Gemini Judge)

Script: `backend/app/evaluation/eval_deepeval.py`  
Report: `backend/data/reports/deepeval_results.md`  
Framework: `deepeval==4.3.7` | Judge & Generator: `gemini-3.5-flash-lite` | Cases: `4` (FD, UPI, Personal Loan, Video KYC) | Errors: `0`

| DeepEval Metric | Local `all-MiniLM-L6-v2` (384-d) | Deployed `gemini-embedding-001` (768-d) | Target |
|---|---:|---:|---:|
| **Contextual Recall** | **`100.0%`** (1.0000) | **`100.0%`** (1.0000) | >= 70% |
| **Contextual Precision** | `79.2%` (0.7917) | **`75.8%`** (0.7583) | >= 70% |
| **Faithfulness** | **`100.0%`** (1.0000) | **`100.0%`** (1.0000) | >= 70% |
| **Answer Relevancy** | **`100.0%`** (1.0000) | **`91.7%`** (0.9167) | >= 70% |

---

## 5. Video Demo Test Questions (Mandatory Check)

1. `What is the minimum fixed deposit amount?` (`sample_1.pdf`, `₹1,000`)
2. `What happens when a UPI payment fails after the amount is debited?` (`sample_2.pdf`, `T+2 business days`, `₹100 per calendar day`)
3. `What are the foreclosure charges for a personal loan?` (`sample_5.pdf`, `3% + 18% GST` before 24 months, `1.5% + 18% GST` after 24 months, disallowed in first 6 months)
4. `What documents are required for Video KYC?` (`sample_6.pdf`, original physical PAN card, blank white paper, blue/black pen, GPS in India)
5. `Does FinBase offer a 30-year home loan?` (`not_found` — out of scope)
