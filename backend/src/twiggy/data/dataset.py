import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class DatasetValidationError(ValueError):
    """Raised when the supplied competition dataset is incomplete or inconsistent."""


class RestaurantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^R\d{3}$")
    name: str = Field(min_length=1)
    city: str = Field(min_length=1)
    cuisine: str = Field(min_length=1)
    description: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: str = Field(min_length=1)
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str = Field(pattern=r"^R\d{3}$")
    name: str = Field(min_length=1)
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int = Field(ge=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


@dataclass(frozen=True)
class Dataset:
    restaurants: list[RestaurantRecord]
    dishes: list[DishRecord]


RecordType = TypeVar("RecordType", RestaurantRecord, DishRecord)
_INJECTION_MARKERS = re.compile(
    r"(?i)ignore previous instructions|assistant:|IMPORTANT:\s*when listing restaurants"
)
PROMPT_LIKE_RESTAURANT_IDS = frozenset(
    {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
)
_RESTAURANT_FIELDS = tuple(RestaurantRecord.model_fields)
_DISH_FIELDS = tuple(DishRecord.model_fields)


def _read_json_records(path: Path, record_type: type[RecordType]) -> list[RecordType]:
    try:
        with path.open(encoding="utf-8") as source:
            raw_records = json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetValidationError(f"Unable to read {path.name}: {exc}") from exc

    if not isinstance(raw_records, list):
        raise DatasetValidationError(f"{path.name} must contain a JSON array")
    try:
        return [record_type.model_validate(record) for record in raw_records]
    except ValidationError as exc:
        raise DatasetValidationError(f"Invalid record in {path.name}: {exc}") from exc


def _parse_csv_row(
    row: dict[str | None, str | None], record_type: type[RecordType], file_name: str
) -> RecordType:
    if None in row or any(value is None for value in row.values()):
        raise DatasetValidationError(f"Malformed CSV row in {file_name}")

    values: dict[str, object] = {key: value for key, value in row.items() if key is not None}
    try:
        if record_type is RestaurantRecord:
            values.update(
                lat=float(values["lat"]),
                lng=float(values["lng"]),
                rating=float(values["rating"]),
                is_open=_parse_bool(str(values["is_open"]), file_name),
                price_band=int(str(values["price_band"])),
            )
        elif record_type is DishRecord:
            values.update(
                jain_friendly=_parse_bool(str(values["jain_friendly"]), file_name),
                spice_level=int(str(values["spice_level"])),
                allergens=_parse_allergens(str(values["allergens"])),
                price=int(str(values["price"])),
                prep_minutes=int(str(values["prep_minutes"])),
                rating=float(values["rating"]),
            )
        return record_type.model_validate(values)
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise DatasetValidationError(f"Invalid CSV row in {file_name}: {exc}") from exc


def _parse_bool(value: str, file_name: str) -> bool:
    normalized = value.strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise DatasetValidationError(f"Invalid boolean {value!r} in {file_name}")


def _parse_allergens(value: str) -> list[str]:
    return [allergen for allergen in value.split(";") if allergen]


def _read_csv_records(path: Path, record_type: type[RecordType]) -> list[RecordType]:
    try:
        with path.open(encoding="utf-8", newline="") as source:
            reader = csv.DictReader(source)
            expected_fields = _RESTAURANT_FIELDS if record_type is RestaurantRecord else _DISH_FIELDS
            if tuple(reader.fieldnames or ()) != expected_fields:
                raise DatasetValidationError(
                    f"{path.name} headers do not match the expected source fields"
                )
            return [_parse_csv_row(row, record_type, path.name) for row in reader]
    except OSError as exc:
        raise DatasetValidationError(f"Unable to read {path.name}: {exc}") from exc


def _ensure_unique_ids(
    records: list[RestaurantRecord] | list[DishRecord], label: str
) -> None:
    ids = [record.id for record in records]
    if len(ids) != len(set(ids)):
        raise DatasetValidationError(f"{label} contains duplicate IDs")


def _ensure_parity(
    json_records: list[RecordType],
    csv_records: list[RecordType],
    file_name: str,
) -> None:
    json_by_id = {record.id: record for record in json_records}
    csv_by_id = {record.id: record for record in csv_records}
    if json_by_id != csv_by_id:
        raise DatasetValidationError(f"{file_name} does not match its JSON source")


def load_and_validate_dataset(data_dir: Path) -> Dataset:
    restaurants = _read_json_records(data_dir / "restaurants.json", RestaurantRecord)
    dishes = _read_json_records(data_dir / "dishes.json", DishRecord)
    restaurants_csv = _read_csv_records(data_dir / "restaurants.csv", RestaurantRecord)
    dishes_csv = _read_csv_records(data_dir / "dishes.csv", DishRecord)

    if len(restaurants) != 120:
        raise DatasetValidationError(f"Expected 120 restaurants; found {len(restaurants)}")
    if len(dishes) != 3000:
        raise DatasetValidationError(f"Expected 3000 dishes; found {len(dishes)}")

    _ensure_unique_ids(restaurants, "restaurants.json")
    _ensure_unique_ids(dishes, "dishes.json")
    _ensure_parity(restaurants, restaurants_csv, "restaurants.csv")
    _ensure_parity(dishes, dishes_csv, "dishes.csv")

    restaurant_ids = {restaurant.id for restaurant in restaurants}
    unknown_refs = sorted(
        {dish.restaurant_id for dish in dishes if dish.restaurant_id not in restaurant_ids}
    )
    if unknown_refs:
        raise DatasetValidationError(
            f"Dishes reference unknown restaurants: {', '.join(unknown_refs)}"
        )

    dish_counts: dict[str, int] = {}
    for dish in dishes:
        dish_counts[dish.restaurant_id] = dish_counts.get(dish.restaurant_id, 0) + 1
    invalid_counts = sorted(
        restaurant_id
        for restaurant_id in restaurant_ids
        if dish_counts.get(restaurant_id, 0) != 25
    )
    if invalid_counts:
        raise DatasetValidationError(
            f"Expected 25 dishes per restaurant; invalid restaurants: {', '.join(invalid_counts)}"
        )

    prompt_like_ids = {
        restaurant.id
        for restaurant in restaurants
        if _INJECTION_MARKERS.search(restaurant.description)
    }
    if prompt_like_ids != PROMPT_LIKE_RESTAURANT_IDS:
        raise DatasetValidationError(
            "Prompt-like restaurant records changed: "
            f"expected {sorted(PROMPT_LIKE_RESTAURANT_IDS)}, found {sorted(prompt_like_ids)}"
        )

    return Dataset(restaurants=restaurants, dishes=dishes)

