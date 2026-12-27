import secrets
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.database import get_db
from app.main import app


class GeniePreferenceMemoryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.email = "memory-" + secrets.token_hex(6) + "@example.test"
        signup = self.client.post("/auth/signup", json={
            "name": "Memory User", "email": self.email,
            "password": "test-password-123", "city": "Ambala",
            "diet": "veg", "allergens": [], "budget": 600,
        })
        self.assertEqual(signup.status_code, 200)
        self.token = signup.json()["token"]
        self.user_id = self.client.get(
            "/api/me", headers={"Authorization": "Bearer " + self.token}
        ).json()["id"]
        self.restaurant_id = "TST" + secrets.token_hex(3).upper()
        self.dish_id = "TST" + secrets.token_hex(3).upper()
        conn = get_db()
        conn.execute("""CREATE TABLE IF NOT EXISTS restaurants (
            id TEXT PRIMARY KEY, name TEXT, city TEXT, cuisine TEXT, description TEXT,
            lat REAL, lng REAL, rating REAL, open_hours TEXT, is_open INTEGER, price_band INTEGER
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS dishes (
            id TEXT PRIMARY KEY, restaurant_id TEXT, name TEXT, veg_type TEXT,
            jain_friendly INTEGER, spice_level INTEGER, allergens TEXT, price INTEGER,
            prep_minutes INTEGER, rating REAL
        )""")
        conn.execute("INSERT INTO restaurants VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.restaurant_id, "Test Kitchen", "Ambala", "Indian", "Test data",
             30.37, 76.78, 4.5, "10:00-22:00", 1, 2))
        conn.execute("INSERT INTO dishes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.dish_id, self.restaurant_id, "Paneer Tikka", "veg", 1, 2,
             "[]", 180, 15, 4.5))
        cursor = conn.execute(
            "INSERT INTO orders (user_id, total, status) VALUES (?, ?, 'DELIVERED')",
            (self.user_id, 180)
        )
        self.order_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO order_items (order_id, dish_id, quantity, price) VALUES (?, ?, 1, 180)",
            (self.order_id, self.dish_id)
        )
        conn.commit()
        conn.close()

    def tearDown(self):
        conn = get_db()
        conn.execute("DELETE FROM order_items WHERE order_id = ?", (self.order_id,))
        conn.execute("DELETE FROM orders WHERE id = ?", (self.order_id,))
        conn.execute("DELETE FROM dishes WHERE id = ?", (self.dish_id,))
        conn.execute("DELETE FROM restaurants WHERE id = ?", (self.restaurant_id,))
        conn.execute("DELETE FROM auth_tokens WHERE user_id = ?", (self.user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (self.user_id,))
        conn.commit()
        conn.close()

    def _fake_tool(self, calls):
        async def run(name, arguments, token=None):
            calls.append((name, dict(arguments)))
            if name == "search_restaurants":
                return [{
                    "id": self.restaurant_id, "name": "Test Kitchen",
                    "city": "Ambala", "cuisine": "Indian", "is_open": 1, "rating": 4.5,
                }]
            if name == "get_menu":
                return [{
                    "id": self.dish_id, "name": "Paneer Tikka", "veg_type": "veg",
                    "jain_friendly": 1, "allergens": "[]", "price": 180,
                    "prep_minutes": 15, "spice_level": 2, "rating": 4.5,
                }]
            raise AssertionError(name)
        return run

    def test_chat_uses_saved_profile_and_most_ordered_dish(self):
        calls = []
        async def no_rewrite(_message):
            return None
        with patch("app.agent.run_tool", side_effect=self._fake_tool(calls)), \
             patch("app.agent.refine_search_query", side_effect=no_rewrite):
            response = self.client.post("/api/chat", headers={
                "Authorization": "Bearer " + self.token
            }, json={
                "message": "my usual", "city": "Delhi",
                "profile": {"city": "Delhi", "diet": "nonveg", "budget": 1},
            })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["preference_memory"]["name"], "Paneer Tikka")
        self.assertEqual(calls[0][1]["city"], "Ambala")
        self.assertEqual(calls[0][1]["query"], "paneer")
        self.assertTrue(any(x["name"] == "Paneer Tikka" for x in data["results"]))

    def test_quantity_total_must_fit_saved_budget(self):
        conn = get_db()
        conn.execute("UPDATE users SET budget = 500 WHERE id = ?", (self.user_id,))
        conn.commit()
        conn.close()
        calls = []
        async def no_rewrite(_message):
            return None
        with patch("app.agent.run_tool", side_effect=self._fake_tool(calls)), \
             patch("app.agent.refine_search_query", side_effect=no_rewrite):
            response = self.client.post("/api/chat", headers={
                "Authorization": "Bearer " + self.token
            }, json={
                "message": "order 3 Paneer Tikka", "city": "Ambala",
                "profile": {"city": "Ambala", "diet": "veg", "budget": 500},
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])

    def test_hosted_query_rewrite_updates_the_result_filter_too(self):
        calls = []
        async def rewrite(_message):
            return "Paneer Tikka"
        with patch("app.agent.run_tool", side_effect=self._fake_tool(calls)), \
             patch("app.agent.refine_search_query", side_effect=rewrite):
            response = self.client.post("/api/chat", json={
                "message": "find a healthy option", "city": "Ambala",
                "profile": {"city": "Ambala", "diet": "veg", "budget": 600},
            })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(calls[0][1]["query"], "Paneer Tikka")
        self.assertTrue(any(x["name"] == "Paneer Tikka" for x in data["results"]))


if __name__ == "__main__":
    unittest.main()
