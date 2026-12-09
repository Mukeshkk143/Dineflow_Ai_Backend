import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from db.database import get_db
from db.queries import (
    create_booking_cart,
    create_order,
    create_payment,
    create_waiter_notification,
    get_dish_by_name,
    get_user_display_info,
    get_waiter_display_name,
    save_customer_agent_order,
    update_dish_stock,
)
from services.websocket_manager import ws_manager
from utils.constants import FALLBACK_DISH_IMAGE, VALID_ORDER_STATUSES

logger = logging.getLogger(__name__)


def _sync_order_items_status(
    order_items_raw: Any,
    status_clean: str,
    waiter_id: Optional[int] = None,
    waiter_name: Optional[str] = None,
) -> str:
    try:
        parsed = json.loads(order_items_raw) if isinstance(order_items_raw, str) else order_items_raw
        items = parsed if isinstance(parsed, list) else ([parsed] if isinstance(parsed, dict) else None)
        if items is None:
            return order_items_raw
        for item in items:
            if isinstance(item, dict):
                item["status"] = status_clean
                if waiter_name:
                    item["waiter_name"] = waiter_name
                if waiter_id:
                    item["waiter_id"] = waiter_id
        return json.dumps(parsed)
    except Exception:
        return order_items_raw


def _extract_order_totals(order_row: dict) -> Tuple[float, int]:
    total_paid = float(order_row.get("total_price") or 0.0)
    total_dishes = 1
    try:
        raw_det = (
            json.loads(order_row["order_items"])
            if isinstance(order_row["order_items"], str)
            else order_row["order_items"]
        )
        items = raw_det if isinstance(raw_det, list) else [raw_det]
        total_dishes = sum(
            int(it.get("amount", it.get("quantity", 1))) for it in items if isinstance(it, dict)
        )
        if total_paid <= 0.0:
            total_paid = sum(
                float(it.get("total_price", it.get("price", 250.0) * it.get("amount", 1)))
                for it in items
                if isinstance(it, dict)
            )
    except Exception:
        if total_paid <= 0.0:
            total_paid = 250.0
    return total_paid, total_dishes


