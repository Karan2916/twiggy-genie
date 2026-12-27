import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from twiggy.models.commerce import OrderStatus


class RestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    eta_minutes: int | None = None


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str] | None
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int | None = None


class CartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(gt=0)


class CartItemQuantityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(gt=0)


class CartItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str] | None


class CartResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: str | None
    items: list[CartItemResponse]
    total_amount: int


class OrderPreviewResponse(BaseModel):
    confirmation_id: uuid.UUID
    cart_id: uuid.UUID
    items: list[CartItemResponse]
    total_amount: int
    eta_minutes: int
    expires_at: datetime
    requires_additional_confirmation: bool


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: uuid.UUID
    confirm_large_order: bool = False


class OrderResponse(BaseModel):
    id: uuid.UUID
    status: OrderStatus
    total_amount: int
    city: str
    delivery_address: str | None
    eta_minutes: int
    items: list[CartItemResponse]
    created_at: datetime


class OrderHistoryItem(BaseModel):
    id: uuid.UUID
    short_id: str
    restaurant_name: str
    items: list[CartItemResponse]
    total_amount: int
    created_at: datetime
    status: OrderStatus
    eta_minutes: int | None


class OrderHistoryResponse(BaseModel):
    orders: list[OrderHistoryItem]
    limit: int
    has_more: bool


class TrackLookupResponse(BaseModel):
    kind: Literal["no_orders", "ambiguous"]
    message: str
    orders: list[OrderResponse] = []

