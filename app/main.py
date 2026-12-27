import os
import math
import time
from typing import Literal
from fastapi.responses import JSONResponse
from fastapi import Request
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.database import get_db, init_db
from app.order_snapshot import build_cart_snapshot, snapshot_matches


def calculate_travel_minutes(lat1, lng1, lat2, lng2):
    radius = 6371
    a1, a2 = math.radians(lat1), math.radians(lat2)
    da = math.radians(lat2-lat1)
    dl = math.radians(lng2-lng1)
    a = math.sin(da/2)**2 + math.cos(a1)*math.cos(a2)*math.sin(dl/2)**2
    a = min(1.0, max(0.0, a))
    distance = 2*radius*math.asin(math.sqrt(a))
    return math.ceil(distance*2)

app = FastAPI(title="Twiggy Genie API")


@app.middleware("http")
async def verify_bearer_token(request, call_next):
    path = request.url.path

    protected_path = (
        path.startswith("/cart/") or path.startswith("/orders/")
        or path.startswith("/users/") or path == "/api/me"
        or path.startswith("/api/preferences/") or path == "/groups"
        or (path.startswith("/groups/") and path.endswith("/merge"))
    )
    optional_chat_auth = path in ("/api/chat", "/api/chat/stream")
    auth = request.headers.get("Authorization", "")
    if protected_path or (optional_chat_auth and auth.startswith("Bearer ")):
        if not auth.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"detail": "Bearer token required"}
            )

        token = auth[7:]
        conn = get_db()
        row = conn.execute(
            "SELECT user_id FROM auth_tokens WHERE token = ?",
            (token,)
        ).fetchone()
        conn.close()

        if not row:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid token"}
            )

        request.state.user_id = row["user_id"]

    return await call_next(request)


init_db()


class User(BaseModel):
    name: str
    city: str
    diet: str
    budget: int = 500


class CartItem(BaseModel):
    user_id: int
    dish_id: str
    quantity: int = Field(gt=0)


class CartRemoval(BaseModel):
    user_id: int
    dish_id: str



def validate_dish_for_user(conn, user_id, dish_id):
    from app.guards import check_dishes

    return check_dishes(conn, user_id, [dish_id])


