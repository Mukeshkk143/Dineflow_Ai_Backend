import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from schemas.order import PayAllOrdersRequest, PayOrderRequest, UpdateOrderStatusRequest
from services import order_service
from services.websocket_manager import ws_manager
from utils.constants import OrderStatus, UserRole
from utils.security import optional_verify_token, verify_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["orders"])


@router.get("/orders")
def get_orders(
    session_id: Optional[str] = Query(None),
    user_id: Optional[int] = Query(None),
    waiter_id: Optional[int] = Query(None),
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    if waiter_id is not None:
        return order_service.get_orders(session_id=session_id, user_id=None, waiter_id=waiter_id)

    role = current_user.get("role", "") if current_user else ""
    if role == UserRole.WAITER.value and not user_id and not session_id:
        return order_service.get_orders(
            session_id=session_id, user_id=None, waiter_id=current_user.get("id")
        )

    uid = user_id if user_id is not None else (current_user.get("id") if current_user else None)
    return order_service.get_orders(session_id=session_id, user_id=uid, waiter_id=None)


@router.post("/orders/{order_id}/accept")
async def accept_order(
    order_id: int,
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    waiter_id = (
        current_user.get("id")
        if current_user and current_user.get("role") == UserRole.WAITER.value
        else None
    )
    waiter_name = order_service.resolve_waiter_name(waiter_id)
    updated = order_service.update_order_status(
        order_id=order_id,
        status=OrderStatus.ACCEPTED.value,
        waiter_id=waiter_id,
        waiter_name=waiter_name,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Order not found")

    resolved_waiter = waiter_name or updated.get("waiter_name") or ""
    await order_service.broadcast_order_status_update(
        order_id=order_id,
        status=OrderStatus.ACCEPTED.value,
        session_id=updated.get("session_id"),
        waiter_id=waiter_id,
        waiter_name=resolved_waiter,
        message=f"Order #{order_id} has been accepted by Waiter {resolved_waiter}!",
    )
    return {
        "status": "SUCCESS",
        "message": f"Order #{order_id} accepted successfully",
        "order": updated,
    }


@router.post("/orders/{order_id}/status")
async def update_order_status(
    order_id: int,
    payload: UpdateOrderStatusRequest,
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    waiter_id = payload.waiter_id or (
        current_user.get("id")
        if current_user and current_user.get("role") == UserRole.WAITER.value
        else None
    )
    waiter_name = order_service.resolve_waiter_name(waiter_id)
    clean_status = payload.status.upper().strip()

    updated = order_service.update_order_status(
        order_id=order_id,
        status=clean_status,
        waiter_id=waiter_id,
        waiter_name=waiter_name,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Order not found")

    await order_service.broadcast_order_status_update(
        order_id=order_id,
        status=clean_status,
        session_id=updated.get("session_id"),
        waiter_id=waiter_id,
        waiter_name=waiter_name or updated.get("waiter_name"),
        message=f"Order #{order_id} status updated to {clean_status}!",
    )
    return {
        "status": "SUCCESS",
        "message": f"Order #{order_id} status updated to {clean_status}",
        "order": updated,
    }


@router.post("/orders/session/{session_id}/accept")
async def accept_session_orders(
    session_id: str,
    current_user: Optional[dict] = Depends(optional_verify_token),
):
    waiter_id = (
        current_user.get("id")
        if current_user and current_user.get("role") == UserRole.WAITER.value
        else None
    )
    waiter_name = order_service.resolve_waiter_name(waiter_id)
    affected = order_service.accept_all_session_orders(
        session_id=session_id, waiter_id=waiter_id, waiter_name=waiter_name
    )

    await order_service.broadcast_order_status_update(
        order_id=None,
        status=OrderStatus.ACCEPTED.value,
        session_id=session_id,
        waiter_id=waiter_id,
        waiter_name=waiter_name,
        message=f"All orders in session accepted by Waiter {waiter_name or ''}!",
    )
    return {
        "status": "SUCCESS",
        "affected": affected,
        "message": f"Accepted {affected} pending orders for session {session_id}",
    }


@router.post("/orders/pay-all")
@router.post("/pay-all")
async def pay_all_orders(
    payload: Optional[PayAllOrdersRequest] = None,
    current_user: dict = Depends(verify_token),
):
    uid = payload.user_id if (payload and payload.user_id is not None) else current_user.get("id")
    sess_id = payload.session_id if payload else None
    payment_mode = payload.payment_mode if payload else "cash"

    result = order_service.pay_all_orders(session_id=sess_id, user_id=uid, payment_mode=payment_mode)

    try:
        await ws_manager.broadcast_all(
            {
                "type": "ORDER_PAID",
                "user_id": uid,
                "session_id": sess_id,
                "payment_mode": payment_mode,
                "message": result.get("message"),
            }
        )
    except Exception as exc:
        logger.warning("WebSocket broadcast error on pay-all: %s", exc)

    return result


@router.post("/orders/{order_id}/pay")
async def pay_order(
    order_id: int,
    payload: Optional[PayOrderRequest] = None,
    current_user: dict = Depends(verify_token),
):
    payment_mode = payload.payment_mode if payload else "cash"
    result = order_service.pay_order(order_id=order_id, payment_mode=payment_mode)
    if not result:
        raise HTTPException(status_code=404, detail="Order not found")

    try:
        await ws_manager.broadcast_all(
            {
                "type": "ORDER_PAID",
                "order_id": order_id,
                "checkout_id": order_id,
                "session_id": result.get("session_id"),
                "payment_mode": payment_mode,
                "message": result.get("message"),
            }
        )
    except Exception as exc:
        logger.warning("WebSocket broadcast error on pay: %s", exc)

    return result


@router.delete("/orders/{order_id}")
async def delete_order(
    order_id: int,
    current_user: dict = Depends(verify_token),
):
    result = order_service.delete_order(order_id=order_id)
    if not result:
        raise HTTPException(status_code=404, detail="Order not found")

    try:
        await ws_manager.broadcast_all(
            {
                "type": "ORDER_DELETED",
                "order_id": order_id,
                "checkout_id": order_id,
                "session_id": result.get("session_id"),
                "message": result.get("message"),
            }
        )
    except Exception as exc:
        logger.warning("WebSocket broadcast error on delete: %s", exc)

    return result
