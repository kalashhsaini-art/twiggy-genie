import math
from fastapi.responses import JSONResponse
from fastapi import Request
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.database import get_db, init_db


def calculate_travel_minutes(lat1, lng1, lat2, lng2):
    radius = 6371
    a1, a2 = math.radians(lat1), math.radians(lat2)
    da = math.radians(lat2-lat1)
    dl = math.radians(lng2-lng1)
    a = math.sin(da/2)**2 + math.cos(a1)*math.cos(a2)*math.sin(dl/2)**2
    distance = 2*radius*math.asin(math.sqrt(a))
    return math.ceil(distance*2)

app = FastAPI(title="Twiggy Genie API")


@app.middleware("http")
async def verify_bearer_token(request, call_next):
    path = request.url.path

    if path.startswith("/cart/") or path.startswith("/orders/"):
        auth = request.headers.get("Authorization", "")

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



def validate_dish_for_user(conn, user_id, dish_id):
    import json

    user = conn.execute(
        "SELECT diet, allergens FROM users WHERE id = ?",
        (user_id,)
    ).fetchone()

    dish = conn.execute(
        """SELECT veg_type, jain_friendly, allergens
           FROM dishes WHERE id = ?""",
        (dish_id,)
    ).fetchone()

    if not user or not dish:
        raise HTTPException(status_code=404, detail="User or dish not found")

    diet = str(user["diet"] or "").strip().lower()
    veg = str(dish["veg_type"] or "").strip().lower()

    allowed = {
        "veg": {"veg", "vegetarian"},
        "vegetarian": {"veg", "vegetarian"},
        "jain": {"veg", "vegetarian"},
        "eggetarian": {"veg", "vegetarian", "egg", "eggs"},
        "nonveg": {"veg", "vegetarian", "egg", "eggs", "nonveg", "non veg", "non-veg"},
        "non-veg": {"veg", "vegetarian", "egg", "eggs", "nonveg", "non veg", "non-veg"},
    }

    if diet in allowed and veg not in allowed[diet]:
        raise HTTPException(status_code=400, detail="Dietary preference mismatch")

    if diet == "jain" and not dish["jain_friendly"]:
        raise HTTPException(status_code=400, detail="Dish is not Jain-friendly")

    def values(raw):
        try:
            return {str(x).lower().strip() for x in json.loads(raw or "[]")}
        except (ValueError, TypeError):
            return set()

    conflicts = values(user["allergens"]) & values(dish["allergens"])

    if conflicts:
        raise HTTPException(
            status_code=400,
            detail="Allergen conflict: " + ", ".join(sorted(conflicts))
        )


def validate_user_cart(conn, user_id):
    items = conn.execute(
        "SELECT dish_id FROM cart WHERE user_id = ?",
        (user_id,)
    ).fetchall()

    for item in items:
        validate_dish_for_user(conn, user_id, item["dish_id"])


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
def get_user(user_id: int):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    conn.close()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return dict(user)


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

    conn.execute(
        "INSERT INTO cart (user_id, dish_id, quantity) VALUES (?, ?, ?)",
        (item.user_id, item.dish_id, item.quantity)
    )
    conn.commit()
    conn.close()
    return {"message": "Item added to cart"}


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
    confirmation_id = str(uuid.uuid4())

    conn.execute("""
        INSERT INTO order_previews (user_id, confirmation_id, total)
        VALUES (?, ?, ?)
    """, (user_id, confirmation_id, total))

    conn.commit()
    conn.close()

    return {
        "confirmation_id": confirmation_id,
        "items": [dict(item) for item in items],
        "total": total,
        "message": "Please confirm before placing your order."
    }


@app.post("/orders/place")
def place_order(confirmation_id: str, request: Request, delivery_lat: float | None = None, delivery_lng: float | None = None):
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
    if delivery_lat is not None and delivery_lng is not None:
        eta_rows = conn.execute("SELECT d.prep_minutes, r.lat, r.lng FROM cart c JOIN dishes d ON c.dish_id=d.id JOIN restaurants r ON d.restaurant_id=r.id WHERE c.user_id=?", (user_id,)).fetchall()
        if eta_rows:
            delivery_eta_minutes = max(int(x[0]) + calculate_travel_minutes(float(x[1]), float(x[2]), delivery_lat, delivery_lng) for x in eta_rows)
    order_id = cursor.lastrowid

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
        "status": "PLACED",
        "message": "Order placed successfully"
    }


@app.get("/orders/track/{order_id}")
def track_order(order_id: int, request: Request):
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

    result = {
        "order_id": order["id"],
        "status": order["status"],
        "message": "Order status fetched successfully"
    }
    conn.close()
    return result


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


@app.post("/api/eval/token")
def eval_token():
    import secrets

    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS auth_tokens (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL
        )
    """)

    cursor = conn.execute(
        "INSERT INTO users (name, city, diet, budget) VALUES (?, ?, ?, ?)",
        ("Twiggy User", "Delhi", "veg", 500)
    )

    user_id = cursor.lastrowid
    token = secrets.token_urlsafe(32)

    conn.execute(
        "INSERT INTO auth_tokens (token, user_id) VALUES (?, ?)",
        (token, user_id)
    )

    conn.commit()
    conn.close()

    return {
        "user_id": user_id,
        "access_token": token,
        "token_type": "Bearer"
    }



@app.post("/api/chat")
async def genie_chat(payload: dict):
    import json

    message = str(payload.get("message", "")).strip()
    city = str(payload.get("city", "Delhi")).strip()
    profile = payload.get("profile") or {}
    diet = str(profile.get("diet", "any")).lower()
    allergens = [str(a).lower() for a in profile.get("allergens", [])]

    conn = get_db()
    try:
        rows = conn.execute("""
            SELECT dishes.*, restaurants.name AS restaurant_name,
                   restaurants.city AS restaurant_city,
                   restaurants.is_open AS restaurant_is_open
            FROM dishes
            JOIN restaurants ON dishes.restaurant_id = restaurants.id
            WHERE LOWER(restaurants.city) = LOWER(?)
              AND restaurants.is_open = 1
        """, (city,)).fetchall()

        results = []
        for row in rows:
            dish = dict(row)
            veg_type = str(dish.get("veg_type", "")).lower()

            veg_type = veg_type.strip().lower().replace("_", "-")
            if diet in ("veg", "vegetarian") and veg_type not in ("veg", "vegetarian"):
                continue
            if diet in ("non-veg", "nonveg", "non vegetarian", "nonvegetarian") and veg_type not in ("non-veg", "nonveg", "non veg"):
                continue
            if diet in ("egg", "eggetarian") and veg_type not in ("veg", "vegetarian", "egg", "eggetarian"):
                continue
            if diet == "jain" and (
                veg_type not in ("veg", "vegetarian")
                or not bool(dish.get("jain_friendly"))
            ):
                continue
            if diet == "vegan" and veg_type != "vegan":
                continue

            raw_allergens = dish.get("allergens") or []
            if isinstance(raw_allergens, str):
                try:
                    raw_allergens = json.loads(raw_allergens)
                except (ValueError, TypeError):
                    raw_allergens = raw_allergens.replace(";", ",").split(",")

            dish_allergens = {str(a).strip().lower() for a in raw_allergens if str(a).strip()}
            if set(allergens).intersection(dish_allergens):
                continue

            results.append(dish)

        return {
            "reply": f"Found {len(results)} matching dishes in {city}.",
            "results": results
        }
    finally:
        conn.close()

from fastapi.responses import FileResponse

@app.get("/ui")
def genie_ui():
    return FileResponse("app/static/index.html")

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
