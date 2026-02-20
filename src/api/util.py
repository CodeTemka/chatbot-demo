from pydantic import BaseModel

class Message(BaseModel):
    role: str = "user"
    content: str

class ChatRequest(BaseModel):
    messages: list[Message]