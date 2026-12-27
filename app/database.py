import sqlite3

def get_db():
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            city TEXT,
            diet TEXT,
            budget INTEGER DEFAULT 500,
    allergens TEXT DEFAULT '[]'
        )
    """)
    user_columns = [row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()]
    for column, definition in (("allergens", "TEXT DEFAULT '[]'"), ("address", "TEXT DEFAULT ''"),
                               ("email", "TEXT"), ("password_hash", "TEXT")):
        if column not in user_columns:
            conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email) WHERE email IS NOT NULL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS auth_tokens (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_previews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            confirmation_id TEXT UNIQUE,
            total INTEGER,
            cart_snapshot TEXT,
            expires_at REAL
        )
    """)
    preview_columns = [row["name"] for row in conn.execute("PRAGMA table_info(order_previews)").fetchall()]
    if "cart_snapshot" not in preview_columns:
        conn.execute("ALTER TABLE order_previews ADD COLUMN cart_snapshot TEXT")
    if "expires_at" not in preview_columns:
        conn.execute("ALTER TABLE order_previews ADD COLUMN expires_at REAL NOT NULL DEFAULT 0")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS group_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_user_id INTEGER NOT NULL,
            share_token TEXT UNIQUE NOT NULL,
            expires_at REAL NOT NULL,
            status TEXT DEFAULT 'OPEN'
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS group_order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            contributor_name TEXT NOT NULL,
            dish_id TEXT NOT NULL,
            quantity INTEGER NOT NULL
        )
    """)
    conn.commit()
    conn.close()

def create_cart_table():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cart (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            dish_id TEXT,
            quantity INTEGER,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    conn.commit()
    conn.close()

def create_order_tables():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            total INTEGER,
            status TEXT DEFAULT 'PLACED',
            confirmation_id TEXT UNIQUE,
            delivery_eta_minutes INTEGER
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            dish_id TEXT,
            quantity INTEGER,
            price INTEGER
        )
    """)
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()]
    if "confirmation_id" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN confirmation_id TEXT")
    if "delivery_eta_minutes" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN delivery_eta_minutes INTEGER")
    conn.commit()
    conn.close()

def create_order_previews_table():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_previews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            confirmation_id TEXT UNIQUE,
            total INTEGER,
            cart_snapshot TEXT
        )
    """)
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(order_previews)").fetchall()]
    if "cart_snapshot" not in columns:
        conn.execute("ALTER TABLE order_previews ADD COLUMN cart_snapshot TEXT")
    conn.commit()
    conn.close()

init_db()
create_cart_table()
create_order_tables()
create_order_previews_table()
