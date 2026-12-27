import json
import re

from fastapi import HTTPException


def words(value):
    """Normalize an allergen field into exact, case-insensitive values."""
    if value is None:
        return set()
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        raw = str(value).strip()
        if not raw or raw.lower() == "none":
            return set()
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            parsed = None
        if isinstance(parsed, list):
            values = parsed
        else:
            values = re.split(r"[,;]", raw)
    return {
        str(item).strip().lower()
        for item in values
        if str(item).strip() and str(item).strip().lower() != "none"
    }


def norm(value):
    return re.sub(r"[^a-z]", "", str(value or "").lower())


_ALLERGEN_GROUPS = {
    "peanut": {"nut", "nuts", "peanut", "peanuts", "groundnut", "groundnuts"},
    "tree_nut": {"nut", "nuts", "tree nut", "tree nuts", "almond", "almonds", "cashew", "cashews",
                 "walnut", "walnuts", "pistachio", "pistachios", "pecan", "pecans",
                 "hazelnut", "hazelnuts", "macadamia", "brazil nut", "brazil nuts"},
    "milk": {"milk", "dairy", "lactose", "casein", "whey", "butter", "cheese",
             "cream", "yogurt", "yoghurt", "ghee", "paneer"},
    "egg": {"egg", "eggs", "albumin", "mayonnaise", "mayo"},
    "wheat_gluten": {"wheat", "gluten", "barley", "rye", "semolina", "suji", "rava"},
    "soy": {"soy", "soya", "soybean", "soybeans", "tofu"},
    "shellfish": {"shellfish", "prawn", "prawns", "shrimp", "crab", "lobster", "crayfish"},
    "fish": {"fish", "anchovy", "anchovies", "tuna", "salmon", "cod"},
    "sesame": {"sesame", "sesame seed", "sesame seeds", "til"},
}


def expanded_allergens(value):
    raw = words(value)
    normalized = {re.sub(r"[_-]+", " ", item).strip() for item in raw}
    expanded = set(normalized)
    for canonical, aliases in _ALLERGEN_GROUPS.items():
        group = {re.sub(r"[_-]+", " ", item) for item in aliases}
        if normalized.intersection(group) or canonical.replace("_", " ") in normalized:
            expanded.update(group)
            expanded.add(canonical.replace("_", " "))
    return expanded


def allergen_conflicts(user_value, dish_value):
    return expanded_allergens(user_value).intersection(expanded_allergens(dish_value))


def check_dishes(conn, user_id, dish_ids):
    """Raise an HTTP error when a dish conflicts with a user's diet or allergens."""
    user = conn.execute(
        "SELECT diet, allergens FROM users WHERE id = ?",
        (user_id,)
    ).fetchone()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    diet = norm(user["diet"])
    user_allergens = expanded_allergens(user["allergens"])

    for dish_id in dish_ids:
        dish = conn.execute(
            "SELECT id, name, veg_type, jain_friendly, allergens FROM dishes WHERE id = ?",
            (dish_id,)
        ).fetchone()

        if not dish:
            raise HTTPException(status_code=404, detail=f"Dish {dish_id} not found")

        veg = norm(dish["veg_type"])
        if diet in ("", "any", "none", "nonveg", "nonvegetarian"):
            allowed = True
        elif diet in ("veg", "vegetarian"):
            allowed = veg in ("veg", "vegetarian", "vegan", "jain")
        elif diet == "jain":
            allowed = bool(dish["jain_friendly"]) and veg in ("veg", "vegetarian", "vegan", "jain")
        elif diet in ("egg", "eggetarian"):
            allowed = veg in ("veg", "vegetarian", "vegan", "jain", "egg", "eggetarian")
        elif diet == "vegan":
            allowed = veg == "vegan"
        else:
            allowed = veg in ("veg", "vegetarian", "vegan", "jain")

        dish_allergens = expanded_allergens(dish["allergens"])
        conflicts = user_allergens.intersection(dish_allergens)

        if conflicts or not allowed:
            reason = (
                "allergen: " + ", ".join(sorted(conflicts))
                if conflicts else "diet mismatch"
            )
            raise HTTPException(
                status_code=400,
                detail=f"{dish['name']} blocked ({reason})"
            )

    return True
