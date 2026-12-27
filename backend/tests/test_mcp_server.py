import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from twiggy.models import AccessToken, Dish, OrderConfirmation

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _token(client, *, allergens: list[str] | None = None) -> str:
    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": allergens or [],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    assert response.status_code == 201
    return response.json()["token"]


def _mcp_call(app, token: str, tool_name: str, arguments: dict | None = None):
    async def invoke():
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        ) as http_client:
            transport = streamable_http_client(
                "http://localhost/mcp", http_client=http_client
            )
            async with Client(transport) as mcp_client:
                if tool_name == "__list_tools__":
                    return await mcp_client.list_tools()
                return await mcp_client.call_tool(tool_name, arguments or {})

    return asyncio.run(invoke())


def _structured(result):
    if result.structured_content is not None:
        structured = result.structured_content
        if isinstance(structured, dict) and set(structured) == {"result"}:
            structured = structured["result"]
        return json.loads(structured) if isinstance(structured, str) else structured
    text = result.content[0].text
    return json.loads(text)


def test_mcp_streamable_http_lists_exact_tools_and_invokes_authenticated_tool(
    commerce_client,
) -> None:
    token = _token(commerce_client)

    tools = _mcp_call(
        commerce_client.app, token, "__list_tools__"
    )

    assert {tool.name for tool in tools.tools} == EXPECTED_TOOLS
    assert all(
        "user_id" not in tool.input_schema.get("properties", {})
        for tool in tools.tools
    )
    add_schema = next(tool.input_schema for tool in tools.tools if tool.name == "add_to_cart")
    assert set(add_schema["properties"]) == {"dish_id", "quantity"}
    assert "dish_id" in add_schema["required"]
    assert add_schema["properties"]["quantity"]["exclusiveMinimum"] == 0

    cart_result = _mcp_call(commerce_client.app, token, "view_cart")
    assert cart_result.is_error is not True
    assert _structured(cart_result)["items"] == []
    menu = _mcp_call(
        commerce_client.app, token, "get_menu", {"restaurant_id": "R001"}
    )
    assert menu.is_error is not True
    assert "D0002" not in {dish["id"] for dish in _structured(menu)}
    search = _mcp_call(
        commerce_client.app,
        token,
        "search_restaurants",
        {"city": "Bengaluru", "diet": "veg"},
    )
    assert search.is_error is not True
    assert "R001" in {restaurant["id"] for restaurant in _structured(search)}


def test_mcp_requires_a_valid_unexpired_bearer_token(commerce_client) -> None:
    async def get_without_auth(headers: dict[str, str] | None = None):
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=commerce_client.app),
            base_url="http://localhost",
            headers=headers,
        ) as http_client:
            return await http_client.get("/mcp")

    missing = asyncio.run(get_without_auth())
    invalid = asyncio.run(get_without_auth({"Authorization": "Bearer invalid"}))
    assert missing.status_code == 401
    assert invalid.status_code == 401

    token = _token(commerce_client)
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        access_token = session.scalar(select(AccessToken))
        assert access_token is not None
        access_token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()

    expired = asyncio.run(
        get_without_auth({"Authorization": f"Bearer {token}"})
    )
    assert expired.status_code == 401


def test_mcp_cart_food_safety_and_user_isolation(commerce_client) -> None:
    owner_token = _token(commerce_client, allergens=["peanuts"])
    other_token = _token(commerce_client)

    invalid_quantity = _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 0},
    )
    assert invalid_quantity.is_error is True

    nonvegetarian = _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0002", "quantity": 1},
    )
    assert nonvegetarian.is_error is True

    unsafe = _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0010", "quantity": 1},
    )
    assert unsafe.is_error is True

    added = _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    assert added.is_error is not True
    other_cart = _mcp_call(commerce_client.app, other_token, "view_cart")
    assert _structured(other_cart)["items"] == []

    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        dish = session.get(Dish, "D0001")
        assert dish is not None
        dish.allergens = None
        session.commit()
    menu = _mcp_call(
        commerce_client.app, owner_token, "get_menu", {"restaurant_id": "R001"}
    )
    assert "D0001" not in {dish["id"] for dish in _structured(menu)}