def get_orders(
    session_id: Optional[str] = None,
    user_id: Optional[int] = None,
    waiter_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()

    if waiter_id:
        cursor.execute(
            """
            SELECT o.*, p.id as payment_id, p.payment_mode, p.total_paid as paid_amount, p.created_at as paid_at
            FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            WHERE o.waiter_id = ?
               OR o.waiter_id IN (SELECT id FROM waiters_table WHERE name IN (SELECT name FROM users WHERE id = ?))
               OR o.waiter_name IN (SELECT name FROM waiters_table WHERE id = ?)
               OR o.waiter_name IN (SELECT name FROM users WHERE id = ?)
            ORDER BY o.id DESC
            """,
            (waiter_id, waiter_id, waiter_id, waiter_id),
        )
        rows = [dict(r) for r in cursor.fetchall()]
        if not rows:
            cursor.execute(
                """
                SELECT o.*, p.id as payment_id, p.payment_mode, p.total_paid as paid_amount, p.created_at as paid_at
                FROM orders o
                LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
                ORDER BY o.id DESC
                """
            )
            rows = [dict(r) for r in cursor.fetchall()]
    elif session_id:
        cursor.execute(
            """
            SELECT o.*, p.id as payment_id, p.payment_mode, p.total_paid as paid_amount, p.created_at as paid_at
            FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            WHERE o.session_id = ?
            ORDER BY o.id DESC
            """,
            (session_id,),
        )
        rows = [dict(r) for r in cursor.fetchall()]
    elif user_id:
        cursor.execute(
            """
            SELECT o.*, p.id as payment_id, p.payment_mode, p.total_paid as paid_amount, p.created_at as paid_at
            FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            WHERE o.user_id = ?
               OR o.session_id IN (SELECT session_id FROM chat_sessions WHERE user_id = ?)
               OR o.customer_name IN (SELECT name FROM users WHERE id = ?)
               OR o.customer_name IN (SELECT username FROM users WHERE id = ?)
            ORDER BY o.id DESC
            """,
            (user_id, user_id, user_id, user_id),
        )
        rows = [dict(r) for r in cursor.fetchall()]
    else:
        cursor.execute(
            """
            SELECT o.*, p.id as payment_id, p.payment_mode, p.total_paid as paid_amount, p.created_at as paid_at
            FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            ORDER BY o.id DESC
            """
        )
        rows = [dict(r) for r in cursor.fetchall()]

    conn.close()

    orders: List[Dict[str, Any]] = []
    for r in rows:
        order_id = r["id"]
        raw_items = r.get("order_items")
        try:
            items_parsed = json.loads(raw_items) if isinstance(raw_items, str) else raw_items
            items = items_parsed if isinstance(items_parsed, list) else [items_parsed]
        except Exception:
            items = []

        is_paid = bool(r.get("payment_id")) or (r.get("status") == "PAID")
        payment_mode = r.get("payment_mode") if is_paid else None

        if not items:
            orders.append(
                {
                    "id": order_id,
                    "order_id": order_id,
                    "checkout_id": order_id,
                    "session_id": r["session_id"],
                    "user_id": r.get("user_id"),
                    "customer_name": r["customer_name"],
                    "created_at": r["created_at"],
                    "dish_name": "Restaurant Order",
                    "amount": 1,
                    "price": float(r.get("total_price") or 250.0),
                    "total_price": float(r.get("total_price") or 250.0),
                    "cooking_time": "15-20 mins",
                    "date": "Today",
                    "time": "Now",
                    "status": "PAID" if is_paid else (r.get("status") or "ORDERED"),
                    "is_paid": is_paid,
                    "payment_mode": payment_mode,
                    "waiter_name": r.get("waiter_name") or "Alex Rivera",
                    "waiter_id": r.get("waiter_id") or 2,
                    "image_link": FALLBACK_DISH_IMAGE,
                    "order_items": items,
                    "notes": r.get("notes"),
                }
            )
            continue

        for d in items:
            if not isinstance(d, dict):
                continue
            dish_name = d.get("dish_name") or d.get("name") or "Special Dish"
            image_link = d.get("image_link")
            d_info = None
            if not image_link or "wikimedia" not in image_link:
                d_info = get_dish_by_name(dish_name)
                if d_info and d_info.get("image_link"):
                    image_link = d_info.get("image_link")
            if not image_link:
                image_link = FALLBACK_DISH_IMAGE

            price = float(d.get("price") or (d_info.get("price") if d_info else 250.0))
            amount = int(d.get("amount") or d.get("quantity") or 1)
            total_price = float(d.get("total_price") or round(price * amount, 2))
            cooking_time = d.get("cooking_time") or (d_info.get("cooking_time") if d_info else "15-20 mins")

            orders.append(
                {
                    "id": order_id,
                    "order_id": order_id,
                    "checkout_id": order_id,
                    "session_id": r["session_id"],
                    "user_id": r.get("user_id"),
                    "customer_name": r["customer_name"],
                    "created_at": r["created_at"],
                    "dish_name": dish_name,
                    "amount": amount,
                    "price": price,
                    "total_price": total_price,
                    "cooking_time": cooking_time,
                    "date": d.get("date") or "Today",
                    "time": d.get("time") or "Now",
                    "status": "PAID" if is_paid else (d.get("status") or r.get("status") or "ORDERED"),
                    "is_paid": is_paid,
                    "payment_mode": payment_mode,
                    "waiter_name": d.get("waiter_name") or r.get("waiter_name") or "Alex Rivera",
                    "waiter_id": d.get("waiter_id") or r.get("waiter_id") or 2,
                    "image_link": image_link,
                    "order_items": items,
                    "notes": r.get("notes"),
                }
            )

    return orders


def pay_order(order_id: int, payment_mode: str = "cash") -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None

    order = dict(row)
    conn.close()

    total_paid, total_dishes = _extract_order_totals(order)
    payment_id = create_payment(
        order_id=order["id"],
        total_paid=total_paid,
        total_dishes=total_dishes,
        payment_mode=payment_mode,
        checkout_id=order["id"],
    )

    return {
        "status": "SUCCESS",
        "payment_id": payment_id,
        "order_id": order["id"],
        "checkout_id": order["id"],
        "session_id": order.get("session_id"),
        "total_paid": total_paid,
        "payment_mode": payment_mode,
        "message": f"Payment of ₹{total_paid} successfully completed via {payment_mode.upper()}!",
    }


def pay_all_orders(
    session_id: Optional[str] = None,
    user_id: Optional[int] = None,
    payment_mode: str = "cash",
) -> Dict[str, Any]:
    conn = get_db()
    cursor = conn.cursor()

    if session_id:
        cursor.execute(
            """
            SELECT o.* FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            WHERE o.session_id = ? AND p.id IS NULL AND o.status != 'PAID'
            """,
            (session_id,),
        )
    elif user_id:
        cursor.execute(
            """
            SELECT o.* FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            WHERE (o.user_id = ?
               OR o.session_id IN (SELECT session_id FROM chat_sessions WHERE user_id = ?)
               OR o.customer_name IN (SELECT name FROM users WHERE id = ?)
               OR o.customer_name IN (SELECT username FROM users WHERE id = ?))
              AND p.id IS NULL AND o.status != 'PAID'
            """,
            (user_id, user_id, user_id, user_id),
        )
    else:
        cursor.execute(
            """
            SELECT o.* FROM orders o
            LEFT JOIN payment_table p ON o.id = coalesce(p.order_id, p.checkout_id)
            WHERE p.id IS NULL AND o.status != 'PAID'
            """
        )

    unpaid_rows = [dict(r) for r in cursor.fetchall()]
    conn.close()

    if not unpaid_rows:
        return {
            "status": "INFO",
            "paid_count": 0,
            "total_paid": 0.0,
            "message": "All orders are already paid!",
        }

    paid_count = 0
    total_paid_all = 0.0
    for r in unpaid_rows:
        total_paid, total_dishes = _extract_order_totals(r)
        create_payment(
            order_id=r["id"],
            total_paid=total_paid,
            total_dishes=total_dishes,
            payment_mode=payment_mode,
            checkout_id=r["id"],
        )
        paid_count += 1
        total_paid_all += total_paid

    total_paid_all = round(total_paid_all, 2)
    return {
        "status": "SUCCESS",
        "paid_count": paid_count,
        "total_paid": total_paid_all,
        "payment_mode": payment_mode,
        "message": f"Successfully paid {paid_count} orders via {payment_mode.upper()} (Total: ₹{total_paid_all})!",
    }


def delete_order(order_id: int) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT session_id FROM orders WHERE id = ?", (order_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    session_id = row["session_id"]

    cursor.execute("DELETE FROM waiter_notifications_table WHERE order_id = ?", (order_id,))
    cursor.execute("DELETE FROM payment_table WHERE order_id = ? OR checkout_id = ?", (order_id, order_id))
    cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    conn.commit()
    conn.close()

    return {
        "status": "SUCCESS",
        "order_id": order_id,
        "checkout_id": order_id,
        "session_id": session_id,
        "message": f"Order #{order_id} removed successfully.",
    }


def update_order_status(
    order_id: int,
    status: str = "ACCEPTED",
    waiter_id: Optional[int] = None,
    waiter_name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None

    status_clean = status.upper().strip()
    if status_clean not in VALID_ORDER_STATUSES:
        status_clean = "ACCEPTED"

    updated_items_json = _sync_order_items_status(
        row["order_items"], status_clean, waiter_id=waiter_id, waiter_name=waiter_name
    )

    if waiter_id and waiter_name:
        cursor.execute(
            """
            UPDATE orders
            SET status = ?, waiter_id = ?, waiter_name = ?, order_items = ?, updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (status_clean, waiter_id, waiter_name, updated_items_json, order_id),
        )
    elif waiter_id:
        cursor.execute(
            """
            UPDATE orders
            SET status = ?, waiter_id = ?, order_items = ?, updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (status_clean, waiter_id, updated_items_json, order_id),
        )
    else:
        cursor.execute(
            """
            UPDATE orders
            SET status = ?, order_items = ?, updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (status_clean, updated_items_json, order_id),
        )

    conn.commit()
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    updated_row = dict(cursor.fetchone())
    conn.close()
    return updated_row


def accept_all_session_orders(
    session_id: str,
    waiter_id: Optional[int] = None,
    waiter_name: Optional[str] = None,
) -> int:
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT id, order_items FROM orders WHERE session_id = ? AND status = 'ORDERED'",
        (session_id,),
    )
    pending_rows = cursor.fetchall()

    for r in pending_rows:
        oid = r["id"]
        updated_items_json = _sync_order_items_status(
            r["order_items"], "ACCEPTED", waiter_id=waiter_id, waiter_name=waiter_name
        )
        if waiter_id and waiter_name:
            cursor.execute(
                """
                UPDATE orders
                SET status = 'ACCEPTED', waiter_id = ?, waiter_name = ?, order_items = ?, updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (waiter_id, waiter_name, updated_items_json, oid),
            )
        elif waiter_id:
            cursor.execute(
                """
                UPDATE orders
                SET status = 'ACCEPTED', waiter_id = ?, order_items = ?, updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (waiter_id, updated_items_json, oid),
            )
        else:
            cursor.execute(
                """
                UPDATE orders
                SET status = 'ACCEPTED', order_items = ?, updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (updated_items_json, oid),
            )

    conn.commit()
    conn.close()
    return len(pending_rows)


async def broadcast_order_status_update(
    order_id: Optional[int],
    status: str,
    session_id: Optional[str],
    waiter_id: Optional[int],
    waiter_name: Optional[str],
    message: str,
) -> None:
    ws_event = {
        "type": "ORDER_STATUS_UPDATED",
        "order_id": order_id,
        "status": status,
        "session_id": session_id,
        "waiter_id": waiter_id,
        "waiter_name": waiter_name,
        "message": message,
    }
    try:
        await ws_manager.broadcast_to_session(session_id, ws_event)
        await ws_manager.broadcast_all(ws_event)
    except Exception as exc:
        logger.warning("WebSocket broadcast error on status update: %s", exc)


def create_order_from_agent_booking(
    session_id: str,
    user_id: Optional[int],
    booking_details: Any,
    waiter_details: Optional[dict],
    final_response: str,
) -> Dict[str, Any]:
    """
    Single source of truth for persisting an AI-placed order:
    - Enriches dish image, price, cooking_time from dishes_table
    - Safely decrements stock once
    - Persists one record in orders + one waiter notification + legacy records
    """
    booking_list = booking_details if isinstance(booking_details, list) else [booking_details]
    wd = waiter_details or {}
    waiter_id = wd.get("id", 2)
    waiter_name = wd.get("name", "Alex Rivera")
    waiter_role = wd.get("role", "waiter")

    customer_name = "Guest"
    parsed_user_id: Optional[int] = None
    if user_id:
        user_row = get_user_display_info(user_id)
        if user_row:
            parsed_user_id = user_row["id"]
            customer_name = user_row.get("name") or user_row.get("username") or f"Customer_{user_id}"
        else:
            customer_name = f"Customer_{user_id}"

    order_items: List[Dict[str, Any]] = []
    grand_total = 0.0

    for bd in booking_list:
        if not bd:
            continue
        raw_dish_name = bd.get("name") or bd.get("dish_name", "") if isinstance(bd, dict) else getattr(bd, "name", "")
        amount = int(bd.get("amount", 1) if isinstance(bd, dict) else getattr(bd, "amount", 1))
        booking_date = bd.get("date", "Today") if isinstance(bd, dict) else getattr(bd, "date", "Today")
        booking_time = bd.get("time", "Now") if isinstance(bd, dict) else getattr(bd, "time", "Now")
        status = bd.get("status", "ORDERED") if isinstance(bd, dict) else getattr(bd, "status", "ORDERED")

        dish_info = get_dish_by_name(raw_dish_name)
        if dish_info:
            dish_name = dish_info.get("name", raw_dish_name)
            image_link = dish_info.get("image_link") or FALLBACK_DISH_IMAGE
            price = float(dish_info.get("price", 250.0))
            cooking_time = dish_info.get("cooking_time", "15-20 mins")
            update_dish_stock(dish_name, amount)
        else:
            dish_name = raw_dish_name
            image_link = FALLBACK_DISH_IMAGE
            price = 250.0
            cooking_time = "15-20 mins"

        item_total = round(price * amount, 2)
        grand_total += item_total

        item_card = {
            "dish_name": dish_name,
            "amount": amount,
            "date": booking_date,
            "time": booking_time,
            "status": status,
            "waiter_id": waiter_id,
            "waiter_name": waiter_name,
            "waiter_role": waiter_role,
            "image_link": image_link,
            "price": price,
            "total_price": item_total,
            "cooking_time": cooking_time,
        }
        order_items.append(item_card)

        try:
            create_booking_cart(
                name=dish_name,
                amount=amount,
                date=booking_date,
                time=booking_time,
                status=status,
                session_id=session_id,
                waiter_id=waiter_id,
                waiter_name=waiter_name,
            )
            save_customer_agent_order(
                session_id=session_id,
                final_response=final_response,
                dish_name=dish_name,
                amount=amount,
                booking_date=booking_date,
                booking_time=booking_time,
                status=status,
                waiter_id=waiter_id,
                waiter_name=waiter_name,
                waiter_role=waiter_role,
            )
        except Exception as exc:
            logger.warning("Legacy order table write failed: %s", exc)

    if not order_items:
        return {"order_id": None, "notification_id": None, "order_items": [], "order_data": None}

    grand_total = round(grand_total, 2)
    order_id = create_order(
        session_id=session_id,
        customer_name=customer_name,
        order_items=order_items,
        total_price=grand_total,
        user_id=parsed_user_id,
        waiter_id=waiter_id,
        waiter_name=waiter_name,
        status="ORDERED",
    )

    for item in order_items:
        item["id"] = order_id
        item["order_id"] = order_id

    dish_summary = ", ".join(f"{it['amount']}x {it['dish_name']}" for it in order_items)
    notif_id = create_waiter_notification(
        order_id=order_id,
        waiter_id=waiter_id,
        waiter_name=waiter_name,
        customer_name=customer_name,
        session_id=session_id,
        title=f"New Order #{order_id} Placed",
        message=f"{customer_name} placed order for {dish_summary} (Total: ₹{grand_total}). Assigned to {waiter_name}.",
        order_json=order_items,
        notification_type="NEW_ORDER",
    )

    order_data = order_items[0] if len(order_items) == 1 else order_items

    return {
        "order_id": order_id,
        "notification_id": notif_id,
        "customer_name": customer_name,
        "waiter_id": waiter_id,
        "waiter_name": waiter_name,
        "grand_total": grand_total,
        "dish_summary": dish_summary,
        "order_items": order_items,
        "order_data": order_data,
    }


async def broadcast_new_order_events(session_id: str, order_summary: Dict[str, Any]) -> None:
    order_id = order_summary.get("order_id")
    if not order_id:
        return

    waiter_event = {
        "type": "WAITER_NOTIFICATION",
        "notification_id": order_summary.get("notification_id"),
        "order_id": order_id,
        "waiter_id": order_summary.get("waiter_id"),
        "waiter_name": order_summary.get("waiter_name"),
        "customer_name": order_summary.get("customer_name"),
        "session_id": session_id,
        "title": f"🔔 New Order #{order_id} assigned to {order_summary.get('waiter_name')}",
        "message": (
            f"{order_summary.get('customer_name')} ordered {order_summary.get('dish_summary')} "
            f"(Total: ₹{order_summary.get('grand_total')})"
        ),
        "order": {
            "id": order_id,
            "order_id": order_id,
            "session_id": session_id,
            "customer_name": order_summary.get("customer_name"),
            "order_items": order_summary.get("order_items"),
            "total_price": order_summary.get("grand_total"),
            "waiter_id": order_summary.get("waiter_id"),
            "waiter_name": order_summary.get("waiter_name"),
            "status": "ORDERED",
        },
    }

    order_event = {
        "type": "ORDER_PLACED",
        "order_id": order_id,
        "session_id": session_id,
        "order": order_summary["order_items"][0],
        "order_items": order_summary["order_items"],
        "message": (
            f"Order #{order_id} for {order_summary.get('dish_summary')} successfully placed "
            f"and assigned to Waiter {order_summary.get('waiter_name')}!"
        ),
    }

    try:
        await ws_manager.broadcast_all(waiter_event)
        await ws_manager.broadcast_to_session(session_id, order_event)
        await ws_manager.broadcast_all(order_event)
    except Exception as exc:
        logger.warning("WebSocket broadcast error on new order: %s", exc)


def resolve_waiter_name(waiter_id: Optional[int]) -> Optional[str]:
    return get_waiter_display_name(waiter_id)
