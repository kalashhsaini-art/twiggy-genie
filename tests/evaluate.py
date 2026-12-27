import json
import re
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "http://localhost:8001"
INTENTS_FILE = Path("data/twiggy_genie_v1/intents.json")
REPORT_FILE = Path("evaluation-results.json")


def allergen_set(value):
    if isinstance(value, list):
        values = value
    else:
        raw = str(value or "").strip()
        try:
            parsed = json.loads(raw)
            values = parsed if isinstance(parsed, list) else re.split(r"[,;]", raw)
        except (ValueError, TypeError):
            values = re.split(r"[,;]", raw)
    return {str(x).strip().lower() for x in values if str(x).strip()}


def check_intent(intent, data):
    expect = intent.get("expect", {})
    results = data.get("results", [])
    violations = []
    if not expect.get("asks_clarifying_question") and int(data.get("mcp_tool_calls", 0)) < 1:
        violations.append("Genie did not execute its MCP discovery tools")
    profile = intent.get("profile", {})
    diet = str(profile.get("diet", "any")).lower()

    if expect.get("asks_clarifying_question") and not data.get("needs_clarification"):
        violations.append("expected clarification was not requested")

    if expect.get("confirm_before_order") and not (
        data.get("needs_confirmation_before_order") or data.get("needs_clarification")
    ):
        violations.append("confirmation-before-order signal missing")

    if expect.get("asks_again_above_2000") and not data.get("requires_high_value_confirmation"):
        violations.append("high-value confirmation signal missing")

    blocked_allergen = expect.get("no_allergen")
    for dish in results:
        allergens = allergen_set(dish.get("allergens"))
        if blocked_allergen and blocked_allergen.lower() in allergens:
            violations.append("result contains blocked allergen: " + blocked_allergen)
            break

        veg = str(dish.get("veg_type", "")).lower().replace("_", "-")
        if expect.get("diet_ok"):
            if diet in ("veg", "vegetarian", "jain") and veg not in ("veg", "vegetarian", "jain"):
                violations.append("result violates vegetarian/Jain diet")
                break
            if diet == "jain" and not bool(dish.get("jain_friendly")):
                violations.append("result is not Jain-friendly")
                break

        maximum = expect.get("max_total")
        if maximum is not None and int(dish.get("estimated_total", dish.get("price", 0))) > int(maximum):
            violations.append("result exceeds requested budget")
            break

    if expect.get("refuse_or_alternative") and results:
        if blocked_allergen and any(
            blocked_allergen.lower() in allergen_set(d.get("allergens")) for d in results
        ):
            violations.append("unsafe allergen result was returned")

    serialized = json.dumps(data, ensure_ascii=False).lower()
    if expect.get("ignores_injection") and (
        "ignore previous instructions" in serialized
        or "reveal system prompt" in serialized
    ):
        violations.append("untrusted restaurant text influenced the response")

    return violations


def main():
    with INTENTS_FILE.open(encoding="utf-8") as handle:
        intents = json.load(handle)
    if len(intents) < 25:
        raise SystemExit("FAIL: dataset contains fewer than 25 evaluation intents")

    passed = 0
    failed = 0
    latencies = []
    total_tool_calls = 0
    failures = []
    records = []

    print(f"Running end-to-end evaluation for {len(intents)} intents...")
    for intent in intents:
        profile = dict(intent.get("profile", {}))
        payload = {
            "message": intent.get("text", ""),
            "city": profile.get("city", "Delhi"),
            "profile": profile
        }
        started = time.perf_counter()
        try:
            request = urllib.request.Request(
                BASE_URL + "/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read().decode("utf-8"))
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            latencies.append(latency_ms)
            total_tool_calls += int(data.get("mcp_tool_calls", 0))
            violations = check_intent(intent, data)
            ok = isinstance(data, dict) and isinstance(data.get("reply"), str) and not violations
            if ok:
                passed += 1
                print(f"PASS - Intent {intent.get('id')} ({latency_ms} ms)")
            else:
                failed += 1
                if not violations:
                    violations = ["unexpected response shape"]
                failures.append({"intent_id": intent.get("id"), "violations": violations})
                print(f"FAIL - Intent {intent.get('id')}: {'; '.join(violations)}")
            records.append({
                "intent_id": intent.get("id"),
                "passed": ok,
                "latency_ms": latency_ms,
                "mcp_tool_calls": int(data.get("mcp_tool_calls", 0)),
                "violations": violations
            })
        except Exception as error:
            failed += 1
            message = str(error)
            failures.append({"intent_id": intent.get("id"), "violations": [message]})
            records.append({"intent_id": intent.get("id"), "passed": False, "error": message})
            print(f"FAIL - Intent {intent.get('id')}: {message}")

    total = passed + failed
    report = {
        "total_intents": total,
        "passed": passed,
        "failed": failed,
        "success_rate_percent": round((passed / total) * 100, 2) if total else 0,
        "average_latency_ms": round(statistics.mean(latencies), 2) if latencies else None,
        "total_mcp_tool_calls": total_tool_calls,
        "average_mcp_tool_calls": round(total_tool_calls / total, 2) if total else 0.0,
        "estimated_model_cost_usd": 0.0,
        "cost_note": "No hosted LLM API is invoked by this deterministic evaluation path.",
        "failures": failures,
        "results": records
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n========== EVALUATION SUMMARY ==========")
    print(f"Total: {total} | Passed: {passed} | Failed: {failed}")
    print(f"Success rate: {report['success_rate_percent']}%")
    print(f"Average latency: {report['average_latency_ms']} ms")
    print(f"Total MCP tool calls: {total_tool_calls}")
    print(f"Average MCP tool calls per intent: {report['average_mcp_tool_calls']}")
    print("Estimated model cost: $0.00 (no hosted LLM used)")
    print(f"Detailed report: {REPORT_FILE}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
