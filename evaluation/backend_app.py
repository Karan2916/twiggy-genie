import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from twiggy.config import Settings, get_settings
from twiggy.db.base import Base
from twiggy.data.dataset import load_and_validate_dataset
from twiggy.data.seeding import seed_dataset
from twiggy.main import create_app
from twiggy.db.session import get_auth_db, get_db


database_url = os.getenv("TWIGGY_EVAL_DATABASE_URL", "sqlite://")
engine = create_engine(
    database_url,
    connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {},
    poolclass=StaticPool if database_url == "sqlite://" else None,
)
factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(engine)
with factory() as session:
    seed_dataset(session, load_and_validate_dataset(ROOT / "data"))

settings = Settings(
    _env_file=None,
    app_env="test",
    database_url=database_url,
    mcp_server_url=os.getenv("TWIGGY_MCP_URL", "http://127.0.0.1:8000/mcp"),
    llm_api_key=os.getenv("LLM_API_KEY"),
    llm_model=os.getenv("LLM_MODEL"),
    llm_base_url=os.getenv("LLM_API_BASE_URL", "https://api.openai.com/v1"),
)

app = create_app(session_factory=factory, settings=settings)


def session_override():
    with factory() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


app.dependency_overrides[get_db] = session_override
app.dependency_overrides[get_auth_db] = session_override
app.dependency_overrides[get_settings] = lambda: settings


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("TWIGGY_API_PORT", "8000")))
