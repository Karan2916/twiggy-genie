from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Literal["veg", "jain", "nonveg"]
    allergens: list[str]
    city: str = Field(min_length=1, max_length=100)
    budget: int = Field(ge=0)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, allergens: list[str]) -> list[str]:
        normalized = [allergen.strip().casefold() for allergen in allergens]
        if any(not allergen for allergen in normalized):
            raise ValueError("Allergen names must not be blank")
        return normalized

    @field_validator("city")
    @classmethod
    def normalize_city(cls, city: str) -> str:
        normalized = city.strip()
        if not normalized:
            raise ValueError("City must not be blank")
        return normalized

class EvalTokenResponse(BaseModel):
    token: str

