"""Step 5 of ingestion: persistent ChromaDB indexer with SHA-256 incremental updates."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import chromadb

from app import config
from app.schemas.document import Chunk


def compute_file_hash(file_path: Path) -> str:
    """Return the SHA-256 hex digest of a file's bytes."""
    sha = hashlib.sha256()
    with file_path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            sha.update(block)
    return sha.hexdigest()


def _load_manifest(manifest_path: Path | None = None) -> dict[str, dict]:
    """Load the per-source index manifest from disk."""
    path = manifest_path or config.INDEX_MANIFEST_FILE
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_manifest(manifest: dict[str, dict], manifest_path: Path | None = None) -> None:
    """Persist the per-source index manifest to disk."""
    path = manifest_path or config.INDEX_MANIFEST_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")


def get_client(persist_dir: Path | None = None) -> chromadb.PersistentClient:
    """Open the persistent ChromaDB client."""
    target = persist_dir or config.VECTOR_STORE_DIR
    target.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(target))


def get_collection(
    client: chromadb.PersistentClient | None = None,
    collection_name: str | None = None,
) -> chromadb.Collection:
    """Return (or create) the ChromaDB collection configured for cosine distance."""
    chroma = client or get_client()
    name = collection_name or config.CHROMA_COLLECTION
    return chroma.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )


def _chunk_metadata(chunk: Chunk, file_hash: str) -> dict[str, str | int]:
    """Build ChromaDB-safe metadata (no nulls, lists already '|'-joined)."""
    return {
        "chunk_id": chunk.chunk_id,
        "source": chunk.source,
        "doc_title": chunk.doc_title,
        "doc_code": chunk.doc_code,
        "effective_date": chunk.effective_date,
        "category": chunk.category,
        "chunk_type": chunk.chunk_type,
        "section_number": chunk.section_number,
        "section": chunk.section,
        "page": chunk.page,
        "page_end": chunk.page_end,
        "faq_id": chunk.faq_id,
        "policy_reference": chunk.policy_reference,
        "policy_codes": chunk.policy_codes,
        "dup_group": chunk.dup_group,
        "table_json": chunk.table_json,
        "token_count": chunk.token_count,
        "file_hash": file_hash,
    }


def _existing_count_for_source(collection: chromadb.Collection, source: str) -> int:
    """Count chunks currently stored in ChromaDB for a given source PDF."""
    result = collection.get(where={"source": source}, include=[])
    return len(result["ids"])


def reset_index(
    persist_dir: Path | None = None,
    collection_name: str | None = None,
    manifest_path: Path | None = None,
) -> None:
    """Delete the ChromaDB collection and clear the index manifest."""
    client = get_client(persist_dir)
    name = collection_name or config.CHROMA_COLLECTION
    try:
        client.delete_collection(name=name)
    except Exception:
        pass
    m_path = manifest_path or config.INDEX_MANIFEST_FILE
    if m_path.exists():
        m_path.unlink()


def index_chunks_incremental(
    chunks: list[Chunk],
    source_hashes: dict[str, str],
    reset: bool = False,
    persist_dir: Path | None = None,
    collection_name: str | None = None,
    manifest_path: Path | None = None,
) -> dict[str, str]:
    """Index chunks incrementally using per-source SHA-256 hashes to prevent duplicates.

    - If reset=True, deletes and rebuilds the entire collection and manifest.
    - If a source's file_hash matches the manifest and its chunks are already in ChromaDB,
      it is skipped (no re-embedding, no duplicate insertion).
    - If a source's file_hash changed, old chunks for that source are deleted and replaced.
    - If a source was removed from raw_dir, its stale chunks are deleted from ChromaDB.

    Returns a dict mapping each source filename to its action:
    'indexed', 'updated', 'skipped', or 'removed'.
    """
    if reset:
        reset_index(persist_dir, collection_name, manifest_path)

    client = get_client(persist_dir)
    collection = get_collection(client, collection_name)
    manifest = _load_manifest(manifest_path)

    # Group chunks by source document.
    chunks_by_source: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        chunks_by_source.setdefault(chunk.source, []).append(chunk)

    actions: dict[str, str] = {}
    now_iso = datetime.now(timezone.utc).isoformat()

    # 1. Remove stale sources no longer present in source_hashes.
    for old_source in list(manifest.keys()):
        if old_source not in source_hashes:
            collection.delete(where={"source": old_source})
            del manifest[old_source]
            actions[old_source] = "removed"

    # 2. Index new or changed sources; skip unchanged ones.
    for source, current_hash in sorted(source_hashes.items()):
        source_chunks = chunks_by_source.get(source, [])
        prev = manifest.get(source)

        if (
            prev is not None
            and prev.get("file_hash") == current_hash
            and prev.get("chunk_count") == len(source_chunks)
            and _existing_count_for_source(collection, source) == len(source_chunks)
        ):
            actions[source] = "skipped"
            continue

        action = "updated" if prev is not None else "indexed"
        if prev is not None or _existing_count_for_source(collection, source) > 0:
            collection.delete(where={"source": source})

        if source_chunks:
            from app.services.embeddings import embed_texts

            vectors = embed_texts([c.embed_text for c in source_chunks])
            collection.upsert(
                ids=[c.chunk_id for c in source_chunks],
                embeddings=vectors,
                documents=[c.text for c in source_chunks],
                metadatas=[_chunk_metadata(c, current_hash) for c in source_chunks],
            )

        manifest[source] = {
            "file_hash": current_hash,
            "doc_code": source_chunks[0].doc_code if source_chunks else "",
            "effective_date": source_chunks[0].effective_date if source_chunks else "",
            "chunk_count": len(source_chunks),
            "indexed_at": now_iso,
        }
        actions[source] = action

    _save_manifest(manifest, manifest_path)
    return actions


def query_collection(
    query: str,
    top_k: int = 5,
    where: dict | None = None,
    persist_dir: Path | None = None,
    collection_name: str | None = None,
) -> list[dict]:
    """Query ChromaDB with a text question and return top_k matches with similarity scores."""
    client = get_client(persist_dir)
    collection = get_collection(client, collection_name)
    from app.services.embeddings import embed_query

    vector = embed_query(query)
    kwargs: dict = {
        "query_embeddings": [vector],
        "n_results": top_k,
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where

    results = collection.query(**kwargs)
    hits: list[dict] = []
    for i, chunk_id in enumerate(results["ids"][0]):
        distance = float(results["distances"][0][i])
        similarity = round(1.0 - distance, 4)
        hits.append(
            {
                "chunk_id": chunk_id,
                "score": similarity,
                "distance": round(distance, 4),
                "metadata": results["metadatas"][0][i],
                "text": results["documents"][0][i],
            }
        )
    return hits
