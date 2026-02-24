import argparse
import base64
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List


BASE_DIR = Path(__file__).resolve().parent


ABSTAIN_HINTS = [
    "don't know",
    "do not know",
    "not enough information",
    "insufficient",
]


def read_dataset(path: Path) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_sse_response(raw: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "answer": "",
        "citations": [],
        "rag_used": False,
        "rag_warning": "",
        "trace": {},
        "conversation_id": "",
    }

    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("data: "):
            continue

        try:
            evt = json.loads(line[6:])
        except json.JSONDecodeError:
            continue

        evt_type = evt.get("type")
        if evt_type == "message":
            out["answer"] += evt.get("content") or ""
        elif evt_type == "completed_message":
            out["answer"] = evt.get("content") or out["answer"]
        elif evt_type == "citations":
            out["citations"] = evt.get("content") or []
        elif evt_type == "rag_used":
            out["rag_used"] = bool(evt.get("content"))
        elif evt_type == "trace":
            out["trace"] = evt.get("content") or {}
        elif evt_type == "rag_warning":
            out["rag_warning"] = str(evt.get("content") or "")
        elif evt_type == "conversation_id":
            out["conversation_id"] = str(evt.get("content") or "")

    return out


def build_headers(args: argparse.Namespace) -> Dict[str, str]:
    headers: Dict[str, str] = {"Content-Type": "application/json"}

    if args.user_id:
        headers["X-User-Id"] = args.user_id

    if args.basic_user:
        token = base64.b64encode(f"{args.basic_user}:{args.basic_password}".encode("utf-8")).decode("utf-8")
        headers["Authorization"] = f"Basic {token}"

    if args.bearer_token:
        headers["Authorization"] = f"Bearer {args.bearer_token}"

    return headers


def build_payload(case: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "messages": [{"role": "user", "content": case["question"]}],
    }

    retrieval_mode = case.get("retrieval_mode") or args.retrieval_mode
    top_k = case.get("top_k") if case.get("top_k") is not None else args.top_k
    history_turns = case.get("history_turns") if case.get("history_turns") is not None else args.history_turns
    assistant_style = case.get("assistant_style") or args.assistant_style

    if retrieval_mode:
        payload["retrieval_mode"] = retrieval_mode
    if top_k is not None:
        payload["top_k"] = int(top_k)
    if history_turns is not None:
        payload["history_turns"] = int(history_turns)
    if assistant_style:
        payload["assistant_style"] = assistant_style

    return payload


def call_chat(api_url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> Dict[str, Any]:
    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")

    return parse_sse_response(raw)


def score_case(case: Dict[str, Any], response: Dict[str, Any]) -> Dict[str, Any]:
    answer = (response.get("answer") or "").lower()
    expected_keywords = [k.lower() for k in case.get("expected_keywords", [])]

    keyword_hits = sum(1 for k in expected_keywords if k in answer)
    keyword_score = 1.0 if not expected_keywords else keyword_hits / len(expected_keywords)

    should_abstain = bool(case.get("should_abstain", False))
    abstained = any(hint in answer for hint in ABSTAIN_HINTS)
    abstain_score = 1.0 if (abstained == should_abstain) else 0.0

    has_citations = bool(response.get("citations"))
    citation_score = 1.0 if (response.get("rag_used") and has_citations) or (not response.get("rag_used")) else 0.0

    checks: List[str] = []

    expected_rag_used = case.get("expected_rag_used")
    if expected_rag_used is not None and bool(response.get("rag_used")) != bool(expected_rag_used):
        checks.append(f"expected_rag_used={expected_rag_used} got={response.get('rag_used')}")

    min_keyword_score = float(case.get("min_keyword_score", 0.0))
    if keyword_score < min_keyword_score:
        checks.append(f"keyword_score<{min_keyword_score}")

    min_overall_score = float(case.get("min_overall_score", 0.0))

    overall = round((keyword_score + abstain_score + citation_score) / 3, 3)
    if overall < min_overall_score:
        checks.append(f"overall<{min_overall_score}")

    trace = response.get("trace", {})
    if case.get("assert_trace", False) and not trace:
        checks.append("missing_trace")

    if case.get("assert_citation_snippets", False) and response.get("rag_used"):
        citations = response.get("citations") or []
        if not citations or any(not str(c.get("snippet", "")).strip() for c in citations):
            checks.append("missing_citation_snippets")

    expect_rag_warning = case.get("expect_rag_warning")
    if expect_rag_warning is not None:
        got_warning = bool(str(response.get("rag_warning") or "").strip())
        if got_warning != bool(expect_rag_warning):
            checks.append(f"expect_rag_warning={expect_rag_warning} got={got_warning}")

    return {
        "id": case.get("id"),
        "question": case.get("question"),
        "overall": overall,
        "keyword_score": round(keyword_score, 3),
        "abstain_score": round(abstain_score, 3),
        "citation_score": round(citation_score, 3),
        "rag_used": response.get("rag_used"),
        "citations_count": len(response.get("citations") or []),
        "trace": trace,
        "rag_warning": response.get("rag_warning", ""),
        "checks_failed": checks,
    }


def validate_dataset(dataset: List[Dict[str, Any]]) -> None:
    for idx, case in enumerate(dataset):
        if "question" not in case:
            raise ValueError(f"Dataset case #{idx} missing 'question'")


def main():
    parser = argparse.ArgumentParser(description="Run lightweight chat/RAG evaluation.")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Base URL for FastAPI app")
    parser.add_argument("--dataset", default=str(BASE_DIR / "eval_dataset.json"), help="Path to eval dataset json")
    parser.add_argument("--dry-run", action="store_true", help="Validate dataset only, no API calls")

    parser.add_argument("--user-id", default="", help="Optional X-User-Id header for dev mode")
    parser.add_argument("--basic-user", default="", help="Optional basic auth username")
    parser.add_argument("--basic-password", default="dev-password", help="Optional basic auth password")
    parser.add_argument("--bearer-token", default="", help="Optional bearer token")

    parser.add_argument("--retrieval-mode", default="", help="Global retrieval mode override")
    parser.add_argument("--top-k", type=int, default=None, help="Global top_k override")
    parser.add_argument("--history-turns", type=int, default=None, help="Global history_turns override")
    parser.add_argument("--assistant-style", default="", help="Global assistant_style override")

    parser.add_argument("--fail-below", type=float, default=0.6, help="Fail if average_overall is below this")
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    dataset = read_dataset(dataset_path)
    validate_dataset(dataset)

    if args.dry_run:
        print(f"Loaded {len(dataset)} eval cases from {dataset_path}")
        return

    headers = build_headers(args)

    results = []
    for case in dataset:
        payload = build_payload(case, args)
        response = call_chat(args.api_url, payload, headers)
        scored = score_case(case, response)
        scored["request"] = {
            "retrieval_mode": payload.get("retrieval_mode"),
            "top_k": payload.get("top_k"),
            "history_turns": payload.get("history_turns"),
            "assistant_style": payload.get("assistant_style"),
        }
        results.append(scored)

    avg = sum(r["overall"] for r in results) / len(results) if results else 0.0
    failed_cases = [r["id"] for r in results if r["checks_failed"]]

    summary = {
        "count": len(results),
        "average_overall": round(avg, 3),
        "fail_below": args.fail_below,
        "failed_case_ids": failed_cases,
        "results": results,
    }
    print(json.dumps(summary, indent=2))

    if avg < args.fail_below or failed_cases:
        sys.exit(1)


if __name__ == "__main__":
    main()
