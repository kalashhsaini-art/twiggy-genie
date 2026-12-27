import json


def build_cart_snapshot(items):
    """Serialize the exact dish, quantity, and unit-price set in a cart."""
    normalized = []
    for item in items:
        dish_id = item["dish_id"] if "dish_id" in item.keys() else item["id"]
        normalized.append({
            "dish_id": str(dish_id),
            "quantity": int(item["quantity"]),
            "price": int(item["price"]),
        })
    normalized.sort(key=lambda row: row["dish_id"])
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"))


def snapshot_matches(snapshot, items):
    """Reject missing/legacy previews and any cart change, even equal-total swaps."""
    if not snapshot:
        return False
    try:
        return json.loads(snapshot) == json.loads(build_cart_snapshot(items))
    except (TypeError, ValueError, KeyError):
        return False
