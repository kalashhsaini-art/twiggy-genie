import unittest
from app.main import calculate_travel_minutes


class DeliveryEtaCalculationTests(unittest.TestCase):
    def test_same_coordinates_have_zero_travel_time(self):
        self.assertEqual(calculate_travel_minutes(28.6139, 77.2090, 28.6139, 77.2090), 0)

    def test_travel_time_is_symmetric(self):
        forward = calculate_travel_minutes(28.6139, 77.2090, 19.0760, 72.8777)
        reverse = calculate_travel_minutes(19.0760, 72.8777, 28.6139, 77.2090)
        self.assertEqual(forward, reverse)
        self.assertGreater(forward, 0)


if __name__ == "__main__":
    unittest.main()
