import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from twiggy.models import AccessToken, Dish, OrderConfirmation
from twiggy.services import weather_recommendations
from twiggy.services.weather_recommendations import CurrentWeather

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "get_weather_recommendations",
    "add_to_cart",
    "remove_from_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "get_order_history",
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
    commerce_client, monkeypatch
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
    remove_schema = next(
        tool.input_schema for tool in tools.tools if tool.name == "remove_from_cart"
    )
    assert set(remove_schema["properties"]) == {"dish_id", "quantity", "clear_all"}
    assert not remove_schema.get("required")
    history_schema = next(
        tool.input_schema for tool in tools.tools if tool.name == "get_order_history"
    )
    assert set(history_schema["properties"]) == {
        "limit",
        "status",
        "date_from",
        "date_to",
    }
    weather_schema = next(
        tool.input_schema
        for tool in tools.tools
        if tool.name == "get_weather_recommendations"
    )
    assert set(weather_schema["properties"]) == {"city"}
    assert not weather_schema.get("required")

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

    async def fake_weather(
        _city: str, _latitude: float, _longitude: float
    ) -> CurrentWeather:
        return CurrentWeather(temperature_c=15, precipitation_mm=0, weather_code=0)

    monkeypatch.setattr(weather_recommendations, "_weather_for_city", fake_weather)
    weather = _mcp_call(
        commerce_client.app, token, "get_weather_recommendations"
    )
    assert weather.is_error is not True
    weather_data = _structured(weather)
    assert weather_data["city"] == "Bengaluru"
    assert weather_data["weather_available"] is True
    assert weather_data["recommendations"]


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


def test_mcp_remove_from_cart_is_atomic_owner_scoped_and_invalidates_preview(
    commerce_client,
) -> None:
    owner_token = _token(commerce_client)
    other_token = _token(commerce_client)
    added = _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 3},
    )
    assert added.is_error is not True
    preview = _mcp_call(commerce_client.app, owner_token, "preview_order")
    confirmation_id = _structured(preview)["confirmation_id"]

    decreased = _mcp_call(
        commerce_client.app,
        owner_token,
        "remove_from_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    decreased_cart = _structured(decreased)
    assert decreased.is_error is not True
    assert decreased_cart["items"][0]["quantity"] == 2
    assert decreased_cart["total_amount"] == 686
    assert _mcp_call(
        commerce_client.app,
        owner_token,
        "place_order",
        {"confirmation_id": confirmation_id},
    ).is_error is True

    too_many = _mcp_call(
        commerce_client.app,
        owner_token,
        "remove_from_cart",
        {"dish_id": "D0001", "quantity": 3},
    )
    assert too_many.is_error is True
    assert _structured(
        _mcp_call(commerce_client.app, owner_token, "view_cart")
    )["items"][0]["quantity"] == 2

    invalid_dish = _mcp_call(
        commerce_client.app,
        owner_token,
        "remove_from_cart",
        {"dish_id": "D9999"},
    )
    assert invalid_dish.is_error is True
    assert _mcp_call(
        commerce_client.app,
        other_token,
        "remove_from_cart",
        {"dish_id": "D0001"},
    ).is_error is True

    removed = _mcp_call(
        commerce_client.app,
        owner_token,
        "remove_from_cart",
        {"dish_id": "D0001"},
    )
    assert _structured(removed)["items"] == []
    _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    cleared = _mcp_call(
        commerce_client.app,
        owner_token,
        "remove_from_cart",
        {"clear_all": True},
    )
    assert _structured(cleared)["items"] == []
    empty_clear = _mcp_call(
        commerce_client.app,
        owner_token,
        "remove_from_cart",
        {"clear_all": True},
    )
    assert empty_clear.is_error is not True
    assert _structured(empty_clear)["total_amount"] == 0


def test_mcp_concurrent_cart_removals_do_not_lose_updates(
    concurrent_commerce_client,
) -> None:
    token = _token(concurrent_commerce_client)
    app = concurrent_commerce_client.app
    added = _mcp_call(
        app, token, "add_to_cart", {"dish_id": "D0001", "quantity": 2}
    )
    assert _structured(added)["items"][0]["quantity"] == 2

    def remove_one():
        return _mcp_call(
            app,
            token,
            "remove_from_cart",
            {"dish_id": "D0001", "quantity": 1},
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: remove_one(), range(2)))

    assert all(result.is_error is not True for result in results)
    assert _structured(_mcp_call(app, token, "view_cart"))["items"] == []


def test_mcp_order_history_filters_and_short_id_tracking_are_user_scoped(
    commerce_client,
) -> None:
    owner_token = _token(commerce_client)
    other_token = _token(commerce_client)
    empty_history = _mcp_call(
        commerce_client.app, owner_token, "get_order_history", {}
    )
    assert empty_history.is_error is not True
    assert _structured(empty_history)["orders"] == []

    _mcp_call(
        commerce_client.app,
        owner_token,
        "add_to_cart",
        {"dish_id": "D0001", "quantity": 1},
    )
    preview = _mcp_call(commerce_client.app, owner_token, "preview_order")
    placed = _mcp_call(
        commerce_client.app,
        owner_token,
        "place_order",
        {"confirmation_id": _structured(preview)["confirmation_id"]},
    )
    order_id = _structured(placed)["id"]
    created = date.fromisoformat(_structured(placed)["created_at"][:10])

    history_result = _mcp_call(
        commerce_client.app,
        owner_token,
        "get_order_history",
        {
            "limit": 1,
            "status": "PLACED",
            "date_from": created.isoformat(),
            "date_to": created.isoformat(),
        },
    )
    history = _structured(history_result)
    assert history_result.is_error is not True
    assert len(history["orders"]) == 1
    record = history["orders"][0]
    assert record["id"] == order_id
    assert record["short_id"] == order_id.replace("-", "")[:8]
    assert record["restaurant_name"] == "Chaat Hub 1"
    assert record["items"][0]["quantity"] == 1
    assert record["status"] == "PLACED"
    assert record["eta_minutes"] is not None
    assert history["has_more"] is False

    tracked = _mcp_call(
        commerce_client.app,
        owner_token,
        "track_order",
        {"display_id": f"#{record['short_id'][:6]}"},
    )
    assert tracked.is_error is not True
    assert _structured(tracked)["id"] == order_id
    assert _mcp_call(
        commerce_client.app,
        other_token,
        "track_order",
        {"display_id": record["short_id"]},
    ).is_error is True

    too_many = _mcp_call(
        commerce_client.app, owner_token, "get_order_history", {"limit": 51}
    )
    assert too_many.is_error is True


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
