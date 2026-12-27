"""CLI to run hybrid search queries and print results as a clean table."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.retriever import HybridRetriever, RetrievalError, infer_category

EXAMPLE_QUESTIONS = [
    "FD rate for senior citizens?",
    "When is a failed UPI payment reversed?",
    "Annual fees and cashback?",
    "Savings interest rate?",
    "Foreclosure charges?",
    "Accepted KYC documents?",
]


def print_table(query: str, hits: list[dict], category: str | None) -> None:
    """Print retrieval results in a compact interview-friendly table."""
    print(f"\nQ: {query}  [filter={category or 'none'}]")
    if not hits:
        print("  (No relevant chunks passed threshold)")
        return
    print(
        f"  {'#':<2} {'Conf':<6} {'Vec':<6} {'BM25':<6} {'RRF':<8} {'Dups':<4} "
        f"{'Source':<13} {'Sec':<3} {'Pg':<3} {'Chunk ID'}"
    )
    print("  " + "-" * 96)
    for i, h in enumerate(hits, start=1):
        m = h["metadata"]
        print(
            f"  {i:<2} {h['confidence']:<6} {h['vector_score']:<6.3f} "
            f"{h['bm25_score']:<6.2f} {h['rrf_score']:<8.5f} "
            f"{m.get('dup_count', 1):<4} {m['source']:<13} "
            f"{m['section_number']:<3} {m['page']:<3} {h['chunk_id']}"
        )
        snippet = h["text"].replace("\n", " ")[:100]
        print(f"     -> {snippet}...")


def main() -> None:
    parser = argparse.ArgumentParser(description="Search FinBase knowledge base.")
    parser.add_argument("question", nargs="?", type=str, help="Question to search.")
    parser.add_argument("--examples", action="store_true", help="Run all 6 example questions.")
    parser.add_argument("--mode", choices=["vector", "bm25", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--no-filter", action="store_true", help="Disable category filtering.")
    parser.add_argument("--rerank", action="store_true", help="Enable cross-encoder reranking.")
    args = parser.parse_args()

    try:
        retriever = HybridRetriever(use_reranker=args.rerank)
        if args.examples:
            for q in EXAMPLE_QUESTIONS:
                cat = None if args.no_filter else infer_category(q)
                hits = retriever.search(
                    q,
                    top_k=args.top_k,
                    mode=args.mode,
                    use_category_filter=not args.no_filter,
                    use_reranker=args.rerank,
                )
                print_table(q, hits, cat)
        elif args.question:
            cat = None if args.no_filter else infer_category(args.question)
            hits = retriever.search(
                args.question,
                top_k=args.top_k,
                mode=args.mode,
                use_category_filter=not args.no_filter,
                use_reranker=args.rerank,
            )
            print_table(args.question, hits, cat)
        else:
            parser.print_help()
    except RetrievalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
