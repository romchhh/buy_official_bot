from datetime import datetime

from database_functions.db import conn, cursor


def _ensure_column(table: str, column: str, definition: str) -> None:
    cursor.execute(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cursor.fetchall()}
    if column not in existing:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def create_feedback_table():
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            kind TEXT,
            rating TEXT,
            comment TEXT,
            created_at TEXT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            question TEXT,
            created_at TEXT
        )
        """
    )
    _ensure_column("feedback", "status", "TEXT DEFAULT 'new'")
    _ensure_column("questions", "status", "TEXT DEFAULT 'new'")
    cursor.execute("UPDATE feedback SET status = 'new' WHERE status IS NULL OR status = ''")
    cursor.execute("UPDATE questions SET status = 'new' WHERE status IS NULL OR status = ''")
    conn.commit()


def add_feedback(user_id: int, username: str, kind: str, rating: str, comment: str):
    cursor.execute(
        """
        INSERT INTO feedback (user_id, username, kind, rating, comment, created_at, status)
        VALUES (?, ?, ?, ?, ?, ?, 'new')
        """,
        (user_id, username, kind, rating, comment, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    return cursor.lastrowid


def add_question(user_id: int, username: str, question: str):
    cursor.execute(
        """
        INSERT INTO questions (user_id, username, question, created_at, status)
        VALUES (?, ?, ?, ?, 'new')
        """,
        (user_id, username, question, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    return cursor.lastrowid


def recent_questions(limit: int = 8) -> list:
    cursor.execute(
        "SELECT id, user_id, username, question, created_at FROM questions ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return cursor.fetchall()


def recent_feedback(limit: int = 8) -> list:
    cursor.execute(
        "SELECT id, user_id, username, kind, rating, comment, created_at FROM feedback ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return cursor.fetchall()


def count_questions(status: str | None = None) -> int:
    if status:
        cursor.execute("SELECT COUNT(*) FROM questions WHERE status = ?", (status,))
    else:
        cursor.execute("SELECT COUNT(*) FROM questions")
    return cursor.fetchone()[0]


def count_feedback(status: str | None = None) -> int:
    if status:
        cursor.execute("SELECT COUNT(*) FROM feedback WHERE status = ?", (status,))
    else:
        cursor.execute("SELECT COUNT(*) FROM feedback")
    return cursor.fetchone()[0]


def list_questions(offset: int = 0, limit: int = 6, only_new: bool = False) -> list:
    if only_new:
        cursor.execute(
            """
            SELECT id, user_id, username, question, created_at, status
            FROM questions WHERE status = 'new'
            ORDER BY id DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
    else:
        cursor.execute(
            """
            SELECT id, user_id, username, question, created_at, status
            FROM questions ORDER BY id DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
    return cursor.fetchall()


def list_feedback(offset: int = 0, limit: int = 6, only_new: bool = False) -> list:
    if only_new:
        cursor.execute(
            """
            SELECT id, user_id, username, kind, rating, comment, created_at, status
            FROM feedback WHERE status = 'new'
            ORDER BY id DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
    else:
        cursor.execute(
            """
            SELECT id, user_id, username, kind, rating, comment, created_at, status
            FROM feedback ORDER BY id DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
    return cursor.fetchall()


def get_question(item_id: int):
    cursor.execute(
        "SELECT id, user_id, username, question, created_at, status FROM questions WHERE id = ?",
        (item_id,),
    )
    return cursor.fetchone()


def get_feedback(item_id: int):
    cursor.execute(
        """
        SELECT id, user_id, username, kind, rating, comment, created_at, status
        FROM feedback WHERE id = ?
        """,
        (item_id,),
    )
    return cursor.fetchone()


def set_question_status(item_id: int, status: str) -> None:
    cursor.execute("UPDATE questions SET status = ? WHERE id = ?", (status, item_id))
    conn.commit()


def set_feedback_status(item_id: int, status: str) -> None:
    cursor.execute("UPDATE feedback SET status = ? WHERE id = ?", (status, item_id))
    conn.commit()


create_feedback_table()
