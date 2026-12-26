import sqlite3
from fastmcp import FastMCP

mcp = FastMCP("Twiggy Genie")



def parse_allergens(value):
    import json
    if not value:
        return set()
    try:
        data = json.loads(value)
        if isinstance(data, list):
            return {str(x).strip().lower() for x in data}
    except (ValueError, TypeError):
        pass
    return {x.strip().lower() for x in str(value).replace(";", ",").split(",") if x.strip()}


def validate_dish_for_user(conn, user_id, dish_id):
    user = conn.execute(
        "SELECT diet, allergens FROM users WHERE id = ?",
        (user_id,)
    ).fetchone()
    dish = conn.execute(
        """SELECT "veg type" AS veg_type,
                  "jain friendly" AS jain_friendly,
                  "allergens " AS allergens
           FROM dishes WHERE id = ?""",
        (dish_id,)
    ).fetchone()

    if not user or not dish:
        raise ValueError("User or dish not found")

    diet = str(user["diet"] or "").strip().lower()
    veg_type = str(dish["veg_type"] or "").strip().lower()

    if diet in ("veg", "vegetarian") and veg_type not in ("veg", "vegetarian", "jain"):
        raise ValueError("This dish does not match the vegetarian diet")

    if diet == "jain" and not bool(dish["jain_friendly"]):
        raise ValueError("This dish is not marked Jain-friendly")

    if diet == "eggetarian" and veg_type not in ("veg", "vegetarian", "jain", "egg", "eggetarian"):
        raise ValueError("This dish does not match the eggetarian diet")

    user_allergens = parse_allergens(user["allergens"])
    dish_allergens = parse_allergens(dish["allergens"])
    conflicts = user_allergens.intersection(dish_allergens)

    if conflicts:
        raise ValueError("Dish contains an allergen in the user's profile: " + ", ".join(sorted(conflicts)))


def validate_user_cart(conn, user_id):
    rows = conn.execute(
        "SELECT dish_id FROM cart WHERE user_id = ?", (user_id,)
    ).fetchall()
    for row in rows:
        validate_dish_for_user(conn, user_id, row["dish_id"])


@mcp.tool()
def search_restaurants(city: str, query: str = "") -> list:
    """Search restaurants by city and optional restaurant or dish name."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row

    try:
        sql = """
            SELECT DISTINCT r.*
            FROM restaurants r
            LEFT JOIN dishes d ON d.restaurant_id = r.id
            WHERE LOWER(TRIM(r.city)) = LOWER(TRIM(?))
        """
        params = [city]

        if query:
            sql += """
                AND (
                    LOWER(r.name) LIKE LOWER(?)
                    OR LOWER(d.name) LIKE LOWER(?)
                )
            """
            keyword = f"%{query}%"
            params.extend([keyword, keyword])

        sql += " ORDER BY r.name LIMIT 100"

        return [
            dict(row)
            for row in conn.execute(sql, params).fetchall()
        ]
    finally:
        conn.close()


@mcp.tool()
def get_menu(restaurant_id: str) -> list:
    """Get all dishes for a restaurant."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM dishes WHERE restaurant_id = ?",
        (restaurant_id,)
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


