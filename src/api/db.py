import sqlite3
from pathlib import Path
from typing import Any, Dict, List


SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_traces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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

CREATE INDEX IF NOT EXISTS idx_conv_messages_conversation_id
ON conversation_messages(conversation_id, id);

CREATE INDEX IF NOT EXISTS idx_chat_traces_conversation_id
ON chat_traces(conversation_id, id);
"""


def _ensure_chat_traces_columns(conn: sqlite3.Connection) -> None:
    rows = conn.execute("PRAGMA table_info(chat_traces)").fetchall()
    existing = {row[1] for row in rows}

    if "top_k" not in existing:
        conn.execute("ALTER TABLE chat_traces ADD COLUMN top_k INTEGER NOT NULL DEFAULT 5")
    if "history_turns" not in existing:
        conn.execute("ALTER TABLE chat_traces ADD COLUMN history_turns INTEGER NOT NULL DEFAULT 8")
    conn.commit()


def init_db(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _ensure_chat_traces_columns(conn)
    conn.commit()
    return conn


def save_message(conn: sqlite3.Connection, conversation_id: str, role: str, content: str) -> None:
    conn.execute(
        "INSERT INTO conversation_messages (conversation_id, role, content) VALUES (?, ?, ?)",
        (conversation_id, role, content),
    )
    conn.commit()


def get_messages(conn: sqlite3.Connection, conversation_id: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT role, content FROM conversation_messages WHERE conversation_id = ? ORDER BY id ASC",
        (conversation_id,),
    ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in rows]


def replace_messages(conn: sqlite3.Connection, conversation_id: str, messages: List[Dict[str, Any]]) -> None:
    conn.execute("DELETE FROM conversation_messages WHERE conversation_id = ?", (conversation_id,))
    conn.executemany(
        "INSERT INTO conversation_messages (conversation_id, role, content) VALUES (?, ?, ?)",
        [(conversation_id, m["role"], m["content"]) for m in messages],
    )
    conn.commit()


def clear_conversation(conn: sqlite3.Connection, conversation_id: str) -> None:
    conn.execute("DELETE FROM conversation_messages WHERE conversation_id = ?", (conversation_id,))
    conn.execute("DELETE FROM chat_traces WHERE conversation_id = ?", (conversation_id,))
    conn.commit()


def save_trace(conn: sqlite3.Connection, trace: Dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO chat_traces
        (conversation_id, retrieval_mode, rag_used, retrieved_docs_count, citations_count, latency_ms, top_k, history_turns)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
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


def get_recent_traces(conn: sqlite3.Connection, limit: int = 50, conversation_id: str = "") -> List[Dict[str, Any]]:
    if conversation_id:
        rows = conn.execute(
            """
            SELECT conversation_id, retrieval_mode, rag_used, retrieved_docs_count, citations_count,
                   latency_ms, top_k, history_turns, created_at
            FROM chat_traces
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT conversation_id, retrieval_mode, rag_used, retrieved_docs_count, citations_count,
                   latency_ms, top_k, history_turns, created_at
            FROM chat_traces
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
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
