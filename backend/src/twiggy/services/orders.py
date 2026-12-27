import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from twiggy.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatus,
    Restaurant,
    User,
    UserProfile,
)
from twiggy.schemas.commerce import (
    CartItemResponse,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
    TrackLookupResponse,
)
from twiggy.services.delivery_eta import dish_eta, resolve_destination
from twiggy.services.errors import CommerceError
from twiggy.services.food_safety import validate_dish_for_profile
from twiggy.services.transactions import service_transaction

_ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PLACED: {OrderStatus.ACCEPTED, OrderStatus.CANCELLED},
    OrderStatus.ACCEPTED: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
    OrderStatus.PREPARING: {OrderStatus.OUT_FOR_DELIVERY, OrderStatus.CANCELLED},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}


def _is_duplicate_confirmation(exc: IntegrityError) -> bool:
    original = exc.orig
    constraint_name = getattr(getattr(original, "diag", None), "constraint_name", None)
    if constraint_name == "orders_confirmation_id_key":
        return True
    return str(original) == "UNIQUE constraint failed: orders.confirmation_id"


def _profile(session: Session, user_id: uuid.UUID) -> UserProfile:
    profile = session.get(UserProfile, user_id)
    if profile is None:
        raise CommerceError(409, "The authenticated user has no profile.")
    return profile


def _active_cart(session: Session, user_id: uuid.UUID) -> Cart:
    cart = session.scalar(
        select(Cart)
        .where(Cart.user_id == user_id, Cart.status == "active")
        .with_for_update()
    )
    if cart is None:
        raise CommerceError(409, "There is no active cart to preview.")
    return cart


def _cart_snapshot(
    session: Session, cart: Cart, profile: UserProfile
) -> tuple[dict[str, object], list[CartItemResponse], int, int]:
    rows = list(
        session.execute(
            select(CartItem, Dish, Restaurant)
            .join(Dish, CartItem.dish_id == Dish.id)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.id)
            .with_for_update()
        )
    )
    if not rows:
        raise CommerceError(409, "Cannot preview an empty cart.")

    restaurant_ids = {restaurant.id for _, _, restaurant in rows}
    if len(restaurant_ids) != 1:
        raise CommerceError(409, "A cart can contain dishes from only one restaurant.")

    snapshot_items: list[dict[str, object]] = []
    response_items: list[CartItemResponse] = []
    total_amount = 0
    eta_values: list[int] = []
    destination = resolve_destination(session, default_city=profile.city)

    for item, dish, restaurant in rows:
        try:
            validate_dish_for_profile(dish, profile)
        except CommerceError as exc:
            raise CommerceError(
                exc.status_code,
                f"{dish.name}: {exc.detail}",
            ) from exc
        if not restaurant.is_open:
            raise CommerceError(409, "This restaurant is closed and cannot accept orders.")
        line_total = dish.price * item.quantity
        total_amount += line_total
        eta_values.append(
            dish_eta(
                dish.prep_minutes,
                (float(restaurant.lat), float(restaurant.lng)),
                destination,
            )
        )
        snapshot_items.append(
            {
                "cart_item_id": str(item.id),
                "dish_id": dish.id,
                "restaurant_id": restaurant.id,
                "quantity": item.quantity,
                "unit_price": dish.price,
            }
        )
        response_items.append(
            CartItemResponse(
                id=item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                quantity=item.quantity,
                unit_price=dish.price,
                line_total=line_total,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=dish.allergens,
            )
        )

    snapshot: dict[str, object] = {
        "cart_id": str(cart.id),
        "items": snapshot_items,
    }
    return snapshot, response_items, total_amount, max(eta_values)


def _order_response(session: Session, order: Order) -> OrderResponse:
    rows = list(
        session.execute(
            select(OrderItem, Dish, Restaurant)
            .join(Dish, OrderItem.dish_id == Dish.id)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
        )
    )
    destination = resolve_destination(session, default_city=order.city)
    response_items: list[CartItemResponse] = []
    eta_values: list[int] = []
    for item, dish, restaurant in rows:
        response_items.append(
            CartItemResponse(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.unit_price * item.quantity,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=dish.allergens,
            )
        )
        eta_values.append(
            dish_eta(
                dish.prep_minutes,
                (float(restaurant.lat), float(restaurant.lng)),
                destination,
            )
        )
    if not eta_values:
        raise CommerceError(500, "Order has no items.")
    return OrderResponse(
        id=order.id,
        status=order.status,
        total_amount=order.total_amount,
        city=order.city,
        delivery_address=order.delivery_address,
        eta_minutes=max(eta_values),
        items=response_items,
        created_at=order.created_at,
    )


def preview_order(
    session: Session,
    user: User,
    *,
    confirmation_ttl_seconds: int,
    large_order_threshold: int,
) -> OrderPreviewResponse:
    with service_transaction(session):
        profile = _profile(session, user.id)
        cart = _active_cart(session, user.id)
        snapshot, items, total_amount, eta_minutes = _cart_snapshot(
            session, cart, profile
        )
        confirmation = OrderConfirmation(
            id=uuid.uuid4(),
            user_id=user.id,
            cart_id=cart.id,
            cart_snapshot=snapshot,
            total_amount=total_amount,
            expires_at=datetime.now(UTC) + timedelta(seconds=confirmation_ttl_seconds),
        )
        session.add(confirmation)
        session.flush()
        return OrderPreviewResponse(
            confirmation_id=confirmation.id,
            cart_id=cart.id,
            items=items,
            total_amount=total_amount,
            eta_minutes=eta_minutes,
            expires_at=confirmation.expires_at,
            requires_additional_confirmation=total_amount > large_order_threshold,
        )


