import sqlite3
from config.env import settings
from db.seed import SEED_DISHES, SEED_WAITERS, get_seed_users
from utils.security import hash_password


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(settings.DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_db()
    cursor = conn.cursor()

    # 1. Users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            name TEXT
        )
    """)

    # 2. Chat sessions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_sessions (
            session_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # 3. Chat messages table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            text TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            order_data TEXT
        )
    """)
    try:
        cursor.execute("ALTER TABLE chat_messages ADD COLUMN order_data TEXT")
    except Exception:
        pass

    # 4. Dishes table + compatibility views/triggers
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dishes_table (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            total_available INTEGER NOT NULL DEFAULT 20,
            type TEXT NOT NULL CHECK(lower(type) IN ('half', 'full')),
            image_link TEXT NOT NULL,
            price REAL NOT NULL,
            cooking_time TEXT NOT NULL
        )
    """)
    cursor.execute("CREATE VIEW IF NOT EXISTS dishes AS SELECT * FROM dishes_table")
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS dishes_insert INSTEAD OF INSERT ON dishes
        BEGIN
            INSERT INTO dishes_table (name, total_available, type, image_link, price, cooking_time)
            VALUES (new.name, new.total_available, new.type, new.image_link, new.price, new.cooking_time);
        END;
    """)
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS dishes_update INSTEAD OF UPDATE ON dishes
        BEGIN
            UPDATE dishes_table SET
                name = new.name,
                total_available = new.total_available,
                type = new.type,
                image_link = new.image_link,
                price = new.price,
                cooking_time = new.cooking_time
            WHERE id = old.id;
        END;
    """)
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS dishes_delete INSTEAD OF DELETE ON dishes
        BEGIN
            DELETE FROM dishes_table WHERE id = old.id;
        END;
    """)

    # 5. Waiters table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS waiters_table (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'waiter'
        )
    """)
    cursor.execute("CREATE VIEW IF NOT EXISTS waiters AS SELECT * FROM waiters_table")
    cursor.execute("CREATE VIEW IF NOT EXISTS waiter_details AS SELECT * FROM waiters_table")
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS waiters_insert INSTEAD OF INSERT ON waiters
        BEGIN
            INSERT INTO waiters_table (name, role)
            VALUES (new.name, coalesce(new.role, 'waiter'));
        END;
    """)

    # 6. Orders table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            user_id INTEGER,
            customer_name TEXT NOT NULL,
            order_items TEXT NOT NULL,
            total_price REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'ORDERED' CHECK(status IN ('ORDERED', 'ACCEPTED', 'PREPARING', 'READY', 'SERVED', 'PAID', 'CANCELLED')),
            waiter_id INTEGER,
            waiter_name TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (waiter_id) REFERENCES waiters_table(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Migrate legacy tables if present
    for legacy_name in ("orders_table", "checkout_table"):
        try:
            cursor.execute("SELECT type FROM sqlite_master WHERE name=?", (legacy_name,))
            tbl_info = cursor.fetchone()
            if tbl_info:
                if tbl_info["type"] == "table" and legacy_name == "orders_table":
                    cursor.execute(
                        "SELECT id, session_id, user_id, customer_name, order_items, total_price, status, waiter_id, waiter_name, notes, created_at, updated_at FROM orders_table"
                    )
                    for old_row in cursor.fetchall():
                        cursor.execute(
                            """
                            INSERT OR IGNORE INTO orders (id, session_id, user_id, customer_name, order_items, total_price, status, waiter_id, waiter_name, notes, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            tuple(old_row),
                        )
                    cursor.execute("DROP TABLE orders_table")
                elif tbl_info["type"] == "table" and legacy_name == "checkout_table":
                    cursor.execute("SELECT id, session_id, customer_name, dishes_details, created_at FROM checkout_table")
                    for old_row in cursor.fetchall():
                        cursor.execute(
                            """
                            INSERT OR IGNORE INTO orders (id, session_id, customer_name, order_items, created_at)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (old_row["id"], old_row["session_id"], old_row["customer_name"], old_row["dishes_details"], old_row["created_at"]),
                        )
                    cursor.execute("DROP TABLE checkout_table")
                elif tbl_info["type"] == "view":
                    cursor.execute(f"DROP VIEW {legacy_name}")
        except Exception:
            pass

    # 7. Waiter notifications table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS waiter_notifications_table (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            waiter_id INTEGER,
            waiter_name TEXT,
            customer_name TEXT,
            session_id TEXT,
            notification_type TEXT NOT NULL DEFAULT 'NEW_ORDER',
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            order_json TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (order_id) REFERENCES orders(id),
            FOREIGN KEY (waiter_id) REFERENCES waiters_table(id)
        )
    """)
    cursor.execute("CREATE VIEW IF NOT EXISTS waiter_notifications AS SELECT * FROM waiter_notifications_table")
    cursor.execute("CREATE VIEW IF NOT EXISTS notifications AS SELECT * FROM waiter_notifications_table")

    # 8. Payment table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payment_table (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            checkout_id INTEGER,
            total_paid REAL NOT NULL,
            total_dishes INTEGER NOT NULL,
            payment_mode TEXT NOT NULL DEFAULT 'cash',
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    """)
    try:
        cursor.execute("ALTER TABLE payment_table ADD COLUMN order_id INTEGER")
    except Exception:
        pass
    try:
        cursor.execute("UPDATE payment_table SET order_id = checkout_id WHERE order_id IS NULL AND checkout_id IS NOT NULL")
    except Exception:
        pass
    cursor.execute("CREATE VIEW IF NOT EXISTS payment AS SELECT * FROM payment_table")
    cursor.execute("CREATE VIEW IF NOT EXISTS payments AS SELECT * FROM payment_table")
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS payment_insert INSTEAD OF INSERT ON payment
        BEGIN
            INSERT INTO payment_table (order_id, checkout_id, total_paid, total_dishes, payment_mode, created_at)
            VALUES (
                coalesce(new.order_id, new.checkout_id),
                coalesce(new.checkout_id, new.order_id),
                new.total_paid,
                new.total_dishes,
                coalesce(new.payment_mode, 'cash'),
                coalesce(new.created_at, datetime('now', 'localtime'))
            );
        END;
    """)

    # 9. Booking cart table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS booking_cart_table (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            name TEXT NOT NULL,
            amount INTEGER NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'ORDERED' CHECK(status IN ('OUT_OF_STOCK', 'ORDERED', 'ORDER_ACCEPTED', 'ORDER_CANCELLED')),
            waiter_id INTEGER,
            waiter_name TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (waiter_id) REFERENCES waiters_table(id)
        )
    """)
    cursor.execute("CREATE VIEW IF NOT EXISTS booking_cart AS SELECT * FROM booking_cart_table")
    cursor.execute("CREATE VIEW IF NOT EXISTS booking_cart_details AS SELECT * FROM booking_cart_table")
    cursor.execute("CREATE VIEW IF NOT EXISTS bookings AS SELECT * FROM booking_cart_table")
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS booking_cart_insert INSTEAD OF INSERT ON booking_cart
        BEGIN
            INSERT INTO booking_cart_table (session_id, name, amount, date, time, status, waiter_id, waiter_name, created_at)
            VALUES (
                new.session_id, new.name, new.amount, new.date, new.time,
                coalesce(new.status, 'ORDERED'), new.waiter_id, new.waiter_name,
                coalesce(new.created_at, datetime('now', 'localtime'))
            );
        END;
    """)

    # 10. Customer agent orders table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customer_agent_orders_table (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            final_response TEXT NOT NULL,
            dish_name TEXT NOT NULL,
            amount INTEGER NOT NULL,
            booking_date TEXT NOT NULL,
            booking_time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'ORDERED' CHECK(status IN ('OUT_OF_STOCK', 'ORDERED', 'ORDER_ACCEPTED', 'ORDER_CANCELLED')),
            waiter_id INTEGER,
            waiter_name TEXT,
            waiter_role TEXT DEFAULT 'waiter',
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (waiter_id) REFERENCES waiters_table(id)
        )
    """)
    cursor.execute("CREATE VIEW IF NOT EXISTS customer_agent_orders AS SELECT * FROM customer_agent_orders_table")
    cursor.execute("CREATE VIEW IF NOT EXISTS customer_agent_schema_table AS SELECT * FROM customer_agent_orders_table")

    # Seed users & upgrade legacy plaintext passwords
    hashed_pwd = hash_password("123")
    cursor.executemany(
        "INSERT OR IGNORE INTO users (username, password, role, name) VALUES (?, ?, ?, ?)",
        get_seed_users(hashed_pwd),
    )
    cursor.execute("SELECT id, password FROM users")
    for row in cursor.fetchall():
        pwd = row["password"]
        if not (pwd.startswith("$2b$") or pwd.startswith("$2a$")):
            cursor.execute("UPDATE users SET password = ? WHERE id = ?", (hash_password(pwd), row["id"]))

    # Seed dishes & waiters
    cursor.executemany(
        "INSERT OR IGNORE INTO dishes_table (name, total_available, type, image_link, price, cooking_time) VALUES (?, ?, ?, ?, ?, ?)",
        SEED_DISHES,
    )
    cursor.executemany(
        "INSERT OR IGNORE INTO waiters_table (id, name, role) VALUES (?, ?, ?)",
        SEED_WAITERS,
    )

    try:
        cursor.execute(
            "UPDATE orders SET waiter_id = 4, waiter_name = 'Leo Santos' WHERE waiter_id IS NULL OR waiter_id = 0"
        )
    except Exception:
        pass

    conn.commit()
    conn.close()
