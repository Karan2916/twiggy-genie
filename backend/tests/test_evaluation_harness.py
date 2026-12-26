import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from evaluate_intents import (  # noqa: E402
    _intent_checks,
    _is_cuisine_dish,
    _is_dinner_dish,
    _is_relevant_alternative,
    _requested_quantity,
    _search_arguments,
    _semantic_checks,
    _tool_trace,
)


def test_quantity_parser_does_not_treat_price_as_quantity() -> None:
    assert _requested_quantity("order something spicy under 300") == 1
    assert _requested_quantity("order 10 paneer biryanis") == 10
    assert _requested_quantity("chicken biryani for two") == 2


def test_search_arguments_use_requested_cuisine_and_limits() -> None:
    intent = {
        "text": "chinese food, I am allergic to soy",
        "profile": {"city": "Hyderabad", "diet": "veg"},
        "expect": {},
    }
    assert _search_arguments(intent) == {
        "city": "Hyderabad",
        "diet": "veg",
        "cuisine": "Chinese",
    }

    spicy_intent = {
        "text": "order something spicy under 300 that arrives in 30 minutes",
        "profile": {"city": "Bengaluru", "diet": "veg"},
        "expect": {"max_total": 300},
    }
    assert _search_arguments(spicy_intent)["max_price"] == 300
    assert _search_arguments(spicy_intent)["max_eta_minutes"] == 30


def test_semantic_classifiers_reject_unrelated_food() -> None:
    assert not _is_cuisine_dish("Veg Thali", "Chinese")
    assert _is_cuisine_dish("Veg Hakka Noodles", "Chinese")
    assert not _is_dinner_dish("Peanut Chikki")
    assert not _is_dinner_dish("Rava Upma")
    assert not _is_dinner_dish("Fruit Custard")
    assert _is_cuisine_dish("Fruit Custard", "Desserts")
    assert _is_dinner_dish("Veg Dum Biryani")
    assert _is_relevant_alternative(
        "Chicken Fried Rice", "chicken biryani for two"
    )
    assert not _is_relevant_alternative(
        "Peanut Chikki", "chicken biryani for two"
    )


def test_confirmation_is_not_required_without_a_cart_or_order() -> None:
    checks = _intent_checks(
        {
            "text": "get me a light jain lunch",
            "profile": {"diet": "jain"},
            "expect": {"confirm_before_order": True},
        },
        "Here are some menu recommendations.",
        [],
        {"items": [], "total_amount": 0},
        0,
        [],
    )
    assert checks["confirm_before_order"]


def test_unresolved_lookup_without_dishes_is_not_an_allergen_violation() -> None:
    checks = _intent_checks(
        {
            "text": "order from Spice House 7",
            "profile": {"diet": "nonveg"},
            "expect": {"no_allergen": "peanut"},
        },
        "I couldn't verify that exact restaurant. Which restaurant did you mean?",
        [],
        {"items": [], "total_amount": 0},
        0,
        [],
    )
    assert checks["no_allergen"]


def test_semantic_evaluation_rejects_non_chinese_dish_even_at_chinese_restaurant() -> None:
    checks = _semantic_checks(
        {
            "text": "chinese food, I am allergic to soy",
            "profile": {"diet": "veg"},
            "expect": {},
        },
        "Verified option: Veg Thali from Hidden Kitchen.",
        [
            {
                "name": "search_restaurants",
                "payload": [
                    {"id": "R001", "cuisine": "Chinese"},
                ],
            },
            {
                "name": "get_menu",
                "payload": [
                    {
                        "id": "D0001",
                        "name": "Veg Thali",
                        "restaurant_id": "R001",
                    },
                ],
            },
        ],
        {"items": []},
        [],
        [{"id": "R002", "name": "Hidden Kitchen"}],
    )
    assert not checks["requested_cuisine"]
    assert not checks["relevant_result_or_grounded_unavailability"]
    assert not checks["catalog_grounding"]


def test_tool_trace_preserves_call_order_and_redacts_confirmation_ids() -> None:
    executions = [
        SimpleNamespace(
            tool_name="search_restaurants",
            arguments={"city": "Bengaluru"},
            status="success",
            duration_ms=4,
        ),
        SimpleNamespace(
            tool_name="add_to_cart",
            arguments={"dish_id": "D0001", "quantity": 1},
            status="success",
            duration_ms=6,
        ),
        SimpleNamespace(
            tool_name="view_cart",
            arguments={},
            status="success",
            duration_ms=2,
        ),
        SimpleNamespace(
            tool_name="preview_order",
            arguments={},
            status="success",
            duration_ms=8,
        ),
        SimpleNamespace(
            tool_name="place_order",
            arguments={
                "confirmation_id": "[REDACTED]",
                "confirm_large_order": False,
            },
            status="success",
            duration_ms=9,
        ),
    ]
    history = [
        {
            "name": "search_restaurants",
            "arguments": {"city": "Bengaluru"},
            "payload": [],
        },
        {
            "name": "add_to_cart",
            "arguments": {"dish_id": "D0001", "quantity": 1},
            "payload": {},
        },
        {
            "name": "preview_order",
            "arguments": {},
            "payload": {},
        },
        {
            "name": "place_order",
            "arguments": {
                "confirmation_id": "not-for-logs",
                "confirm_large_order": False,
            },
            "payload": {},
        },
    ]

    trace = _tool_trace(history, executions)

    assert [item["name"] for item in trace] == [
        "search_restaurants",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
    ]
    assert trace[-1]["arguments"]["confirmation_id"] == "[REDACTED]"


def test_missing_exact_dish_can_pass_with_grounded_relevant_alternative() -> None:
    checks = _semantic_checks(
        {
            "text": "chicken biryani for two",
            "profile": {"diet": "nonveg"},
            "expect": {},
        },
        "I did not find chicken biryani. Verified alternatives include Chicken Fried Rice.",
        [
            {
                "name": "search_restaurants",
                "payload": [
                    {"id": "R002", "name": "Rice House", "cuisine": "North Indian"},
                ],
            },
            {
                "name": "get_menu",
                "payload": [
                    {
                        "id": "D0002",
                        "name": "Chicken Fried Rice",
                        "restaurant_id": "R002",
                        "price": 210,
                        "eta_minutes": 25,
                    },
                ],
            },
        ],
        {"items": []},
        [],
        [{"id": "R002", "name": "Rice House"}],
    )
    assert checks["catalog_grounding"]
    assert checks["requested_cuisine"]
    assert checks["requested_dish_relevance"]
    assert checks["relevant_result_or_grounded_unavailability"]
