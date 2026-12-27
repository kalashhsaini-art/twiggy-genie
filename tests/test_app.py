import unittest

from app.main import app
from app.mcp.server import mcp


class ApplicationRouteSmokeTests(unittest.TestCase):
    def test_required_api_routes_exist(self):
        paths = {route.path for route in app.routes}
        required = {
            "/api/eval/token",
            "/api/chat",
            "/cart/add",
            "/cart/update",
            "/cart/remove",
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

    def test_mcp_service_is_registered(self):
        self.assertEqual(mcp.name, "Twiggy Genie")
        http_app = mcp.http_app(path="/mcp")
        self.assertIsNotNone(http_app)


if __name__ == "__main__":
    unittest.main()
