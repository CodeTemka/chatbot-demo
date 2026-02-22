import json
from typing import Dict, List

import fastapi
from fastapi import Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from .util import ChatRequest

router = fastapi.APIRouter()
templates = Jinja2Templates(directory="api/templates")


def serialize_sse_event(data: Dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def to_openai_messages(chat_request: ChatRequest) -> List[Dict]:
    return [{"role": m.role, "content": m.content} for m in chat_request.messages]


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/chat-config")
async def chat_config(request: Request):
    return {
        "chat_model": request.app.state.chat_model,
        "rag_available": getattr(request.app.state, "search_helper", None) is not None,
    }


@router.post("/chat")
async def chat(chat_request: ChatRequest, request: Request):
    openai_client = request.app.state.openai_client
    model = request.app.state.chat_model
    search_helper = getattr(request.app.state, "search_helper", None)

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "Content-Type": "text/event-stream",
    }

    async def response_stream():
        user_messages = to_openai_messages(chat_request)
        accumulated = ""
        citations = []
        context = ""
        rag_used = False

        try:
            if not user_messages:
                yield serialize_sse_event({"type": "completed_message", "content": "Error: No messages provided."})
                yield serialize_sse_event({"type": "stream_end"})
                return

            user_query = user_messages[-1]["content"]
            if not user_query or not str(user_query).strip():
                yield serialize_sse_event({"type": "completed_message", "content": "Error: Empty user message."})
                yield serialize_sse_event({"type": "stream_end"})
                return

            # Try RAG, but DO NOT fail if it returns nothing
            if search_helper is not None:
                try:
                    docs = search_helper.retrieve(user_query, k=5)
                    context = search_helper.build_context(docs)
                    citations = search_helper.build_citations(docs)

                    if context.strip():
                        rag_used = True
                    else:
                        # No usable context found -> fall back to normal chat
                        rag_used = False
                        context = ""
                        citations = []
                except Exception as e:
                    # Retrieval failed -> fall back to normal chat
                    rag_used = False
                    context = ""
                    citations = []
                    # Optional: send a debug event to the client (safe, no crash)
                    yield serialize_sse_event({"type": "rag_warning", "content": f"RAG failed, using fallback: {e}"})

            # Build system prompt
            if rag_used:
                system_prompt = (
                    "You are a helpful assistant. Use the provided context to answer. "
                    "If the context is insufficient, say you don't have enough information.\n\n"
                    f"Context:\n{context}"
                )
            else:
                system_prompt = (
                    "You are a helpful assistant. "
                    "If you don't know the answer, say you don't know."
                )

            messages = [{"role": "system", "content": system_prompt}] + user_messages

            # Stream response from model
            stream = openai_client.chat.completions.create(
                model=model,
                messages=messages,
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

            # Completed text
            yield serialize_sse_event({"type": "completed_message", "content": accumulated})

            # Send citations only if RAG succeeded and we have citations
            if rag_used and citations:
                yield serialize_sse_event({"type": "citations", "content": citations})

            # Optional: tell the UI whether RAG was used
            yield serialize_sse_event({"type": "rag_used", "content": rag_used})

            yield serialize_sse_event({"type": "stream_end"})

        except Exception as e:
            yield serialize_sse_event({"type": "completed_message", "content": f"Error: {e}"})
            yield serialize_sse_event({"type": "stream_end"})

    return StreamingResponse(response_stream(), headers=headers)
