import unittest

from app.main import normalize_hinglish_message


class HinglishNormalizationTests(unittest.TestCase):
    def test_basic_food_request(self):
        self.assertEqual(
            normalize_hinglish_message("Mujhe paneer chahiye"),
            "i want paneer want",
        )

    def test_allergen_and_spice_constraints(self):
        self.assertEqual(
            normalize_hinglish_message("Bina peanut, kam teekha"),
            "without peanut, less spicy",
        )

    def test_quantity_followup(self):
        self.assertEqual(
            normalize_hinglish_message("Do kar do"),
            "make it two",
        )


if __name__ == "__main__":
    unittest.main()
