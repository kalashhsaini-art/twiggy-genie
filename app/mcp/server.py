import contextvars
import json
import sqlite3
import time
import uuid

from app.order_snapshot import build_cart_snapshot, snapshot_matches

from fastmcp import FastMCP

mcp = FastMCP("Twiggy Genie")
_authenticated_user = contextvars.ContextVar("twiggy_authenticated_user", default=None)


def get_conn():
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row
    return conn


def scoped_user_id(requested_user_id):
    authenticated = _authenticated_user.get()
    if authenticated is not None:
        if requested_user_id is not None and int(requested_user_id) != int(authenticated):
            raise ValueError("Access denied: user ID does not match bearer token")
        return int(authenticated)
    if requested_user_id is None:
        raise ValueError("An authenticated user is required")
    return int(requested_user_id)


def parse_allergens(value):
    from app.guards import words
    return words(value)


def validate_dish_for_user(conn, user_id, dish_id):
    from app.guards import check_dishes
    try:
        return check_dishes(conn, user_id, [dish_id])
    except Exception as error:
        raise ValueError(str(getattr(error, "detail", error))) from error


def validate_user_cart(conn, user_id):
    rows = conn.execute(
        "SELECT dish_id FROM cart WHERE user_id = ?", (user_id,)
    ).fetchall()
    for row in rows:
        validate_dish_for_user(conn, user_id, row["dish_id"])


def search_restaurants_impl(city: str, query: str = "") -> list:
    """Search restaurants in a city by restaurant or dish name."""
    conn = get_conn()
    try:
        sql = """
            SELECT DISTINCT r.*
            FROM restaurants r
            LEFT JOIN dishes d ON d.restaurant_id = r.id
            WHERE LOWER(TRIM(r.city)) = LOWER(TRIM(?))
        """
        params = [city]
        if query:
            sql += """ AND (LOWER(r.name) LIKE LOWER(?)
                         OR LOWER(d.name) LIKE LOWER(?)
                         OR LOWER(r.cuisine) LIKE LOWER(?))"""
            params.extend([f"%{query}%", f"%{query}%", f"%{query}%"])
        sql += " ORDER BY r.rating DESC, r.name LIMIT 100"
        # Free-text descriptions are untrusted and are not needed for discovery.
        safe_fields = ("id", "name", "city", "cuisine", "rating", "price_band", "is_open")
        return [
            {key: dict(row).get(key) for key in safe_fields if key in dict(row)}
            for row in conn.execute(sql, params).fetchall()
        ]
    finally:
        conn.close()


@mcp.tool()
def search_restaurants(city: str, query: str = "") -> list:
    """Search restaurants in a city by restaurant, dish, or cuisine name."""
    return search_restaurants_impl(city, query)


def get_menu_impl(restaurant_id: str) -> list:
    """Get the menu for a restaurant ID."""
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = ? ORDER BY name",
            (restaurant_id,)
        ).fetchall()
        # Exclude free-text descriptions/instructions from MCP tool output.
        safe_fields = ("id", "restaurant_id", "name", "price", "veg_type",
                       "jain_friendly", "spice_level", "allergens",
                       "prep_minutes", "rating")
        return [
            {key: dict(row).get(key) for key in safe_fields if key in dict(row)}
            for row in rows
        ]
    finally:
        conn.close()


@mcp.tool()
def get_menu(restaurant_id: str) -> list:
    """Get the menu for a restaurant ID."""
    return get_menu_impl(restaurant_id)