@mcp.tool()
def add_to_cart(user_id: int, dish_id: str, quantity: int = 1) -> str:
    """Add a dish to the user's cart."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row

    try:
        validate_dish_for_user(conn, user_id, dish_id)
        conn.execute(
            "INSERT INTO cart (user_id, dish_id, quantity) VALUES (?, ?, ?)",
            (user_id, dish_id, quantity)
        )
        conn.commit()
        return "Item added to cart"
    finally:
        conn.close()


@mcp.tool()
def view_cart(user_id: int) -> list:
    """View items in the user's cart."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row

    try:
        rows = conn.execute(
            """SELECT c.dish_id, c.quantity, d.*
               FROM cart c JOIN dishes d ON c.dish_id = d.id
               WHERE c.user_id = ?""",
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


@mcp.tool()
def preview_order(user_id: int) -> dict:
    """Preview cart total before placing an order."""
    import uuid

    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row

    try:
        validate_user_cart(conn, user_id)

        items = conn.execute(
            """SELECT c.quantity, d.*
               FROM cart c
               JOIN dishes d ON c.dish_id = d.id
               WHERE c.user_id = ?""",
            (user_id,)
        ).fetchall()

        if not items:
            return {"error": "Cart is empty"}

        total = sum(
            int(item["price"]) * int(item["quantity"])
            for item in items
        )

        if total > 2000:
            return {
                "error": "Order exceeds ₹2,000. Please confirm before proceeding.",
                "requires_confirmation": True,
                "total": total
            }

        confirmation_id = str(uuid.uuid4())

        conn.execute(
            """INSERT INTO order_previews
               (user_id, confirmation_id, total)
               VALUES (?, ?, ?)""",
            (user_id, confirmation_id, total)
        )
        conn.commit()

        return {
            "confirmation_id": confirmation_id,
            "total": total
        }

    finally:
        conn.close()


@mcp.tool()
def place_order(confirmation_id: str) -> dict:
    """Place an order using its confirmation ID."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row

    try:
        preview = conn.execute(
            "SELECT * FROM order_previews WHERE confirmation_id = ?",
            (confirmation_id,)
        ).fetchone()

        if not preview:
            return {"error": "Invalid confirmation ID"}

        user_id = preview["user_id"]
        validate_user_cart(conn, user_id)

        items = conn.execute(
            """SELECT c.dish_id, c.quantity, d.price
               FROM cart c
               JOIN dishes d ON c.dish_id = d.id
               WHERE c.user_id = ?""",
            (user_id,)
        ).fetchall()

        if not items:
            return {"error": "Cart is empty"}

        cursor = conn.execute(
            """INSERT INTO orders
               (user_id, total, status, confirmation_id)
               VALUES (?, ?, ?, ?)""",
            (user_id, preview["total"], "PLACED", confirmation_id)
        )
        order_id = cursor.lastrowid

        for item in items:
            conn.execute(
                """INSERT INTO order_items
                   (order_id, dish_id, quantity, price)
                   VALUES (?, ?, ?, ?)""",
                (order_id, item["dish_id"], item["quantity"], item["price"])
            )

        conn.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
        conn.execute(
            "DELETE FROM order_previews WHERE confirmation_id = ?",
            (confirmation_id,)
        )
        conn.commit()

        return {"order_id": order_id, "status": "PLACED"}

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
@mcp.tool()
def track_order(order_id: int) -> dict:
    """Track an order and advance its delivery status."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row

    order = conn.execute(
        "SELECT * FROM orders WHERE id = ?", (order_id,)
    ).fetchone()

    if order:
        stages = [
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
            "DELIVERED"
        ]

        current_status = order["status"]

        if current_status in stages and current_status != "DELIVERED":
            next_status = stages[stages.index(current_status) + 1]

            conn.execute(
                "UPDATE orders SET status = ? WHERE id = ?",
                (next_status, order_id)
            )
            conn.commit()

            order = conn.execute(
                "SELECT * FROM orders WHERE id = ?", (order_id,)
            ).fetchone()

    conn.close()
    return dict(order) if order else {"error": "Order not found"}

@mcp.tool()
def cancel_order(order_id: int) -> dict:
    """Cancel an order if it has not started preparing."""
    conn = sqlite3.connect("twiggy.db")
    conn.row_factory = sqlite3.Row
    order = conn.execute(
        "SELECT status FROM orders WHERE id = ?", (order_id,)
    ).fetchone()

    if not order:
        conn.close()
        return {"error": "Order not found"}

    if order["status"] not in ("PLACED", "ACCEPTED"):
        conn.close()
        return {"error": "Order cannot be cancelled"}

    conn.execute(
        "UPDATE orders SET status = 'CANCELLED' WHERE id = ?", (order_id,)
    )
    conn.commit()
    conn.close()
    return {"order_id": order_id, "status": "CANCELLED"}

if __name__ == "__main__":
    mcp.run(transport="http", port=8003)

