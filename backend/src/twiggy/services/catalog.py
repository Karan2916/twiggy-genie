from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from twiggy.models import Dish, Restaurant, UserProfile
from twiggy.schemas.commerce import DishResponse, RestaurantResponse
from twiggy.services.delivery_eta import (
    dish_eta,
    resolve_destination,
    restaurant_eta,
)
from twiggy.services.errors import CommerceError
from twiggy.services.food_safety import (
    dish_is_safe_for_profile,
    validate_profile_allergens,
)


def list_cities(session: Session) -> list[str]:
    return list(
        session.scalars(
            select(Restaurant.city).distinct().order_by(Restaurant.city)
        )
    )


def city_for_location(session: Session, location: str) -> str | None:
    return session.scalar(
        select(Restaurant.city)
        .where(func.lower(Restaurant.city) == location.strip().casefold())
        .limit(1)
    )


def _restaurant_response(
    restaurant: Restaurant, eta_minutes: int | None
) -> RestaurantResponse:
    return RestaurantResponse(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=restaurant.description,
        lat=float(restaurant.lat),
        lng=float(restaurant.lng),
        rating=float(restaurant.rating),
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        eta_minutes=eta_minutes,
    )


def _validate_diet_filter(diet: str | None) -> None:
    if diet is not None and diet not in {"veg", "jain", "nonveg"}:
        raise CommerceError(422, "Diet must be one of: veg, jain, nonveg.")


def _apply_diet_filter(query: Select[Any], diet: str | None) -> Select[Any]:
    if diet == "veg":
        return query.where(Dish.veg_type == "veg")
    if diet == "jain":
        return query.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
    if diet == "nonveg":
        return query.where(Dish.veg_type != "veg")
    return query


def list_restaurants(
    session: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    profile: UserProfile | None = None,
    vegetarian: bool | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    destination_lat: float | None = None,
    destination_lng: float | None = None,
) -> list[RestaurantResponse]:
    _validate_diet_filter(diet)
    if profile is not None:
        validate_profile_allergens(profile)

    query = select(Restaurant)
    if city:
        query = query.where(func.lower(Restaurant.city) == city.strip().casefold())
    if cuisine:
        query = query.where(func.lower(Restaurant.cuisine) == cuisine.strip().casefold())
    if min_rating is not None:
        query = query.where(Restaurant.rating >= min_rating)
    qualifying_dish = select(Dish.id).where(Dish.restaurant_id == Restaurant.id)
    if vegetarian is True:
        qualifying_dish = qualifying_dish.where(Dish.veg_type == "veg")
    elif vegetarian is False:
        qualifying_dish = qualifying_dish.where(Dish.veg_type != "veg")
    qualifying_dish = _apply_diet_filter(qualifying_dish, diet)
    if max_price is not None:
        qualifying_dish = qualifying_dish.where(Dish.price <= max_price)
    if vegetarian is not None or diet is not None or max_price is not None:
        query = query.where(qualifying_dish.exists())

    restaurants = list(session.scalars(query.order_by(Restaurant.rating.desc(), Restaurant.id)))
    if not restaurants:
        return []

    profile_prep_by_restaurant: dict[str, list[int]] | None = None
    if profile is not None:
        restaurant_ids = [restaurant.id for restaurant in restaurants]
        dish_query = select(Dish).where(Dish.restaurant_id.in_(restaurant_ids))
        if vegetarian is True:
            dish_query = dish_query.where(Dish.veg_type == "veg")
        elif vegetarian is False:
            dish_query = dish_query.where(Dish.veg_type != "veg")
        dish_query = _apply_diet_filter(dish_query, diet)
        if max_price is not None:
            dish_query = dish_query.where(Dish.price <= max_price)

        profile_prep_by_restaurant = {}
        for dish in session.scalars(dish_query):
            if dish_is_safe_for_profile(dish, profile):
                profile_prep_by_restaurant.setdefault(dish.restaurant_id, []).append(
                    dish.prep_minutes
                )
        restaurants = [
            restaurant
            for restaurant in restaurants
            if restaurant.id in profile_prep_by_restaurant
        ]
        if not restaurants:
            return []

    destination = None
    if city or max_eta_minutes is not None or destination_lat is not None or destination_lng is not None:
        destination = resolve_destination(
            session,
            city=city,
            latitude=destination_lat,
            longitude=destination_lng,
        )
    prep_by_restaurant: dict[str, list[int]] = {}
    if destination is not None:
        if profile_prep_by_restaurant is not None:
            prep_by_restaurant = profile_prep_by_restaurant
        else:
            restaurant_ids = [restaurant.id for restaurant in restaurants]
            prep_query = select(Dish.restaurant_id, func.min(Dish.prep_minutes)).where(
                Dish.restaurant_id.in_(restaurant_ids)
            )
            if vegetarian is True:
                prep_query = prep_query.where(Dish.veg_type == "veg")
            elif vegetarian is False:
                prep_query = prep_query.where(Dish.veg_type != "veg")
            prep_query = _apply_diet_filter(prep_query, diet)
            if max_price is not None:
                prep_query = prep_query.where(Dish.price <= max_price)
            rows = session.execute(prep_query.group_by(Dish.restaurant_id))
            prep_by_restaurant = {
                restaurant_id: [int(prep_minutes)]
                for restaurant_id, prep_minutes in rows
            }

    results: list[RestaurantResponse] = []
    for restaurant in restaurants:
        eta = None
        if destination is not None:
            eta = restaurant_eta(
                prep_by_restaurant.get(restaurant.id, []),
                (float(restaurant.lat), float(restaurant.lng)),
                destination,
            )
        if max_eta_minutes is not None and (eta is None or eta > max_eta_minutes):
            continue
        results.append(_restaurant_response(restaurant, eta))
    return results


