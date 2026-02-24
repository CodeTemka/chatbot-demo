from typing import Optional

from pydantic import BaseModel


class Message(BaseModel):
    role: str = "user"
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]
    conversation_id: Optional[str] = None
    retrieval_mode: Optional[str] = None
    top_k: Optional[int] = None
    history_turns: Optional[int] = None
    assistant_style: Optional[str] = None


class ResetRequest(BaseModel):
    conversation_id: Optional[str] = None
