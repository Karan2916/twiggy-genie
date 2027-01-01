import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select

from twiggy.models import (
    Cart,
    Dish,
    Order,
    OrderConfirmation,
    OrderStatus,
    Restaurant,
    UserProfile,
)
from twiggy.services.auth import authenticate_bearer_token
from twiggy.services.delivery_eta import (
    city_centroid,
    dish_eta,
    distance_km,
    travel_minutes,
)
from twiggy.services.errors import CommerceError
from twiggy.services.food_safety import validate_dish_for_profile
from twiggy.services.orders import transition_order_status
from twiggy.services import orders as orders_service


def _headers(
    client,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
) -> dict[str, str]:
    response = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _add_item(client, headers: dict[str, str], dish_id: str = "D0001", quantity: int = 1):
    return client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id, "quantity": quantity},
    )


def _preview(client, headers: dict[str, str], dish_id: str = "D0001", quantity: int = 1):
    added = _add_item(client, headers, dish_id, quantity)
    assert added.status_code == 201
    response = client.post("/api/orders/preview", headers=headers)
    assert response.status_code == 200
    return response.json()


def _place(client, headers: dict[str, str], confirmation_id: str, **kwargs):
    return client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": confirmation_id, **kwargs},
    )


def test_restaurant_filtering_and_detail(commerce_client) -> None:
    response = commerce_client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "cuisine": "South Indian",
            "vegetarian": "true",
            "max_price": 230,
            "min_rating": 4.5,
            "max_eta_minutes": 200,
        },
    )

    assert response.status_code == 200
    restaurants = response.json()
    assert "R001" in {restaurant["id"] for restaurant in restaurants}
    assert all(restaurant["city"] == "Bengaluru" for restaurant in restaurants)
    assert all(restaurant["cuisine"] == "South Indian" for restaurant in restaurants)
    assert all(restaurant["rating"] >= 4.5 for restaurant in restaurants)
    assert all(restaurant["eta_minutes"] <= 200 for restaurant in restaurants)

    detail = commerce_client.get("/api/restaurants/R001")
    assert detail.status_code == 200
    assert detail.json()["id"] == "R001"
    assert detail.json()["eta_minutes"] is not None
    assert commerce_client.get("/api/restaurants/R999").status_code == 404


def test_available_cities_are_derived_from_restaurant_rows(commerce_client) -> None:
    response = commerce_client.get("/api/cities")

    assert response.status_code == 200
    with commerce_client.app.state.test_session_factory() as session:
        expected = sorted(set(session.scalars(select(Restaurant.city))))
    assert response.json() == expected


def test_restaurant_diet_and_price_filters_match_same_dish(commerce_client) -> None:
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        dishes = list(
            session.scalars(select(Dish).where(Dish.restaurant_id == "R001"))
        )
        assert len(dishes) > 1
        for dish in dishes:
            dish.veg_type = "veg"
            dish.price = 500
        dishes[0].veg_type = "nonveg"
        dishes[0].price = 100
        session.commit()

    response = commerce_client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "cuisine": "South Indian",
            "vegetarian": "true",
            "max_price": 200,
        },
    )

    assert response.status_code == 200
    assert "R001" not in {restaurant["id"] for restaurant in response.json()}


def test_menu_retrieval_supports_menu_filters(commerce_client) -> None:
    response = commerce_client.get(
        "/api/restaurants/R001/menu",
        params={
            "vegetarian": "true",
            "max_price": 230,
            "min_rating": 0,
            "max_eta_minutes": 200,
        },
    )

    assert response.status_code == 200
    dishes = response.json()
    assert dishes
    assert all(dish["veg_type"] == "veg" for dish in dishes)
    assert all(dish["price"] <= 230 for dish in dishes)
    assert all(dish["eta_minutes"] <= 200 for dish in dishes)
    assert commerce_client.get("/api/restaurants/R999/menu").status_code == 404


