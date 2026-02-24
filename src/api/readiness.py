import os
import sqlite3
from typing import Any, Dict, List


REQUIRED_ENV_VARS = (
    "PROJECT_ENDPOINT",
    "AZURE_AI_CHAT_DEPLOYMENT_NAME",
)

RAG_ENV_VARS = (
    "AZURE_AI_SEARCH_ENDPOINT",
    "AZURE_AI_SEARCH_INDEX_NAME",
    "AZURE_AI_EMBED_DEPLOYMENT_NAME",
)

OPENAI_KEY_VARS = (
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
)


def _present(var_name: str) -> bool:
    return bool(str(os.getenv(var_name, "")).strip())


def build_readiness_payload(db: Any, search_helper: Any) -> Dict[str, Any]:
    missing_required = [name for name in REQUIRED_ENV_VARS if not _present(name)]

    rag_present = [name for name in RAG_ENV_VARS if _present(name)]
    rag_config_complete = len(rag_present) == len(RAG_ENV_VARS)

    openai_key_present = [name for name in OPENAI_KEY_VARS if _present(name)]
    openai_key_mode = len(openai_key_present) == len(OPENAI_KEY_VARS)

    db_ok = False
    db_error = ""
    try:
        if isinstance(db, sqlite3.Connection):
            db.execute("SELECT 1")
            db_ok = True
        else:
            db_error = "Database connection is not initialized."
    except Exception as exc:
        db_error = str(exc)

    issues: List[str] = []
    if missing_required:
        issues.append(
            "Missing required env vars: " + ", ".join(missing_required)
        )

    if not db_ok:
        issues.append(f"Database not ready: {db_error or 'unknown database error'}")

    if 0 < len(rag_present) < len(RAG_ENV_VARS):
        issues.append(
            "RAG env vars are partially configured. Set all of: " + ", ".join(RAG_ENV_VARS)
        )

    if 0 < len(openai_key_present) < len(OPENAI_KEY_VARS):
        issues.append(
            "OpenAI API-key mode is partially configured. Set both vars or remove both: " + ", ".join(OPENAI_KEY_VARS)
        )

    checks = {
        "required_env_ok": len(missing_required) == 0,
        "db_ok": db_ok,
        "rag_config_complete": rag_config_complete,
        "rag_runtime_available": search_helper is not None,
        "openai_key_mode": openai_key_mode,
    }

    ready = checks["required_env_ok"] and checks["db_ok"]

    return {
        "ready": ready,
        "checks": checks,
        "issues": issues,
    }
