import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Optional, Union

from db.database import get_db
from db.queries import get_waiter_display_name
from schemas.agent import ChatRequest
from schemas.chat import MessageRequest
from services.websocket_manager import ws_manager
from utils.constants import WELCOME_MESSAGES

logger = logging.getLogger(__name__)


def create_new_session(user_id: int, role: str, title: str = "New Chat"):
    session_id = str(uuid.uuid4())[:8]
    created_at = datetime.now().strftime("%b %d, %Y %I:%M %p")
    time_str = datetime.now().strftime("%I:%M %p")

    welcome_text = WELCOME_MESSAGES.get(
        role.lower(), "Welcome to DineFlow AI! How can I help you today?"
    )

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO chat_sessions (session_id, user_id, role, title, created_at) VALUES (?, ?, ?, ?, ?)",
        (session_id, user_id, role, title, created_at),
    )

    msg_id = str(uuid.uuid4())[:8]
    cursor.execute(
        "INSERT INTO chat_messages (id, session_id, sender, text, timestamp) VALUES (?, ?, ?, ?, ?)",
        (msg_id, session_id, "bot", welcome_text, time_str),
    )
    conn.commit()
    conn.close()

    return {
        "session_id": session_id,
        "user_id": user_id,
        "role": role,
        "title": title,
        "created_at": created_at,
        "messages": [
            {
                "id": msg_id,
                "sender": "bot",
                "text": welcome_text,
                "timestamp": time_str,
            }
        ],
    }


def get_ordered_customer_sessions(waiter_id: Optional[int] = None):
    conn = get_db()
    cursor = conn.cursor()

    if waiter_id is not None:
        cursor.execute(
            """
            SELECT DISTINCT
                o.session_id, o.user_id, o.customer_name, o.status as order_status,
                o.total_price, o.order_items, o.waiter_id, o.waiter_name,
                o.id as order_id, o.created_at as order_created_at
            FROM orders o
            WHERE o.waiter_id = ?
               OR o.waiter_id IN (SELECT id FROM waiters_table WHERE name IN (SELECT name FROM users WHERE id = ?))
               OR o.waiter_name IN (SELECT name FROM waiters_table WHERE id = ?)
               OR o.waiter_name IN (SELECT name FROM users WHERE id = ?)
            ORDER BY o.id DESC
            """,
            (waiter_id, waiter_id, waiter_id, waiter_id),
        )
        order_rows = cursor.fetchall()
        if not order_rows:
            cursor.execute(
                """
                SELECT DISTINCT
                    o.session_id, o.user_id, o.customer_name, o.status as order_status,
                    o.total_price, o.order_items, o.waiter_id, o.waiter_name,
                    o.id as order_id, o.created_at as order_created_at
                FROM orders o
                ORDER BY o.id DESC
                """
            )
            order_rows = cursor.fetchall()
    else:
        cursor.execute(
            """
            SELECT DISTINCT
                o.session_id, o.user_id, o.customer_name, o.status as order_status,
                o.total_price, o.order_items, o.waiter_id, o.waiter_name,
                o.id as order_id, o.created_at as order_created_at
            FROM orders o
            ORDER BY o.id DESC
            """
        )
        order_rows = cursor.fetchall()

    sessions = []
    seen_sessions = set()

    for r in order_rows:
        s_id = r["session_id"]
        if not s_id or s_id in seen_sessions:
            continue
        seen_sessions.add(s_id)

        cursor.execute(
            "SELECT sender, text, timestamp FROM chat_messages WHERE session_id = ? ORDER BY rowid DESC LIMIT 1",
            (s_id,),
        )
        last_msg = cursor.fetchone()

        items_summary = []
        try:
            raw_items = r["order_items"]
            parsed_items = json.loads(raw_items) if isinstance(raw_items, str) else raw_items
            items_list = parsed_items if isinstance(parsed_items, list) else [parsed_items]
            for it in items_list:
                if isinstance(it, dict):
                    name = it.get("dish_name") or it.get("name") or "Dish"
                    qty = it.get("amount") or it.get("quantity") or 1
                    items_summary.append(f"{name} x{qty}")
        except Exception:
            pass

        dishes_text = ", ".join(items_summary) if items_summary else "Ordered items"

        sessions.append(
            {
                "session_id": s_id,
                "user_id": r["user_id"],
                "customer_name": r["customer_name"],
                "role": "customer",
                "title": f"🍽️ {r['customer_name']} (Order #{r['order_id']})",
                "order_id": r["order_id"],
                "order_status": r["order_status"],
                "total_price": r["total_price"],
                "dishes_summary": dishes_text,
                "created_at": r["order_created_at"],
                "last_message": last_msg["text"] if last_msg else f"Order placed: {dishes_text}",
                "last_message_sender": last_msg["sender"] if last_msg else "bot",
                "last_message_time": last_msg["timestamp"] if last_msg else "",
                "waiter_id": r["waiter_id"],
                "waiter_name": r["waiter_name"],
                "is_customer_order": True,
            }
        )

    conn.close()
    return sessions


def get_user_sessions(user_id: int, role: Optional[str] = None):
    conn = get_db()
    cursor = conn.cursor()

    if not role:
        cursor.execute("SELECT role FROM users WHERE id = ?", (user_id,))
        u = cursor.fetchone()
        role = u["role"] if u else "customer"

    sessions = []
    if role == "waiter":
        sessions.extend(get_ordered_customer_sessions(waiter_id=user_id))

    cursor.execute(
        "SELECT session_id, user_id, role, title, created_at FROM chat_sessions WHERE user_id = ? ORDER BY rowid DESC",
        (user_id,),
    )
    rows = cursor.fetchall()

    for r in rows:
        if any(s["session_id"] == r["session_id"] for s in sessions):
            continue
        cursor.execute(
            "SELECT text FROM chat_messages WHERE session_id = ? ORDER BY rowid DESC LIMIT 1",
            (r["session_id"],),
        )
        last_msg = cursor.fetchone()
        sessions.append(
            {
                "session_id": r["session_id"],
                "user_id": r["user_id"],
                "role": r["role"],
                "title": r["title"],
                "created_at": r["created_at"],
                "last_message": last_msg["text"] if last_msg else "",
                "is_customer_order": False,
            }
        )

    conn.close()
    return sessions


