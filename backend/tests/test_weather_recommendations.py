import pytest

from twiggy.services import weather_recommendations
from twiggy.services.weather_recommendations import CurrentWeather, WeatherProviderError


def _headers(client, *, city: str = "Bengaluru", diet: str = "veg", budget: int = 500):
    response = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": ["peanut"], "city": city, "budget": budget},
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.mark.parametrize(
    ("hour", "expected"),
    [
        (4, "late_night"),
        (5, "breakfast"),
        (10, "breakfast"),
        (11, "lunch"),
        (15, "lunch"),
        (16, "dinner"),
        (22, "dinner"),
        (23, "late_night"),
    ],
)
def test_meal_period_boundaries(hour: int, expected: str) -> None:
    assert weather_recommendations._meal_period(hour) == expected


def test_weather_recommendations_match_current_meal_period(
    commerce_client, monkeypatch
) -> None:
    async def mild_weather(
        _city: str, _latitude: float, _longitude: float
    ) -> CurrentWeather:
        return CurrentWeather(temperature_c=24, precipitation_mm=0, weather_code=0)

    monkeypatch.setattr(
        weather_recommendations,
        "_current_meal_period",
        lambda: "breakfast",
    )
    monkeypatch.setattr(weather_recommendations, "_weather_for_city", mild_weather)
    response = commerce_client.get(
        "/api/recommendations/weather",
        headers=_headers(commerce_client),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["meal_period"] == "breakfast"
    assert body["summary"].startswith("Breakfast picks")
    assert any(
        any(term in item["dish_name"].casefold() for term in ("idli", "dosa", "upma"))
        for item in body["recommendations"]
    )


def test_weather_recommendations_use_city_weather_and_profile_filters(
    commerce_client, monkeypatch
) -> None:
    async def fake_weather(_city: str, _latitude: float, _longitude: float) -> CurrentWeather:
        return CurrentWeather(temperature_c=15, precipitation_mm=0, weather_code=0)

    monkeypatch.setattr(
        weather_recommendations,
        "_current_meal_period",
        lambda: "lunch",
    )
    monkeypatch.setattr(weather_recommendations, "_weather_for_city", fake_weather)
    response = commerce_client.get(
        "/api/recommendations/weather",
        headers=_headers(commerce_client, budget=300),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["city"] == "Bengaluru"
    assert body["meal_period"] in {"breakfast", "lunch", "dinner", "late_night"}
    assert body["weather_available"] is True
    assert body["weather_description"] == "Clear"
    assert body["temperature_c"] == 15
    assert body["recommendations"]
    assert all(item["price"] <= 300 for item in body["recommendations"])
    assert all(item["veg_type"] == "veg" for item in body["recommendations"])
    assert not {"D0010", "D0015"}.intersection(
        item["dish_id"] for item in body["recommendations"]
    )
    assert any("hearty" in item["reason"] for item in body["recommendations"])


def test_weather_recommendations_allow_city_override(commerce_client, monkeypatch) -> None:
    seen_cities: list[str] = []

    async def fake_weather(city: str, _latitude: float, _longitude: float) -> CurrentWeather:
        seen_cities.append(city)
        return CurrentWeather(temperature_c=34, precipitation_mm=0, weather_code=0)

    monkeypatch.setattr(weather_recommendations, "_weather_for_city", fake_weather)
    response = commerce_client.get(
        "/api/recommendations/weather",
        headers=_headers(commerce_client),
        params={"city": "Pune"},
    )

    assert response.status_code == 200
    assert response.json()["city"] == "Pune"
    assert seen_cities == ["Pune"]
    assert any("lighter" in item["reason"] for item in response.json()["recommendations"])


def test_weather_provider_failure_returns_honest_rating_fallback(
    commerce_client, monkeypatch
) -> None:
    async def unavailable(_city: str, _latitude: float, _longitude: float) -> CurrentWeather:
        raise WeatherProviderError("unavailable")

    monkeypatch.setattr(
        weather_recommendations,
        "_current_meal_period",
        lambda: "breakfast",
    )
    monkeypatch.setattr(weather_recommendations, "_weather_for_city", unavailable)
    response = commerce_client.get(
        "/api/recommendations/weather",
        headers=_headers(commerce_client),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["weather_available"] is False
    assert body["meal_period"] == "breakfast"
    assert body["temperature_c"] is None
    assert "temporarily unavailable" in body["summary"]
    assert "breakfast picks" in body["summary"]
    assert body["recommendations"]
    assert all(
        "breakfast pick" in item["reason"] and "ratings" in item["reason"]
        for item in body["recommendations"]
    )


def test_weather_recommendations_require_authentication(commerce_client) -> None:
    assert commerce_client.get("/api/recommendations/weather").status_code == 401
