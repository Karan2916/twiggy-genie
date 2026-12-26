import hashlib
from datetime import UTC, datetime
from datetime import timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from sqlalchemy import select

from twiggy.db.session import get_auth_db
from twiggy.models import AccessToken, User, UserProfile
from twiggy.services.auth import authenticate_bearer_token, get_current_user


COMPETITION_REQUEST = {
    "diet": "veg",
    "allergens": ["peanuts"],
    "city": "Bengaluru",
    "budget": 500,
}


def test_flat_eval_token_contract_creates_isolated_users_and_hashed_tokens(client) -> None:
    first_response = client.post("/api/eval/token", json=COMPETITION_REQUEST)
    second_response = client.post("/api/eval/token", json=COMPETITION_REQUEST)

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    first = first_response.json()
    second = second_response.json()
    assert set(first) == {"token"}
    assert set(second) == {"token"}
    assert first["token"] != second["token"]

    session_factory = client.app.state.test_session_factory
    with session_factory() as session:
        users = list(session.scalars(select(User)))
        profiles = list(session.scalars(select(UserProfile)))
        tokens = list(session.scalars(select(AccessToken)))

    assert len(users) == len(profiles) == len(tokens) == 2
    assert {profile.user_id for profile in profiles} == {user.id for user in users}
    assert len({token.user_id for token in tokens}) == 2
    assert {profile.diet for profile in profiles} == {"veg"}
    assert {profile.city for profile in profiles} == {"Bengaluru"}
    assert {tuple(profile.allergens) for profile in profiles} == {("peanuts",)}
    assert {profile.default_budget for profile in profiles} == {500}

    token_by_hash = {
        hashlib.sha256(response["token"].encode("utf-8")).hexdigest(): response["token"]
        for response in (first, second)
    }
    for access_token in tokens:
        raw_token = token_by_hash[access_token.token_hash]
        assert raw_token not in access_token.token_hash
        assert access_token.expires_at > datetime.now(UTC).replace(tzinfo=None)
        assert access_token.revoked_at is None

    with session_factory() as session:
        authenticated_users = {
            get_current_user(
                HTTPAuthorizationCredentials(scheme="Bearer", credentials=response["token"]),
                session,
            ).id
            for response in (first, second)
        }
    assert authenticated_users == {user.id for user in users}

    auth_app = FastAPI()

    @auth_app.get("/protected")
    def protected_route(user: User = Depends(get_current_user)) -> dict[str, str]:
        return {"user_id": str(user.id)}

    def override_get_db():
        with session_factory() as session:
            yield session

    auth_app.dependency_overrides[get_auth_db] = override_get_db
    with TestClient(auth_app) as auth_client:
        protected_response = auth_client.get(
            "/protected",
            headers={"Authorization": f"Bearer {first['token']}"},
        )
    assert protected_response.status_code == 200
    assert protected_response.json()["user_id"] in {str(user_id) for user_id in authenticated_users}


def test_bearer_authentication_rejects_expired_and_revoked_tokens(client) -> None:
    response = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": [], "city": "Delhi", "budget": 250},
    )
    assert response.status_code == 201

    session_factory = client.app.state.test_session_factory
    with session_factory() as session:
        token = session.scalar(select(AccessToken))
        assert token is not None
        bearer_token = response.json()["token"]
        token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
        assert authenticate_bearer_token(session, bearer_token) is None

        token.expires_at = datetime.now(UTC) + timedelta(minutes=1)
        token.revoked_at = datetime.now(UTC)
        session.commit()
        assert authenticate_bearer_token(session, bearer_token) is None


def test_eval_token_rejects_invalid_diet(client) -> None:
    request = dict(COMPETITION_REQUEST, diet="omnivore")
    response = client.post("/api/eval/token", json=request)

    assert response.status_code == 422


@pytest.mark.parametrize("missing_field", ["diet", "allergens", "city", "budget"])
def test_eval_token_rejects_missing_required_fields(client, missing_field: str) -> None:
    request = {key: value for key, value in COMPETITION_REQUEST.items() if key != missing_field}
    response = client.post("/api/eval/token", json=request)

    assert response.status_code == 422


def test_swagger_openapi_documents_flat_request_and_token_only_response(client) -> None:
    assert client.get("/docs").status_code == 200
    openapi = client.get("/openapi.json").json()
    operation = openapi["paths"]["/api/eval/token"]["post"]
    request_schema = openapi["components"]["schemas"]["EvalTokenRequest"]
    response_schema = openapi["components"]["schemas"]["EvalTokenResponse"]

    assert set(request_schema["properties"]) == {"diet", "allergens", "city", "budget"}
    assert set(request_schema["required"]) == {"diet", "allergens", "city", "budget"}
    assert set(response_schema["properties"]) == {"token"}
    assert operation["responses"]["201"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/EvalTokenResponse"
    )