def get_session_by_id(session_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT session_id, user_id, role, title, created_at FROM chat_sessions WHERE session_id = ?",
        (session_id,),
    )
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_session_messages(session_id: str):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, sender, text, timestamp, order_data FROM chat_messages WHERE session_id = ? ORDER BY rowid ASC",
        (session_id,),
    )
    rows = cursor.fetchall()
    conn.close()

    messages = []
    for r in rows:
        order_dict = None
        if "order_data" in r.keys() and r["order_data"]:
            try:
                order_dict = json.loads(r["order_data"])
            except Exception:
                order_dict = None
        messages.append(
            {
                "id": r["id"],
                "sender": r["sender"],
                "text": r["text"],
                "timestamp": r["timestamp"],
                "order": order_dict,
            }
        )
    return messages


def add_message(
    session_id: str,
    sender: str,
    text: str,
    order_data: Optional[Union[dict, list, str]] = None,
):
    msg_id = str(uuid.uuid4())[:8]
    time_str = datetime.now().strftime("%I:%M %p")
    order_str = (
        json.dumps(order_data)
        if order_data is not None and not isinstance(order_data, str)
        else order_data
    )

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO chat_messages (id, session_id, sender, text, timestamp, order_data) VALUES (?, ?, ?, ?, ?, ?)",
        (msg_id, session_id, sender, text, time_str, order_str),
    )

    if sender == "user":
        cursor.execute("SELECT title FROM chat_sessions WHERE session_id = ?", (session_id,))
        curr_session = cursor.fetchone()
        if curr_session and curr_session["title"] == "New Chat":
            new_title = text[:28] + ("..." if len(text) > 28 else "")
            cursor.execute(
                "UPDATE chat_sessions SET title = ? WHERE session_id = ?", (new_title, session_id)
            )

    conn.commit()
    conn.close()

    parsed_order = None
    if order_str:
        try:
            parsed_order = json.loads(order_str)
        except Exception:
            parsed_order = order_str

    return {
        "id": msg_id,
        "sender": sender,
        "text": text,
        "timestamp": time_str,
        "order": parsed_order,
    }


async def process_chat_message(data: MessageRequest, role: str = "customer", user_id: Optional[int] = None):
    from ai.orchestrator import Orchestrator
    from services.order_service import broadcast_new_order_events, create_order_from_agent_booking

    user_msg = data.message
    session_id = data.session_id
    role = (role or "customer").lower()

    session = get_session_by_id(session_id)
    session_role = session.get("role", "customer").lower() if session else "customer"

    is_direct_waiter_chat = (
        role == "waiter"
        and session_role == "customer"
        and not (user_msg.startswith("@ai") or user_msg.startswith("/ai"))
    )

    if is_direct_waiter_chat:
        waiter_name = get_waiter_display_name(user_id) or "Waiter"
        saved_waiter_msg = add_message(session_id=session_id, sender="waiter", text=user_msg)

        ws_event = {
            "type": "CHAT_MESSAGE",
            "session_id": session_id,
            "message": saved_waiter_msg,
            "sender": "waiter",
            "waiter_name": waiter_name,
            "waiter_id": user_id,
        }
        try:
            await ws_manager.broadcast_to_session(session_id, ws_event)
            await ws_manager.broadcast_all(ws_event)
        except Exception as exc:
            logger.warning("WebSocket broadcast error on waiter chat: %s", exc)

        return {
            "user_message": user_msg,
            "bot_message": saved_waiter_msg,
            "sender": "waiter",
            "waiter_name": waiter_name,
        }

    clean_prompt = user_msg[3:].strip() if user_msg.startswith(("@ai", "/ai")) else user_msg

    orchestrator = Orchestrator()
    chat_request = ChatRequest(
        prompt=clean_prompt,
        role=role,
        user_id=str(user_id) if user_id is not None else "",
        session_id=session_id,
    )
    response = orchestrator.invoke_orchestrator(chat_request)

    bot_msg = response.get("final_response", "")
    booking_details = response.get("booking_details")
    waiter_details = response.get("waiter_details")

    order_data = None
    if booking_details:
        order_summary = create_order_from_agent_booking(
            session_id=session_id,
            user_id=user_id,
            booking_details=booking_details,
            waiter_details=waiter_details,
            final_response=bot_msg,
        )
        order_data = order_summary.get("order_data")
        if order_summary.get("order_id"):
            asyncio.create_task(broadcast_new_order_events(session_id, order_summary))

    saved_user_msg = add_message(session_id, sender="user", text=user_msg)
    saved_bot_msg = add_message(session_id, sender="bot", text=bot_msg, order_data=order_data)

    try:
        await ws_manager.broadcast_to_session(
            session_id,
            {
                "type": "CHAT_MESSAGE",
                "session_id": session_id,
                "message": saved_user_msg,
                "sender": "user",
            },
        )
        await ws_manager.broadcast_to_session(
            session_id,
            {
                "type": "CHAT_MESSAGE",
                "session_id": session_id,
                "message": saved_bot_msg,
                "sender": "bot",
            },
        )
    except Exception as exc:
        logger.warning("WebSocket broadcast error on chat response: %s", exc)

    return {
        "user_message": user_msg,
        "bot_message": saved_bot_msg,
    }
