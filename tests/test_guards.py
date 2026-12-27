import json
import sqlite3
import unittest

from fastapi import HTTPException

from app.guards import check_dishes


class DietaryGuardTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, diet TEXT, allergens TEXT)"
        )
        self.conn.execute(
            """CREATE TABLE dishes (
                id TEXT PRIMARY KEY, name TEXT, veg_type TEXT,
                jain_friendly INTEGER, allergens TEXT
            )"""
        )
        self.conn.execute(
            "INSERT INTO users VALUES (1, 'vegetarian', '[]')"
        )
        self.conn.execute(
            "INSERT INTO dishes VALUES (?, ?, ?, ?, ?)",
            ("D1", "Paneer", "veg", 1, json.dumps(["milk"]))
        )
        self.conn.execute(
            "INSERT INTO dishes VALUES (?, ?, ?, ?, ?)",
            ("D2", "Chicken", "nonveg", 0, "[]")
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_allows_matching_vegetarian_dish(self):
        self.assertTrue(check_dishes(self.conn, 1, ["D1"]))

    def test_blocks_nonvegetarian_dish(self):
        with self.assertRaises(HTTPException) as error:
            check_dishes(self.conn, 1, ["D2"])
        self.assertEqual(error.exception.status_code, 400)

    def test_blocks_exact_allergen_match(self):
        self.conn.execute(
            "UPDATE users SET allergens = ? WHERE id = 1",
            (json.dumps(["milk"]),)
        )
        self.conn.commit()
        with self.assertRaises(HTTPException) as error:
            check_dishes(self.conn, 1, ["D1"])
        self.assertIn("milk", error.exception.detail)

    def test_reports_missing_dish(self):
        with self.assertRaises(HTTPException) as error:
            check_dishes(self.conn, 1, ["MISSING"])
        self.assertEqual(error.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
