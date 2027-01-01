from typing import Literal

from pydantic import BaseModel


class WeatherFoodRecommendationResponse(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    price: int
    rating: float
    veg_type: str
    reason: str


class WeatherRecommendationsResponse(BaseModel):
    city: str
    meal_period: Literal["breakfast", "lunch", "dinner", "late_night"]
    weather_available: bool
    temperature_c: float | None
    precipitation_mm: float | None
    weather_description: str | None
    summary: str
    recommendations: list[WeatherFoodRecommendationResponse]
