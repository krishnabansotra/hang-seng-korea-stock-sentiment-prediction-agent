import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
URL = "https://t.me/s/StockIntelligence"
CHANNEL = "StockIntelligence"
STOCKS = {
    "00700": ("0700.HK", "Tencent"),
    "09988": ("9988.HK", "Alibaba"),
    "01810": ("1810.HK", "Xiaomi"),
    "03690": ("3690.HK", "Meituan"),
    "01211": ("1211.HK", "BYD"),
}
MESSAGE_BLOCK = re.compile(
    r'<div class="tgme_widget_message_wrap\b.*?</div>\s*</div>',
    re.S,
)


def _parse_count(value: str | None) -> int | None:
    if value is None:
        return None
    digits = value.replace(",", "").strip()
    return int(digits) if digits.isdigit() else None


def parse_telegram_html(
    html: str,
    *,
    now: datetime | None = None,
) -> list[dict]:
    current_time = now or datetime.now(timezone.utc)
    cutoff = current_time - timedelta(days=10)
    records = []

    for block in MESSAGE_BLOCK.findall(html):
        date_match = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        text_match = re.search(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            block,
            re.S,
        )
        post_match = re.search(r'data-post="([^"]+)"', block)
        if not date_match or not text_match:
            continue

        try:
            timestamp = datetime.fromisoformat(
                date_match.group(1).replace("Z", "+00:00")
            )
        except ValueError:
            continue
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        timestamp = timestamp.astimezone(timezone.utc)
        if timestamp < cutoff or timestamp > current_time + timedelta(days=1):
            continue

        message = unescape(re.sub(r"<[^>]+>", " ", text_match.group(1)))
        message = re.sub(r"\s+", " ", message).strip()
        if not message:
            continue

        post_ref = unescape(post_match.group(1)) if post_match else None
        post_url = f"https://t.me/{post_ref}" if post_ref else URL
        views_match = re.search(
            r'<span class="tgme_widget_message_views">([^<]+)</span>',
            block,
        )
        views = _parse_count(views_match.group(1)) if views_match else None

        for code, (ticker, name) in STOCKS.items():
            if not re.search(rf"(?<!\d){re.escape(code)}\.HK(?!\w)", message):
                continue
            records.append(
                {
                    "exchange": "HKEX",
                    "ticker": ticker,
                    "asset_name": name,
                    "source": "Telegram",
                    "text": message,
                    "timestamp_utc": timestamp.isoformat(),
                    "author": CHANNEL,
                    "views": views,
                    "likes": None,
                    "dislikes": None,
                    "reposts": None,
                    "comments": None,
                    "engagement": None,
                    "followers": None,
                    "url": post_url,
                }
            )

    return records


def collect_telegram_posts() -> list[dict]:
    response = requests.get(
        URL,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30,
    )
    response.raise_for_status()
    return parse_telegram_html(response.text)


def main() -> None:
    records = collect_telegram_posts()
    output = ROOT / "data" / "raw" / "social" / "hk_telegram.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("Recent Telegram ticker mentions:", len(records))
    print("By stock:", dict(Counter(record["asset_name"] for record in records)))
    print("Saved to:", output)


if __name__ == "__main__":
    main()
