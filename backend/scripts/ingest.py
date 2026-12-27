"""Run the full Phase 1 ingestion pipeline: parse -> preprocess -> chunk -> index -> validate."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

# Allow running directly as `python scripts/ingest.py` or `python -m scripts.ingest`.
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import config
from app.schemas.document import Chunk, ProcessedDocument
from app.services.chunking import chunk_all, extract_policy_codes, summarize_chunks
from app.services.document_loader import parse_all_pdfs
from app.services.indexer import (
    compute_file_hash,
    get_collection,
    index_chunks_incremental,
)
from app.services.preprocessing import preprocess_all


def _build_report(
    processed_docs: list[ProcessedDocument],
    chunks: list[Chunk],
    source_hashes: dict[str, str],
    index_actions: dict[str, str],
    collection_count: int,
) -> dict:
    """Validate outputs and build per-document ingestion report."""
    chunks_by_source: dict[str, list[Chunk]] = {}
    for c in chunks:
        chunks_by_source.setdefault(c.source, []).append(c)

    chunk_ids = [c.chunk_id for c in chunks]
    duplicate_ids = len(chunk_ids) - len(set(chunk_ids))
    empty_chunks = sum(1 for c in chunks if not c.text.strip() or not c.embed_text.strip())
    over_limit_chunks = sum(1 for c in chunks if c.token_count > config.CHUNK_TOKEN_LIMIT)

    # Check policy codes in processed text survive into chunks.
    doc_reports: list[dict] = []
    for doc in processed_docs:
        doc_chunks = chunks_by_source.get(doc.source, [])
        doc_stats = summarize_chunks(doc_chunks)

        processed_codes: set[str] = set()
        for sec in doc.sections:
            processed_codes.update(extract_policy_codes(sec.text))
            for tbl in sec.tables:
                for row in tbl.rows:
                    processed_codes.update(extract_policy_codes(" ".join(row)))
            for faq in sec.faqs:
                if faq.policy_reference:
                    processed_codes.add(faq.policy_reference)
                processed_codes.update(
                    extract_policy_codes(
                        f"{faq.question} {faq.answer} {' '.join(faq.extra_lines)}"
                    )
                )

        chunk_codes: set[str] = set()
        for c in doc_chunks:
            if c.policy_codes:
                chunk_codes.update(c.policy_codes.split("|"))
        missing_codes = sorted(processed_codes - chunk_codes)

        warnings: list[str] = []
        if doc.black_squares_remaining > 0:
            warnings.append(f"{doc.black_squares_remaining} unexplained '■' remaining")
        if missing_codes:
            warnings.append(f"{len(missing_codes)} policy codes missing from chunks")
        if doc_stats["max_tokens"] > config.CHUNK_TOKEN_LIMIT:
            warnings.append(
                f"max_tokens {doc_stats['max_tokens']} exceeds {config.CHUNK_TOKEN_LIMIT}"
            )

        doc_reports.append(
            {
                "source": doc.source,
                "category": doc.category,
                "doc_code": doc.doc_code,
                "effective_date": doc.effective_date,
                "file_hash": source_hashes.get(doc.source, ""),
                "index_action": index_actions.get(doc.source, "unknown"),
                "pages": doc.page_count,
                "sections": doc.section_count,
                "tables": doc.table_count,
                "continuation_tables_fixed": doc.continuation_tables_fixed,
                "faqs": doc.faq_count,
                "rupee_fixes": doc.rupee_fixes,
                "chunks": doc_stats["total_chunks"],
                "chunk_types": doc_stats["by_type"],
                "unique_dup_groups": doc_stats["unique_dup_groups"],
                "repeated_dup_groups": doc_stats["repeated_dup_groups"],
                "max_tokens": doc_stats["max_tokens"],
                "policy_codes_total": len(processed_codes),
                "policy_codes_missing": missing_codes,
                "warnings": warnings,
            }
        )

    global_stats = summarize_chunks(chunks)
    return {
        "total_documents": len(processed_docs),
        "total_chunks_jsonl": len(chunks),
        "total_chunks_chromadb": collection_count,
        "duplicate_chunk_ids": duplicate_ids,
        "empty_chunks": empty_chunks,
        "over_token_limit_chunks": over_limit_chunks,
        "index_actions": dict(sorted(index_actions.items())),
        "action_counts": dict(Counter(index_actions.values())),
        "global_dup_groups": global_stats["unique_dup_groups"],
        "global_repeated_dup_groups": global_stats["repeated_dup_groups"],
        "global_max_tokens": global_stats["max_tokens"],
        "documents": doc_reports,
    }


def run_pipeline(reset: bool = False, skip_render: bool = True) -> dict:
    """Execute all ingestion stages and save the validation report."""
    config.ensure_directories()

    pdf_files = sorted(config.RAW_DIR.glob("*.pdf"))
    source_hashes = {p.name: compute_file_hash(p) for p in pdf_files}

    print(f"[1/5] Parsing {len(pdf_files)} PDFs...")
    parse_all_pdfs(render_tables=not skip_render)

    print("[2/5] Preprocessing parsed JSONs...")
    processed_docs = preprocess_all()

    print("[3/5] Chunking processed documents...")
    chunks = chunk_all()

    print(f"[4/5] Indexing into ChromaDB (reset={reset})...")
    index_actions = index_chunks_incremental(
        chunks=chunks,
        source_hashes=source_hashes,
        reset=reset,
    )

    print("[5/5] Validating and writing ingestion report...")
    collection_count = get_collection().count()
    report = _build_report(
        processed_docs=processed_docs,
        chunks=chunks,
        source_hashes=source_hashes,
        index_actions=index_actions,
        collection_count=collection_count,
    )
    config.INGESTION_REPORT_FILE.write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run FinBase Phase 1 ingestion pipeline.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete and rebuild the ChromaDB collection and manifest from scratch.",
    )
    parser.add_argument(
        "--render-pages",
        action="store_true",
        help="Render table pages to PNG in data/reports/pages/.",
    )
    args = parser.parse_args()

    report = run_pipeline(reset=args.reset, skip_render=not args.render_pages)
    print(
        f"\nDone. JSONL chunks={report['total_chunks_jsonl']}, "
        f"ChromaDB chunks={report['total_chunks_chromadb']}, "
        f"actions={report['action_counts']}, "
        f"dup_ids={report['duplicate_chunk_ids']}, "
        f"empty={report['empty_chunks']}, "
        f"over_limit={report['over_token_limit_chunks']}, "
        f"max_tokens={report['global_max_tokens']}"
    )
    for d in report["documents"]:
        print(
            f"  {d['source']}: action={d['index_action']} chunks={d['chunks']} "
            f"codes_missing={len(d['policy_codes_missing'])} warnings={d['warnings']}"
        )


if __name__ == "__main__":
    main()
