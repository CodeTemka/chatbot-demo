import json
import os
import time
from uuid import uuid4
from typing import Dict, List

import fastapi
from fastapi import Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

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
    }


@router.post("/chat/reset")
async def reset_chat(reset_request: ResetRequest, request: Request):
    conversation_id = (reset_request.conversation_id or "").strip()
    conversations = request.app.state.conversations

    if conversation_id and conversation_id in conversations:
        del conversations[conversation_id]

    return {"status": "ok"}


@router.post("/chat")
async def chat(chat_request: ChatRequest, request: Request):
    openai_client = request.app.state.openai_client
    model = request.app.state.chat_model
    search_helper = getattr(request.app.state, "search_helper", None)
    max_turns = int(os.getenv("CHAT_HISTORY_TURNS", "8"))
    conversations = request.app.state.conversations
    retrieval_mode = getattr(request.app.state, "retrieval_mode", "hybrid")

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
            history = conversations.get(conversation_id, [])
            history.append(latest_user_message)
            history = trim_to_last_turns(history, max_turns=max_turns)
            conversations[conversation_id] = history

            yield serialize_sse_event({"type": "conversation_id", "content": conversation_id})

            user_query = latest_user_message["content"]

            if search_helper is not None:
                try:
                    docs = search_helper.retrieve(user_query, k=5)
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
            updated_history = conversations.get(conversation_id, [])
            updated_history.append(assistant_message)
            updated_history = trim_to_last_turns(updated_history, max_turns=max_turns)
            conversations[conversation_id] = updated_history

            yield serialize_sse_event({"type": "completed_message", "content": accumulated})

            if rag_used and citations:
                yield serialize_sse_event({"type": "citations", "content": citations})

            yield serialize_sse_event({"type": "rag_used", "content": rag_used})
            yield serialize_sse_event({
                "type": "trace",
                "content": {
                    "conversation_id": conversation_id,
                    "retrieval_mode": retrieval_mode,
                    "rag_used": rag_used,
                    "retrieved_docs_count": retrieved_docs_count,
                    "latency_ms": int((time.perf_counter() - started_at) * 1000),
                    "citations_count": len(citations),
                },
            })
            yield serialize_sse_event({"type": "stream_end"})

        except Exception as e:
            yield serialize_sse_event({"type": "completed_message", "content": f"Error: {e}"})
            yield serialize_sse_event({"type": "stream_end"})

    return StreamingResponse(response_stream(), headers=headers)
