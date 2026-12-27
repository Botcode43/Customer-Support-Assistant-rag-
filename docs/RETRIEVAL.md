# Phase 2A: Retrieval

```
query (+ history)
 -> [Guard 1: input]                     (GUARDRAILS.md)
 -> rewrite / decompose                  (only if needed)
 -> hybrid search + metadata filter
 -> [Guard 2: relevance]
 -> top chunks
```

## Query rewriting (services/query_rewriter.py)
- Skip it for a single, complete question with no history (saves cost and time).
- Follow-up: turn into a standalone question using history (MEMORY.md).
- Multi-part question: split into at most 3 sub-queries.
- Return JSON: `{"queries": [], "category": null}`.
- The rewrite must not add numbers, products or facts the user did not give.
- If the LLM call fails or returns bad JSON, use the original question.

## Hybrid search (services/retriever.py)
1. Vector: ChromaDB, cosine, top 20.
2. Keyword: BM25 (`rank_bm25`) over `chunks.jsonl`, top 20. The tokenizer must keep
   codes and amounts together: `PAY-ERR-402`, `U30`, `T+2`, `3.49%`.
3. Merge with Reciprocal Rank Fusion: score = sum of 1 / (60 + rank).
4. Group by `dup_group`: show one, keep every member's policy code and section.
5. Return top 5 (`TOP_K`).
6. Optional experiment: rerank the top 20 with `cross-encoder/ms-marco-MiniLM-L-6-v2`.

For sub-queries, search each one and make sure each gets at least 2 chunks in the result.

## Metadata filtering
- Filter by `category` only when the subject is clear. Apply it to both searches.
- If unclear, or the filtered result fails the relevance check, search everything.

## Relevance check (Safeguard 1)
- RRF scores only show order, not relevance. Do not use them as a threshold.
- Use the best cosine similarity, or the reranker score if enabled.
- Choose the threshold from the `dev` questions of the golden set, not by guessing.
- An exact code match (error code, policy code, FAQ id) also passes.
- If nothing passes: do not call the answer LLM. Return the "not available" message.

## Result format
`chunk_id, text, metadata, vector_score, bm25_score, rrf_score, rerank_score`

Build `scripts/search.py "question"` to print the results as a table.
