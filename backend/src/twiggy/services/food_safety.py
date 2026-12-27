from twiggy.models import Dish, UserProfile
from twiggy.services.errors import CommerceError

_ALLERGEN_ALIASES = {
    "dairy": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "peanut": "peanut",
    "peanuts": "peanut",
    "shellfish": "shellfish",
    "soy": "soy",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
}


def canonical_allergen(value: str) -> str:
    normalized = value.strip().casefold().replace("-", " ").replace("_", " ")
    canonical = _ALLERGEN_ALIASES.get(normalized)
    if canonical is None:
        raise CommerceError(
            422,
            f"Allergen {value!r} is not in the dataset vocabulary; safety cannot be verified.",
        )
    return canonical


def validate_profile_allergens(profile: UserProfile) -> set[str]:
    return {canonical_allergen(value) for value in profile.allergens}


def validate_dish_for_profile(dish: Dish, profile: UserProfile) -> None:
    user_allergens = validate_profile_allergens(profile)
    if profile.diet == "veg" and dish.veg_type != "veg":
        raise CommerceError(409, "This dish does not meet the user's vegetarian restriction.")
    if profile.diet == "jain" and (
        dish.veg_type != "veg" or not dish.jain_friendly
    ):
        raise CommerceError(409, "This dish is not marked Jain-friendly.")

    if (
        not isinstance(dish.allergens, list)
        or any(
        not isinstance(allergen, str) or not allergen.strip()
        for allergen in dish.allergens
        )
    ):
        raise CommerceError(
            409,
            "Dish allergen information is unavailable; safety cannot be verified.",
        )

    try:
        dish_allergens = {canonical_allergen(value) for value in dish.allergens}
    except CommerceError as exc:
        raise CommerceError(
            409,
            "Dish allergen information cannot be interpreted; safety cannot be verified.",
        ) from exc
    restricted = sorted(user_allergens.intersection(dish_allergens))
    if restricted:
        dish_allergens_sorted = sorted(dish_allergens)
        nonrestricted = sorted(dish_allergens.difference(user_allergens))
        raise CommerceError(
            409,
            "This dish contains restricted allergens.",
            details={
                "validation": "allergen_restriction",
                "restricted_allergens": restricted,
                "dish_allergens": dish_allergens_sorted,
                "nonrestricted_dish_allergens": nonrestricted,
            },
        )


def dish_is_safe_for_profile(dish: Dish, profile: UserProfile) -> bool:
    try:
        validate_dish_for_profile(dish, profile)
    except CommerceError as exc:
        if exc.status_code == 409:
            return False
        raise
    return True

