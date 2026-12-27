"""Conversation memory backed by SQLite (UUID sessions, last 5 turns, PII-masked)."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app import config
from app.guardrails.input_guard import mask_pii


class ConversationMemory:
    """Stores per-conversation chat turns in SQLite after PII masking."""

    def __init__(self, db_path: Path | None = None, max_turns: int = 5) -> None:
        self.db_path = db_path or config.MEMORY_DB_PATH
        self.max_turns = max_turns
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        conversation_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages (conversation_id, id)"
                )
        finally:
            conn.close()

    @staticmethod
    def ensure_conversation_id(conversation_id: str | None = None) -> str:
        """Return the given conversation_id or generate a new UUID4 string."""
        cleaned = (conversation_id or "").strip()
        return cleaned if cleaned else str(uuid.uuid4())

    def add_message(self, conversation_id: str, role: str, content: str) -> None:
        """Persist a single message after masking PII."""
        if role not in ("user", "assistant"):
            raise ValueError(f"Unsupported role: {role}")
        masked, _ = mask_pii((content or "").strip())
        now_iso = datetime.now(timezone.utc).isoformat()
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                    (conversation_id, role, masked, now_iso),
                )
        finally:
            conn.close()

    def add_turn(self, conversation_id: str, user_message: str, assistant_message: str) -> None:
        """Persist one user+assistant turn (PII-masked)."""
        self.add_message(conversation_id, "user", user_message)
        self.add_message(conversation_id, "assistant", assistant_message)

    def get_history(self, conversation_id: str, max_turns: int | None = None) -> list[dict[str, str]]:
        """Return the last N turns (2*N messages) for this conversation in chronological order."""
        limit_msgs = (max_turns or self.max_turns) * 2
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT role, content FROM messages
                WHERE conversation_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (conversation_id, limit_msgs),
            ).fetchall()
        finally:
            conn.close()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def clear_conversation(self, conversation_id: str) -> None:
        """Delete all stored messages for a single conversation."""
        conn = self._connect()
        try:
            with conn:
                conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        finally:
            conn.close()
