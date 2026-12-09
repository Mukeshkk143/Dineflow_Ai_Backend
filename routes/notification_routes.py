from typing import Optional
from fastapi import APIRouter, Depends, Query

from services import notification_service
from utils.constants import UserRole
from utils.security import verify_token

router = APIRouter(prefix="/api/chat", tags=["notifications"])


@router.get("/notifications")
def get_notifications(
    waiter_id: Optional[int] = Query(None),
    unread_only: bool = Query(False),
    current_user: dict = Depends(verify_token),
):
    """Retrieve notifications for waiters."""
    wid = waiter_id
    if wid is None and current_user.get("role") == UserRole.WAITER.value:
        wid = current_user.get("id")
    return notification_service.list_notifications(waiter_id=wid, unread_only=unread_only)


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    current_user: dict = Depends(verify_token),
):
    """Mark a waiter notification as read."""
    return {"success": notification_service.mark_notification_read(notification_id)}