def test_cart_crud_and_owner_isolation(commerce_client) -> None:
    owner = _headers(commerce_client)
    other_user = _headers(commerce_client)
    empty_cart = commerce_client.get("/api/cart", headers=owner).json()
    added = _add_item(commerce_client, owner, quantity=2)
    assert added.status_code == 201
    cart = added.json()
    item_id = cart["items"][0]["id"]
    assert cart["total_amount"] == 686

    other_cart = commerce_client.get("/api/cart", headers=other_user).json()
    assert other_cart["items"] == []
    assert other_cart["id"] != empty_cart["id"]
    assert commerce_client.put(
        f"/api/cart/items/{item_id}",
        headers=other_user,
        json={"quantity": 5},
    ).status_code == 404
    assert commerce_client.delete(
        f"/api/cart/items/{item_id}", headers=other_user
    ).status_code == 404

    updated = commerce_client.put(
        f"/api/cart/items/{item_id}", headers=owner, json={"quantity": 3}
    )
    assert updated.status_code == 200
    assert updated.json()["total_amount"] == 1029
    removed = commerce_client.delete(f"/api/cart/items/{item_id}", headers=owner)
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert removed.json()["total_amount"] == 0


def test_allergen_restriction_validation_intersections(commerce_client) -> None:
    from twiggy.models import Dish

    factory = commerce_client.app.state.test_session_factory

    headers = _headers(commerce_client, allergens=["dairy"])
    with factory() as session:
        dish = session.get(Dish, "D0001")
        dish.allergens = ["dairy", "tree_nut"]
        session.commit()

    result = commerce_client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert result.status_code == 409
    assert result.json()["details"]["restricted_allergens"] == ["dairy"]
    assert result.json()["details"]["dish_allergens"] == ["dairy", "tree_nut"]
    assert result.json()["details"]["nonrestricted_dish_allergens"] == ["tree_nut"]


def test_cart_rejects_invalid_diet_allergens_and_quantities(commerce_client) -> None:
    vegetarian = _headers(commerce_client)
    assert _add_item(commerce_client, vegetarian, "D0002").status_code == 409
    assert _add_item(commerce_client, vegetarian, quantity=0).status_code == 422

    peanut_allergic = _headers(commerce_client, allergens=["peanuts"])
    assert _add_item(commerce_client, peanut_allergic, "D0010").status_code == 409

    jain_user = _headers(commerce_client, diet="jain")
    assert _add_item(commerce_client, jain_user, "D0001").status_code == 409
    accepted_jain_dish = _add_item(commerce_client, jain_user, "D0005")
    assert accepted_jain_dish.status_code == 201

    unknown_allergen = _headers(commerce_client, allergens=["sesame"])
    assert _add_item(commerce_client, unknown_allergen).status_code == 422


def test_missing_and_unrecognized_dish_allergens_fail_closed(commerce_client) -> None:
    headers = _headers(commerce_client)
    token = headers["Authorization"].removeprefix("Bearer ")
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        user = authenticate_bearer_token(session, token)
        assert user is not None
        profile = session.get(UserProfile, user.id)
        dish = session.get(Dish, "D0001")
        assert profile is not None and dish is not None

        assert dish.allergens == []
        validate_dish_for_profile(dish, profile)

        dish.allergens = None
        with pytest.raises(CommerceError, match="unavailable"):
            validate_dish_for_profile(dish, profile)

        dish.allergens = ["sesame"]
        with pytest.raises(CommerceError, match="cannot be interpreted"):
            validate_dish_for_profile(dish, profile)


def test_cart_rejects_dishes_from_closed_restaurants(commerce_client) -> None:
    headers = _headers(commerce_client, diet="nonveg")
    menu = commerce_client.get("/api/restaurants/R013/menu").json()
    assert menu

    response = _add_item(commerce_client, headers, menu[0]["id"])

    assert response.status_code == 409
    assert "closed" in response.json()["detail"].lower()


def test_deterministic_distance_eta() -> None:
    distance = distance_km((0, 0), (0, 1))

    assert distance == pytest.approx(111.195, abs=0.02)
    assert travel_minutes((0, 0), (0, 1)) == 334
    assert dish_eta(10, (0, 0), (0, 1)) == 344
    assert travel_minutes((13.0, 77.0), (13.0, 77.0)) == 0


