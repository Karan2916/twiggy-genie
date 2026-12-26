from decimal import Decimal
from typing import Any

from sqlalchemy import Engine, insert
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from twiggy.data.dataset import Dataset
from twiggy.models import Dish, Restaurant


def _restaurant_values(record: Any) -> dict[str, object]:
    values = record.model_dump()
    values["lat"] = Decimal(str(record.lat))
    values["lng"] = Decimal(str(record.lng))
    values["rating"] = Decimal(str(record.rating))
    return values


def _dish_values(record: Any) -> dict[str, object]:
    values = record.model_dump()
    values["rating"] = Decimal(str(record.rating))
    return values


def _upsert_statement(engine: Engine, model: type[Any], rows: list[dict[str, object]]):
    dialect = engine.dialect.name
    if dialect == "postgresql":
        statement = postgresql_insert(model).values(rows)
    elif dialect == "sqlite":
        statement = sqlite_insert(model).values(rows)
    else:
        return None

    excluded = statement.excluded
    update_values = {
        key: getattr(excluded, key) for key in rows[0] if key != "id"
    }
    return statement.on_conflict_do_update(index_elements=["id"], set_=update_values)


def seed_dataset(session: Session, dataset: Dataset) -> tuple[int, int]:
    bind = session.get_bind()
    restaurant_rows = [_restaurant_values(record) for record in dataset.restaurants]
    dish_rows = [_dish_values(record) for record in dataset.dishes]

    with session.begin():
        restaurant_statement = _upsert_statement(bind, Restaurant, restaurant_rows)
        dish_statement = _upsert_statement(bind, Dish, dish_rows)
        if restaurant_statement is not None and dish_statement is not None:
            session.execute(restaurant_statement)
            session.execute(dish_statement)
        else:
            for record in dataset.restaurants:
                session.merge(Restaurant(**_restaurant_values(record)))
            for record in dataset.dishes:
                session.merge(Dish(**_dish_values(record)))

    return len(restaurant_rows), len(dish_rows)

