from collections.abc import Generator, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from twiggy.config import Settings, get_settings
from twiggy.db.base import Base
from twiggy.db.session import get_auth_db, get_db
from twiggy.data.dataset import load_and_validate_dataset
from twiggy.data.seeding import seed_dataset
from twiggy.main import create_app


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    test_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_get_db() -> Iterator[Session]:
        session = test_session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    settings = Settings(database_url="sqlite://", token_ttl_seconds=300)
    app = create_app(session_factory=test_session)
    app.state.test_session_factory = test_session
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_auth_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def data_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data"


@pytest.fixture
def commerce_client(client: TestClient, data_dir: Path) -> TestClient:
    dataset = load_and_validate_dataset(data_dir)
    session_factory = client.app.state.test_session_factory
    with session_factory() as session:
        seed_dataset(session, dataset)
    return client


@pytest.fixture
def concurrent_commerce_client(tmp_path: Path, data_dir: Path) -> Generator[TestClient, None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrent-commerce.db'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    test_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_get_db() -> Iterator[Session]:
        session = test_session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    settings = Settings(database_url="sqlite://", token_ttl_seconds=300)
    app = create_app(session_factory=test_session)
    app.state.test_session_factory = test_session
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_auth_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    dataset = load_and_validate_dataset(data_dir)
    with test_session() as session:
        seed_dataset(session, dataset)
        session.commit()

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()

