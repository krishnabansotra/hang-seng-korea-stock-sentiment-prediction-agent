import logging
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

import pandas as pd
from dotenv import load_dotenv
from exa_py import Exa

from src.ingestion.price_data import ASSETS, ASSET_ALIASES, PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")

OUT = PROJECT_ROOT / "data" / "raw" / "news" / "news.csv"
NEWS_COLUMNS = [
    "exchange",
    "ticker",
    "company",
    "title",
    "url",
    "published_date",
    "highlights",
    "source",
]


def _article_is_relevant(ticker: str, text: str) -> bool:
    lowered = text.lower()
    code = ticker.split(".")[0]
    if re.search(rf"(?<!\d){re.escape(code)}(?!\d)", lowered):
        return True
    aliases = ASSET_ALIASES.get(
        ticker,
        (next(name for group in ASSETS.values() for symbol, name in group.items() if symbol == ticker),),
    )
    return any(alias.lower() in lowered for alias in aliases)


def _canonical_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return url.strip().lower().rstrip("/")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", ""))


def fetch_news(*, now: datetime | None = None) -> pd.DataFrame:
    key = os.getenv("EXA_API_KEY")
    if not key:
        logging.warning("Exa news collection skipped: EXA_API_KEY is missing")
        return pd.DataFrame(columns=NEWS_COLUMNS)

    current_time = now or datetime.now(timezone.utc)
    cutoff = current_time - timedelta(days=10)
    client = Exa(api_key=key)
    rows = []
    for exchange, assets in ASSETS.items():
        for ticker, company in assets.items():
            query = f"Recent company and stock news for {company} ({ticker})"
            try:
                response = client.search(
                    query,
                    type="auto",
                    num_results=5,
                    start_published_date=cutoff.isoformat().replace("+00:00", "Z"),
                    end_published_date=current_time.isoformat().replace("+00:00", "Z"),
                    contents={"highlights": True},
                )
            except Exception as exc:
                logging.error("Exa search failed for %s: %s", ticker, type(exc).__name__)
                continue

            ticker_count = 0
            for article in response.results or []:
                title = str(getattr(article, "title", "") or "").strip()
                url = str(getattr(article, "url", "") or "").strip()
                published = pd.to_datetime(
                    getattr(article, "published_date", None), utc=True, errors="coerce"
                )
                highlights = getattr(article, "highlights", None) or []
                highlights_text = " ".join(str(part) for part in highlights).strip()
                if pd.isna(published):
                    continue
                if published.to_pydatetime() < cutoff or published.to_pydatetime() > current_time:
                    continue
                if not title or not _article_is_relevant(
                    ticker, f"{title} {highlights_text} {url}"
                ):
                    continue
                host = urlsplit(url).netloc.lower() if url else ""
                rows.append(
                    {
                        "exchange": exchange,
                        "ticker": ticker,
                        "company": company,
                        "title": title,
                        "url": url,
                        "published_date": published.isoformat(),
                        "highlights": highlights_text,
                        "source": host.removeprefix("www.") or "Exa",
                    }
                )
                ticker_count += 1
            logging.info("Exa returned %s relevant recent articles for %s", ticker_count, ticker)

    result = pd.DataFrame(rows, columns=NEWS_COLUMNS)
    if result.empty:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        result.to_csv(OUT, index=False)
        return result

    result["url_key"] = result["url"].map(_canonical_url)
    result["title_key"] = result["title"].str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    result = result.drop_duplicates(
        subset=["ticker", "url_key"],
        keep="first",
    )
    missing_url = result["url_key"].eq("")
    result = pd.concat(
        [
            result.loc[~missing_url],
            result.loc[missing_url].drop_duplicates(
                subset=["ticker", "title_key"], keep="first"
            ),
        ],
        ignore_index=True,
    )
    result = result.drop(columns=["url_key", "title_key"])[NEWS_COLUMNS]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(OUT, index=False)
    logging.info("Saved %s recent relevant news articles", len(result))
    return result
