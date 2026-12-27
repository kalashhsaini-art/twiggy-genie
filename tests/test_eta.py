import unittest
from app.main import calculate_travel_minutes
from app.database import get_db


class DeliveryEtaCalculationTests(unittest.TestCase):
    def test_same_coordinates_have_zero_travel_time(self):
        self.assertEqual(calculate_travel_minutes(28.6139, 77.2090, 28.6139, 77.2090), 0)

    def test_orders_table_persists_eta_column(self):
        conn = get_db()
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()}
        conn.close()
        self.assertIn("delivery_eta_minutes", columns)

    def test_travel_time_is_symmetric(self):
        forward = calculate_travel_minutes(28.6139, 77.2090, 19.0760, 72.8777)
        reverse = calculate_travel_minutes(19.0760, 72.8777, 28.6139, 77.2090)
        self.assertEqual(forward, reverse)
        self.assertGreater(forward, 0)


if __name__ == "__main__":
    unittest.main()
