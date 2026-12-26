
import re
from fastapi import HTTPException


def words(value):
    if isinstance(value, (list, tuple, set)):
            text = " ".join(str(x) for x in value)
                else:
                        text = str(value or "")

                            return {
                                    word.strip()
                                            for word in re.split(r"[,;:\[\]\s]+", text.lower())
                                                    if word.strip() and word.strip() != "none"
                                                        }


                                                        def norm(value):
                                                            return re.sub(r"[^a-z]", "", str(value or "").lower())


                                                            def check_dishes(conn, user_id, dish_ids):
                                                                user = conn.execute(
                                                                        "SELECT diet, allergens FROM users WHERE id=?",
                                                                                (user_id,)
                                                                                    ).fetchone()

                                                                                        if not user:
                                                                                                raise HTTPException(status_code=404, detail="User not found")

                                                                                                    diet = norm(user["diet"])
                                                                                                        user_allergens = words(user["allergens"])

                                                                                                            for dish_id in dish_ids:
                                                                                                                    dish = conn.execute(
                                                                                                                                'SELECT * FROM dishes WHERE id=?',
                                                                                                                                            (dish_id,)
                                                                                                                                                    ).fetchone()

                                                                                                                                                            if not dish:
                                                                                                                                                                        raise HTTPException(
                                                                                                                                                                                        status_code=404,
                                                                                                                                                                                                        detail=f"Dish {dish_id} not found"
                                                                                                                                                                                                                    )

                                                                                                                                                                                                                            veg = norm(dish["veg_type"])

                                                                                                                                                                                                                                    if diet in ("", "any", "none", "nonveg", "nonvegetarian"):
                                                                                                                                                                                                                                                ok = True
                                                                                                                                                                                                                                                        elif diet == "jain":
                                                                                                                                                                                                                                                                    ok = (
                                                                                                                                                                                                                                                                                    dish["jain_friendly"] == 1
                                                                                                                                                                                                                                                                                                    and veg in ("veg", "vegetarian", "vegan")
                                                                                                                                                                                                                                                                                                                )
                                                                                                                                                                                                                                                                                                                        elif diet in ("egg", "eggetarian"):
                                                                                                                                                                                                                                                                                                                                    ok = veg in ("veg", "vegetarian", "vegan", "egg", "eggetarian")
                                                                                                                                                                                                                                                                                                                                            elif diet == "vegan":
                                                                                                                                                                                                                                                                                                                                                        ok = veg == "vegan"
                                                                                                                                                                                                                                                                                                                                                                else:
                                                                                                                                                                                                                                                                                                                                                                            ok = veg in ("veg", "vegetarian", "vegan")

                                                                                                                                                                                                                                                                                                                                                                                    dish_allergens = words(dish["allergens"])
                                                                                                                                                                                                                                                                                                                                                                                            bad = user_allergens & dish_allergens

                                                                                                                                                                                                                                                                                                                                                                                                    if bad or not ok:
                                                                                                                                                                                                                                                                                                                                                                                                                why = (
                                                                                                                                                                                                                                                                                                                                                                                                                                "allergen: " + ", ".join(sorted(bad))
                                                                                                                                                                                                                                                                                                                                                                                                                                                if bad else "diet mismatch"
                                                                                                                                                                                                                                                                                                                                                                                                                                                            )
                                                                                                                                                                                                                                                                                                                                                                                                                                                                        raise HTTPException(
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        status_code=400,
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        detail=f"{dish['name']} blocked ({why})"
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    )

                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        return True
