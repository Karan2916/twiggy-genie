import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


Diet = Literal["veg", "jain", "nonveg"]
_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}


def _normalize_profile_allergens(allergens: list[str]) -> list[str]:
    aliases = {
        "peanuts": "peanut",
        "eggs": "egg",
        "tree nut": "tree_nut",
        "tree nuts": "tree_nut",
    }
    normalized: list[str] = []
    for allergen in allergens:
        value = allergen.strip().casefold().replace("-", " ").replace("_", " ")
        value = aliases.get(value, value)
        if value == "tree nut":
            value = "tree_nut"
        value = value.replace(" ", "_")
        if value not in _ALLERGENS:
            raise ValueError("Allergen is not supported")
        if value not in normalized:
            normalized.append(value)
    return normalized


class AccountBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(min_length=1, max_length=500)
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = Field(ge=0)

    @field_validator("address")
    @classmethod
    def normalize_address(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Address may not be blank")
        return value

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, allergens: list[str]) -> list[str]:
        return _normalize_profile_allergens(allergens)


class SignupRequest(AccountBase):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name may not be blank")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().casefold()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=72)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().casefold()


class ProfileResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    address: str | None
    city: str | None = None
    diet: Diet
    allergens: list[str]
    default_budget: int | None


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str | None = None
    diet: Diet | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, ge=0)

    @field_validator("address")
    @classmethod
    def normalize_address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Address may not be blank")
        return value

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, allergens: list[str] | None) -> list[str] | None:
        if allergens is None:
            return None
        return _normalize_profile_allergens(allergens)


class AuthResponse(BaseModel):
    token: str
