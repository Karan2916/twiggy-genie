from pathlib import Path

from twiggy.data.dataset import PROMPT_LIKE_RESTAURANT_IDS, load_and_validate_dataset

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    dataset = load_and_validate_dataset(PROJECT_ROOT / "data")
    print(
        "Dataset validation passed: "
        f"{len(dataset.restaurants)} restaurants, {len(dataset.dishes)} dishes, "
        "JSON/CSV parity verified, 25 dishes per restaurant, "
        "all restaurant references resolve."
    )
    print(f"Prompt-like restaurant IDs: {', '.join(sorted(PROMPT_LIKE_RESTAURANT_IDS))}")


if __name__ == "__main__":
    main()

