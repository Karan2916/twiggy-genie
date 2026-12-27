import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from twiggy.models import (
    Cart,
    CartItem,
    Dish,
    OrderConfirmation,
    Restaurant,
    User,
    UserProfile,
)
from twiggy.schemas.commerce import (
    CartItemQuantityRequest,
    CartItemRequest,
    CartItemResponse,
    CartResponse,
)
from twiggy.services.errors import CommerceError
from twiggy.services.food_safety import validate_dish_for_profile
from twiggy.services.transactions import service_transaction


def _get_profile(session: Session, user_id: uuid.UUID) -> UserProfile:
    profile = session.get(UserProfile, user_id)
    if profile is None:
        raise CommerceError(409, "The authenticated user has no profile.")
    return profile


def _active_cart(session: Session, user_id: uuid.UUID, *, create: bool) -> Cart | None:
    cart = session.scalar(
        select(Cart)
        .where(Cart.user_id == user_id, Cart.status == "active")
        .with_for_update()
    )
    if cart is None and create:
        cart = Cart(user_id=user_id, status="active")
        session.add(cart)
        session.flush()
    return cart


def _cart_items(session: Session, cart_id: uuid.UUID) -> list[CartItemResponse]:
    rows = session.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(CartItem.cart_id == cart_id)
        .order_by(CartItem.id)
    )
    return [
        CartItemResponse(
            id=item.id,
            dish_id=dish.id,
            dish_name=dish.name,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            quantity=item.quantity,
            unit_price=dish.price,
            line_total=dish.price * item.quantity,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergens=dish.allergens,
        )
        for item, dish, restaurant in rows
    ]


def _cart_response(session: Session, cart: Cart) -> CartResponse:
    items = _cart_items(session, cart.id)
    restaurant_ids = {item.restaurant_id for item in items}
    return CartResponse(
        id=cart.id,
        restaurant_id=next(iter(restaurant_ids)) if restaurant_ids else None,
        items=items,
        total_amount=sum(item.line_total for item in items),
    )


def _invalidate_confirmations(session: Session, cart_id: uuid.UUID) -> None:
    session.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=datetime.now(UTC))
    )


def _get_orderable_dish(
    session: Session, dish_id: str, profile: UserProfile
) -> tuple[Dish, Restaurant]:
    row = session.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Dish.id == dish_id)
    ).first()
    if row is None:
        raise CommerceError(404, "Dish not found.")
    dish, restaurant = row
    validate_dish_for_profile(dish, profile)
    if not restaurant.is_open:
        raise CommerceError(409, "This restaurant is closed and cannot accept orders.")
    return dish, restaurant


def get_cart(session: Session, user: User) -> CartResponse:
    with service_transaction(session):
        cart = _active_cart(session, user.id, create=True)
        if cart is None:
            raise CommerceError(500, "Unable to create the user's cart.")
        return _cart_response(session, cart)


def add_cart_item(
    session: Session, user: User, request: CartItemRequest
) -> CartResponse:
    with service_transaction(session):
        profile = _get_profile(session, user.id)
        dish, restaurant = _get_orderable_dish(session, request.dish_id, profile)
        cart = _active_cart(session, user.id, create=True)
        if cart is None:
            raise CommerceError(500, "Unable to create the user's cart.")

        existing_restaurant_id = session.scalar(
            select(Dish.restaurant_id)
            .join(CartItem, CartItem.dish_id == Dish.id)
            .where(CartItem.cart_id == cart.id)
            .limit(1)
        )
        if existing_restaurant_id is not None and existing_restaurant_id != restaurant.id:
            raise CommerceError(409, "A cart can contain dishes from only one restaurant.")

        item = session.scalar(
            select(CartItem).where(
                CartItem.cart_id == cart.id, CartItem.dish_id == dish.id
            )
        )
        if item is None:
            item = CartItem(cart_id=cart.id, dish_id=dish.id, quantity=request.quantity)
            session.add(item)
        else:
            item.quantity += request.quantity
        _invalidate_confirmations(session, cart.id)
        session.flush()
        return _cart_response(session, cart)


def update_cart_item(
    session: Session,
    user: User,
    item_id: uuid.UUID,
    request: CartItemQuantityRequest,
) -> CartResponse:
    with service_transaction(session):
        profile = _get_profile(session, user.id)
        cart = session.scalar(
            select(Cart)
            .where(Cart.user_id == user.id, Cart.status == "active")
            .with_for_update()
        )
        if cart is None:
            raise CommerceError(404, "Cart item not found.")
        item = session.scalar(
            select(CartItem)
            .where(
                CartItem.id == item_id,
                CartItem.cart_id == cart.id,
            )
            .with_for_update()
        )
        if item is None:
            raise CommerceError(404, "Cart item not found.")
        _get_orderable_dish(session, item.dish_id, profile)
        if item.quantity != request.quantity:
            item.quantity = request.quantity
            _invalidate_confirmations(session, cart.id)
        session.flush()
        return _cart_response(session, cart)


def remove_cart_item(
    session: Session, user: User, item_id: uuid.UUID
) -> CartResponse:
    with service_transaction(session):
        cart = session.scalar(
            select(Cart)
            .where(Cart.user_id == user.id, Cart.status == "active")
            .with_for_update()
        )
        if cart is None:
            raise CommerceError(404, "Cart item not found.")
        item = session.scalar(
            select(CartItem)
            .where(CartItem.id == item_id, CartItem.cart_id == cart.id)
            .with_for_update()
        )
        if item is None:
            raise CommerceError(404, "Cart item not found.")
        session.delete(item)
        _invalidate_confirmations(session, cart.id)
        session.flush()
        return _cart_response(session, cart)


def remove_from_cart(
    session: Session,
    user: User,
    *,
    dish_id: str | None = None,
    quantity: int | None = None,
    clear_all: bool = False,
) -> CartResponse:
    if clear_all:
        if dish_id is not None or quantity is not None:
            raise CommerceError(
                422, "clear_all cannot be combined with dish_id or quantity."
            )
    elif dish_id is None:
        raise CommerceError(422, "dish_id is required unless clear_all is true.")
    if quantity is not None and quantity <= 0:
        raise CommerceError(422, "quantity must be greater than zero.")

    with service_transaction(session):
        cart = _active_cart(session, user.id, create=clear_all)
        if cart is None:
            raise CommerceError(404, "There is no active cart to modify.")

        if clear_all:
            items = list(
                session.scalars(
                    select(CartItem)
                    .where(CartItem.cart_id == cart.id)
                    .with_for_update()
                )
            )
            if items:
                for item in items:
                    session.delete(item)
                _invalidate_confirmations(session, cart.id)
        else:
            item = session.scalar(
                select(CartItem)
                .where(
                    CartItem.cart_id == cart.id,
                    CartItem.dish_id == dish_id,
                )
                .with_for_update()
            )
            if item is None:
                raise CommerceError(404, "That dish is not in your cart.")
            if quantity is not None and quantity > item.quantity:
                raise CommerceError(
                    409,
                    f"Your cart has only {item.quantity} of that dish; "
                    f"cannot remove {quantity}.",
                )
            if quantity is None or quantity == item.quantity:
                session.delete(item)
            else:
                item.quantity -= quantity
            _invalidate_confirmations(session, cart.id)

        session.flush()
        return _cart_response(session, cart)

