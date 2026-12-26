import json
import urllib.request
import urllib.error

BASE_URL = "http://localhost:8001"
INTENTS_FILE = "data/twiggy_genie_v1/intents.json"

with open(INTENTS_FILE, encoding="utf-8") as f:
    intents = json.load(f)

passed = 0
failed = 0

print(f"\nRunning evaluation for {len(intents)} intents...\n")

for intent in intents:
    payload = {
        "message": intent.get("text", ""),
        "city": intent.get("city", "Delhi"),
        "profile": intent.get("profile", {})
    }

    try:
        request = urllib.request.Request(
            BASE_URL + "/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))

        if isinstance(data, dict) and "reply" in data:
            passed += 1
            print(f"PASS - Intent {intent.get('id')}")
        else:
            failed += 1
            print(f"FAIL - Intent {intent.get('id')}: unexpected response")

    except Exception as e:
        failed += 1
        print(f"FAIL - Intent {intent.get('id')}: {e}")

print("\n========== EVALUATION SUMMARY ==========")
print(f"Total:  {len(intents)}")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
print(f"Pass rate: {passed / len(intents) * 100:.1f}%")
