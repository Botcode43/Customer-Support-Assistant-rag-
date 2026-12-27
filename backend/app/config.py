"""Central configuration for paths and pipeline settings."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Base paths (resolved relative to backend/)
BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")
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
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "gemini").strip().lower()
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))

# ChromaDB settings
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "finbase_kb")

# Phase 2: Retrieval settings
TOP_K = int(os.getenv("TOP_K", "7"))
CANDIDATE_K = int(os.getenv("CANDIDATE_K", "20"))
RRF_K = int(os.getenv("RRF_K", "60"))
RELEVANCE_THRESHOLD = float(os.getenv("RELEVANCE_THRESHOLD", "0.35"))
RERANK_MODEL = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")

# Phase 3: LLM settings (used in Step 6)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
LLM_TIMEOUT_SECONDS = int(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))

# Phase 2 Step 5: SQLite memory DB path
MEMORY_DB_PATH = DATA_DIR / "memory.sqlite"

# CORS origins (comma-separated in .env for production)
_raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
)
CORS_ORIGINS: list[str] = [o.strip() for o in _raw_origins.split(",") if o.strip()]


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
