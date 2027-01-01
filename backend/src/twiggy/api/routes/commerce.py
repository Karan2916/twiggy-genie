import uuid
from datetime import date

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from twiggy.config import Settings, get_settings
from twiggy.db.session import get_db
from twiggy.models import User
from twiggy.schemas.commerce import (
    CartItemQuantityRequest,
    CartItemRequest,
    CartResponse,
    DishResponse,
    OrderHistoryResponse,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatus,
    PlaceOrderRequest,
    RestaurantResponse,
)
from twiggy.schemas.weather import WeatherRecommendationsResponse
from twiggy.services import carts, catalog, orders
from twiggy.services.auth import get_current_user
from twiggy.services.errors import CommerceError
from twiggy.services.weather_recommendations import recommend_food_for_weather

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/cities", response_model=list[str])
def available_cities(session: Session = Depends(get_db)) -> list[str]:
    return catalog.list_cities(session)


@router.get(
    "/recommendations/weather",
    response_model=WeatherRecommendationsResponse,
)
async def weather_food_recommendations(
    city: str | None = Query(default=None, min_length=1, max_length=100),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> WeatherRecommendationsResponse:
    profile = session.get(User, user.id)
    if profile is None or profile.profile is None:
        raise CommerceError(409, "The authenticated account has no food profile.")
    return await recommend_food_for_weather(session, profile.profile, city=city)


@router.get("/restaurants", response_model=list[RestaurantResponse])
def restaurants(
    city: str | None = Query(default=None, min_length=1),
    cuisine: str | None = Query(default=None, min_length=1),
    vegetarian: bool | None = None,
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    destination_lat: float | None = Query(default=None, ge=-90, le=90),
    destination_lng: float | None = Query(default=None, ge=-180, le=180),
    session: Session = Depends(get_db),
) -> list[RestaurantResponse]:
    return catalog.list_restaurants(
        session,
        city=city,
        cuisine=cuisine,
        vegetarian=vegetarian,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        destination_lat=destination_lat,
        destination_lng=destination_lng,
    )


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantResponse)
def restaurant_detail(
    restaurant_id: str = Path(pattern=r"^R\d{3}$"),
    city: str | None = Query(default=None, min_length=1),
    destination_lat: float | None = Query(default=None, ge=-90, le=90),
    destination_lng: float | None = Query(default=None, ge=-180, le=180),
    session: Session = Depends(get_db),
) -> RestaurantResponse:
    return catalog.get_restaurant(
        session,
        restaurant_id,
        destination_city=city,
        destination_lat=destination_lat,
        destination_lng=destination_lng,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=list[DishResponse])
def restaurant_menu(
    restaurant_id: str = Path(pattern=r"^R\d{3}$"),
    city: str | None = Query(default=None, min_length=1),
    vegetarian: bool | None = None,
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    destination_lat: float | None = Query(default=None, ge=-90, le=90),
    destination_lng: float | None = Query(default=None, ge=-180, le=180),
    session: Session = Depends(get_db),
) -> list[DishResponse]:
    return catalog.get_menu(
        session,
        restaurant_id,
        city=city,
        vegetarian=vegetarian,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        destination_lat=destination_lat,
        destination_lng=destination_lng,
    )


@router.get("/cart", response_model=CartResponse)
def read_cart(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartResponse:
    return carts.get_cart(session, user)


@router.post("/cart/items", response_model=CartResponse, status_code=201)
def add_item_to_cart(
    request: CartItemRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartResponse:
    return carts.add_cart_item(session, user, request)


@router.put("/cart/items/{item_id}", response_model=CartResponse)
def change_cart_item_quantity(
    request: CartItemQuantityRequest,
    item_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartResponse:
    return carts.update_cart_item(session, user, item_id, request)


@router.delete("/cart/items/{item_id}", response_model=CartResponse)
def delete_cart_item(
    item_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartResponse:
    return carts.remove_cart_item(session, user, item_id)


@router.post("/orders/preview", response_model=OrderPreviewResponse)
def preview_current_order(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OrderPreviewResponse:
    return orders.preview_order(
        session,
        user,
        confirmation_ttl_seconds=settings.confirmation_ttl_seconds,
        large_order_threshold=settings.large_order_confirmation_threshold,
    )


@router.post("/orders", response_model=OrderResponse, status_code=201)
def place_current_order(
    request: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OrderResponse:
    return orders.place_order(
        session,
        user,
        request,
        large_order_threshold=settings.large_order_confirmation_threshold,
    )


@router.get("/orders", response_model=OrderHistoryResponse)
def read_order_history(
    limit: int = Query(default=10, ge=1, le=50),
    status: OrderStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderHistoryResponse:
    return orders.get_order_history(
        session,
        user,
        limit=limit,
        status=status,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/orders/{order_id}", response_model=OrderResponse)
def read_order(
    order_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderResponse:
    return orders.get_order(session, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
def cancel_current_order(
    order_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderResponse:
    return orders.cancel_order(session, user, order_id)

