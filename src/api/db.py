import sqlite3
from pathlib import Path
from typing import Any, Dict, List


TABLES_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL DEFAULT 'anonymous',
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_traces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL DEFAULT 'anonymous',
    conversation_id TEXT NOT NULL,
    retrieval_mode TEXT NOT NULL,
    rag_used INTEGER NOT NULL,
    retrieved_docs_count INTEGER NOT NULL,
    citations_count INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL,
    top_k INTEGER NOT NULL DEFAULT 5,
    history_turns INTEGER NOT NULL DEFAULT 8,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    if not _column_exists(conn, "conversation_messages", "user_id"):
        conn.execute("ALTER TABLE conversation_messages ADD COLUMN user_id TEXT NOT NULL DEFAULT 'anonymous'")

    if not _column_exists(conn, "chat_traces", "user_id"):
        conn.execute("ALTER TABLE chat_traces ADD COLUMN user_id TEXT NOT NULL DEFAULT 'anonymous'")

    if not _column_exists(conn, "chat_traces", "top_k"):
        conn.execute("ALTER TABLE chat_traces ADD COLUMN top_k INTEGER NOT NULL DEFAULT 5")

    if not _column_exists(conn, "chat_traces", "history_turns"):
        conn.execute("ALTER TABLE chat_traces ADD COLUMN history_turns INTEGER NOT NULL DEFAULT 8")

    conn.commit()


def _ensure_indexes(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_conv_messages_user_conversation_id
        ON conversation_messages(user_id, conversation_id, id)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_chat_traces_user_conversation_id
        ON chat_traces(user_id, conversation_id, id)
        """
    )
    conn.commit()


def init_db(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row

    # 1) Ensure tables exist (for fresh DBs)
    conn.executescript(TABLES_SCHEMA)
    conn.commit()

    # 2) Migrate legacy DBs (older schema missing user_id/top_k/history_turns)
    _ensure_columns(conn)

    # 3) Create indexes only after required columns exist
    _ensure_indexes(conn)

    return conn


def save_message(conn: sqlite3.Connection, user_id: str, conversation_id: str, role: str, content: str) -> None:
    conn.execute(
        "INSERT INTO conversation_messages (user_id, conversation_id, role, content) VALUES (?, ?, ?, ?)",
        (user_id, conversation_id, role, content),
    )
    conn.commit()


def get_messages(conn: sqlite3.Connection, user_id: str, conversation_id: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT role, content FROM conversation_messages WHERE user_id = ? AND conversation_id = ? ORDER BY id ASC",
        (user_id, conversation_id),
    ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in rows]


def replace_messages(conn: sqlite3.Connection, user_id: str, conversation_id: str, messages: List[Dict[str, Any]]) -> None:
    conn.execute("DELETE FROM conversation_messages WHERE user_id = ? AND conversation_id = ?", (user_id, conversation_id))
    conn.executemany(
        "INSERT INTO conversation_messages (user_id, conversation_id, role, content) VALUES (?, ?, ?, ?)",
        [(user_id, conversation_id, m["role"], m["content"]) for m in messages],
    )
    conn.commit()


def clear_conversation(conn: sqlite3.Connection, user_id: str, conversation_id: str) -> None:
    conn.execute("DELETE FROM conversation_messages WHERE user_id = ? AND conversation_id = ?", (user_id, conversation_id))
    conn.execute("DELETE FROM chat_traces WHERE user_id = ? AND conversation_id = ?", (user_id, conversation_id))
    conn.commit()


def save_trace(conn: sqlite3.Connection, trace: Dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO chat_traces
        (user_id, conversation_id, retrieval_mode, rag_used, retrieved_docs_count, citations_count, latency_ms, top_k, history_turns)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trace["user_id"],
            trace["conversation_id"],
            trace["retrieval_mode"],
            1 if trace["rag_used"] else 0,
            int(trace["retrieved_docs_count"]),
            int(trace["citations_count"]),
            int(trace["latency_ms"]),
            int(trace["top_k"]),
            int(trace["history_turns"]),
        ),
    )
    conn.commit()


def get_recent_traces(conn: sqlite3.Connection, user_id: str, limit: int = 50, conversation_id: str = "") -> List[Dict[str, Any]]:
    if conversation_id:
        rows = conn.execute(
            """
            SELECT conversation_id, retrieval_mode, rag_used, retrieved_docs_count, citations_count,
                   latency_ms, top_k, history_turns, created_at
            FROM chat_traces
            WHERE user_id = ? AND conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, conversation_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT conversation_id, retrieval_mode, rag_used, retrieved_docs_count, citations_count,
                   latency_ms, top_k, history_turns, created_at
            FROM chat_traces
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()

    return [
        {
            "conversation_id": row["conversation_id"],
            "retrieval_mode": row["retrieval_mode"],
            "rag_used": bool(row["rag_used"]),
            "retrieved_docs_count": row["retrieved_docs_count"],
            "citations_count": row["citations_count"],
            "latency_ms": row["latency_ms"],
            "top_k": row["top_k"],
            "history_turns": row["history_turns"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_conversations(conn: sqlite3.Connection, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT c.conversation_id, c.last_message_at, m.role AS last_role, m.content AS last_content
        FROM (
            SELECT conversation_id, MAX(id) AS max_id, MAX(created_at) AS last_message_at
            FROM conversation_messages
            WHERE user_id = ?
            GROUP BY conversation_id
            ORDER BY max_id DESC
            LIMIT ?
        ) c
        JOIN conversation_messages m ON m.id = c.max_id
        ORDER BY c.max_id DESC
        """,
        (user_id, limit),
    ).fetchall()

    return [
        {
            "conversation_id": row["conversation_id"],
            "last_message_at": row["last_message_at"],
            "last_role": row["last_role"],
            "last_content": row["last_content"],
        }
        for row in rows
    ]