def get_restaurant(
    session: Session,
    restaurant_id: str,
    *,
    destination_city: str | None = None,
    destination_lat: float | None = None,
    destination_lng: float | None = None,
) -> RestaurantResponse:
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CommerceError(404, "Restaurant not found.")
    destination = resolve_destination(
        session,
        city=destination_city,
        latitude=destination_lat,
        longitude=destination_lng,
        default_city=restaurant.city,
    )
    prep_minutes = session.scalar(
        select(func.min(Dish.prep_minutes)).where(Dish.restaurant_id == restaurant.id)
    )
    eta = (
        dish_eta(
            int(prep_minutes),
            (float(restaurant.lat), float(restaurant.lng)),
            destination,
        )
        if prep_minutes is not None
        else None
    )
    return _restaurant_response(restaurant, eta)


def get_menu(
    session: Session,
    restaurant_id: str,
    *,
    city: str | None = None,
    diet: str | None = None,
    profile: UserProfile | None = None,
    vegetarian: bool | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    destination_lat: float | None = None,
    destination_lng: float | None = None,
) -> list[DishResponse]:
    _validate_diet_filter(diet)
    if profile is not None:
        validate_profile_allergens(profile)

    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CommerceError(404, "Restaurant not found.")
    destination = resolve_destination(
        session,
        city=city,
        latitude=destination_lat,
        longitude=destination_lng,
        default_city=restaurant.city,
    )
    query = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if vegetarian is not None:
        if vegetarian:
            query = query.where(Dish.veg_type == "veg")
        else:
            query = query.where(Dish.veg_type != "veg")
    query = _apply_diet_filter(query, diet)
    if max_price is not None:
        query = query.where(Dish.price <= max_price)
    if min_rating is not None:
        query = query.where(Dish.rating >= min_rating)

    dishes = list(session.scalars(query.order_by(Dish.id)))
    results: list[DishResponse] = []
    for dish in dishes:
        if profile is not None and not dish_is_safe_for_profile(dish, profile):
            continue
        eta = dish_eta(
            dish.prep_minutes,
            (float(restaurant.lat), float(restaurant.lng)),
            destination,
        )
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        results.append(
            DishResponse(
                id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish.allergens,
                price=dish.price,
                prep_minutes=dish.prep_minutes,
                rating=float(dish.rating),
                eta_minutes=eta,
            )
        )
    return results

