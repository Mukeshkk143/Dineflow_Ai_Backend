from pydantic import BaseModel


class CreateSessionRequest(BaseModel):
    user_id: int
    role: str
    title: str = "New Chat"


class MessageRequest(BaseModel):
    session_id: str
    message: str


class Message(BaseModel):
    id: str
    sender: str
    text: str
    timestamp: str


class ChatSession(BaseModel):
    session_id: str
    user_id: int
    role: str
    title: str
    created_at: str
