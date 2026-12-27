import unittest

from app.main import app


class ApplicationRouteSmokeTests(unittest.TestCase):
    def test_required_api_routes_exist(self):
        paths = {route.path for route in app.routes}
        required = {
            "/api/eval/token",
            "/api/chat",
            "/cart/add",
            "/cart/{user_id}",
            "/orders/preview/{user_id}",
            "/orders/place",
            "/orders/track/{order_id}",
            "/orders/cancel/{order_id}",
            "/ui",
        }
        self.assertTrue(required.issubset(paths), required - paths)

    def test_application_has_expected_title(self):
        self.assertEqual(app.title, "Twiggy Genie API")


if __name__ == "__main__":
    unittest.main()
