"""Phase 2A: Hybrid retriever (Vector + BM25 + RRF + dup_group collapse + category filter)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from rank_bm25 import BM25Okapi

from app import config
from app.services.indexer import get_collection

SearchMode = Literal["vector", "bm25", "hybrid"]

# Keeps policy/error codes (PAY-ERR-402, U30, Q001), T+2, amounts (₹1,00,000), and percentages (3.49%) intact.
TOKEN_PATTERN = re.compile(
    r"[A-Za-z]{2,}(?:-[A-Za-z0-9]+)+|"  # hyphenated policy/error codes
    r"T\+\d+|"                          # settlement timelines like T+2
    r"₹[\d,]+(?:\.\d+)?|"               # rupee amounts
    r"\d+(?:\.\d+)?%|"                  # percentages
    r"[A-Za-z]+\d+[A-Za-z0-9]*|"        # short codes like U30, Q001, 15G, 15H
    r"\d+(?:,\d+)*(?:\.\d+)?|"          # plain/comma numbers
    r"[A-Za-z]+",                       # normal words
    re.IGNORECASE,
)

EXACT_CODE_PATTERN = re.compile(
    r"\b([A-Z]{2,}(?:-[A-Z0-9]+)+|U\d{2}|Q\d{3})\b"
)

# Clear single-topic hints for optional category metadata filtering.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "fixed_deposits": ("fixed deposit", "fd ", "fd?", "senior citizen", "tds", "form 15g", "form 15h", "premature", "mutual fund", "sip"),
    "payments_upi": ("upi", "auto-reversal", "reversal", "pay-err", "u30", "u16", "chargeback", "merchant dispute", "failed transaction", "failed payment"),
    "credit_cards": ("credit card", "neo card", "luxe card", "metal card", "cashback", "lounge", "forex markup", "grace period", "mad"),
    "savings_accounts": ("savings", "savings account", "minimum balance", "mab", "atm withdrawal", "imps", "neft", "rtgs", "zero-balance"),
    "personal_loans": ("personal loan", "foreclosure", "cibil", "apr", "processing fee", "part-prepay", "emi", "pl-core", "pl-micro"),
    "kyc_compliance": ("kyc", "video kyc", "ovd", "aadhaar", "dormant", "inactive account", "zero liability", "fraud"),
}


class RetrievalError(Exception):
    """Raised when retrieval cannot proceed due to missing data, bad input, or DB errors."""


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize text while keeping codes, timelines, currency amounts, and rates intact."""
    return [m.group(0).lower() for m in TOKEN_PATTERN.finditer(text)]


def infer_category(query: str) -> str | None:
    """Return a single clear category if the query unmistakably matches one topic, else None."""
    q = f" {query.lower().strip()} "
    matched: list[str] = []
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in q for kw in keywords):
            matched.append(category)
    return matched[0] if len(matched) == 1 else None


def extract_exact_codes(query: str) -> list[str]:
    """Extract uppercase error codes, policy codes, or FAQ IDs from the user query."""
    return [m.group(1) for m in EXACT_CODE_PATTERN.finditer(query.upper())]


def confidence_label(
    vector_score: float,
    bm25_score: float = 0.0,
    rerank_score: float | None = None,
    code_match: bool = False,
) -> str:
    """Map retrieval score to a simple UI confidence indicator: high, medium, low, or none."""
    if code_match:
        return "high"
    if rerank_score is not None:
        if rerank_score >= 2.0:
            return "high"
        if rerank_score >= 0.0:
            return "medium"
        if rerank_score >= -2.0:
            return "low"
        return "none"
    if config.EMBEDDING_PROVIDER == "gemini":
        # gemini-embedding-001 cosine similarities sit higher (~0.47 unrelated, ~0.70+ relevant).
        if vector_score >= 0.70:
            return "high"
        if vector_score >= 0.58:
            return "medium"
        if vector_score >= 0.48:
            return "low"
    else:
        if vector_score >= 0.60:
            return "high"
        if vector_score >= 0.45:
            return "medium"
        if vector_score >= 0.35:
            return "low"
    if vector_score == 0.0 and bm25_score >= 8.0:
        return "medium"
    if vector_score == 0.0 and bm25_score > 0.0:
        return "low"
    return "none"


