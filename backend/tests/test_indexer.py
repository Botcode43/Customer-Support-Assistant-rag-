"""Tests for SHA-256 incremental indexing in indexer.py."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from app.schemas.document import Chunk
from app.services.indexer import get_client, get_collection, index_chunks_incremental


def _make_chunk(source: str, chunk_id: str, text: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        source=source,
        doc_title="Test Doc",
        doc_code="TEST-001",
        effective_date="2026-10-01",
        category="fixed_deposits",
        chunk_type="section",
        section_number=1,
        section="Test Section",
        page=1,
        page_end=1,
        dup_group="abc123",
        token_count=10,
        embed_text=f"Test > Section 1\n{text}",
        text=text,
    )


def _fake_embed(texts: list[str]) -> list[list[float]]:
    return [[0.1] * 384 for _ in texts]


def test_incremental_index_skips_updates_and_removes(tmp_path: Path) -> None:
    persist_dir = tmp_path / "vs"
    manifest_path = tmp_path / "vs" / "index_manifest.json"
    col_name = "test_kb"

    c1 = [_make_chunk("sample_1.pdf", "s1_c1", "FD rate is 7.5%")]
    c2 = [_make_chunk("sample_2.pdf", "s2_c1", "UPI refund is T+2")]

    with patch("app.services.indexer.embed_texts", side_effect=_fake_embed) as mock_embed:
        # 1. Initial index: both indexed.
        actions = index_chunks_incremental(
            chunks=c1 + c2,
            source_hashes={"sample_1.pdf": "hash_a1", "sample_2.pdf": "hash_b1"},
            persist_dir=persist_dir,
            collection_name=col_name,
            manifest_path=manifest_path,
        )
        assert actions == {"sample_1.pdf": "indexed", "sample_2.pdf": "indexed"}
        assert mock_embed.call_count == 2
        assert get_collection(client=get_client(persist_dir), collection_name=col_name).count() == 2

        # 2. Re-run with identical hashes: both skipped, no embedding calls!
        mock_embed.reset_mock()
        actions = index_chunks_incremental(
            chunks=c1 + c2,
            source_hashes={"sample_1.pdf": "hash_a1", "sample_2.pdf": "hash_b1"},
            persist_dir=persist_dir,
            collection_name=col_name,
            manifest_path=manifest_path,
        )
        assert actions == {"sample_1.pdf": "skipped", "sample_2.pdf": "skipped"}
        assert mock_embed.call_count == 0

        # 3. sample_1 changed, sample_2 removed: s1 updated, s2 deleted.
        c1_new = [
            _make_chunk("sample_1.pdf", "s1_c1", "FD rate is 7.75%"),
            _make_chunk("sample_1.pdf", "s1_c2", "Senior bonus is 0.50%"),
        ]
        actions = index_chunks_incremental(
            chunks=c1_new,
            source_hashes={"sample_1.pdf": "hash_a2"},
            persist_dir=persist_dir,
            collection_name=col_name,
            manifest_path=manifest_path,
        )
        assert actions == {"sample_1.pdf": "updated", "sample_2.pdf": "removed"}
        assert mock_embed.call_count == 1
        assert get_collection(client=get_client(persist_dir), collection_name=col_name).count() == 2
