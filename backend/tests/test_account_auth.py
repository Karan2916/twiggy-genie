from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from twiggy.models import AccessToken, User
from twiggy.services.tokens import hash_bearer_token


ACCOUNT = {
    "name": "Ada Lovelace",
    "email": "Ada@Example.com",
    "password": "correct horse battery",
    "address": "1 Analytical Engine Way",
    "diet": "veg",
    "allergens": ["PEANUTS"],
    "default_budget": 500,
}


def _signup(client, payload=ACCOUNT):
    return client.post("/api/auth/signup", json=payload)


def test_account_signup_duplicate_and_password_hashing(client) -> None:
    signup = _signup(client)
    assert signup.status_code == 201
    assert "token" in signup.json()

    duplicate = _signup(client)
    assert duplicate.status_code == 409

    with client.app.state.test_session_factory() as session:
        user = session.scalar(select(User).where(User.email == "ada@example.com"))
        assert user is not None
        assert user.password_hash.startswith("$2")
        assert "correct horse battery" not in user.password_hash


def test_signup_and_profile_location_keep_city_in_sync(commerce_client) -> None:
    signup = commerce_client.post(
        "/api/auth/signup",
        json={**ACCOUNT, "email": "city-profile@example.com", "address": "Mumbai"},
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['token']}"}

    profile = commerce_client.get("/api/profile", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["address"] == "Mumbai"
    assert profile.json()["city"] == "Mumbai"

    updated = commerce_client.patch(
        "/api/profile",
        headers=headers,
        json={"address": "Delhi"},
    )
    assert updated.status_code == 200
    assert updated.json()["address"] == "Delhi"
    assert updated.json()["city"] == "Delhi"


def test_account_login_success_and_failure(client) -> None:
    assert _signup(client).status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": "ADA@example.com", "password": "correct horse battery"},
    )
    assert login.status_code == 200
    assert "token" in login.json()

    failed = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "wrong password"},
    )
    assert failed.status_code == 401


def test_profile_get_patch_and_cross_user_isolation(client) -> None:
    first = _signup(client)
    first_token = first.json()["token"]
    second = _signup(client, {**ACCOUNT, "email": "second@example.com", "name": "Second"})

    profile = client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {first_token}"},
    )
    assert profile.status_code == 200
    assert profile.json()["email"] == "ada@example.com"
    assert profile.json()["address"] == "1 Analytical Engine Way"

    patched = client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {first_token}"},
        json={"address": "2 New Address", "diet": "jain", "default_budget": 750},
    )
    assert patched.status_code == 200
    assert patched.json()["address"] == "2 New Address"
    assert patched.json()["diet"] == "jain"

    second_profile = client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {second.json()['token']}"},
    )
    assert second_profile.status_code == 200
    assert second_profile.json()["address"] == "1 Analytical Engine Way"


def test_account_tokens_expire_and_are_revoked(client) -> None:
    assert _signup(client).status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "correct horse battery"},
    )
    token = login.json()["token"]
    with client.app.state.test_session_factory() as session:
        access_token = session.scalar(
            select(AccessToken).where(AccessToken.token_hash == hash_bearer_token(token))
        )
        assert access_token is not None
        access_token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    assert client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
    ).status_code == 401

    active = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "correct horse battery"},
    )
    active_token = active.json()["token"]
    with client.app.state.test_session_factory() as session:
        access_token = session.scalar(
            select(AccessToken).where(
                AccessToken.token_hash == hash_bearer_token(active_token)
            )
        )
        assert access_token is not None
        access_token.revoked_at = datetime.now(UTC)
        session.commit()
    assert client.get(
        "/api/profile",
        headers={"Authorization": f"Bearer {active_token}"},
    ).status_code == 401


def test_profile_preferences_invalidate_confirmation_and_restrict_cart(commerce_client) -> None:
    signup = commerce_client.post(
        "/api/auth/signup",
        json={**ACCOUNT, "email": "cart-profile@example.com", "allergens": []},
    )
    token = signup.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    added = commerce_client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0010", "quantity": 1},
    )
    assert added.status_code == 201
    preview = commerce_client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200

    updated = commerce_client.patch(
        "/api/profile",
        headers=headers,
        json={"allergens": ["peanut"]},
    )
    assert updated.status_code == 200

    confirmation = preview.json()["confirmation_id"]
    placed = commerce_client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": confirmation},
    )
    assert placed.status_code == 409


def test_profile_change_clears_conversation_pending_and_confirmation(commerce_client) -> None:
    from sqlalchemy import select
    from twiggy.models import Conversation, OrderConfirmation, User

    signup = commerce_client.post(
        "/api/auth/signup",
        json={**ACCOUNT, "email": "pending-profile@example.com", "allergens": []},
    )
    token = signup.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert commerce_client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1},
    ).status_code == 201
    preview = commerce_client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200

    with commerce_client.app.state.test_session_factory() as session:
        user = session.scalar(select(User).where(User.email == "pending-profile@example.com"))
        conversation = Conversation(user_id=user.id)
        conversation.pending_confirmation = {
            "confirmation_id": preview.json()["confirmation_id"],
            "user_id": str(user.id),
        }
        session.add(conversation)
        session.commit()

    updated = commerce_client.patch(
        "/api/profile",
        headers=headers,
        json={"allergens": ["dairy"]},
    )
    assert updated.status_code == 200

    with commerce_client.app.state.test_session_factory() as session:
        confirmation = session.scalar(
            select(OrderConfirmation).where(
                OrderConfirmation.id == __import__("uuid").UUID(preview.json()["confirmation_id"])
            )
        )
        conversation = session.scalar(select(Conversation).where(Conversation.user_id == confirmation.user_id))
        assert confirmation.invalidated_at is not None
        assert conversation.pending_confirmation is None