class HybridRetriever:
    """Hybrid retriever combining ChromaDB vector search, BM25 keyword search, and RRF."""

    def __init__(
        self,
        chunks_file: Path | None = None,
        use_reranker: bool = False,
    ) -> None:
        self.chunks_file = chunks_file or config.CHUNKS_FILE
        self.use_reranker = use_reranker
        self._chunks: list[dict] = []
        self._chunk_by_id: dict[str, dict] = {}
        self._tokenized_corpus: list[list[str]] = []
        self._bm25: BM25Okapi | None = None
        self._reranker = None
        self._load_bm25_index()

    def _load_bm25_index(self) -> None:
        if not self.chunks_file.exists():
            raise RetrievalError(
                f"Chunks file not found: {self.chunks_file}. Run ingestion first."
            )
        try:
            self._chunks = [
                json.loads(line)
                for line in self.chunks_file.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except Exception as exc:
            raise RetrievalError(f"Failed to load chunks from {self.chunks_file}: {exc}") from exc

        if not self._chunks:
            raise RetrievalError(f"Chunks file is empty: {self.chunks_file}")

        self._chunk_by_id = {c["chunk_id"]: c for c in self._chunks}
        # Index embed_text so context headers (category + section title) participate in BM25.
        self._tokenized_corpus = [
            tokenize_for_bm25(c.get("embed_text", c.get("text", "")))
            for c in self._chunks
        ]
        self._bm25 = BM25Okapi(self._tokenized_corpus)

    def _get_reranker(self):
        if self._reranker is None:
            from sentence_transformers import CrossEncoder

            self._reranker = CrossEncoder(config.RERANK_MODEL)
        return self._reranker

    def _vector_search(self, query: str, k: int, category: str | None) -> list[dict]:
        try:
            from app.services.embeddings import embed_query

            collection = get_collection()
            vec = embed_query(query)
            kwargs: dict = {
                "query_embeddings": [vec],
                "n_results": k,
                "include": ["documents", "metadatas", "distances"],
            }
            if category:
                kwargs["where"] = {"category": category}
            res = collection.query(**kwargs)
        except Exception as exc:
            raise RetrievalError(f"Vector database search failed: {exc}") from exc

        hits: list[dict] = []
        ids = res["ids"][0] if res.get("ids") else []
        for idx, cid in enumerate(ids):
            dist = float(res["distances"][0][idx])
            sim = round(1.0 - dist, 4)
            hits.append(
                {
                    "chunk_id": cid,
                    "text": res["documents"][0][idx],
                    "metadata": res["metadatas"][0][idx],
                    "vector_score": sim,
                    "bm25_score": 0.0,
                    "rrf_score": 0.0,
                    "rerank_score": None,
                }
            )
        return hits

    def _bm25_search(self, query: str, k: int, category: str | None) -> list[dict]:
        if self._bm25 is None:
            raise RetrievalError("BM25 index is not initialized.")
        q_tokens = tokenize_for_bm25(query)
        if not q_tokens:
            return []

        scores = self._bm25.get_scores(q_tokens)
        ranked: list[tuple[float, dict]] = []
        for chunk, score in zip(self._chunks, scores):
            if category and chunk.get("category") != category:
                continue
            if score > 0:
                ranked.append((float(score), chunk))
        ranked.sort(key=lambda x: x[0], reverse=True)

        hits: list[dict] = []
        for score, chunk in ranked[:k]:
            meta = {kk: vv for kk, vv in chunk.items() if kk not in ("text", "embed_text")}
            hits.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "text": chunk["text"],
                    "metadata": meta,
                    "vector_score": 0.0,
                    "bm25_score": round(score, 4),
                    "rrf_score": 0.0,
                    "rerank_score": None,
                }
            )
        return hits

    def _collapse_by_dup_group(self, hits: list[dict]) -> list[dict]:
        """Keep one representative chunk per dup_group while preserving all member policy codes."""
        grouped: dict[str, dict] = {}
        order: list[str] = []

        for h in hits:
            meta = h["metadata"]
            dg = meta.get("dup_group") or h["chunk_id"]
            if dg not in grouped:
                entry = dict(h)
                entry["metadata"] = dict(meta)
                entry["_codes"] = set(
                    c for c in meta.get("policy_codes", "").split("|") if c
                )
                entry["_sections"] = {str(meta.get("section_number", ""))}
                entry["_members"] = [h["chunk_id"]]
                grouped[dg] = entry
                order.append(dg)
            else:
                g = grouped[dg]
                g["vector_score"] = max(g["vector_score"], h["vector_score"])
                g["bm25_score"] = max(g["bm25_score"], h["bm25_score"])
                g["rrf_score"] = max(g["rrf_score"], h["rrf_score"])
                if h["rerank_score"] is not None:
                    prev = g["rerank_score"]
                    g["rerank_score"] = h["rerank_score"] if prev is None else max(prev, h["rerank_score"])
                g["_codes"].update(
                    c for c in meta.get("policy_codes", "").split("|") if c
                )
                g["_sections"].add(str(meta.get("section_number", "")))
                g["_members"].append(h["chunk_id"])

        collapsed: list[dict] = []
        for dg in order:
            g = grouped[dg]
            codes = sorted(g.pop("_codes"))
            sections = sorted(g.pop("_sections"))
            members = g.pop("_members")
            g["metadata"]["policy_codes"] = "|".join(codes)
            g["metadata"]["dup_count"] = len(members)
            g["metadata"]["dup_members"] = "|".join(members[:10])
            g["metadata"]["dup_sections"] = "|".join(sections)
            collapsed.append(g)
        return collapsed

    def _rerank(self, query: str, hits: list[dict]) -> list[dict]:
        if not hits:
            return hits
        reranker = self._get_reranker()
        pairs = [(query, h["text"]) for h in hits]
        scores = reranker.predict(pairs)
        for h, sc in zip(hits, scores):
            h["rerank_score"] = round(float(sc), 4)
        hits.sort(key=lambda x: x["rerank_score"], reverse=True)
        return hits

    def search(
        self,
        query: str,
        top_k: int | None = None,
        candidate_k: int | None = None,
        mode: SearchMode = "hybrid",
        use_category_filter: bool = True,
        category_override: str | None = None,
        use_reranker: bool | None = None,
        relevance_threshold: float | None = None,
        enforce_relevance: bool = False,
    ) -> list[dict]:
        """Run retrieval and return top_k deduplicated results with scores and confidence."""
        clean_query = (query or "").strip()
        if not clean_query:
            raise RetrievalError("Query cannot be empty.")

        k_final = top_k or config.TOP_K
        k_cand = candidate_k or config.CANDIDATE_K
        threshold = config.RELEVANCE_THRESHOLD if relevance_threshold is None else relevance_threshold
        do_rerank = self.use_reranker if use_reranker is None else use_reranker
        category = category_override if category_override is not None else (
            infer_category(clean_query) if use_category_filter else None
        )

        results = self._run_search_once(clean_query, k_cand, mode, category)
        exact_codes = extract_exact_codes(clean_query)

        # Fallback: if filtered search yields nothing passing relevance, retry unfiltered.
        if category and enforce_relevance:
            if not self._passes_relevance(results, exact_codes, threshold, use_rerank=False):
                results = self._run_search_once(clean_query, k_cand, mode, category=None)

        collapsed = self._collapse_by_dup_group(results)

        if do_rerank:
            collapsed = self._rerank(clean_query, collapsed[:k_cand])

        # Annotate exact code match & confidence indicator.
        for h in collapsed:
            haystack = f"{h['text']} {h['metadata'].get('policy_codes', '')} {h['metadata'].get('faq_id', '')}".upper()
            code_hit = any(code in haystack for code in exact_codes)
            h["exact_code_match"] = code_hit
            h["confidence"] = confidence_label(
                h["vector_score"],
                bm25_score=h["bm25_score"],
                rerank_score=h["rerank_score"],
                code_match=code_hit,
            )

        if enforce_relevance and not self._passes_relevance(
            collapsed, exact_codes, threshold, use_rerank=do_rerank
        ):
            return []

        return collapsed[:k_final]

    def _run_search_once(
        self,
        query: str,
        k_cand: int,
        mode: SearchMode,
        category: str | None,
    ) -> list[dict]:
        # Pull a wider candidate pool before dup_group collapsing so repeated FAQs
        # cannot starve unique section chunks out of the top results.
        pool_k = max(k_cand * 3, 60)
        vec_hits = self._vector_search(query, pool_k, category) if mode in ("vector", "hybrid") else []
        bm25_hits = self._bm25_search(query, pool_k, category) if mode in ("bm25", "hybrid") else []

        if mode == "vector":
            return vec_hits
        if mode == "bm25":
            return bm25_hits

        # Reciprocal Rank Fusion (RRF): sum of 1 / (RRF_K + rank)
        merged: dict[str, dict] = {}
        rrf_k = config.RRF_K

        for rank, h in enumerate(vec_hits, start=1):
            cid = h["chunk_id"]
            merged[cid] = dict(h)
            merged[cid]["rrf_score"] = round(1.0 / (rrf_k + rank), 6)

        for rank, h in enumerate(bm25_hits, start=1):
            cid = h["chunk_id"]
            if cid not in merged:
                merged[cid] = dict(h)
                merged[cid]["rrf_score"] = round(1.0 / (rrf_k + rank), 6)
            else:
                merged[cid]["bm25_score"] = h["bm25_score"]
                merged[cid]["rrf_score"] = round(
                    merged[cid]["rrf_score"] + 1.0 / (rrf_k + rank), 6
                )

        fused = sorted(merged.values(), key=lambda x: x["rrf_score"], reverse=True)
        return fused

    @staticmethod
    def _passes_relevance(
        hits: list[dict],
        exact_codes: list[str],
        threshold: float,
        use_rerank: bool = False,
    ) -> bool:
        if not hits:
            return False
        if exact_codes:
            for h in hits:
                haystack = f"{h['text']} {h['metadata'].get('policy_codes', '')} {h['metadata'].get('faq_id', '')}".upper()
                if any(code in haystack for code in exact_codes):
                    return True
        if use_rerank and hits[0]["rerank_score"] is not None:
            return hits[0]["rerank_score"] >= threshold
        best_vec = max((h["vector_score"] for h in hits), default=0.0)
        return best_vec >= threshold

    def search_multi(
        self,
        queries: list[str],
        top_k: int | None = None,
        min_per_query: int = 2,
        **kwargs,
    ) -> list[dict]:
        """Search multiple sub-queries and ensure each gets at least min_per_query chunks."""
        k_final = top_k or config.TOP_K
        if not queries:
            return []
        if len(queries) == 1:
            return self.search(queries[0], top_k=k_final, **kwargs)

        combined: dict[str, dict] = {}
        selected: list[dict] = []
        seen_ids: set[str] = set()
        per_query_hits: list[list[dict]] = []

        for q in queries[:3]:
            hits = self.search(q, top_k=max(k_final, min_per_query), **kwargs)
            per_query_hits.append(hits)
            for h in hits:
                combined.setdefault(h["chunk_id"], h)

        # Guarantee at least min_per_query chunks from each sub-query.
        for hits in per_query_hits:
            added = 0
            for h in hits:
                if h["chunk_id"] not in seen_ids:
                    selected.append(h)
                    seen_ids.add(h["chunk_id"])
                    added += 1
                if added >= min_per_query:
                    break

        # Fill remaining slots by highest RRF/vector score.
        remaining = sorted(
            (h for cid, h in combined.items() if cid not in seen_ids),
            key=lambda x: (x["rrf_score"], x["vector_score"]),
            reverse=True,
        )
        for h in remaining:
            if len(selected) >= max(k_final, len(per_query_hits) * min_per_query):
                break
            selected.append(h)
        return selected
