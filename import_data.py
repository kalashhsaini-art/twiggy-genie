import json
import sqlite3

DB = "twiggy.db"
DATA = "data/twiggy_genie_v1"

with open(f"{DATA}/restaurants.json") as f:
    restaurants = json.load(f)

with open(f"{DATA}/dishes.json") as f:
    dishes = json.load(f)

conn = sqlite3.connect(DB)

conn.execute("""
CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT,
    city TEXT,
    cuisine TEXT,
    description TEXT,
    lat REAL,
    lng REAL,
    rating REAL,
    open_hours TEXT,
    is_open INTEGER,
    price_band INTEGER
)
""")

conn.execute("""
CREATE TABLE IF NOT EXISTS dishes (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT,
    name TEXT,
    veg_type TEXT,
    jain_friendly INTEGER,
    spice_level INTEGER,
    allergens TEXT,
    price INTEGER,
    prep_minutes INTEGER,
    rating REAL
)
""")

conn.executemany("""
INSERT OR REPLACE INTO restaurants
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
""", [
    (
        r["id"], r["name"], r["city"], r["cuisine"],
        r["description"], r["lat"], r["lng"], r["rating"],
        r["open_hours"], int(r["is_open"]), r["price_band"]
    )
    for r in restaurants
])

conn.executemany("""
INSERT OR REPLACE INTO dishes
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
""", [
    (
        d["id"], d["restaurant_id"], d["name"], d["veg_type"],
        int(d["jain_friendly"]), d["spice_level"],
        json.dumps(d["allergens"]), d["price"],
        d["prep_minutes"], d["rating"]
    )
    for d in dishes
])

conn.execute("CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id)")
conn.execute("CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city)")

conn.commit()
print("Restaurants imported:", len(restaurants))
print("Dishes imported:", len(dishes))

conn.close()
