import json
import os
import time
from uuid import uuid4
from typing import Dict, List

import fastapi
from fastapi import Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from .auth import get_current_user_context, get_current_user_id
from .db import (
    clear_conversation,
    get_messages,
    get_recent_traces,
    replace_messages,
    save_message,
    save_trace,
)
from .util import ChatRequest, ResetRequest

router = fastapi.APIRouter()
templates = Jinja2Templates(directory="api/templates")


def serialize_sse_event(data: Dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def to_openai_messages(chat_request: ChatRequest) -> List[Dict]:
    return [{"role": m.role, "content": m.content} for m in chat_request.messages]


def trim_to_last_turns(messages: List[Dict], max_turns: int) -> List[Dict]:
    if max_turns <= 0:
        return messages

    user_indices = [idx for idx, msg in enumerate(messages) if msg.get("role") == "user"]
    if len(user_indices) <= max_turns:
        return messages

    start_idx = user_indices[-max_turns]
    return messages[start_idx:]


def normalize_retrieval_mode(value: str, default_mode: str) -> str:
    mode = (value or default_mode or "hybrid").lower().strip()
    if mode in {"hybrid", "vector"}:
        return mode

    safe_default = (default_mode or "hybrid").lower().strip()
    return safe_default if safe_default in {"hybrid", "vector"} else "hybrid"


def clamp_int(value, fallback: int, minimum: int, maximum: int) -> int:
    if value is None:
        return fallback

    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback

    return max(minimum, min(maximum, parsed))


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/chat-config")
async def chat_config(request: Request):
    max_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    return {
        "chat_model": request.app.state.chat_model,
        "rag_available": getattr(request.app.state, "search_helper", None) is not None,
        "chat_history_turns": max_turns,
        "server_sessions": True,
        "retrieval_mode": getattr(request.app.state, "retrieval_mode", "hybrid"),
        "retrieval_top_k": getattr(request.app.state, "retrieval_top_k", 5),
        "auth_required": os.getenv("AUTH_REQUIRED", "false").lower() == "true",
        "auth_mode": os.getenv("AUTH_MODE", "dev"),
    }




@router.get("/me")
async def me(request: Request):
    user = get_current_user_context(request)
    return user


@router.post("/chat/reset")
async def reset_chat(reset_request: ResetRequest, request: Request):
    conversation_id = (reset_request.conversation_id or "").strip()
    db = request.app.state.db
    user = get_current_user_context(request)
    user_id = user["user_id"]

    if conversation_id:
        clear_conversation(db, user_id, conversation_id)

    return {"status": "ok"}


@router.get("/traces")
async def traces(request: Request, limit: int = Query(50, ge=1, le=200), conversation_id: str = ""):
    db = request.app.state.db
    user = get_current_user_context(request)
    user_id = user["user_id"]
    return {"items": get_recent_traces(db, user_id=user_id, limit=limit, conversation_id=conversation_id.strip())}


@router.post("/chat")
async def chat(chat_request: ChatRequest, request: Request):
    openai_client = request.app.state.openai_client
    model = request.app.state.chat_model
    search_helper = getattr(request.app.state, "search_helper", None)
    max_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    db = request.app.state.db
    retrieval_mode = getattr(request.app.state, "retrieval_mode", "hybrid")

    app_default_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    app_default_mode = getattr(request.app.state, "retrieval_mode", "hybrid")
    app_default_top_k = int(getattr(request.app.state, "retrieval_top_k", 5))

    effective_turns = clamp_int(chat_request.history_turns, fallback=app_default_turns, minimum=1, maximum=20)
    effective_top_k = clamp_int(chat_request.top_k, fallback=app_default_top_k, minimum=1, maximum=20)
    effective_mode = normalize_retrieval_mode(chat_request.retrieval_mode or "", app_default_mode)

    db = request.app.state.db

    app_default_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    app_default_mode = getattr(request.app.state, "retrieval_mode", "hybrid")
    app_default_top_k = int(getattr(request.app.state, "retrieval_top_k", 5))

    effective_turns = clamp_int(chat_request.history_turns, fallback=app_default_turns, minimum=1, maximum=20)
    effective_top_k = clamp_int(chat_request.top_k, fallback=app_default_top_k, minimum=1, maximum=20)
    effective_mode = normalize_retrieval_mode(chat_request.retrieval_mode or "", app_default_mode)

    db = request.app.state.db

    app_default_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    app_default_mode = getattr(request.app.state, "retrieval_mode", "hybrid")
    app_default_top_k = int(getattr(request.app.state, "retrieval_top_k", 5))

    effective_turns = clamp_int(chat_request.history_turns, fallback=app_default_turns, minimum=1, maximum=20)
    effective_top_k = clamp_int(chat_request.top_k, fallback=app_default_top_k, minimum=1, maximum=20)
    effective_mode = normalize_retrieval_mode(chat_request.retrieval_mode or "", app_default_mode)

    db = request.app.state.db
    user_id = get_current_user_id(request)

    app_default_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    app_default_mode = getattr(request.app.state, "retrieval_mode", "hybrid")
    app_default_top_k = int(getattr(request.app.state, "retrieval_top_k", 5))

    effective_turns = clamp_int(chat_request.history_turns, fallback=app_default_turns, minimum=1, maximum=20)
    effective_top_k = clamp_int(chat_request.top_k, fallback=app_default_top_k, minimum=1, maximum=20)
    effective_mode = normalize_retrieval_mode(chat_request.retrieval_mode or "", app_default_mode)

    db = request.app.state.db
    user_id = get_current_user_id(request)

    app_default_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    app_default_mode = getattr(request.app.state, "retrieval_mode", "hybrid")
    app_default_top_k = int(getattr(request.app.state, "retrieval_top_k", 5))

    effective_turns = clamp_int(chat_request.history_turns, fallback=app_default_turns, minimum=1, maximum=20)
    effective_top_k = clamp_int(chat_request.top_k, fallback=app_default_top_k, minimum=1, maximum=20)
    effective_mode = normalize_retrieval_mode(chat_request.retrieval_mode or "", app_default_mode)

    db = request.app.state.db
    user = get_current_user_context(request)
    user_id = user["user_id"]

    app_default_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    app_default_mode = getattr(request.app.state, "retrieval_mode", "hybrid")
    app_default_top_k = int(getattr(request.app.state, "retrieval_top_k", 5))

    effective_turns = clamp_int(chat_request.history_turns, fallback=app_default_turns, minimum=1, maximum=20)
    effective_top_k = clamp_int(chat_request.top_k, fallback=app_default_top_k, minimum=1, maximum=20)
    effective_mode = normalize_retrieval_mode(chat_request.retrieval_mode or "", app_default_mode)

    db = request.app.state.db
    user = get_current_user_context(request)
    user_id = user["user_id"]

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "Content-Type": "text/event-stream",
    }

    async def response_stream():
        incoming_messages = to_openai_messages(chat_request)
        latest_user_message = None
        for msg in reversed(incoming_messages):
            if msg.get("role") == "user" and str(msg.get("content", "")).strip():
                latest_user_message = msg
                break

        accumulated = ""
        citations = []
        context = ""
        rag_used = False
        retrieved_docs_count = 0
        started_at = time.perf_counter()

        try:
            if latest_user_message is None:
                yield serialize_sse_event({"type": "completed_message", "content": "Error: No user message provided."})
                yield serialize_sse_event({"type": "stream_end"})
                return

            conversation_id = (chat_request.conversation_id or "").strip() or str(uuid4())
            save_message(db, user_id, conversation_id, latest_user_message["role"], latest_user_message["content"])
            history = get_messages(db, user_id, conversation_id)
            history = trim_to_last_turns(history, max_turns=effective_turns)
            replace_messages(db, user_id, conversation_id, history)

            yield serialize_sse_event({"type": "conversation_id", "content": conversation_id})

            user_query = latest_user_message["content"]

            if search_helper is not None:
                try:
                    docs = search_helper.retrieve(user_query, k=effective_top_k, retrieval_mode=effective_mode)
                    context = search_helper.build_context(docs)
                    citations = search_helper.build_citations(docs)
                    retrieved_docs_count = len(docs)

                    if context.strip():
                        rag_used = True
                    else:
                        rag_used = False
                        context = ""
                        citations = []
                except Exception as e:
                    rag_used = False
                    context = ""
                    citations = []
                    yield serialize_sse_event({"type": "rag_warning", "content": f"RAG failed, using fallback: {e}"})

            if rag_used:
                system_prompt = (
                    "You are a helpful assistant. Use ONLY the provided context when answering factual questions. "
                    "If the context is insufficient, clearly say you do not have enough information from the knowledge base. "
                    "Do not invent sources.\n\n"
                    f"Context:\n{context}"
                )
            else:
                system_prompt = (
                    "You are a helpful assistant. "
                    "If you don't know the answer, say you don't know and ask the user to provide more details."
                )

            model_messages = [{"role": "system", "content": system_prompt}] + history

            stream = openai_client.chat.completions.create(
                model=model,
                messages=model_messages,
                stream=True,
            )

            for chunk in stream:
                try:
                    choices = getattr(chunk, "choices", None) or []
                    if not choices:
                        continue
                    delta = getattr(choices[0], "delta", None)
                    token = getattr(delta, "content", None) if delta else None
                except Exception:
                    token = None

                if token:
                    accumulated += token
                    yield serialize_sse_event({"type": "message", "content": token})

            assistant_message = {"role": "assistant", "content": accumulated}
            save_message(db, user_id, conversation_id, assistant_message["role"], assistant_message["content"])
            updated_history = get_messages(db, user_id, conversation_id)
            updated_history = trim_to_last_turns(updated_history, max_turns=effective_turns)
            replace_messages(db, user_id, conversation_id, updated_history)

            yield serialize_sse_event({"type": "completed_message", "content": accumulated})

            if rag_used and citations:
                yield serialize_sse_event({"type": "citations", "content": citations})

            yield serialize_sse_event({"type": "rag_used", "content": rag_used})
            trace = {
                "user_id": user_id,
                "conversation_id": conversation_id,
                "retrieval_mode": effective_mode,
                "rag_used": rag_used,
                "retrieved_docs_count": retrieved_docs_count,
                "latency_ms": int((time.perf_counter() - started_at) * 1000),
                "citations_count": len(citations),
                "top_k": effective_top_k,
                "history_turns": effective_turns,
            }
            save_trace(db, trace)
            yield serialize_sse_event({"type": "trace", "content": trace})
            yield serialize_sse_event({"type": "stream_end"})

        except Exception as e:
            yield serialize_sse_event({"type": "completed_message", "content": f"Error: {e}"})
            yield serialize_sse_event({"type": "stream_end"})

    return StreamingResponse(response_stream(), headers=headers)
