import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
INPUT_FILE = ROOT / "data" / "raw" / "naver_all.json"
OUTPUT_FILE = ROOT / "data" / "raw" / "naver_normalized.csv"
OUTPUT_COLUMNS = [
    "exchange",
    "ticker",
    "asset_name",
    "source",
    "text",
    "timestamp_utc",
    "author",
    "views",
    "likes",
    "dislikes",
    "reposts",
    "comments",
    "engagement",
    "followers",
    "url",
]


def _observed_count(value: Any) -> int | None:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return int(number) if number.is_integer() else None


def normalize_posts(posts: list[dict]) -> list[dict]:
    rows = []
    for post in posts:
        if not isinstance(post, dict):
            continue

        title = str(post.get("title") or "").strip()
        body = str(post.get("text") or "").strip()
        text = " ".join(part for part in (title, body) if part)
        if not text:
            continue

        written_at = post.get("writtenAt")
        try:
            timestamp = datetime.fromisoformat(
                str(written_at).replace("Z", "+00:00")
            )
        except (ValueError, TypeError):
            continue
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        timestamp_utc = timestamp.astimezone(timezone.utc).isoformat()

        likes = _observed_count(post.get("likes"))
        dislikes = _observed_count(post.get("dislikes"))
        interactions = [value for value in (likes, dislikes) if value is not None]
        rows.append(
            {
                "exchange": "KRX",
                "ticker": str(post.get("stockCode") or "").strip(),
                "asset_name": post.get("stockName") or "",
                "source": "Naver Finance",
                "text": text,
                "timestamp_utc": timestamp_utc,
                "author": post.get("author"),
                "views": _observed_count(post.get("views")),
                "likes": likes,
                "dislikes": dislikes,
                "reposts": None,
                "comments": _observed_count(post.get("commentCount")),
                "engagement": sum(interactions) if interactions else None,
                "followers": None,
                "url": post.get("url") or None,
            }
        )
    return rows


def main() -> None:
    with INPUT_FILE.open("r", encoding="utf-8") as file:
        posts = json.load(file)
    if not isinstance(posts, list):
        raise ValueError("Naver input must contain a JSON list")

    rows = normalize_posts(posts)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Original records: {len(posts)}")
    print(f"Valid records: {len(rows)}")
    print(f"Saved to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
