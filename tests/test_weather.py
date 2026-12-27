import unittest

from app.weather import suggestions_for_weather


class WeatherSuggestionTests(unittest.TestCase):
    def test_rainy_weather_suggests_warm_food(self):
        self.assertIn("hot soup", suggestions_for_weather(22, 61))

    def test_hot_weather_suggests_light_food(self):
        self.assertIn("fresh fruit bowl", suggestions_for_weather(36, 0))

    def test_cold_weather_suggests_warm_meals(self):
        self.assertIn("dal khichdi", suggestions_for_weather(10, 0))

    def test_mild_weather_suggests_balanced_meals(self):
        self.assertIn("balanced thali", suggestions_for_weather(24, 1))


if __name__ == "__main__":
    unittest.main()
