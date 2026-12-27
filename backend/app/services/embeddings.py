"""Step 4 of ingestion: generate L2-normalized embeddings (Gemini API default, zero PyTorch)."""

from __future__ import annotations

import math
import time

from app import config

_GENAI_CLIENT = None
_ST_MODEL = None


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def _get_genai_client():
    global _GENAI_CLIENT
    if _GENAI_CLIENT is None:
        if not config.GEMINI_API_KEY or config.GEMINI_API_KEY == "your_gemini_api_key_here":
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Set it in backend/.env or Render environment variables."
            )
        from google import genai

        _GENAI_CLIENT = genai.Client(api_key=config.GEMINI_API_KEY)
    return _GENAI_CLIENT


def _embed_with_gemini(texts: list[str], batch_size: int) -> list[list[float]]:
    import re
    from google.genai import types

    client = _get_genai_client()
    all_vectors: list[list[float]] = []

    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        for attempt in range(8):
            try:
                resp = client.models.embed_content(
                    model=config.EMBEDDING_MODEL,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        output_dimensionality=config.EMBEDDING_DIM
                    ),
                )
                for emb in resp.embeddings:
                    all_vectors.append(_l2_normalize(list(emb.values)))
                break
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                if attempt < 7 and ("429" in low or "quota" in low or "rate" in low or "resource_exhausted" in low):
                    m = re.search(r"retry\s+in\s+([\d.]+)s", low)
                    wait_s = min(65.0, float(m.group(1)) + 3.0) if m else min(65.0, 15.0 * (attempt + 1))
                    print(f"  [embeddings] Rate limit (429); sleeping {wait_s:.1f}s before retry...")
                    time.sleep(wait_s)
                    continue
                raise
    return all_vectors


def _embed_with_sentence_transformers(texts: list[str], batch_size: int) -> list[list[float]]:
    global _ST_MODEL
    if _ST_MODEL is None:
        from sentence_transformers import SentenceTransformer

        _ST_MODEL = SentenceTransformer(config.EMBEDDING_MODEL)
    vectors = _ST_MODEL.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vectors.tolist()


def embed_texts(texts: list[str], batch_size: int | None = None) -> list[list[float]]:
    """Compute L2-normalized embedding vectors for a batch of texts."""
    if not texts:
        return []
    bs = batch_size or config.EMBEDDING_BATCH_SIZE
    if config.EMBEDDING_PROVIDER == "local":
        return _embed_with_sentence_transformers(texts, bs)
    return _embed_with_gemini(texts, bs)


def embed_query(query: str) -> list[float]:
    """Compute a single normalized embedding vector for a user query."""
    return embed_texts([query])[0]
