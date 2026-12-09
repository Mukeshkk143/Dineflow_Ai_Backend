import json
from typing import Any, Dict, List, Optional, Union
from db.database import get_db


def get_user_by_username_and_role(username: str, role: str) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, username, password, role, name FROM users WHERE username = ? AND role = ?",
        (username.strip().lower(), role.strip().lower()),
    )
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_display_info(user_id: Union[int, str]) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, username, role FROM users WHERE id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_waiter_display_name(waiter_id: Optional[int]) -> Optional[str]:
    if not waiter_id:
        return None
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT name, username FROM users WHERE id = ?", (waiter_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("SELECT name FROM waiters_table WHERE id = ?", (waiter_id,))
        row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    row_dict = dict(row)
    return row_dict.get("name") or row_dict.get("username")


def get_all_waiter_users() -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, username, role, name FROM users WHERE role = 'waiter' AND username != 'waiter'")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def get_all_waiters() -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM waiters_table ORDER BY id ASC")
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows


def get_all_dishes() -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM dishes_table ORDER BY id ASC")
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows


def get_dish_by_id(dish_id: int) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM dishes_table WHERE id = ?", (dish_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def get_dish_by_name(dish_name: str) -> Optional[Dict[str, Any]]:
    if not dish_name:
        return None
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM dishes_table WHERE LOWER(name) = LOWER(?) LIMIT 1",
        (dish_name.strip(),),
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            "SELECT * FROM dishes_table WHERE LOWER(name) LIKE LOWER(?) LIMIT 1",
            (f"%{dish_name.strip()}%",),
        )
        row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def update_dish_stock(dish_name: str, amount: int) -> bool:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE dishes_table
        SET total_available = MAX(0, total_available - ?)
        WHERE LOWER(name) = LOWER(?) OR LOWER(name) LIKE LOWER(?)
        """,
        (amount, dish_name.strip(), f"%{dish_name.strip()}%"),
    )
    conn.commit()
    conn.close()
    return True


def create_order(
    session_id: str,
    customer_name: str,
    order_items: Union[str, list, dict],
    total_price: float = 0.0,
    user_id: Optional[int] = None,
    waiter_id: Optional[int] = None,
    waiter_name: Optional[str] = None,
    status: str = "ORDERED",
    notes: Optional[str] = None,
) -> int:
    conn = get_db()
    cursor = conn.cursor()

    if not isinstance(order_items, str):
        items_json = json.dumps(order_items)
        items_list = order_items if isinstance(order_items, list) else [order_items]
    else:
        items_json = order_items
        try:
            parsed = json.loads(order_items)
            items_list = parsed if isinstance(parsed, list) else [parsed]
        except Exception:
            items_list = []

    if total_price <= 0.0 and items_list:
        calculated_total = 0.0
        for it in items_list:
            if isinstance(it, dict):
                p = float(it.get("price", 0.0))
                qty = int(it.get("amount", it.get("quantity", 1)))
                calculated_total += p * qty
        if calculated_total > 0.0:
            total_price = round(calculated_total, 2)

    cursor.execute(
        """
        INSERT INTO orders (session_id, user_id, customer_name, order_items, total_price, status, waiter_id, waiter_name, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (session_id, user_id, customer_name, items_json, total_price, status, waiter_id, waiter_name, notes),
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return order_id


def get_order_by_id(order_id: int) -> Optional[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    res = dict(row)
    try:
        res["order_items_parsed"] = json.loads(res["order_items"])
    except Exception:
        res["order_items_parsed"] = []
    return res


def create_payment(
    order_id: int,
    total_paid: float,
    total_dishes: int,
    payment_mode: str = "cash",
    checkout_id: Optional[int] = None,
) -> int:
    conn = get_db()
    cursor = conn.cursor()
    chk_id = checkout_id if checkout_id is not None else order_id
    cursor.execute(
        "INSERT INTO payment_table (order_id, checkout_id, total_paid, total_dishes, payment_mode) VALUES (?, ?, ?, ?, ?)",
        (order_id, chk_id, total_paid, total_dishes, payment_mode),
    )
    payment_id = cursor.lastrowid
    cursor.execute(
        "UPDATE orders SET status = 'PAID', updated_at = datetime('now', 'localtime') WHERE id = ?",
        (order_id,),
    )
    conn.commit()
    conn.close()
    return payment_id


def create_waiter_notification(
    order_id: int,
    waiter_id: Optional[int],
    waiter_name: Optional[str],
    customer_name: str,
    session_id: str,
    title: str,
    message: str,
    order_json: Union[str, dict, list],
    notification_type: str = "NEW_ORDER",
) -> int:
    conn = get_db()
    cursor = conn.cursor()
    order_str = json.dumps(order_json) if not isinstance(order_json, str) else order_json
    cursor.execute(
        """
        INSERT INTO waiter_notifications_table (
            order_id, waiter_id, waiter_name, customer_name, session_id, notification_type, title, message, order_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (order_id, waiter_id, waiter_name, customer_name, session_id, notification_type, title, message, order_str),
    )
    notif_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return notif_id


def get_waiter_notifications(waiter_id: Optional[int] = None, unread_only: bool = False) -> List[Dict[str, Any]]:
    conn = get_db()
    cursor = conn.cursor()
    query = "SELECT * FROM waiter_notifications_table WHERE 1=1"
    params = []
    if waiter_id is not None:
        query += " AND (waiter_id = ? OR waiter_id IS NULL)"
        params.append(waiter_id)
    if unread_only:
        query += " AND is_read = 0"
    query += " ORDER BY id DESC LIMIT 50"
    cursor.execute(query, tuple(params))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    for r in rows:
        if r.get("order_json"):
            try:
                r["order_data"] = json.loads(r["order_json"])
            except Exception:
                r["order_data"] = None
    return rows


def mark_notification_as_read(notification_id: int) -> bool:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE waiter_notifications_table SET is_read = 1 WHERE id = ?", (notification_id,))
    conn.commit()
    conn.close()
    return True


def create_booking_cart(
    name: str,
    amount: int,
    date: str,
    time: str,
    status: str = "ORDERED",
    session_id: Optional[str] = None,
    waiter_id: Optional[int] = None,
    waiter_name: Optional[str] = None,
) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO booking_cart_table (session_id, name, amount, date, time, status, waiter_id, waiter_name)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (session_id, name, amount, date, time, status, waiter_id, waiter_name),
    )
    booking_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return booking_id


def save_customer_agent_order(
    session_id: str,
    final_response: str,
    dish_name: str,
    amount: int,
    booking_date: str,
    booking_time: str,
    status: str = "ORDERED",
    waiter_id: Optional[int] = None,
    waiter_name: Optional[str] = None,
    waiter_role: str = "waiter",
) -> int:
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO customer_agent_orders_table (
            session_id, final_response, dish_name, amount, booking_date, booking_time, status, waiter_id, waiter_name, waiter_role
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (session_id, final_response, dish_name, amount, booking_date, booking_time, status, waiter_id, waiter_name, waiter_role),
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return order_id


def execute_readonly_select(query: str) -> List[Dict[str, Any]]:
    """Execute a validated SELECT query against SQLite."""
    clean_query = query.strip().upper()
    if not clean_query.startswith("SELECT"):
        raise ValueError("Only SELECT queries are permitted")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(query)
    result = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return result
