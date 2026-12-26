import math
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from twiggy.models import Restaurant
from twiggy.services.errors import CommerceError

Coordinate = tuple[float, float]
EARTH_RADIUS_KM = 6371.0088
SIMULATED_SPEED_KMH = 20.0


def city_centroid(session: Session, city: str) -> Coordinate:
    latitude, longitude = session.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(
            func.lower(Restaurant.city) == city.strip().casefold()
        )
    ).one()
    if latitude is None or longitude is None:
        raise CommerceError(404, f"No restaurants are available in {city}.")
    return float(latitude), float(longitude)


def resolve_destination(
    session: Session,
    *,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    default_city: str | None = None,
) -> Coordinate:
    if (latitude is None) != (longitude is None):
        raise CommerceError(422, "Both destination_lat and destination_lng are required.")
    if latitude is not None and longitude is not None:
        return latitude, longitude
    resolved_city = city or default_city
    if resolved_city is None:
        raise CommerceError(
            422,
            "Specify a destination coordinate or city to calculate delivery ETA.",
        )
    return city_centroid(session, resolved_city)


def distance_km(origin: Coordinate, destination: Coordinate) -> float:
    origin_latitude, origin_longitude = map(math.radians, origin)
    destination_latitude, destination_longitude = map(math.radians, destination)
    latitude_delta = destination_latitude - origin_latitude
    longitude_delta = destination_longitude - origin_longitude
    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(origin_latitude)
        * math.cos(destination_latitude)
        * math.sin(longitude_delta / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, haversine)))


def travel_minutes(origin: Coordinate, destination: Coordinate) -> int:
    return math.ceil(distance_km(origin, destination) / SIMULATED_SPEED_KMH * 60)


def dish_eta(prep_minutes: int, origin: Coordinate, destination: Coordinate) -> int:
    return prep_minutes + travel_minutes(origin, destination)


def restaurant_eta(
    prep_times: Sequence[int], origin: Coordinate, destination: Coordinate
) -> int | None:
    if not prep_times:
        return None
    return min(dish_eta(prep, origin, destination) for prep in prep_times)

