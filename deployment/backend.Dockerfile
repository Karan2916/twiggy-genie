FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY backend/pyproject.toml backend/
COPY backend/src backend/src
COPY backend/migrations backend/migrations
COPY backend/alembic.ini backend/
COPY backend/scripts backend/scripts
COPY data /app/data

RUN pip install ./backend \
    && useradd --create-home --uid 10001 app

USER app
WORKDIR /app/backend

EXPOSE 8000

CMD ["sh", "-c", "python -m alembic upgrade head && python scripts/validate_dataset.py && python scripts/seed_data.py && exec uvicorn twiggy.main:app --host 0.0.0.0 --port 8000"]
