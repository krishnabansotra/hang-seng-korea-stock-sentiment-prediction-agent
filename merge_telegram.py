import json
from pathlib import Path

import pandas as pd

from src.ingestion.apify_scraper import (
    RAW_DIR,
    SOCIAL_COLUMNS,
    deduplicate_social,
    normalize_social_item,
)

ROOT = Path(__file__).resolve().parent
SOCIAL_PATH = ROOT / "data" / "processed" / "social_normalized.csv"
TELEGRAM_PATH = RAW_DIR / "hk_telegram.json"


def merge_telegram_posts() -> pd.DataFrame:
    with TELEGRAM_PATH.open("r", encoding="utf-8") as file:
        raw_posts = json.load(file)
    if not isinstance(raw_posts, list):
        raise ValueError("Telegram input must contain a JSON list")

    telegram_rows = []
    for post in raw_posts:
        if not isinstance(post, dict):
            continue
        normalized = normalize_social_item(
            {**post, "_collection_label": "hk_telegram"}
        )
        if normalized is not None:
            telegram_rows.append(normalized)
    telegram = pd.DataFrame(telegram_rows, columns=SOCIAL_COLUMNS)

    if SOCIAL_PATH.exists():
        existing = pd.read_csv(SOCIAL_PATH, dtype={"ticker": str})
        existing = existing.reindex(columns=SOCIAL_COLUMNS)
    else:
        existing = pd.DataFrame(columns=SOCIAL_COLUMNS)

    combined = deduplicate_social(
        pd.concat([existing, telegram], ignore_index=True)
    )
    SOCIAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(SOCIAL_PATH, index=False)
    return combined


def main() -> None:
    combined = merge_telegram_posts()
    print(f"Social records after merge: {len(combined)}")
    print(combined.groupby(["exchange", "source"]).size().to_string())


if __name__ == "__main__":
    main()
