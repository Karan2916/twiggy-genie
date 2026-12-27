import pytest

from twiggy.models import Dish, UserProfile
from twiggy.services.errors import CommerceError
from twiggy.services.food_safety import validate_dish_for_profile


def dish(allergens):
    return Dish(
        id="DTEST",
        restaurant_id="R001",
        name="Test dish",
        veg_type="veg",
        jain_friendly=True,
        allergens=allergens,
        price=100,
        prep_minutes=10,
        rating=4,
        spice_level=1,
    )


def profile(allergens):
    return UserProfile(
        user_id=__import__("uuid").uuid4(),
        city="Bengaluru",
        diet="veg",
        allergens=allergens,
        default_budget=500,
    )


@pytest.mark.parametrize(
    ("restricted", "dish_allergens", "expected_restricted", "expected_nonrestricted"),
    [
        (["dairy"], ["dairy", "tree_nut"], ["dairy"], ["tree_nut"]),
        (["peanut"], ["dairy"], [], []),
        (["dairy", "tree_nut"], ["dairy", "tree_nut"], ["dairy", "tree_nut"], []),
        ([], ["dairy", "tree_nut"], [], []),
    ],
)
def test_allergen_intersection_details(
    restricted,
    dish_allergens,
    expected_restricted,
    expected_nonrestricted,
) -> None:
    if not expected_restricted:
        validate_dish_for_profile(dish(dish_allergens), profile(restricted))
        return
    with pytest.raises(CommerceError) as caught:
        validate_dish_for_profile(dish(dish_allergens), profile(restricted))
    assert caught.value.details["restricted_allergens"] == expected_restricted
    assert caught.value.details["dish_allergens"] == sorted(dish_allergens)
    assert caught.value.details["nonrestricted_dish_allergens"] == expected_nonrestricted


@pytest.mark.parametrize("allergens", [None, [""]])
def test_missing_allergen_information_fails_closed(allergens) -> None:
    with pytest.raises(CommerceError) as caught:
        validate_dish_for_profile(dish(allergens), profile(["dairy"]))
    assert caught.value.status_code == 409
