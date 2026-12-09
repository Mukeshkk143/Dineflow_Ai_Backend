from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from schemas.chat import CreateSessionRequest, MessageRequest
from services import chat_service
from utils.constants import UserRole
from utils.security import optional_verify_token, verify_token

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/sessions")
def create_session(
    payload: CreateSessionRequest,
    current_user: dict = Depends(verify_token),
):
    return chat_service.create_new_session(payload.user_id, payload.role, payload.title)


@router.get("/sessions")
def list_sessions(
    user_id: int = Query(...),
    role: Optional[str] = Query(None),
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    user_role = role or (current_user.get("role") if current_user else None)
    return chat_service.get_user_sessions(user_id=user_id, role=user_role)


@router.get("/customer-sessions")
def get_customer_sessions(
    waiter_id: Optional[int] = Query(None),
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    target_waiter_id = waiter_id or (
        current_user.get("id")
        if current_user and current_user.get("role") == UserRole.WAITER.value
        else None
    )
    return chat_service.get_ordered_customer_sessions(waiter_id=target_waiter_id)


@router.get("/sessions/{session_id}/messages")
def get_messages(
    session_id: str,
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    if not chat_service.get_session_by_id(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    return chat_service.get_session_messages(session_id)


@router.post("/message")
async def send_message(
    payload: MessageRequest,
    role: Optional[str] = Query(None),
    current_user: dict = Depends(verify_token),
):
    user_role = role or current_user.get("role", UserRole.CUSTOMER.value)
    user_id = current_user.get("id")
    return await chat_service.process_chat_message(payload, role=user_role, user_id=user_id)
