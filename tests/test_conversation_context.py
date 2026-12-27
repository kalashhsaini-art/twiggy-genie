import unittest

from app.main import resolve_conversation_message


class ConversationContextTests(unittest.TestCase):
    def test_explicit_dish_substitution_uses_replacement(self):
        self.assertEqual(
            resolve_conversation_message(
                "Instead of paneer tikka, get dal makhani", []
            ),
            "dal makhani",
        )

    def test_replace_with_pattern(self):
        self.assertEqual(
            resolve_conversation_message("Replace pizza with dosa", []),
            "dosa",
        )

    def test_short_budget_followup_keeps_previous_dish(self):
        history = [{"role": "user", "content": "Find paneer tikka"}]
        self.assertEqual(
            resolve_conversation_message("under 300", history),
            "Find paneer tikka under 300",
        )

    def test_new_full_request_does_not_inherit_old_request(self):
        history = [{"role": "user", "content": "Find pizza"}]
        self.assertEqual(
            resolve_conversation_message("Find dosa", history),
            "Find dosa",
        )


if __name__ == "__main__":
    unittest.main()
