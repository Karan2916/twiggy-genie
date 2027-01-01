import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx2
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.models import Dish, Restaurant, UserProfile
from twiggy.services.delivery_eta import city_centroid
from twiggy.services.errors import CommerceError
from twiggy.services.food_safety import dish_is_safe_for_profile

logger = logging.getLogger(__name__)
_WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
_WEATHER_CACHE_SECONDS = 600
_WEATHER_CACHE: dict[str, tuple[float, "CurrentWeather"]] = {}
MealPeriod = Literal["breakfast", "lunch", "dinner", "late_night"]
_RAIN_CODES = frozenset(
    {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
)
_WARMING_TERMS = (
    "sambar",
    "upma",
    "khichdi",
    "curry",
    "biryani",
    "chole",
    "paratha",
    "pav bhaji",
    "noodles",
    "manchurian",
    "dal",
    "rogan josh",
)
_LIGHT_TERMS = (
    "salad",
    "sprouts",
    "bhel puri",
    "pani puri",
    "fruit",
    "lemon rice",
    "lassi",
    "raita",
)
_MEAL_LABELS: dict[MealPeriod, str] = {
    "breakfast": "Breakfast",
    "lunch": "Lunch",
    "dinner": "Dinner",
    "late_night": "Late-night",
}
_MEAL_CUES: dict[MealPeriod, tuple[str, ...]] = {
    "breakfast": (
        "idli",
        "dosa",
        "upma",
        "poha",
        "pongal",
        "uttapam",
        "paratha",
        "puri",
        "vada",
        "chilla",
        "appam",
        "omelette",
        "omelet",
        "toast",
        "pancake",
        "waffle",
        "sandwich",
        "dhokla",
    ),
    "lunch": (
        "thali",
        "meals",
        "biryani",
        "rice",
        "pulao",
        "dal",
        "sambar",
        "rajma",
        "chole",
        "curry",
        "roti",
        "naan",
        "noodles",
    ),
    "dinner": (
        "thali",
        "biryani",
        "paneer",
        "curry",
        "roti",
        "naan",
        "kebab",
        "noodles",
        "pizza",
        "pasta",
        "soup",
        "stew",
        "rice",
    ),
    "late_night": (
        "roll",
        "wrap",
        "sandwich",
        "burger",
        "noodles",
        "pizza",
        "dosa",
        "momo",
        "frankie",
    ),
}


class WeatherProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class CurrentWeather:
    temperature_c: float
    precipitation_mm: float
    weather_code: int


@dataclass(frozen=True)
class WeatherRecommendation:
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    price: int
    rating: float
    veg_type: str
    reason: str


@dataclass(frozen=True)
class WeatherRecommendations:
    city: str
    meal_period: MealPeriod
    weather_available: bool
    temperature_c: float | None
    precipitation_mm: float | None
    weather_description: str | None
    summary: str
    recommendations: list[WeatherRecommendation]


def _meal_period(hour: int) -> MealPeriod:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 23:
        return "dinner"
    return "late_night"


def _current_meal_period() -> MealPeriod:
    return _meal_period(datetime.now(ZoneInfo("Asia/Kolkata")).hour)


def _weather_description(weather_code: int) -> str:
    if weather_code == 0:
        return "Clear"
    if weather_code in {1, 2, 3}:
        return "Partly cloudy"
    if weather_code in {45, 48}:
        return "Foggy"
    if weather_code in {51, 53, 55, 56, 57}:
        return "Drizzle"
    if weather_code in {61, 63, 65, 66, 67, 80, 81, 82}:
        return "Rainy"
    if weather_code in {71, 73, 75, 77, 85, 86}:
        return "Snowy"
    if weather_code in {95, 96, 99}:
        return "Thunderstorms"
    return "Current conditions"


async def _fetch_current_weather(latitude: float, longitude: float) -> CurrentWeather:
    try:
        async with httpx2.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                _WEATHER_URL,
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "current": "temperature_2m,precipitation,weather_code",
                },
            )
            response.raise_for_status()
            payload: Any = response.json()
        current = payload["current"]
        return CurrentWeather(
            temperature_c=float(current["temperature_2m"]),
            precipitation_mm=float(current["precipitation"]),
            weather_code=int(current["weather_code"]),
        )
    except (httpx2.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise WeatherProviderError("Current weather could not be retrieved.") from exc


async def _weather_for_city(city: str, latitude: float, longitude: float) -> CurrentWeather:
    cache_key = city.casefold()
    cached = _WEATHER_CACHE.get(cache_key)
    if cached is not None and cached[0] > time.monotonic():
        return cached[1]
    current = await _fetch_current_weather(latitude, longitude)
    _WEATHER_CACHE[cache_key] = (time.monotonic() + _WEATHER_CACHE_SECONDS, current)
    return current


def _weather_category(weather: CurrentWeather) -> str:
    if weather.weather_code in _RAIN_CODES or weather.precipitation_mm >= 0.2:
        return "rainy"
    if weather.temperature_c >= 30:
        return "hot"
    if weather.temperature_c <= 18:
        return "cool"
    return "mild"


def _weather_reason(dish: Dish, category: str) -> str:
    dish_name = dish.name.casefold()
    if category in {"cool", "rainy"} and any(term in dish_name for term in _WARMING_TERMS):
        return "A hearty pick for cooler or rainy weather."
    if category == "hot" and (
        any(term in dish_name for term in _LIGHT_TERMS) or dish.spice_level <= 2
    ):
        return "A lighter, milder pick for warm weather."
    return "A popular local pick for today's conditions."


def _meal_score(dish: Dish, meal_period: MealPeriod) -> float:
    dish_name = dish.name.casefold()
    matches_period = any(term in dish_name for term in _MEAL_CUES[meal_period])
    return 2.0 if matches_period else 0.0


def _weather_score(dish: Dish, category: str) -> float:
    dish_name = dish.name.casefold()
    if category in {"cool", "rainy"}:
        score = 1.5 if any(term in dish_name for term in _WARMING_TERMS) else 0
        return score + (0.25 if dish.spice_level in {2, 3} else 0)
    if category == "hot":
        score = 1.5 if any(term in dish_name for term in _LIGHT_TERMS) else 0
        return score + (0.5 if dish.spice_level <= 2 else 0)
    return 0


async def recommend_food_for_weather(
    session: Session,
    profile: UserProfile,
    *,
    city: str | None = None,
) -> WeatherRecommendations:
    selected_city = (city or profile.city).strip()
    meal_period = _current_meal_period()
    latitude, longitude = city_centroid(session, selected_city)
    restaurants_and_dishes = session.execute(
        select(Restaurant, Dish)
        .join(Dish, Dish.restaurant_id == Restaurant.id)
        .where(
            Restaurant.is_open.is_(True),
            Restaurant.city.ilike(selected_city),
        )
    ).all()

    eligible = [
        (restaurant, dish)
        for restaurant, dish in restaurants_and_dishes
        if (profile.default_budget is None or dish.price <= profile.default_budget)
        and dish_is_safe_for_profile(dish, profile)
    ]

    weather: CurrentWeather | None
    try:
        weather = await _weather_for_city(selected_city, latitude, longitude)
    except WeatherProviderError:
        logger.warning(
            "Weather recommendations are using fallback ranking for city %s",
            selected_city,
        )
        weather = None

    if weather is None:
        ranked = sorted(
            eligible,
            key=lambda row: (
                -(_meal_score(row[1], meal_period) + float(row[1].rating) * 0.2),
                row[1].id,
            ),
        )
        category = "mild"
        summary = (
            f"Weather is temporarily unavailable; these {_MEAL_LABELS[meal_period].lower()} "
            "picks are based on your preferences and ratings."
        )
    else:
        category = _weather_category(weather)
        if category == "rainy":
            weather_summary = "rainy weather — here are some hearty picks."
        elif category == "cool":
            weather_summary = "cool weather — here are some hearty picks."
        elif category == "hot":
            weather_summary = "warm weather — here are some lighter, milder picks."
        else:
            weather_summary = "today's weather."
        summary = (
            f"{_MEAL_LABELS[meal_period]} picks for {weather_summary}"
        )
        ranked = sorted(
            eligible,
            key=lambda row: (
                -(
                    _meal_score(row[1], meal_period)
                    + _weather_score(row[1], category)
                    + float(row[1].rating) * 0.2
                ),
                row[1].id,
            ),
        )

    recommendations = [
        WeatherRecommendation(
            dish_id=dish.id,
            dish_name=dish.name,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            cuisine=restaurant.cuisine,
            price=dish.price,
            rating=float(dish.rating),
            veg_type=dish.veg_type,
            reason=(
                f"A popular {_MEAL_LABELS[meal_period].lower()} pick based on your "
                "preferences and ratings."
                if weather is None
                else (
                    f"{_weather_reason(dish, category)} "
                    f"A {_MEAL_LABELS[meal_period].lower()}-time pick."
                )
            ),
        )
        for restaurant, dish in ranked[:5]
    ]
    return WeatherRecommendations(
        city=selected_city,
        meal_period=meal_period,
        weather_available=weather is not None,
        temperature_c=weather.temperature_c if weather is not None else None,
        precipitation_mm=weather.precipitation_mm if weather is not None else None,
        weather_description=(
            _weather_description(weather.weather_code) if weather is not None else None
        ),
        summary=summary,
        recommendations=recommendations,
    )
