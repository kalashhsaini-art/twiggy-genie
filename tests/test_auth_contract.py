import json
import secrets
import unittest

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