def test_city_only_eta_uses_the_documented_centroid(commerce_client) -> None:
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        city_restaurants = list(
            session.scalars(
                select(Restaurant).where(func.lower(Restaurant.city) == "bengaluru")
            )
        )
        expected_destination = (
            sum(float(item.lat) for item in city_restaurants) / len(city_restaurants),
            sum(float(item.lng) for item in city_restaurants) / len(city_restaurants),
        )
        assert city_centroid(session, "Bengaluru") == pytest.approx(expected_destination)

        restaurant = session.get(Restaurant, "R001")
        assert restaurant is not None
        prep_minutes = session.scalar(
            select(func.min(Dish.prep_minutes)).where(Dish.restaurant_id == restaurant.id)
        )
        assert prep_minutes is not None
        expected_eta = dish_eta(
            int(prep_minutes),
            (float(restaurant.lat), float(restaurant.lng)),
            expected_destination,
        )

    response = commerce_client.get("/api/restaurants/R001")
    assert response.status_code == 200
    assert response.json()["eta_minutes"] == expected_eta


def test_preview_confirmation_places_once_and_scopes_orders(commerce_client) -> None:
    owner = _headers(commerce_client)
    other_user = _headers(commerce_client)
    preview = _preview(commerce_client, owner)
    confirmation_id = preview["confirmation_id"]
    assert preview["total_amount"] == 343
    assert preview["requires_additional_confirmation"] is False

    assert _place(commerce_client, other_user, confirmation_id).status_code == 409
    placed = _place(commerce_client, owner, confirmation_id)
    assert placed.status_code == 201
    order = placed.json()
    assert order["status"] == "PLACED"
    assert order["total_amount"] == 343

    replay = _place(commerce_client, owner, confirmation_id)
    assert replay.status_code == 409
    assert commerce_client.get(
        f"/api/orders/{order['id']}", headers=other_user
    ).status_code == 404
    assert commerce_client.get(
        f"/api/orders/{order['id']}", headers=owner
    ).status_code == 200

    cancelled = commerce_client.post(
        f"/api/orders/{order['id']}/cancel", headers=owner
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert commerce_client.post(
        f"/api/orders/{order['id']}/cancel", headers=owner
    ).status_code == 409

    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 1


def test_order_history_is_user_scoped_newest_first_and_filterable(commerce_client) -> None:
    owner = _headers(commerce_client)
    other_user = _headers(commerce_client)
    assert commerce_client.get("/api/orders", headers=owner).json()["orders"] == []

    first_preview = _preview(commerce_client, owner)
    first = _place(commerce_client, owner, first_preview["confirmation_id"]).json()
    cancelled = commerce_client.post(
        f"/api/orders/{first['id']}/cancel", headers=owner
    )
    assert cancelled.status_code == 200

    second_preview = _preview(commerce_client, owner)
    second = _place(commerce_client, owner, second_preview["confirmation_id"]).json()
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        first_order = session.get(Order, uuid.UUID(first["id"]))
        second_order = session.get(Order, uuid.UUID(second["id"]))
        assert first_order is not None and second_order is not None
        first_order.created_at = datetime(2026, 3, 1, 19, 0, tzinfo=UTC)
        second_order.created_at = datetime(2026, 3, 2, 19, 0, tzinfo=UTC)
        session.commit()

    history = commerce_client.get("/api/orders", headers=owner)
    assert history.status_code == 200
    payload = history.json()
    assert [order["id"] for order in payload["orders"]] == [
        second["id"],
        first["id"],
    ]
    assert payload["orders"][0]["short_id"] == second["id"].replace("-", "")[:8]
    assert payload["orders"][0]["restaurant_name"] == "Chaat Hub 1"
    assert payload["orders"][0]["items"][0]["quantity"] == 1
    assert payload["orders"][0]["status"] == "PLACED"
    assert payload["orders"][0]["eta_minutes"] is not None
    assert payload["orders"][1]["status"] == "CANCELLED"
    assert payload["orders"][1]["eta_minutes"] is None

    limited = commerce_client.get(
        "/api/orders",
        headers=owner,
        params={"limit": 1, "status": "PLACED"},
    )
    assert limited.status_code == 200
    assert [order["id"] for order in limited.json()["orders"]] == [second["id"]]
    assert limited.json()["has_more"] is False

    date_filter = commerce_client.get(
        "/api/orders",
        headers=owner,
        params={
            "date_from": "2026-03-02",
            "date_to": "2026-03-02",
        },
    )
    assert date_filter.status_code == 200
    assert [order["id"] for order in date_filter.json()["orders"]] == [first["id"]]

    assert commerce_client.get("/api/orders", headers=other_user).json()["orders"] == []
    assert commerce_client.get(
        "/api/orders", headers=owner, params={"limit": 51}
    ).status_code == 422
    assert commerce_client.get(
        "/api/orders", headers=owner, params={"status": "NOT_A_STATUS"}
    ).status_code == 422
    assert commerce_client.get(
        "/api/orders",
        headers=owner,
        params={"date_from": "2026-03-02", "date_to": "2026-03-01"},
    ).status_code == 422


def test_simultaneous_placements_create_at_most_one_order(
    concurrent_commerce_client, monkeypatch
) -> None:
    headers = _headers(concurrent_commerce_client)
    preview = _preview(concurrent_commerce_client, headers)
    rendezvous = Barrier(2)
    original_snapshot = orders_service._cart_snapshot

    def synchronize_snapshot(*args, **kwargs):
        result = original_snapshot(*args, **kwargs)
        rendezvous.wait(timeout=10)
        return result

    monkeypatch.setattr(orders_service, "_cart_snapshot", synchronize_snapshot)

    def place_concurrently():
        try:
            return _place(
                concurrent_commerce_client, headers, preview["confirmation_id"]
            )
        except Exception as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: place_concurrently(), range(2)))

    successful_responses = [
        result
        for result in outcomes
        if not isinstance(result, Exception) and result.status_code == 201
    ]
    assert len(successful_responses) == 1, outcomes
    assert sorted(
        result.status_code for result in outcomes if not isinstance(result, Exception)
    ) == [201, 409], outcomes

    factory = concurrent_commerce_client.app.state.test_session_factory
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 1