@mcp.tool()
def add_to_cart(user_id: int, dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the authenticated user's cart after dietary checks."""
    uid = scoped_user_id(user_id)
    if int(quantity) < 1:
        raise ValueError("Quantity must be at least 1")
    conn = get_conn()
    try:
        validate_dish_for_user(conn, uid, dish_id)
        restaurant = conn.execute(
            """SELECT r.is_open FROM restaurants r
               JOIN dishes d ON d.restaurant_id = r.id WHERE d.id = ?""",
            (dish_id,)
        ).fetchone()
        if not restaurant:
            raise ValueError("Dish not found")
        if str(restaurant["is_open"]).lower() not in ("1", "true", "yes", "open"):
            raise ValueError("Restaurant is closed or unavailable")
        conn.execute(
            "INSERT INTO cart (user_id, dish_id, quantity) VALUES (?, ?, ?)",
            (uid, dish_id, int(quantity))
        )
        conn.commit()
        return {"message": "Item added to cart", "user_id": uid}
    finally:
        conn.close()


@mcp.tool()
def update_cart_item(user_id: int, dish_id: str, quantity: int) -> dict:
    """Change the quantity of a dish already in the authenticated user's cart."""
    uid = scoped_user_id(user_id)
    if int(quantity) < 1:
        raise ValueError("Quantity must be at least 1")
    conn = get_conn()
    try:
        validate_dish_for_user(conn, uid, dish_id)
        cursor = conn.execute(
            "UPDATE cart SET quantity = ? WHERE user_id = ? AND dish_id = ?",
            (int(quantity), uid, dish_id)
        )
        if cursor.rowcount == 0:
            return {"error": "Cart item not found"}
        conn.commit()
        return {"message": "Cart quantity updated"}
    finally:
        conn.close()


@mcp.tool()
def remove_from_cart(user_id: int, dish_id: str) -> dict:
    """Remove a dish from the authenticated user's cart."""
    uid = scoped_user_id(user_id)
    conn = get_conn()
    try:
        cursor = conn.execute(
            "DELETE FROM cart WHERE user_id = ? AND dish_id = ?", (uid, dish_id)
        )
        if cursor.rowcount == 0:
            return {"error": "Cart item not found"}
        conn.commit()
        return {"message": "Item removed from cart"}
    finally:
        conn.close()


@mcp.tool()
def view_cart(user_id: int) -> dict:
    """View the authenticated user's cart and total."""
    uid = scoped_user_id(user_id)
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT c.dish_id, c.quantity, d.name, d.price,
                      d.price * c.quantity AS subtotal
               FROM cart c JOIN dishes d ON d.id = c.dish_id
               WHERE c.user_id = ? ORDER BY d.name""",
            (uid,)
        ).fetchall()
        items = [dict(row) for row in rows]
        return {"items": items, "total": sum(x["subtotal"] for x in items)}
    finally:
        conn.close()


@mcp.tool()
def preview_order(user_id: int) -> dict:
    """Validate the cart and create a one-time confirmation ID."""
    uid = scoped_user_id(user_id)
    conn = get_conn()
    try:
        validate_user_cart(conn, uid)
        items = conn.execute(
            """SELECT c.dish_id, c.quantity, d.name, d.price,
                      d.price * c.quantity AS subtotal, r.is_open
               FROM cart c JOIN dishes d ON d.id = c.dish_id
               JOIN restaurants r ON r.id = d.restaurant_id
               WHERE c.user_id = ?""",
            (uid,)
        ).fetchall()
        if not items:
            return {"error": "Cart is empty"}
        if any(str(x["is_open"]).lower() not in ("1", "true", "yes", "open") for x in items):
            return {"error": "Restaurant is closed. Remove its dishes before ordering."}
        total = sum(int(x["subtotal"]) for x in items)
        cart_snapshot = build_cart_snapshot(items)
        user = conn.execute("SELECT budget FROM users WHERE id = ?", (uid,)).fetchone()
        if user and user["budget"] is not None and total > int(user["budget"]):
            return {"error": "Order exceeds the user's saved budget."}
        confirmation_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO order_previews (user_id, confirmation_id, total, cart_snapshot, expires_at)
               VALUES (?, ?, ?, ?, ?)""",
            (uid, confirmation_id, total, cart_snapshot, time.time() + 600)
        )
        conn.commit()
        return {
            "confirmation_id": confirmation_id,
            "items": [dict(x) for x in items],
            "total": total,
            "requires_high_value_confirmation": total > 2000,
            "message": "Ask the user to confirm this exact order before placement."
        }
    finally:
        conn.close()


