from typing import Optional
from db.queries import get_waiter_notifications, mark_notification_as_read


def list_notifications(waiter_id: Optional[int] = None, unread_only: bool = False):
    return get_waiter_notifications(waiter_id=waiter_id, unread_only=unread_only)


def mark_notification_read(notification_id: int) -> bool:
    return mark_notification_as_read(notification_id)