def place_order(
    session: Session,
    user: User,
    request: PlaceOrderRequest,
    *,
    large_order_threshold: int,
) -> OrderResponse:
    try:
        return _place_order(
            session,
            user,
            request,
            large_order_threshold=large_order_threshold,
        )
    except IntegrityError as exc:
        if not _is_duplicate_confirmation(exc):
            raise
        raise CommerceError(409, "This confirmation has already been used.") from exc


def _place_order(
    session: Session,
    user: User,
    request: PlaceOrderRequest,
    *,
    large_order_threshold: int,
) -> OrderResponse:
    stale_confirmation = False
    order_response: OrderResponse | None = None
    with service_transaction(session):
        confirmation_ref = session.scalar(
            select(OrderConfirmation)
            .where(
                OrderConfirmation.id == request.confirmation_id,
                OrderConfirmation.user_id == user.id,
            )
        )
        if confirmation_ref is None:
            raise CommerceError(409, "Confirmation ID is invalid for this user.")
        cart = session.scalar(
            select(Cart)
            .where(
                Cart.id == confirmation_ref.cart_id,
                Cart.user_id == user.id,
                Cart.status == "active",
            )
            .with_for_update()
        )
        if cart is None:
            raise CommerceError(409, "The confirmed cart is no longer active.")
        confirmation = session.scalar(
            select(OrderConfirmation)
            .where(
                OrderConfirmation.id == request.confirmation_id,
                OrderConfirmation.user_id == user.id,
            )
            .with_for_update()
        )
        if confirmation is None:
            raise CommerceError(409, "Confirmation ID is invalid for this user.")
        if confirmation.invalidated_at is not None:
            raise CommerceError(409, "This confirmation was invalidated by a cart change.")
        if confirmation.consumed_at is not None:
            raise CommerceError(409, "This confirmation has already been used.")
        expires_at = confirmation.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            raise CommerceError(409, "This confirmation has expired.")

        profile = _profile(session, user.id)
        current_snapshot, current_items, total_amount, _ = _cart_snapshot(
            session, cart, profile
        )
        if (
            current_snapshot != confirmation.cart_snapshot
            or total_amount != confirmation.total_amount
        ):
            confirmation.invalidated_at = datetime.now(UTC)
            session.flush()
            stale_confirmation = True
        else:
            if total_amount > large_order_threshold and not request.confirm_large_order:
                raise CommerceError(
                    409,
                    "Orders above ₹2,000 require an additional explicit confirmation.",
                )
            order = Order(
                user_id=user.id,
                confirmation_id=confirmation.id,
                status=OrderStatus.PLACED,
                total_amount=total_amount,
                delivery_address=profile.address,
                city=profile.city,
            )
            session.add(order)
            confirmation.consumed_at = datetime.now(UTC)
            cart.status = "checked_out"
            session.flush()
            for item in current_items:
                session.add(
                    OrderItem(
                        order_id=order.id,
                        dish_id=item.dish_id,
                        dish_name=item.dish_name,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                    )
                )
            session.flush()
            order_response = _order_response(session, order)

    if stale_confirmation:
        raise CommerceError(409, "The cart changed after preview; preview the order again.")
    if order_response is None:
        raise CommerceError(500, "Unable to place the confirmed order.")
    return order_response


def get_order(session: Session, user: User, order_id: uuid.UUID) -> OrderResponse:
    order = session.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
    )
    if order is None:
        raise CommerceError(404, "Order not found.")
    return _order_response(session, order)


def track_orders(
    session: Session,
    user: User,
    *,
    order_id: uuid.UUID | None = None,
    latest: bool = False,
) -> OrderResponse | TrackLookupResponse:
    if order_id is not None:
        return get_order(session, user, order_id)

    orders = list(
        session.scalars(
            select(Order)
            .where(Order.user_id == user.id)
            .order_by(Order.created_at.desc(), Order.id.desc())
        )
    )
    if not orders:
        return TrackLookupResponse(
            kind="no_orders",
            message="You don't have any orders yet.",
        )
    if latest or len(orders) == 1:
        return _order_response(session, orders[0])

    recent = [_order_response(session, order) for order in orders[:5]]
    return TrackLookupResponse(
        kind="ambiguous",
        message="Which recent order would you like to track?",
        orders=recent,
    )


def transition_order_status(
    session: Session,
    user: User,
    order_id: uuid.UUID,
    next_status: OrderStatus,
) -> OrderResponse:
    with service_transaction(session):
        order = session.scalar(
            select(Order)
            .where(Order.id == order_id, Order.user_id == user.id)
            .with_for_update()
        )
        if order is None:
            raise CommerceError(404, "Order not found.")
        if next_status not in _ALLOWED_TRANSITIONS[order.status]:
            raise CommerceError(
                409,
                f"Order cannot transition from {order.status.value} to {next_status.value}.",
            )
        order.status = next_status
        session.flush()
        return _order_response(session, order)


def cancel_order(
    session: Session, user: User, order_id: uuid.UUID
) -> OrderResponse:
    return transition_order_status(session, user, order_id, OrderStatus.CANCELLED)