@mcp.tool()
def place_order(confirmation_id: str, high_value_confirmed: bool = False) -> dict:
    """Place only the exact previewed order after explicit user confirmation."""
    conn = get_conn()
    try:
        preview = conn.execute(
            "SELECT * FROM order_previews WHERE confirmation_id = ?",
            (confirmation_id,)
        ).fetchone()
        if not preview:
            return {"error": "Invalid or already-used confirmation ID"}
        uid = scoped_user_id(preview["user_id"])
        if not preview["expires_at"] or time.time() >= float(preview["expires_at"]):
            conn.execute("DELETE FROM order_previews WHERE confirmation_id = ?", (confirmation_id,))
            conn.commit()
            return {"error": "Confirmation expired. Create a new preview."}
        validate_user_cart(conn, uid)
        items = conn.execute(
            """SELECT c.dish_id, c.quantity, d.price, r.is_open
               FROM cart c JOIN dishes d ON d.id = c.dish_id
               JOIN restaurants r ON r.id = d.restaurant_id
               WHERE c.user_id = ?""",
            (uid,)
        ).fetchall()
        if not items:
            return {"error": "Cart is empty"}
        if any(str(x["is_open"]).lower() not in ("1", "true", "yes", "open") for x in items):
            return {"error": "Restaurant is closed. Remove its dishes before ordering."}
        total = sum(int(x["price"]) * int(x["quantity"]) for x in items)
        if total != int(preview["total"]) or not snapshot_matches(preview["cart_snapshot"], items):
            return {"error": "Cart changed after preview. Create a new preview."}
        user = conn.execute("SELECT budget FROM users WHERE id = ?", (uid,)).fetchone()
        if user and user["budget"] is not None and total > int(user["budget"]):
            return {"error": "Order exceeds the user's saved budget."}
        if total > 2000 and not high_value_confirmed:
            return {
                "error": "Order exceeds ₹2,000. Explicit high-value confirmation is required.",
                "requires_high_value_confirmation": True
            }
        cursor = conn.execute(
            """INSERT INTO orders (user_id, total, status, confirmation_id)
               VALUES (?, ?, 'PLACED', ?)""",
            (uid, total, confirmation_id)
        )
        order_id = cursor.lastrowid
        for item in items:
            conn.execute(
                """INSERT INTO order_items (order_id, dish_id, quantity, price)
                   VALUES (?, ?, ?, ?)""",
                (order_id, item["dish_id"], item["quantity"], item["price"])
            )
        conn.execute("DELETE FROM cart WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM order_previews WHERE confirmation_id = ?", (confirmation_id,))
        conn.commit()
        return {"order_id": order_id, "status": "PLACED", "total": total}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@mcp.tool()
def track_order(order_id: int, user_id: int) -> dict:
    """Track only an order belonging to the authenticated user."""
    uid = scoped_user_id(user_id)
    conn = get_conn()
    try:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, uid)
        ).fetchone()
        if not order:
            return {"error": "Order not found"}
        stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        status = order["status"]
        if status in stages and status != "DELIVERED":
            status = stages[stages.index(status) + 1]
            conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
            conn.commit()
        return {"order_id": order_id, "status": status,
                "delivery_eta_minutes": order["delivery_eta_minutes"]}
    finally:
        conn.close()


@mcp.tool()
def cancel_order(order_id: int, user_id: int) -> dict:
    """Cancel only the authenticated user's order before preparation starts."""
    uid = scoped_user_id(user_id)
    conn = get_conn()
    try:
        order = conn.execute(
            "SELECT status FROM orders WHERE id = ? AND user_id = ?", (order_id, uid)
        ).fetchone()
        if not order:
            return {"error": "Order not found"}
        if order["status"] not in ("PLACED", "ACCEPTED"):
            return {"error": "Order cannot be cancelled"}
        conn.execute(
            "UPDATE orders SET status = 'CANCELLED' WHERE id = ?", (order_id,)
        )
        conn.commit()
        return {"order_id": order_id, "status": "CANCELLED"}
    finally:
        conn.close()


class BearerAuthMiddleware:
    """Bind each Streamable HTTP MCP request to the user owning its bearer token."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        authorization = headers.get(b"authorization", b"").decode("latin1")
        if not authorization.startswith("Bearer "):
            return await self._unauthorized(scope, receive, send, "Bearer token required")
        token = authorization[7:].strip()
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT user_id FROM auth_tokens WHERE token = ?", (token,)
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return await self._unauthorized(scope, receive, send, "Invalid bearer token")
        marker = _authenticated_user.set(int(row["user_id"]))
        try:
            await self.app(scope, receive, send)
        finally:
            _authenticated_user.reset(marker)

    async def _unauthorized(self, scope, receive, send, message):
        body = ('{"detail":"' + message + '"}').encode()
        await send({"type": "http.response.start", "status": 401,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


if __name__ == "__main__":
    import uvicorn
    http_app = mcp.http_app(path="/mcp")
    http_app.add_middleware(BearerAuthMiddleware)
    uvicorn.run(http_app, host="0.0.0.0", port=8003)
