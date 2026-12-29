"""
SQLite-сховище чернеток, статусів підтвердження і дедуплікації тем та новин.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Optional

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS pending_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL,
    rubric_key TEXT NOT NULL,
    hashtag TEXT NOT NULL,
    text TEXT NOT NULL,
    image_path TEXT,
    image_kind TEXT,
    source_url TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    approval_chat_id INTEGER,
    approval_message_id INTEGER,
    published_message_id INTEGER,
    decided_by INTEGER,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS seen_newsroom_articles (
    url TEXT PRIMARY KEY,
    seen_at REAL NOT NULL,
    reason TEXT
);

CREATE TABLE IF NOT EXISTS published_topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rubric_key TEXT NOT NULL,
    topic TEXT NOT NULL,
    published_at REAL NOT NULL
);
"""


@dataclass
class PendingPost:
    id: int
    created_at: float
    rubric_key: str
    hashtag: str
    text: str
    image_path: Optional[str]
    image_kind: Optional[str]
    source_url: Optional[str]
    status: str
    approval_chat_id: Optional[int]
    approval_message_id: Optional[int]
    published_message_id: Optional[int]
    decided_by: Optional[int]
    meta: dict[str, Any]

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "PendingPost":
        keys = row.keys()
        return cls(
            id=row["id"],
            created_at=row["created_at"],
            rubric_key=row["rubric_key"],
            hashtag=row["hashtag"],
            text=row["text"],
            image_path=row["image_path"],
            image_kind=row["image_kind"],
            source_url=row["source_url"],
            status=row["status"],
            approval_chat_id=row["approval_chat_id"],
            approval_message_id=row["approval_message_id"],
            published_message_id=row["published_message_id"],
            decided_by=row["decided_by"] if "decided_by" in keys else None,
            meta=json.loads(row["meta_json"] or "{}"),
        )


class Storage:
    def __init__(self, db_path: Path | str = settings.db_path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(pending_posts)")}
            if "decided_by" not in columns:
                conn.execute("ALTER TABLE pending_posts ADD COLUMN decided_by INTEGER")
            seen_columns = {row["name"] for row in conn.execute("PRAGMA table_info(seen_newsroom_articles)")}
            if "reason" not in seen_columns:
                conn.execute("ALTER TABLE seen_newsroom_articles ADD COLUMN reason TEXT")
        self.normalize_image_paths()

    def normalize_image_paths(self) -> None:
        from .media_paths import resolve_stored_image, store_image_path

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, image_path FROM pending_posts WHERE image_path IS NOT NULL"
            ).fetchall()
            for row in rows:
                resolved = resolve_stored_image(row["image_path"])
                if resolved is None:
                    continue
                stored = store_image_path(resolved)
                if stored != row["image_path"]:
                    conn.execute(
                        "UPDATE pending_posts SET image_path=? WHERE id=?",
                        (stored, row["id"]),
                    )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def create_pending_post(
        self,
        rubric_key: str,
        hashtag: str,
        text: str,
        image_path: Optional[str],
        image_kind: Optional[str],
        source_url: Optional[str] = None,
        meta: Optional[dict] = None,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO pending_posts
                    (created_at, rubric_key, hashtag, text, image_path,
                     image_kind, source_url, meta_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    time.time(),
                    rubric_key,
                    hashtag,
                    text,
                    image_path,
                    image_kind,
                    source_url,
                    json.dumps(meta or {}, ensure_ascii=False),
                ),
            )
            return cur.lastrowid

    def set_approval_message(self, post_id: int, chat_id: int, message_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE pending_posts SET approval_chat_id=?, approval_message_id=? WHERE id=?",
                (chat_id, message_id, post_id),
            )

    def update_text(self, post_id: int, text: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE pending_posts SET text=? WHERE id=?",
                (text, post_id),
            )

    def update_meta(self, post_id: int, **updates) -> None:
        post = self.get_post(post_id)
        if post is None:
            return
        meta = dict(post.meta)
        meta.update(updates)
        with self._connect() as conn:
            conn.execute(
                "UPDATE pending_posts SET meta_json=? WHERE id=?",
                (json.dumps(meta, ensure_ascii=False), post_id),
            )

    def get_post(self, post_id: int) -> Optional[PendingPost]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM pending_posts WHERE id=?", (post_id,)
            ).fetchone()
            return PendingPost.from_row(row) if row else None

    def claim_status(self, post_id: int, expected: str, new_status: str, decided_by: int | None = None) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE pending_posts
                SET status=?, decided_by=COALESCE(?, decided_by)
                WHERE id=? AND status=?
                """,
                (new_status, decided_by, post_id, expected),
            )
            return cur.rowcount == 1

    def set_status(
        self,
        post_id: int,
        status: str,
        published_message_id: Optional[int] = None,
        decided_by: Optional[int] = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_posts
                SET status=?,
                    published_message_id=COALESCE(?, published_message_id),
                    decided_by=COALESCE(?, decided_by)
                WHERE id=?
                """,
                (status, published_message_id, decided_by, post_id),
            )

    def recent_topics(self, rubric_key: str, limit: int = 15) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT topic FROM published_topics
                WHERE rubric_key=? ORDER BY published_at DESC LIMIT ?
                """,
                (rubric_key, limit),
            ).fetchall()
            return [r["topic"] for r in rows]

    def record_topic(self, rubric_key: str, topic: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO published_topics (rubric_key, topic, published_at) VALUES (?, ?, ?)",
                (rubric_key, topic, time.time()),
            )

    def is_article_seen(self, url: str) -> bool:
        return self.article_seen_reason(url) is not None

    def article_seen_reason(self, url: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT reason FROM seen_newsroom_articles WHERE url=?", (url,)
            ).fetchone()
            if row is None:
                return None
            return row["reason"] or "seen"

    def mark_article_seen(self, url: str, reason: str = "drafted") -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO seen_newsroom_articles (url, seen_at, reason)
                VALUES (?, ?, ?)
                """,
                (url, time.time(), reason),
            )

    def count_by_status(self, status: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM pending_posts WHERE status=?",
                (status,),
            ).fetchone()
            return int(row["n"] if row else 0)

    def recent_posts(self, limit: int = 8) -> list[PendingPost]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM pending_posts ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [PendingPost.from_row(row) for row in rows]

    def last_post_time(self) -> Optional[float]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(created_at) AS t FROM pending_posts WHERE status='published'"
            ).fetchone()
            return row["t"] if row and row["t"] else None


storage = Storage()