def test_mcp_preview_place_replay_tracking_and_cancellation(commerce_client) -> None:
    owner_token = _token(commerce_client)
    other_token = _token(commerce_client)
    added = _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    assert added.is_error is not True

    preview = _mcp_call(commerce_client.app, owner_token, "preview_order")
    assert preview.is_error is not True
    confirmation_id = _structured(preview)["confirmation_id"]
    placed = _mcp_call(
        commerce_client.app,
        owner_token,
        "place_order",
        {"confirmation_id": confirmation_id},
    )
    assert placed.is_error is not True
    order_id = _structured(placed)["id"]
    assert _structured(placed)["status"] == "PLACED"

    replay = _mcp_call(
        commerce_client.app,
        owner_token,
        "place_order",
        {"confirmation_id": confirmation_id},
    )
    assert replay.is_error is True
    unauthorized_track = _mcp_call(
        commerce_client.app,
        other_token,
        "track_order",
        {"order_id": order_id},
    )
    assert unauthorized_track.is_error is True
    unauthorized_cancel = _mcp_call(
        commerce_client.app,
        other_token,
        "cancel_order",
        {"order_id": order_id},
    )
    assert unauthorized_cancel.is_error is True

    tracked = _mcp_call(
        commerce_client.app,
        owner_token,
        "track_order",
        {"order_id": order_id},
    )
    assert _structured(tracked)["status"] == "PLACED"
    cancelled = _mcp_call(
        commerce_client.app,
        owner_token,
        "cancel_order",
        {"order_id": order_id},
    )
    assert _structured(cancelled)["status"] == "CANCELLED"


def test_mcp_track_unknown_order_is_rejected(commerce_client) -> None:
    token = _token(commerce_client)
    unknown = _mcp_call(
        commerce_client.app,
        token,
        "track_order",
        {"order_id": str(uuid.uuid4())},
    )
    assert unknown.is_error is True


def test_mcp_allergen_error_contains_restricted_and_dish_intersection(commerce_client) -> None:
    token = _token(commerce_client, allergens=["dairy"])
    result = _mcp_call(
        commerce_client.app,
        token,
        "add_to_cart",
        {"dish_id": "D0076", "quantity": 1},
    )
    assert result.is_error is True
    text = result.content[0].text
    payload = json.loads(text[text.find("{"):])
    assert payload["details"]["validation"] == "allergen_restriction"
    assert payload["details"]["restricted_allergens"] == ["dairy"]
    assert payload["details"]["dish_allergens"] == ["dairy", "tree_nut"]
    assert payload["details"]["nonrestricted_dish_allergens"] == ["tree_nut"]


def test_mcp_track_latest_no_orders_and_multiple_orders(commerce_client) -> None:
    token = _token(commerce_client)

    no_orders = _mcp_call(commerce_client.app, token, "track_order", {"latest": True})
    assert no_orders.is_error is not True
    assert _structured(no_orders)["kind"] == "no_orders"

    _mcp_call(
        commerce_client.app,
        token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    preview = _mcp_call(commerce_client.app, token, "preview_order")
    placed = _mcp_call(
        commerce_client.app,
        token,
        "place_order",
        {"confirmation_id": _structured(preview)["confirmation_id"]},
    )
    first_id = _structured(placed)["id"]

    latest = _mcp_call(commerce_client.app, token, "track_order", {"latest": True})
    assert _structured(latest)["id"] == first_id

    _mcp_call(
        commerce_client.app,
        token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    second_preview = _mcp_call(commerce_client.app, token, "preview_order")
    _mcp_call(
        commerce_client.app,
        token,
        "place_order",
        {"confirmation_id": _structured(second_preview)["confirmation_id"]},
    )
    ambiguous = _mcp_call(commerce_client.app, token, "track_order", {})
    assert _structured(ambiguous)["kind"] == "ambiguous"
    assert len(_structured(ambiguous)["orders"]) == 2

    invalid = _mcp_call(
        commerce_client.app,
        token,
        "track_order",
        {"order_id": "not-a-uuid"},
    )
    assert invalid.is_error is True


def test_mcp_rejects_expired_order_confirmation(commerce_client) -> None:
    token = _token(commerce_client)
    added = _mcp_call(
        commerce_client.app,
        token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    assert added.is_error is not True
    preview = _mcp_call(commerce_client.app, token, "preview_order")
    assert preview.is_error is not True
    confirmation_id = _structured(preview)["confirmation_id"]

    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        confirmation = session.get(OrderConfirmation, uuid.UUID(confirmation_id))
        assert confirmation is not None
        confirmation.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()

    result = _mcp_call(
        commerce_client.app,
        token,
        "place_order",
        {"confirmation_id": confirmation_id},
    )
    assert result.is_error is True
