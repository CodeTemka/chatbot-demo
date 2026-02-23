import argparse
import json
import urllib.request
from pathlib import Path
from typing import Dict, Any, List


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
        elif evt_type == "conversation_id":
            out["conversation_id"] = str(evt.get("content") or "")

    return out


def call_chat(api_url: str, question: str) -> Dict[str, Any]:
    payload = {
        "messages": [{"role": "user", "content": question}],
    }
    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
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

    overall = round((keyword_score + abstain_score + citation_score) / 3, 3)

    return {
        "id": case.get("id"),
        "question": case.get("question"),
        "overall": overall,
        "keyword_score": round(keyword_score, 3),
        "abstain_score": round(abstain_score, 3),
        "citation_score": round(citation_score, 3),
        "rag_used": response.get("rag_used"),
        "trace": response.get("trace", {}),
    }


def main():
    parser = argparse.ArgumentParser(description="Run lightweight chat/RAG evaluation.")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Base URL for FastAPI app")
    parser.add_argument("--dataset", default=str(BASE_DIR / "eval_dataset.json"), help="Path to eval dataset json")
    parser.add_argument("--dry-run", action="store_true", help="Validate dataset only, no API calls")
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    dataset = read_dataset(dataset_path)

    if args.dry_run:
        print(f"Loaded {len(dataset)} eval cases from {dataset_path}")
        return

    results = []
    for case in dataset:
        response = call_chat(args.api_url, case["question"])
        results.append(score_case(case, response))

    avg = sum(r["overall"] for r in results) / len(results) if results else 0.0

    summary = {
        "count": len(results),
        "average_overall": round(avg, 3),
        "results": results,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
