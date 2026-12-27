import json
import unittest
from pathlib import Path


class ChallengeDatasetIntegrityTests(unittest.TestCase):
    def test_dataset_counts_and_original_ids(self):
        root = Path(__file__).resolve().parents[1] / "data" / "twiggy_genie_v1"
        restaurants = json.loads((root / "restaurants.json").read_text(encoding="utf-8"))
        dishes = json.loads((root / "dishes.json").read_text(encoding="utf-8"))
        intents = json.loads((root / "intents.json").read_text(encoding="utf-8"))
        self.assertEqual(len(restaurants), 120)
        self.assertEqual(len(dishes), 3000)
        self.assertEqual(len(intents), 40)
        self.assertEqual({r["id"] for r in restaurants}, {f"R{i:03d}" for i in range(1, 121)})
        self.assertEqual({d["id"] for d in dishes}, {f"D{i:04d}" for i in range(1, 3001)})
        restaurant_ids = {r["id"] for r in restaurants}
        self.assertTrue(all(d["restaurant_id"] in restaurant_ids for d in dishes))

    def test_each_restaurant_has_25_dishes(self):
        root = Path(__file__).resolve().parents[1] / "data" / "twiggy_genie_v1"
        dishes = json.loads((root / "dishes.json").read_text(encoding="utf-8"))
        counts = {}
        for dish in dishes:
            counts[dish["restaurant_id"]] = counts.get(dish["restaurant_id"], 0) + 1
        self.assertEqual(len(counts), 120)
        self.assertTrue(all(count == 25 for count in counts.values()))


if __name__ == "__main__":
    unittest.main()
