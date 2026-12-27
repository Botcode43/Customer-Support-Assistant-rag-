"""Inspect chunks and test vector search queries against ChromaDB."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.indexer import get_collection, query_collection

# The 6 example questions from docs/PROJECT_OVERVIEW.md.
EXAMPLE_QUESTIONS: list[tuple[str, str]] = [
    ("sample_1.pdf", "FD rate for senior citizens?"),
    ("sample_2.pdf", "When is a failed UPI payment reversed?"),
    ("sample_3.pdf", "Annual fees and cashback?"),
    ("sample_4.pdf", "Savings interest rate?"),
    ("sample_5.pdf", "Foreclosure charges?"),
    ("sample_6.pdf", "Accepted KYC documents?"),
]


def print_results(query: str, top_k: int = 5, expected_source: str | None = None) -> bool:
    """Run one query and print the top_k hits with cosine similarity scores."""
    hits = query_collection(query, top_k=top_k)
    matched = False
    header = f"\nQ: {query}"
    if expected_source:
        header += f"  (expected: {expected_source})"
    print(header)
    for rank, h in enumerate(hits, start=1):
        m = h["metadata"]
        src = m["source"]
        if expected_source and src == expected_source:
            matched = True
        snippet = h["text"].replace("\n", " ")[:110]
        print(
            f"  #{rank} score={h['score']:.4f} | {src} | {m['chunk_type']} | "
            f"sec {m['section_number']} p{m['page']} | {h['chunk_id']}"
        )
        print(f"      {snippet}...")
    if expected_source:
        print(f"  -> expected in top {top_k}: {'PASS' if matched else 'FAIL'}")
    return matched


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect ChromaDB chunks and test queries.")
    parser.add_argument("--query", type=str, help="Run a single custom query.")
    parser.add_argument("--top-k", type=int, default=5, help="Number of results to show.")
    parser.add_argument(
        "--examples",
        action="store_true",
        help="Run all 6 example questions from PROJECT_OVERVIEW.md.",
    )
    parser.add_argument("--stats", action="store_true", help="Show collection count.")
    args = parser.parse_args()

    if args.stats or (not args.query and not args.examples):
        col = get_collection()
        print(f"Collection '{col.name}': {col.count()} chunks")

    if args.query:
        print_results(args.query, top_k=args.top_k)

    if args.examples:
        passed = 0
        for expected_src, q in EXAMPLE_QUESTIONS:
            if print_results(q, top_k=args.top_k, expected_source=expected_src):
                passed += 1
        print(f"\nExample questions summary: {passed}/{len(EXAMPLE_QUESTIONS)} passed")


if __name__ == "__main__":
    main()
