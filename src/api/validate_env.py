import os
from pathlib import Path
from typing import Dict, List, Tuple

from dotenv import load_dotenv


REQUIRED_VARS = (
    "PROJECT_ENDPOINT",
    "AZURE_AI_CHAT_DEPLOYMENT_NAME",
)

RECOMMENDED_VARS = (
    "OPENAI_API_VERSION",
    "CHATBOT_DB_PATH",
)

RAG_VARS = (
    "AZURE_AI_SEARCH_ENDPOINT",
    "AZURE_AI_SEARCH_INDEX_NAME",
    "AZURE_AI_EMBED_DEPLOYMENT_NAME",
)

OPENAI_KEY_MODE_VARS = (
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_ENDPOINT",
)


def _split_present_and_missing(keys: Tuple[str, ...], env: Dict[str, str]) -> Tuple[List[str], List[str]]:
    present = [key for key in keys if str(env.get(key, "")).strip()]
    missing = [key for key in keys if key not in present]
    return present, missing


def evaluate_env(env: Dict[str, str]) -> Dict[str, object]:
    _, required_missing = _split_present_and_missing(REQUIRED_VARS, env)
    _, recommended_missing = _split_present_and_missing(RECOMMENDED_VARS, env)

    rag_present, rag_missing = _split_present_and_missing(RAG_VARS, env)
    openai_key_present, openai_key_missing = _split_present_and_missing(OPENAI_KEY_MODE_VARS, env)

    rag_enabled = len(rag_present) == len(RAG_VARS)
    rag_partial = 0 < len(rag_present) < len(RAG_VARS)

    openai_key_mode = len(openai_key_present) == len(OPENAI_KEY_MODE_VARS)
    openai_key_partial = 0 < len(openai_key_present) < len(OPENAI_KEY_MODE_VARS)

    warnings: List[str] = []
    if rag_partial:
        warnings.append(
            "RAG is partially configured. Set all Azure AI Search vars to enable retrieval: "
            + ", ".join(RAG_VARS)
        )
    if openai_key_partial:
        warnings.append(
            "OpenAI API-key mode is partially configured. Set both vars or remove both: "
            + ", ".join(OPENAI_KEY_MODE_VARS)
        )

    return {
        "required_missing": required_missing,
        "recommended_missing": recommended_missing,
        "rag_enabled": rag_enabled,
        "rag_missing": rag_missing,
        "openai_key_mode": openai_key_mode,
        "openai_key_mode_missing": openai_key_missing,
        "warnings": warnings,
        "ok": len(required_missing) == 0,
    }


def load_app_env() -> None:
    api_dir = Path(__file__).resolve().parent
    src_env_path = api_dir.parent / ".env"
    api_env_path = api_dir / ".env"

    if src_env_path.exists():
        load_dotenv(dotenv_path=src_env_path, override=True)
    if api_env_path.exists():
        load_dotenv(dotenv_path=api_env_path, override=True)


def main() -> int:
    load_app_env()
    result = evaluate_env(dict(os.environ))

    print("=== Chatbot environment validation ===")
    print(f"Required vars missing: {result['required_missing']}")
    print(f"Recommended vars missing: {result['recommended_missing']}")
    print(f"RAG enabled: {result['rag_enabled']}")
    print(f"RAG missing vars: {result['rag_missing']}")
    print(f"OpenAI API-key mode enabled: {result['openai_key_mode']}")
    print(f"OpenAI API-key mode missing vars: {result['openai_key_mode_missing']}")

    warnings = result["warnings"]
    if warnings:
        print("Warnings:")
        for item in warnings:
            print(f"- {item}")

    if result["ok"]:
        print("Validation passed: required settings are present.")
        return 0

    print("Validation failed: add the missing required variables before starting the API.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
