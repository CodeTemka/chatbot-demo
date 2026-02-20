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

        try:
            # RAG retrieval (optional). If retrieval fails (for example 403 from
            # Azure AI Search or embeddings), continue without RAG context.
            if search_helper and user_messages:
                user_query = user_messages[-1]["content"]
                try:
                    docs = search_helper.retrieve(user_query, k=5)
                    context = search_helper.build_context(docs)
                    citations = search_helper.build_citations(docs)
                except Exception:
                    context = ""
                    citations = []

            # Build final messages with system instruction
            if context:
                system_prompt = (
                    "You are a helpful assistant. Use the provided context to answer. "
                    "If context is insufficient, say so.\n\n"
                    f"Context:\n{context}"
                )
            else:
                system_prompt = "You are a helpful assistant."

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

            # Send citations as separate event
            if citations:
                yield serialize_sse_event({"type": "citations", "content": citations})

            yield serialize_sse_event({"type": "stream_end"})

        except Exception as e:
            yield serialize_sse_event({"type": "completed_message", "content": f"Error: {e}"})
            yield serialize_sse_event({"type": "stream_end"})

    return StreamingResponse(response_stream(), headers=headers)
