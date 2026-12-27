import json
import secrets
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class AuthenticationContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_eval_token_has_exact_challenge_contract(self):
        response = self.client.post("/api/eval/token", json={
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Delhi",
            "budget": 500,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"token"})
        self.assertTrue(response.json()["token"])

    def test_eval_token_can_be_disabled_for_public_deployment(self):
        with patch.dict("os.environ", {"TWIGGY_DISABLE_EVAL_TOKEN": "1"}):
            response = self.client.post("/api/eval/token", json={
                "diet": "veg",
                "allergens": [],
                "city": "Delhi",
                "budget": 500,
            })
        self.assertEqual(response.status_code, 404)

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_user_profile_endpoint_is_private_and_never_exposes_password_hash(self):
        email = "private-" + secrets.token_hex(6) + "@example.test"
        signup = self.client.post("/auth/signup", json={
            "name": "Private User", "email": email, "password": "test-password-123",
            "city": "Delhi", "diet": "veg", "allergens": [], "budget": 500,
        })
        self.assertEqual(signup.status_code, 200)
        token = signup.json()["token"]
        profile = self.client.get("/api/me", headers={"Authorization": "Bearer " + token})
        user_id = profile.json()["id"]

        anonymous = self.client.get(f"/users/{user_id}")
        self.assertEqual(anonymous.status_code, 401)
        private = self.client.get(f"/users/{user_id}",
                                  headers={"Authorization": "Bearer " + token})
        self.assertEqual(private.status_code, 200)
        self.assertNotIn("password_hash", private.json())

    def test_eval_token_rejects_unsupported_diet(self):
        response = self.client.post("/api/eval/token", json={
            "diet": "vegan",
            "allergens": [],
            "city": "Delhi",
            "budget": 500,
        })
        self.assertEqual(response.status_code, 422)

    def test_signup_login_and_profile(self):
        email = "test-" + secrets.token_hex(6) + "@example.test"
        signup = self.client.post("/auth/signup", json={
            "name": "Test User",
            "email": email,
            "password": "test-password-123",
            "city": "Delhi",
            "address": "Test address",
            "diet": "jain",
            "allergens": ["peanut"],
            "budget": 700,
        })
        self.assertEqual(signup.status_code, 200)
        token = signup.json()["token"]

        profile = self.client.get("/api/me", headers={"Authorization": "Bearer " + token})
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.json()["diet"], "jain")
        self.assertEqual(profile.json()["address"], "Test address")
        self.assertNotIn("password_hash", profile.json())

        login = self.client.post("/auth/login", json={
            "email": email,
            "password": "test-password-123",
        })
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.json()["token"])

        bad_login = self.client.post("/auth/login", json={
            "email": email,
            "password": "wrong-password",
        })
        self.assertEqual(bad_login.status_code, 401)


if __name__ == "__main__":
    unittest.main()
