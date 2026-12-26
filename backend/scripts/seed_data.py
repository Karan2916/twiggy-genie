import argparse
from pathlib import Path

from twiggy.data.dataset import load_and_validate_dataset
from twiggy.data.seeding import seed_dataset
from twiggy.db.session import SessionLocal

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and seed Twiggy's canonical JSON data.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data",
        help="Directory containing the source JSON and CSV files.",
    )
    args = parser.parse_args()

    dataset = load_and_validate_dataset(args.data_dir)
    with SessionLocal() as session:
        restaurant_count, dish_count = seed_dataset(session, dataset)
    print(f"Seeded {restaurant_count} restaurants and {dish_count} dishes.")


if __name__ == "__main__":
    main()

