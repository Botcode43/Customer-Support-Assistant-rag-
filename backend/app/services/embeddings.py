"""Step 4 of ingestion: generate normalized 384-d embeddings with all-MiniLM-L6-v2."""

from __future__ import annotations

from sentence_transformers import SentenceTransformer

from app import config

_MODEL: SentenceTransformer | None = None


def get_embedding_model() -> SentenceTransformer:
    """Load and cache the SentenceTransformer model once."""
    global _MODEL
    if _MODEL is None:
        _MODEL = SentenceTransformer(config.EMBEDDING_MODEL)
    return _MODEL


def embed_texts(texts: list[str], batch_size: int | None = None) -> list[list[float]]:
    """Compute L2-normalized embedding vectors for a batch of texts."""
    if not texts:
        return []
    model = get_embedding_model()
    vectors = model.encode(
        texts,
        batch_size=batch_size or config.EMBEDDING_BATCH_SIZE,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vectors.tolist()


def embed_query(query: str) -> list[float]:
    """Compute a single normalized embedding vector for a user query."""
    return embed_texts([query])[0]
