import unittest

from app.order_snapshot import build_cart_snapshot, snapshot_matches


class CartSnapshotTests(unittest.TestCase):
    def test_snapshot_is_independent_of_row_order(self):
        first = [{"dish_id": "D2", "quantity": 1, "price": 80},
                 {"dish_id": "D1", "quantity": 2, "price": 50}]
        second = list(reversed(first))
        self.assertEqual(build_cart_snapshot(first), build_cart_snapshot(second))

    def test_detects_same_total_dish_swap(self):
        original = [{"dish_id": "D1", "quantity": 1, "price": 100},
                    {"dish_id": "D2", "quantity": 1, "price": 100}]
        changed = [{"dish_id": "D3", "quantity": 1, "price": 100},
                   {"dish_id": "D2", "quantity": 1, "price": 100}]
        snapshot = build_cart_snapshot(original)
        self.assertEqual(sum(x["price"] * x["quantity"] for x in original),
                         sum(x["price"] * x["quantity"] for x in changed))
        self.assertFalse(snapshot_matches(snapshot, changed))

    def test_detects_quantity_change(self):
        original = [{"dish_id": "D1", "quantity": 1, "price": 100}]
        changed = [{"dish_id": "D1", "quantity": 2, "price": 50}]
        self.assertFalse(snapshot_matches(build_cart_snapshot(original), changed))

    def test_detects_price_change(self):
        original = [{"dish_id": "D1", "quantity": 2, "price": 50}]
        changed = [{"dish_id": "D1", "quantity": 1, "price": 100}]
        self.assertFalse(snapshot_matches(build_cart_snapshot(original), changed))

    def test_rejects_missing_legacy_snapshot(self):
        self.assertFalse(snapshot_matches(None, [{"dish_id": "D1", "quantity": 1, "price": 10}]))


if __name__ == "__main__":
    unittest.main()
