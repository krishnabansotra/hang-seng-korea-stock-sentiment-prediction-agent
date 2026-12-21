
import json
import csv
from datetime import datetime, timezone
from pathlib import Path

INPUT_FILE = Path("data/raw/naver_all.json")
OUTPUT_FILE = Path("data/raw/naver_normalized.csv")

with INPUT_FILE.open("r", encoding="utf-8") as f:
    posts = json.load(f)

rows = []

for post in posts:
    text = " ".join(
        filter(None, [
            post.get("title", ""),
            post.get("text", "")
        ])
    ).strip()

    if not text:
        continue

    written_at = post.get("writtenAt")

    try:
        timestamp = datetime.fromisoformat(
            written_at.replace("Z", "+00:00")
        ).astimezone(timezone.utc).isoformat()
    except (ValueError, AttributeError):
        continue

    rows.append({
        "exchange": "KRX",
        "ticker": post.get("stockCode", ""),
        "asset_name": post.get("stockName", ""),
        "source": "Naver Finance",
        "text": text,
        "timestamp_utc": timestamp,
        "author": post.get("author", ""),
        "views": post.get("views", 0),
        "likes": post.get("likes", 0),
        "dislikes": post.get("dislikes", 0),
        "engagement": (
            (post.get("views") or 0)
            + (post.get("likes") or 0)
            + (post.get("dislikes") or 0)
        ),
        "followers": None,
        "url": post.get("url", "")
    })

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

if rows:
    with OUTPUT_FILE.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

print(f"Original records: {len(posts)}")
print(f"Valid records: {len(rows)}")
print(f"Saved to: {OUTPUT_FILE}")
print("\nRecords by stock:")

for ticker in sorted(set(row["ticker"] for row in rows)):
    count = sum(row["ticker"] == ticker for row in rows)
    print(f"{ticker}: {count}")
