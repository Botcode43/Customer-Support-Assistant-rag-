"""Central configuration for paths and pipeline settings."""

from __future__ import annotations

import os
from pathlib import Path

# Base paths (resolved relative to backend/)
BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PARSED_DIR = DATA_DIR / "parsed"
PROCESSED_DIR = DATA_DIR / "processed"
CHUNKS_DIR = DATA_DIR / "chunks"
REPORTS_DIR = DATA_DIR / "reports"
PAGES_DIR = REPORTS_DIR / "pages"
VECTOR_STORE_DIR = BACKEND_DIR / "vector_store"

# Output file paths
CHUNKS_FILE = CHUNKS_DIR / "chunks.jsonl"
INGESTION_REPORT_FILE = REPORTS_DIR / "ingestion_report.json"
INDEX_MANIFEST_FILE = VECTOR_STORE_DIR / "index_manifest.json"

# Document category mapping (from docs/PROJECT_OVERVIEW.md)
DOC_CATEGORIES: dict[str, str] = {
    "sample_1.pdf": "fixed_deposits",
    "sample_2.pdf": "payments_upi",
    "sample_3.pdf": "credit_cards",
    "sample_4.pdf": "savings_accounts",
    "sample_5.pdf": "personal_loans",
    "sample_6.pdf": "kyc_compliance",
}

# Chunking settings
CHUNK_TOKEN_LIMIT = int(os.getenv("CHUNK_TOKEN_LIMIT", "230"))
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", "30"))
DEDUP_ENABLED = os.getenv("DEDUP_ENABLED", "true").strip().lower() in {"1", "true", "yes"}

# Embedding settings
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
)
EMBEDDING_DIM = 384
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))

# ChromaDB settings
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "finbase_kb")


def ensure_directories() -> None:
    """Create all required data and vector store directories if missing."""
    for directory in (
        RAW_DIR,
        PARSED_DIR,
        PROCESSED_DIR,
        CHUNKS_DIR,
        REPORTS_DIR,
        PAGES_DIR,
        VECTOR_STORE_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