def validate_user_cart(conn, user_id):
    items = conn.execute(
        "SELECT dish_id FROM cart WHERE user_id = ?",
        (user_id,)
    ).fetchall()

    for item in items:
        validate_dish_for_user(conn, user_id, item["dish_id"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def home():
    return {"message": "Twiggy Genie API is running!"}


@app.post("/register")
def register(user: User):
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO users (name, city, diet, budget) VALUES (?, ?, ?, ?)",
        (user.name, user.city, user.diet, user.budget)
    )
    conn.commit()
    user_id = cursor.lastrowid
    conn.close()
    return {"user_id": user_id, "message": "User registered"}


@app.get("/users/{user_id}")
def get_user(user_id: int, request: Request):
    if user_id != request.state.user_id:
        raise HTTPException(status_code=403, detail="Access denied")
    conn = get_db()
    try:
        user = conn.execute(
            """SELECT id, name, city, diet, budget, allergens, address, email
               FROM users WHERE id = ?""",
            (user_id,)
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return dict(user)
    finally:
        conn.close()


@app.get("/restaurants")
def get_restaurants(city: str = None, cuisine: str = None):
    conn = get_db()

    query = "SELECT * FROM restaurants WHERE 1=1"
    params = []

    if city:
        query += " AND city = ?"
        params.append(city)

    if cuisine:
        query += " AND cuisine LIKE ?"
        params.append("%" + cuisine + "%")

    restaurants = conn.execute(query, params).fetchall()
    conn.close()

    return [dict(r) for r in restaurants]


@app.get("/restaurants/filter")
def filter_restaurants(
    city: str = None,
    cuisine: str = None,
    min_rating: float = 0,
    max_price: int = None,
    veg_only: bool = False
):
    conn = get_db()

    query = """
        SELECT DISTINCT r.*
        FROM restaurants r
        LEFT JOIN dishes d ON r.id = d.restaurant_id
        WHERE 1=1
    """
    params = []

    if city:
        query += " AND r.city = ?"
        params.append(city)

    if cuisine:
        query += " AND r.cuisine LIKE ?"
        params.append("%" + cuisine + "%")

    query += " AND r.rating >= ?"
    params.append(min_rating)

    if max_price is not None:
        query += " AND r.price_band <= ?"
        params.append(max_price)

    if veg_only:
        query += " AND d.veg_type = 'veg'"

    restaurants = conn.execute(query, params).fetchall()
    conn.close()

    return [dict(r) for r in restaurants]


@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str):
    conn = get_db()

    restaurant = conn.execute(
        "SELECT * FROM restaurants WHERE id = ?",
        (restaurant_id,)
    ).fetchone()

    if not restaurant:
        conn.close()
        raise HTTPException(status_code=404, detail="Restaurant not found")

    dishes = conn.execute(
        "SELECT * FROM dishes WHERE restaurant_id = ?",
        (restaurant_id,)
    ).fetchall()

    conn.close()

    return {
        "restaurant": dict(restaurant),
        "menu": [dict(d) for d in dishes]
    }


@app.post("/cart/add")
def add_to_cart(item: CartItem, request: Request):
    if item.user_id != request.state.user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    conn = get_db()
    user = conn.execute(
        "SELECT id FROM users WHERE id = ?", (item.user_id,)
    ).fetchone()
    dish = conn.execute(
        "SELECT id FROM dishes WHERE id = ?", (item.dish_id,)
    ).fetchone()

    if not user or not dish:
        conn.close()
        raise HTTPException(status_code=404, detail="User or dish not found")

    validate_dish_for_user(conn, item.user_id, item.dish_id)
    restaurant = conn.execute(
        """SELECT r.is_open FROM restaurants r
           JOIN dishes d ON d.restaurant_id = r.id WHERE d.id = ?""",
        (item.dish_id,)
    ).fetchone()
    if not restaurant or str(restaurant["is_open"]).lower() not in ("1", "true", "yes", "open"):
        conn.close()
        raise HTTPException(status_code=400, detail="Restaurant is closed or unavailable")

    conn.execute(
        "INSERT INTO cart (user_id, dish_id, quantity) VALUES (?, ?, ?)",
        (item.user_id, item.dish_id, item.quantity)
    )
    conn.commit()
    conn.close()
    return {"message": "Item added to cart"}


@app.post("/cart/update")
def update_cart(item: CartItem, request: Request):
    if item.user_id != request.state.user_id:
        raise HTTPException(status_code=403, detail="Access denied")
    conn = get_db()
    try:
        validate_dish_for_user(conn, item.user_id, item.dish_id)
        cursor = conn.execute(
            "UPDATE cart SET quantity = ? WHERE user_id = ? AND dish_id = ?",
            (item.quantity, item.user_id, item.dish_id)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Cart item not found")
        conn.commit()
        return {"message": "Cart quantity updated"}
    finally:
        conn.close()


@app.post("/cart/remove")
def remove_from_cart(item: CartRemoval, request: Request):
    if item.user_id != request.state.user_id:
        raise HTTPException(status_code=403, detail="Access denied")
    conn = get_db()
    try:
        cursor = conn.execute(
            "DELETE FROM cart WHERE user_id = ? AND dish_id = ?",
            (item.user_id, item.dish_id)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Cart item not found")
        conn.commit()
        return {"message": "Item removed from cart"}
    finally:
        conn.close()


@app.get("/cart/{user_id}")
def view_cart(user_id: int, request: Request):
    if user_id != request.state.user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    conn = get_db()
    items = conn.execute("""
        SELECT dishes.id, dishes.name, dishes.price, cart.quantity
        FROM cart
        JOIN dishes ON cart.dish_id = dishes.id
        WHERE cart.user_id = ?
    """, (user_id,)).fetchall()

    result = []
    total = 0
    for item in items:
        row = dict(item)
        row["subtotal"] = row["price"] * row["quantity"]
        total += row["subtotal"]
        result.append(row)

    conn.close()
    return {"items": result, "total": total}


@app.post("/orders/preview/{user_id}")
def preview_order(user_id: int, request: Request):
    if user_id != request.state.user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    conn = get_db()
    validate_user_cart(conn, user_id)
    items = conn.execute("""
        SELECT dishes.id, dishes.name, dishes.price, cart.quantity
        FROM cart
        JOIN dishes ON cart.dish_id = dishes.id
        WHERE cart.user_id = ?
    """, (user_id,)).fetchall()

    if not items:
        conn.close()
        raise HTTPException(status_code=400, detail="Cart is empty")

    total = sum(item["price"] * item["quantity"] for item in items)
    cart_snapshot = build_cart_snapshot(items)
    confirmation_id = str(uuid.uuid4())

    conn.execute("""
        INSERT INTO order_previews (user_id, confirmation_id, total, cart_snapshot, expires_at)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, confirmation_id, total, cart_snapshot, time.time() + 600))

    conn.commit()
    conn.close()

    return {
        "confirmation_id": confirmation_id,
        "items": [dict(item) for item in items],
        "total": total,
        "message": "Please confirm before placing your order."
    }


@app.post("/orders/place")
def place_order(confirmation_id: str, request: Request, delivery_lat: float | None = None, delivery_lng: float | None = None, high_value_confirmed: bool = False):
    if (delivery_lat is None) != (delivery_lng is None):
        raise HTTPException(status_code=422, detail="Provide both delivery_lat and delivery_lng.")
    if delivery_lat is not None and not -90 <= delivery_lat <= 90:
        raise HTTPException(status_code=422, detail="delivery_lat must be between -90 and 90.")
    if delivery_lng is not None and not -180 <= delivery_lng <= 180:
        raise HTTPException(status_code=422, detail="delivery_lng must be between -180 and 180.")
    conn = get_db()
    preview = conn.execute(
        "SELECT * FROM order_previews WHERE confirmation_id = ?",
        (confirmation_id,)
    ).fetchone()

    if not preview:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid confirmation ID")

    if preview["user_id"] != request.state.user_id:
        conn.close()
        raise HTTPException(status_code=403, detail="Access denied")
    if not preview["expires_at"] or time.time() >= float(preview["expires_at"]):
        conn.execute("DELETE FROM order_previews WHERE confirmation_id = ?", (confirmation_id,))
        conn.commit()
        conn.close()
        raise HTTPException(status_code=400, detail="Confirmation expired. Preview the order again.")

    user_id = preview["user_id"]
    validate_user_cart(conn, user_id)

    items = conn.execute("""
        SELECT cart.dish_id, cart.quantity, dishes.price
        FROM cart
        JOIN dishes ON cart.dish_id = dishes.id
        WHERE cart.user_id = ?
    """, (user_id,)).fetchall()

    if not items:
        conn.close()
        raise HTTPException(status_code=400, detail="Cart is empty")

    current_total = sum(int(item["price"]) * int(item["quantity"]) for item in items)
    user = conn.execute("SELECT budget FROM users WHERE id = ?", (user_id,)).fetchone()
    if user and user["budget"] is not None and current_total > int(user["budget"]):
        conn.close()
        raise HTTPException(status_code=400, detail="Order exceeds the user's saved budget. Update the cart or budget before ordering.")
    if current_total != int(preview["total"]) or not snapshot_matches(preview["cart_snapshot"], items):
        conn.close()
        raise HTTPException(status_code=400, detail="Cart changed after preview. Preview the order again.")
    if current_total > 2000 and not high_value_confirmed:
        conn.close()
        raise HTTPException(status_code=400, detail="Order exceeds ₹2,000. Explicit confirmation is required.")

    # CLOSED_RESTAURANT_GUARD
    closed_restaurants = conn.execute(
        """SELECT DISTINCT r."name" FROM cart c
        JOIN dishes d ON c."dish_id" = d."id"
        JOIN restaurants r ON d."restaurant_id" = r."id"
        WHERE c."user_id" = ?
        AND LOWER(CAST(r."is_open" AS TEXT)) NOT IN ('1', 'true', 'yes', 'open')""",
        (user_id,)
    ).fetchall()
    if closed_restaurants:
        conn.close()
        raise HTTPException(
            status_code=400,
            detail="Restaurant is closed. Remove its dishes before ordering."
        )

    cursor = conn.execute("""
        INSERT INTO orders (user_id, total, status, confirmation_id)
        VALUES (?, ?, ?, ?)
    """, (user_id, preview["total"], "PLACED", confirmation_id))

    delivery_eta_minutes = None
    delivery_eta_note = "Share your delivery location to include estimated travel time."
    if delivery_lat is not None and delivery_lng is not None:
        eta_rows = conn.execute("SELECT d.prep_minutes, r.lat, r.lng FROM cart c JOIN dishes d ON c.dish_id=d.id JOIN restaurants r ON d.restaurant_id=r.id WHERE c.user_id=?", (user_id,)).fetchall()
        if eta_rows:
            delivery_eta_minutes = max(
                int(x[0]) + calculate_travel_minutes(
                    float(x[1]), float(x[2]), delivery_lat, delivery_lng
                )
                for x in eta_rows
            )
            delivery_eta_note = "Estimated preparation plus straight-line travel time; not live traffic."
    order_id = cursor.lastrowid
    conn.execute(
        "UPDATE orders SET delivery_eta_minutes = ? WHERE id = ?",
        (delivery_eta_minutes, order_id)
    )

    for item in items:
        conn.execute("""
            INSERT INTO order_items (order_id, dish_id, quantity, price)
            VALUES (?, ?, ?, ?)
        """, (order_id, item["dish_id"], item["quantity"], item["price"]))

    conn.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))

    conn.execute(
        "DELETE FROM order_previews WHERE confirmation_id = ?",
        (confirmation_id,)
    )

    conn.commit()
    conn.close()

    return {
        "order_id": order_id,
        "delivery_eta_minutes": delivery_eta_minutes,
        "delivery_eta_note": delivery_eta_note,
        "status": "PLACED",
        "message": "Order placed successfully"
    }


@app.post("/api/chat/stream")
async def genie_chat_stream(payload: dict, request: Request):
    import asyncio
    import json
    from fastapi.responses import StreamingResponse

    async def events():
        result = await genie_chat(payload, request)
        if str(payload.get("language", "en")).lower() == "hinglish":
            if result.get("needs_clarification"):
                result["reply"] = "Aap kis dish ya cuisine ko prefer karenge? Thoda aur bata dijiye."
            elif result.get("results"):
                result["reply"] = str(len(result["results"])) + " matching dishes mil gayi hain. Cart review karke checkout se pehle confirm karna hoga."
            else:
                result["reply"] = "Aapke preferences aur restrictions ke hisaab se dish nahi mili. Kya budget, dish ya city change karein?"
        for tool_event in result.get("tool_trace", []):
            yield "event: tool\ndata: " + json.dumps(tool_event) + "\n\n"
        reply = str(result.get("reply", ""))
        for start in range(0, len(reply), 24):
            yield "event: token\ndata: " + json.dumps({"text": reply[start:start + 24]}) + "\n\n"
            await asyncio.sleep(0.025)
        payload_out = {k: v for k, v in result.items() if k != "reply"}
        yield "event: result\ndata: " + json.dumps(payload_out, ensure_ascii=False) + "\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/orders/stream/{order_id}")
async def stream_order_status(order_id: int, request: Request):
    import asyncio
    import json
    from fastapi.responses import StreamingResponse

    async def events():
        stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        for _ in range(len(stages)):
            conn = get_db()
            try:
                row = conn.execute("SELECT status, delivery_eta_minutes FROM orders WHERE id = ? AND user_id = ?",
                                   (order_id, request.state.user_id)).fetchone()
                if not row:
                    yield "event: error\ndata: " + json.dumps({"message": "Order not found"}) + "\n\n"
                    return
                status = row["status"]
                if status in stages and status != "DELIVERED":
                    status = stages[stages.index(status) + 1]
                    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
                    conn.commit()
                yield "event: status\ndata: " + json.dumps({
                    "order_id": order_id, "status": status,
                    "delivery_eta_minutes": row["delivery_eta_minutes"]
                }) + "\n\n"
                if status in ("DELIVERED", "CANCELLED"):
                    return
            finally:
                conn.close()
            await asyncio.sleep(3)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/orders/track/{order_id}")
def track_order(order_id: int, request: Request):
    conn = get_db()
    try:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ?", (order_id,)
        ).fetchone()

        if not order:
            raise HTTPException(status_code=404, detail="Order not found")

        if order["user_id"] != request.state.user_id:
            raise HTTPException(status_code=403, detail="Access denied")

        stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        current = order["status"]
        if current in stages and current != "DELIVERED":
            current = stages[stages.index(current) + 1]
            conn.execute("UPDATE orders SET status = ? WHERE id = ?", (current, order_id))
            conn.commit()

        return {
            "order_id": order["id"],
            "status": current,
            "delivery_eta_minutes": order["delivery_eta_minutes"],
            "message": "Order status updated successfully"
        }
    finally:
        conn.close()


@app.post("/orders/cancel/{order_id}")
def cancel_order(order_id: int, request: Request):
    conn = get_db()
    order = conn.execute(
        "SELECT * FROM orders WHERE id = ?", (order_id,)
    ).fetchone()

    if not order:
        conn.close()
        raise HTTPException(status_code=404, detail="Order not found")

    if order["user_id"] != request.state.user_id:
        conn.close()
        raise HTTPException(status_code=403, detail="Access denied")

    if order["status"] not in ("PLACED", "ACCEPTED"):
        conn.close()
        raise HTTPException(status_code=400, detail="Order cannot be cancelled")

    conn.execute(
        "UPDATE orders SET status = 'CANCELLED' WHERE id = ?",
        (order_id,)
    )
    conn.commit()
    conn.close()

    return {
        "order_id": order_id,
        "status": "CANCELLED",
        "message": "Order cancelled successfully"
    }


class EvalProfile(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=0)
    address: str = Field(default="", max_length=300)


class AccountSignup(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    city: str = Field(min_length=1, max_length=100)
    address: str = Field(default="", max_length=300)
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=0)


class ProfileUpdate(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    address: str = Field(default="", max_length=300)
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=0)


class AccountLogin(BaseModel):
    email: str
    password: str


def _password_digest(password: str, salt: bytes | None = None) -> str:
    import hashlib
    import secrets
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 240000)
    return salt.hex() + "$" + digest.hex()


def _password_matches(password: str, stored: str) -> bool:
    import hmac
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        return hmac.compare_digest(_password_digest(password, bytes.fromhex(salt_hex)).split("$", 1)[1], digest_hex)
    except (ValueError, TypeError):
        return False


def _issue_user_token(conn, user_id: int) -> str:
    import secrets
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO auth_tokens (token, user_id) VALUES (?, ?)", (token, user_id))
    return token


@app.post("/auth/signup")
def signup(account: AccountSignup):
    import json
    import re
    email = account.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="An account with this email already exists")
        cursor = conn.execute("""INSERT INTO users
            (name, city, diet, budget, allergens, address, email, password_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (account.name, account.city, account.diet, account.budget,
             json.dumps(account.allergens), account.address, email, _password_digest(account.password)))
        token = _issue_user_token(conn, cursor.lastrowid)
        conn.commit()
        return {"token": token}
    finally:
        conn.close()


@app.post("/auth/login")
def login(account: AccountLogin):
    conn = get_db()
    try:
        row = conn.execute("SELECT id, password_hash FROM users WHERE email = ?",
                           (account.email.strip().lower(),)).fetchone()
        if not row or not row["password_hash"] or not _password_matches(account.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        token = _issue_user_token(conn, row["id"])
        conn.commit()
        return {"token": token}
    finally:
        conn.close()


@app.post("/api/eval/token")
def eval_token(profile: EvalProfile | None = None):
    if os.getenv("TWIGGY_DISABLE_EVAL_TOKEN", "0").strip().lower() in ("1", "true", "yes", "on"):
        raise HTTPException(status_code=404, detail="Not found")
    import secrets
    import json

    if profile is None:
        raise HTTPException(status_code=422, detail="A profile is required")
    conn = get_db()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS auth_tokens (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL
            )
        """)
        cursor = conn.execute(
            """INSERT INTO users (name, city, diet, budget, allergens, address)
               VALUES (?, ?, ?, ?, ?, ?)""",
            ("Twiggy User", profile.city, profile.diet, profile.budget,
             json.dumps(profile.allergens), profile.address)
        )
        user_id = cursor.lastrowid
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO auth_tokens (token, user_id) VALUES (?, ?)",
            (token, user_id)
        )
        conn.commit()
        return {"token": token}
    finally:
        conn.close()


@app.put("/api/me")
def update_current_user(profile: ProfileUpdate, request: Request):
    import json
    conn = get_db()
    try:
        cursor = conn.execute(
            """UPDATE users SET city = ?, address = ?, diet = ?, allergens = ?, budget = ?
               WHERE id = ?""",
            (profile.city.strip(), profile.address.strip(), profile.diet,
             json.dumps(profile.allergens), profile.budget, request.state.user_id)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="User not found")
        conn.commit()
        row = conn.execute(
            "SELECT id, name, city, address, diet, budget, allergens FROM users WHERE id = ?",
            (request.state.user_id,)
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.get("/api/me")
def current_user(request: Request):
    conn = get_db()
    try:
        row = conn.execute("SELECT id, name, city, address, diet, budget, allergens FROM users WHERE id = ?",
                           (request.state.user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        return dict(row)
    finally:
        conn.close()


@app.get("/api/preferences/usual")
def usual_order(request: Request):
    conn = get_db()
    try:
        row = conn.execute("""
            SELECT oi.dish_id, d.name, COUNT(*) AS order_count
            FROM orders o JOIN order_items oi ON oi.order_id = o.id
            JOIN dishes d ON d.id = oi.dish_id
            WHERE o.user_id = ? AND o.status != 'CANCELLED'
            GROUP BY oi.dish_id, d.name ORDER BY order_count DESC, d.name LIMIT 1
        """, (request.state.user_id,)).fetchone()
        return dict(row) if row else {"message": "No previous orders yet."}
    finally:
        conn.close()


class GroupItem(BaseModel):
    contributor_name: str = Field(default="Guest", min_length=1, max_length=80)
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)


@app.post("/groups")
def create_group_order(request: Request):
    import secrets
    conn = get_db()
    try:
        token = secrets.token_urlsafe(24)
        cursor = conn.execute(
            "INSERT INTO group_orders (owner_user_id, share_token, expires_at) VALUES (?, ?, ?)",
            (request.state.user_id, token, time.time() + 86400))
        conn.commit()
        return {"group_id": cursor.lastrowid, "share_token": token,
                "share_url": str(request.base_url).rstrip("/") + "/ui?group=" + token,
                "expires_in_hours": 24}
    finally:
        conn.close()


@app.get("/groups/{share_token}")
def view_group_order(share_token: str):
    conn = get_db()
    try:
        group = conn.execute("SELECT * FROM group_orders WHERE share_token = ?",
                             (share_token,)).fetchone()
        if not group or group["status"] != "OPEN" or time.time() >= group["expires_at"]:
            raise HTTPException(status_code=404, detail="Group link is invalid, expired, or closed")
        rows = conn.execute("""SELECT gi.contributor_name, gi.dish_id, gi.quantity,
                                      d.name, d.price, d.price * gi.quantity AS subtotal
                               FROM group_order_items gi JOIN dishes d ON d.id = gi.dish_id
                               WHERE gi.group_id = ? ORDER BY gi.id""",
                            (group["id"],)).fetchall()
        return {"status": group["status"], "items": [dict(row) for row in rows],
                "total": sum(row["subtotal"] for row in rows)}
    finally:
        conn.close()


@app.post("/groups/{share_token}/items")
def add_group_order_item(share_token: str, item: GroupItem):
    conn = get_db()
    try:
        group = conn.execute("SELECT * FROM group_orders WHERE share_token = ?",
                             (share_token,)).fetchone()
        if not group or group["status"] != "OPEN" or time.time() >= group["expires_at"]:
            raise HTTPException(status_code=404, detail="Group link is invalid, expired, or closed")
        validate_dish_for_user(conn, group["owner_user_id"], item.dish_id)
        restaurant = conn.execute("""SELECT r.is_open FROM restaurants r
                                     JOIN dishes d ON d.restaurant_id = r.id
                                     WHERE d.id = ?""", (item.dish_id,)).fetchone()
        if not restaurant or str(restaurant["is_open"]).lower() not in ("1", "true", "yes", "open"):
            raise HTTPException(status_code=400, detail="Restaurant is closed or unavailable")
        conn.execute("""INSERT INTO group_order_items
                        (group_id, contributor_name, dish_id, quantity)
                        VALUES (?, ?, ?, ?)""",
                     (group["id"], item.contributor_name, item.dish_id, item.quantity))
        conn.commit()
        return {"message": "Item added to shared order", "group_id": group["id"]}
    finally:
        conn.close()


@app.post("/groups/{share_token}/merge")
def merge_group_order(share_token: str, request: Request):
    conn = get_db()
    try:
        group = conn.execute("SELECT * FROM group_orders WHERE share_token = ?",
                             (share_token,)).fetchone()
        if not group or group["owner_user_id"] != request.state.user_id:
            raise HTTPException(status_code=404, detail="Group order not found")
        if group["status"] != "OPEN" or time.time() >= group["expires_at"]:
            raise HTTPException(status_code=400, detail="Group order is closed or expired")
        rows = conn.execute("SELECT dish_id, SUM(quantity) AS quantity FROM group_order_items WHERE group_id = ? GROUP BY dish_id",
                            (group["id"],)).fetchall()
        if not rows:
            raise HTTPException(status_code=400, detail="Shared order has no items")
        for row in rows:
            validate_dish_for_user(conn, request.state.user_id, row["dish_id"])
            existing = conn.execute("SELECT quantity FROM cart WHERE user_id = ? AND dish_id = ?",
                                    (request.state.user_id, row["dish_id"])).fetchone()
            if existing:
                conn.execute("UPDATE cart SET quantity = ? WHERE user_id = ? AND dish_id = ?",
                             (int(existing["quantity"]) + int(row["quantity"]),
                              request.state.user_id, row["dish_id"]))
            else:
                conn.execute("INSERT INTO cart (user_id, dish_id, quantity) VALUES (?, ?, ?)",
                             (request.state.user_id, row["dish_id"], row["quantity"]))
        conn.execute("UPDATE group_orders SET status = 'MERGED' WHERE id = ?", (group["id"],))
        conn.commit()
        return {"message": "Shared items merged into your cart. Preview before checkout.",
                "items_merged": len(rows)}
    finally:
        conn.close()


@app.get("/api/suggestions")
def time_based_suggestions():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    hour = datetime.now(ZoneInfo("Asia/Kolkata")).hour
    if 5 <= hour < 11:
        meal = "breakfast"
        ideas = ["idli", "dosa", "paratha", "poha"]
    elif 11 <= hour < 16:
        meal = "lunch"
        ideas = ["thali", "biryani", "rice bowl", "roti"]
    elif 16 <= hour < 19:
        meal = "evening snack"
        ideas = ["sandwich", "chaat", "snacks"]
    else:
        meal = "dinner"
        ideas = ["paneer", "dal", "noodles", "soup"]
    return {"meal": meal, "suggestions": ideas}

@app.get("/api/weather-suggestions")
async def weather_based_suggestions(city: str):
    """Return optional weather-aware food ideas using Open-Meteo's public APIs."""
    from app.weather import get_weather_suggestion

    result = await get_weather_suggestion(city)
    if result is None:
        return {
            "available": False,
            "city": city,
            "message": "Weather suggestions are temporarily unavailable."
        }
    return {"available": True, **result}


def normalize_hinglish_message(message: str) -> str:
    """Normalize common Hinglish food-order phrases for deterministic intent matching."""
    import re

    text = str(message or "").strip().lower()
    replacements = (
        (r"\bkam\s+teekha\b", "less spicy"),
        (r"\bthoda\s+kam\s+teekha\b", "less spicy"),
        (r"\bzyada\s+teekha\b", "spicy"),
        (r"\bbahut\s+teekha\b", "spicy"),
        (r"\bteekha\b", "spicy"),
        (r"\bbina\s+", "without "),
        (r"\bmere\s+liye\b", "for me"),
        (r"\bmujhe\b", ""),
        (r"\bchahiye\b", ""),
        (r"\bkhana\s+hai\b", "want food"),
        (r"\bkuch\b", "something"),
        (r"\bdo\s+kar\s+do\b", "make it two"),
        (r"\b2\s+kar\s+do\b", "make it two"),
        (r"\bkar\s+do\b", "please do"),
        (r"\baur\b", "and"),
        (r"\bkam\b", "less"),
    )
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def resolve_conversation_message(message: str, history: list) -> str:
    """Resolve short follow-ups and explicit dish substitutions from recent chat turns."""
    import re
    clean_history = [str(item.get("content", "")).strip()
                     for item in history[-8:]
                     if isinstance(item, dict) and item.get("role") == "user"
                     and str(item.get("content", "")).strip()]
    previous = clean_history[-1] if clean_history else ""
    text = message.strip()

    substitution_patterns = (
        r"\b(?:instead of|rather than)\s+.+?\s+(?:get|choose|order|add|try|have)\s+(.+)$",
        r"\b(?:replace|swap)\s+.+?\s+(?:with|for)\s+(.+)$",
        r"\bchange\s+.+?\s+to\s+(.+)$",
    )
    for pattern in substitution_patterns:
        match = re.search(pattern, text, re.I)
        if match and match.group(1).strip():
            return match.group(1).strip()

    followup_starters = (
        "under ", "within ", "no ", "without ", "make it ", "keep it ",
        "same but ", "also ", "and ", "jain", "vegetarian", "eggetarian",
        "nonveg", "spicier", "less spicy", "not spicy", "gluten free",
    )
    if previous and (text.lower().startswith(followup_starters)
                     or re.fullmatch(r"(?:jain|veg|vegetarian|eggetarian|nonveg|vegan)", text, re.I)):
        return previous + " " + text
    return text


@app.post("/api/chat")
async def genie_chat(payload: dict, request: Request):
    import json
    import re
    from app.guards import words, norm

    message = str(payload.get("message", "")).strip()
    if str(payload.get("language", "en")).lower() == "hinglish":
        message = normalize_hinglish_message(message)
    history = payload.get("history") if isinstance(payload.get("history"), list) else []
    search_message = resolve_conversation_message(message, history)
    profile = payload.get("profile") or {}
    authenticated_user_id = getattr(request.state, "user_id", None)
    usual_preference = None
    if authenticated_user_id is not None:
        conn = get_db()
        try:
            saved = conn.execute(
                "SELECT city, diet, budget, allergens FROM users WHERE id = ?",
                (authenticated_user_id,)
            ).fetchone()
            if saved:
                profile = dict(saved)
                usual = conn.execute("""
                    SELECT oi.dish_id, d.name, COUNT(*) AS order_count
                    FROM orders o
                    JOIN order_items oi ON oi.order_id = o.id
                    JOIN dishes d ON d.id = oi.dish_id
                    WHERE o.user_id = ? AND o.status != 'CANCELLED'
                    GROUP BY oi.dish_id, d.name
                    ORDER BY order_count DESC, d.name LIMIT 1
                """, (authenticated_user_id,)).fetchone()
                if usual:
                    usual_preference = dict(usual)
        finally:
            conn.close()

    wants_usual = bool(re.search(
        r"\b(?:my\s+)?(?:usual|regular order|usual order|order again|same as before)\b",
        message, re.I
    ))
    if wants_usual:
        if authenticated_user_id is None:
            return {"reply": "Sign in so I can use your previous orders.", "results": [],
                    "needs_clarification": True}
        if not usual_preference:
            return {"reply": "I don't have a previous completed order to use as your usual yet.",
                    "results": [], "needs_clarification": True}
        search_message = str(usual_preference["name"])

    city = str(profile.get("city") or payload.get("city") or "Delhi").strip()
    diet = norm(profile.get("diet", "any"))
    if re.search(r"\bjain\b", search_message, re.I):
        diet = "jain"
    elif re.search(r"\b(?:eggetarian|egg)\b", search_message, re.I):
        diet = "eggetarian"
    elif re.search(r"\b(?:non.?veg|chicken|mutton|fish)\b", search_message, re.I):
        diet = "nonveg"
    elif re.search(r"\b(?:vegetarian|veg)\b", search_message, re.I):
        diet = "veg"
    from app.guards import allergen_conflicts
    allergens = words(profile.get("allergens", []))
    avoid_match = re.search(r"\b(?:no|without|allergic to)\s+([a-z ,]+)", message, re.I)
    if avoid_match:
        allergens.update(words(avoid_match.group(1)))
    budget = profile.get("budget")
    budget_match = re.search(r"under\s*(?:₹|rs\.?\s*)?(\d+)", search_message, re.I)
    if budget_match:
        budget = int(budget_match.group(1))
    if budget is not None:
        try:
            budget = max(0, int(budget))
        except (TypeError, ValueError):
            budget = None
    time_match = re.search(r"(?:within|in)\s*(\d+)\s*(?:minutes?|mins?)", search_message, re.I)
    max_prep = int(time_match.group(1)) if time_match else None

    generic = {"something", "anything", "nice", "good", "food", "please", "order",
               "get", "me", "i", "it", "want", "would", "like", "to", "eat", "some", "make", "same", "but", "change", "instead", "replace", "swap", "with", "rather", "than", "choose", "try", "have", "less", "more",
               "under", "within", "in", "minutes", "minute", "mins", "arrives",
               "arrive", "that", "is", "am", "a", "an", "the", "for", "two",
               "spicy", "light", "lunch", "dinner", "breakfast", "jain",
               "vegetarian", "vegetarian", "nonveg", "nonvegetarian",
               "eggetarian", "vegan", "allergic", "allergy", "without",
               "free", "no", "peanut", "peanuts", "dairy", "milk", "soy",
               "gluten", "egg", "shellfish", "tree", "nut", "nuts",
               "chinese", "indian", "italian", "mexican", "continental",
               "cuisine", "under", "budget", "arrive", "arrives", "fast"}
    terms = [x.lower() for x in re.findall(r"[a-zA-Z]+", search_message)
             if x.lower() not in generic and len(x) > 2]
    follow_up_only = bool(re.match(r"^(make it|make that|change it|same|that|two|it)\b", message, re.I)) and not history
    has_broad_preference = any(x in search_message.lower() for x in
                               ("spicy", "light", "lunch", "dinner", "breakfast",
                                "vegetarian", "jain", "vegan", "chinese", "indian",
                                "italian", "mexican", "dessert", "under", "allergic",
                                "without", "no ", "food", "nonveg", "eggetarian", "egg", "veg"))
    if follow_up_only or (not terms and not has_broad_preference):
        return {"reply": "What dish or cuisine would you prefer?", "results": [],
                "needs_clarification": True}

    from app.agent import run_tool, capture_tool_trace, refine_search_query
    refined_query = await refine_search_query(search_message)
    if refined_query:
        refined_terms = [
            x.lower() for x in re.findall(r"[a-zA-Z]+", refined_query)
            if x.lower() not in generic and len(x) > 2
        ]
        if refined_terms:
            terms = refined_terms
    with capture_tool_trace() as tool_trace:
        search_query = refined_query or (terms[0] if terms else "")
        restaurants = await run_tool(
            "search_restaurants", {"city": city, "query": search_query},
            token=payload.get("mcp_token")
        )
        if not isinstance(restaurants, list):
            return {"reply": "Restaurant search is temporarily unavailable.",
                    "results": [], "needs_clarification": True}
        rows = []
        mcp_tool_calls = 1
        for restaurant in restaurants[:40]:
            if str(restaurant.get("is_open")).lower() not in ("1", "true", "yes", "open"):
                continue
            menu = await run_tool(
                "get_menu", {"restaurant_id": restaurant["id"]},
                token=payload.get("mcp_token")
            )
            mcp_tool_calls += 1
            if not isinstance(menu, list):
                continue
            for item in menu:
                dish_row = dict(item)
                dish_row["restaurant_name"] = restaurant.get("name", "")
                dish_row["restaurant_city"] = restaurant.get("city", "")
                dish_row["restaurant_cuisine"] = restaurant.get("cuisine", "")
                dish_row["restaurant_is_open"] = restaurant.get("is_open")
                dish_row["restaurant_rating"] = restaurant.get("rating")
                rows.append(dish_row)

        quantity_match = re.search(r"\b(?:order|add|make it|quantity)\s+(\d+)\b", message, re.I)
        requested_quantity = int(quantity_match.group(1)) if quantity_match else 1
        requested_quantity = min(max(requested_quantity, 1), 50)
        results = []
        cuisine_filters = ("chinese", "indian", "italian", "mexican", "continental")
        requested_cuisine = next((c for c in cuisine_filters if c in search_message.lower()), None)
        for row in rows:
            dish = dict(row)
            if requested_cuisine and requested_cuisine not in str(dish.get("restaurant_cuisine", "")).lower():
                continue
            veg = norm(dish.get("veg_type", ""))
            if diet in ("veg", "vegetarian", "jain") and veg not in ("veg", "vegetarian", "jain", "vegan"):
                continue
            if diet in ("egg", "eggetarian") and veg not in ("veg", "vegetarian", "egg", "eggetarian", "vegan", "jain"):
                continue
            if diet in ("nonveg", "nonvegetarian") and veg not in ("nonveg", "nonvegetarian", "veg", "vegetarian", "egg", "vegan", "jain"):
                continue
            if diet == "jain" and not bool(dish.get("jain_friendly")):
                continue
            if diet == "vegan" and veg != "vegan":
                continue
            if allergen_conflicts(allergens, dish.get("allergens")):
                continue
            dish_total = int(dish.get("price") or 0) * requested_quantity
            if budget is not None and dish_total > budget:
                continue
            if max_prep is not None and int(dish.get("prep_minutes") or 9999) > max_prep:
                continue
            searchable = " ".join(str(dish.get(k, "")) for k in
                                  ("name", "restaurant_name", "restaurant_cuisine"))
            if terms and not any(term in searchable.lower() for term in terms):
                continue
            if "spicy" in search_message.lower() and "less spicy" not in search_message.lower() and "not spicy" not in search_message.lower() and int(dish.get("spice_level") or 0) < 3:
                continue
            results.append(dish)

        results.sort(key=lambda x: (-float(x.get("rating") or 0), int(x.get("price") or 0)))
        for dish in results:
            dish["requested_quantity"] = requested_quantity
            dish["estimated_total"] = int(dish.get("price") or 0) * requested_quantity
        high_value = requested_quantity >= 10 or any(
            int(x.get("estimated_total") or 0) > 2000 for x in results[:20]
        )
        if not results:
            return {"reply": f"I couldn't find a matching dish in {city} within those restrictions. Would you like to change the dish, budget, or city?",
                    "results": [], "needs_clarification": True,
                    "requires_high_value_confirmation": high_value,
                    "preference_memory": usual_preference,
                    "mcp_tool_calls": mcp_tool_calls, "tool_trace": tool_trace}
        reply = f"Found {len(results)} matching dishes in {city}. I have not placed an order; review a dish and confirm before checkout."
        if usual_preference:
            reply = f"Your most ordered dish is {usual_preference['name']}. " + reply
        return {"reply": reply,
                "results": results[:20], "needs_confirmation_before_order": True,
                "requires_high_value_confirmation": high_value,
                "preference_memory": usual_preference,
                "mcp_tool_calls": mcp_tool_calls, "tool_trace": tool_trace}

from pathlib import Path
from fastapi.responses import FileResponse

@app.get("/ui")
def genie_ui():
    return FileResponse("app/static/index.html")


@app.get("/static/twiggy-genie-mascot.webp")
def twiggy_genie_logo():
    return FileResponse(Path(__file__).resolve().parent / "static" / "twiggy-genie-mascot.webp", media_type="image/webp", headers={"Cache-Control":"no-cache"})


@app.get("/static/twiggy-genie-mascot.jpg")
def twiggy_genie_mascot_jpg():
    return FileResponse(Path(__file__).resolve().parent / "static" / "twiggy-genie-mascot.jpg", media_type="image/jpeg", headers={"Cache-Control":"no-cache"})

@app.get("/menu")
def get_menu():
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT dishes.*, restaurants.cuisine AS cuisine
            FROM dishes
            LEFT JOIN restaurants
            ON dishes.restaurant_id = restaurants.id
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


@app.get("/menu/cuisine/{cuisine}")
def get_menu_by_cuisine(cuisine: str):
    conn = get_db()
    try:
        rows = conn.execute("""
            SELECT dishes.*, restaurants.cuisine AS cuisine
            FROM dishes
            JOIN restaurants ON dishes.restaurant_id = restaurants.id
            WHERE LOWER(restaurants.cuisine) = LOWER(?)
        """, (cuisine,)).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


@app.get("/menu/search/{query}")
def search_menu(query: str):
    conn = get_db()
    try:
        rows = conn.execute("""
            SELECT dishes.*, restaurants.cuisine AS cuisine,
                   restaurants.name AS restaurant_name
            FROM dishes
            JOIN restaurants ON dishes.restaurant_id = restaurants.id
            WHERE LOWER(dishes.name) LIKE LOWER(?)
        """, (f"%{query}%",)).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()

@app.get("/menu/dish/{dish_id}")
def get_dish(dish_id: str):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM dishes WHERE id = ?",
            (dish_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Dish not found")
        return dict(row)
    finally:
        conn.close()

@app.get("/menu/price")
def filter_menu_by_price(min_price: int = 0, max_price: int = 10000):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM dishes WHERE price BETWEEN ? AND ?",
            (min_price, max_price)
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
