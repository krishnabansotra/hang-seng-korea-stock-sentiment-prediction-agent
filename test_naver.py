import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent


def run_naver_collection() -> int:
    load_dotenv(ROOT / ".env")
    token = os.getenv("APIFY_API_TOKEN")
    if not token:
        raise RuntimeError("APIFY_API_TOKEN is missing from .env")

    date_from = (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
    request = urllib.request.Request(
        "https://api.apify.com/v2/acts/"
        "hgservices~naver-stock-discussion-scraper/"
        "run-sync-get-dataset-items?format=json",
        data=json.dumps(
            {
                "stocks": ["005930", "000660", "005380", "373220", "035420"],
                "dateFrom": date_from,
                "maxResults": 100,
            }
        ).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            records = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Naver actor returned HTTP {exc.code}") from exc
    except (TimeoutError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Naver actor request failed: {type(exc).__name__}") from exc

    posts = [record for record in records if record.get("type") == "post"]
    output = ROOT / "data" / "raw" / "social" / "naver_refresh.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(posts, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logging.info("Naver actor returned %s posts; raw output saved to %s", len(posts), output)
    return len(posts)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    run_naver_collection()