def test_order_requires_a_valid_preview_confirmation(commerce_client) -> None:
    headers = _headers(commerce_client)
    _add_item(commerce_client, headers)

    assert commerce_client.post("/api/orders", headers=headers, json={}).status_code == 422
    invalid_id = str(uuid.uuid4())
    assert _place(commerce_client, headers, invalid_id).status_code == 409


def test_confirmation_expiry_and_cart_mutation_invalidate_previews(commerce_client) -> None:
    headers = _headers(commerce_client)
    preview = _preview(commerce_client, headers)
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        confirmation = session.get(OrderConfirmation, uuid.UUID(preview["confirmation_id"]))
        assert confirmation is not None
        confirmation.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    assert _place(commerce_client, headers, preview["confirmation_id"]).status_code == 409

    second_preview = _preview(commerce_client, headers)
    cart = commerce_client.get("/api/cart", headers=headers).json()
    item_id = cart["items"][0]["id"]
    update = commerce_client.put(
        f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 3}
    )
    assert update.status_code == 200
    assert _place(commerce_client, headers, second_preview["confirmation_id"]).status_code == 409

    with factory() as session:
        confirmation = session.get(
            OrderConfirmation, uuid.UUID(second_preview["confirmation_id"])
        )
        assert confirmation is not None
        assert confirmation.invalidated_at is not None


def test_add_remove_and_price_changes_invalidate_previews(commerce_client) -> None:
    headers = _headers(commerce_client)
    first_preview = _preview(commerce_client, headers)

    added = _add_item(commerce_client, headers, "D0005")
    assert added.status_code == 201
    assert _place(commerce_client, headers, first_preview["confirmation_id"]).status_code == 409

    second_preview = commerce_client.post("/api/orders/preview", headers=headers).json()
    cart = commerce_client.get("/api/cart", headers=headers).json()
    removed_item = next(item for item in cart["items"] if item["dish_id"] == "D0005")
    assert commerce_client.delete(
        f"/api/cart/items/{removed_item['id']}", headers=headers
    ).status_code == 200
    assert _place(commerce_client, headers, second_preview["confirmation_id"]).status_code == 409

    third_preview = commerce_client.post("/api/orders/preview", headers=headers).json()
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        dish = session.get(Dish, "D0001")
        assert dish is not None
        dish.price += 1
        session.commit()

    assert _place(commerce_client, headers, third_preview["confirmation_id"]).status_code == 409
    with factory() as session:
        confirmation = session.get(
            OrderConfirmation, uuid.UUID(third_preview["confirmation_id"])
        )
        assert confirmation is not None
        assert confirmation.invalidated_at is not None


