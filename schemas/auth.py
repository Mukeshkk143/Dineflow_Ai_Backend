from typing import Optional
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str
    role: str


class User(BaseModel):
    id: int
    username: str
    role: str
    name: Optional[str] = None


class TokenResponse(BaseModel):
    success: bool
    token: str
    user: User