def test_order_placement_revalidates_diet_and_allergens(commerce_client) -> None:
    nonvegetarian = _headers(commerce_client, diet="nonveg")
    diet_preview = _preview(commerce_client, nonvegetarian, dish_id="D0002")
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        user = authenticate_bearer_token(
            session, nonvegetarian["Authorization"].removeprefix("Bearer ")
        )
        assert user is not None
        profile = session.get(UserProfile, user.id)
        assert profile is not None
        profile.diet = "veg"
        session.commit()

    assert _place(
        commerce_client, nonvegetarian, diet_preview["confirmation_id"]
    ).status_code == 409

    peanut_allergic = _headers(commerce_client, allergens=["peanuts"])
    allergen_preview = _preview(commerce_client, peanut_allergic, dish_id="D0001")
    with factory() as session:
        dish = session.get(Dish, "D0001")
        assert dish is not None
        dish.allergens = ["peanut"]
        session.commit()

    assert _place(
        commerce_client, peanut_allergic, allergen_preview["confirmation_id"]
    ).status_code == 409


def test_failed_order_transaction_does_not_consume_confirmation(
    commerce_client, monkeypatch
) -> None:
    headers = _headers(commerce_client)
    preview = _preview(commerce_client, headers)

    def fail_order_response(*args, **kwargs):
        raise RuntimeError("simulated failure after order writes")

    monkeypatch.setattr(orders_service, "_order_response", fail_order_response)
    with pytest.raises(RuntimeError, match="simulated failure"):
        _place(commerce_client, headers, preview["confirmation_id"])

    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        confirmation = session.get(
            OrderConfirmation, uuid.UUID(preview["confirmation_id"])
        )
        assert confirmation is not None
        assert confirmation.consumed_at is None
        assert session.scalar(select(func.count()).select_from(Order)) == 0
        cart = session.get(Cart, confirmation.cart_id)
        assert cart is not None and cart.status == "active"


def test_closed_restaurant_is_revalidated_at_order_placement(commerce_client) -> None:
    headers = _headers(commerce_client, diet="nonveg")
    dish = commerce_client.get("/api/restaurants/R001/menu").json()[0]["id"]
    preview = _preview(commerce_client, headers, dish)
    factory = commerce_client.app.state.test_session_factory
    with factory() as session:
        restaurant = session.get(Restaurant, "R001")
        assert restaurant is not None
        restaurant.is_open = False
        session.commit()

    response = _place(commerce_client, headers, preview["confirmation_id"])

    assert response.status_code == 409
    assert "closed" in response.json()["detail"].lower()


def test_large_orders_require_an_additional_confirmation(commerce_client) -> None:
    headers = _headers(commerce_client, budget=5000)
    preview = _preview(commerce_client, headers, quantity=6)
    assert preview["total_amount"] == 2058
    assert preview["requires_additional_confirmation"] is True
    assert _place(commerce_client, headers, preview["confirmation_id"]).status_code == 409

    accepted = _place(
        commerce_client,
        headers,
        preview["confirmation_id"],
        confirm_large_order=True,
    )
    assert accepted.status_code == 201


def test_order_status_transitions_follow_lifecycle(commerce_client) -> None:
    headers = _headers(commerce_client)
    preview = _preview(commerce_client, headers)
    placed = _place(commerce_client, headers, preview["confirmation_id"])
    assert placed.status_code == 201
    order_id = uuid.UUID(placed.json()["id"])
    token = headers["Authorization"].removeprefix("Bearer ")
    factory = commerce_client.app.state.test_session_factory

    with factory() as session:
        user = authenticate_bearer_token(session, token)
        assert user is not None
        with pytest.raises(CommerceError, match="cannot transition"):
            transition_order_status(session, user, order_id, OrderStatus.PREPARING)

    for next_status in (
        OrderStatus.ACCEPTED,
        OrderStatus.PREPARING,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
    ):
        with factory() as session:
            user = authenticate_bearer_token(session, token)
            assert user is not None
            result = transition_order_status(session, user, order_id, next_status)
            session.commit()
        assert result.status == next_status

    assert commerce_client.post(
        f"/api/orders/{order_id}/cancel", headers=headers
    ).status_code == 409

