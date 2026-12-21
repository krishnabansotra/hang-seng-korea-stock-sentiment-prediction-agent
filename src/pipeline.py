import json
import logging

import pandas as pd

from src.ingestion.apify_scraper import (
    SOCIAL_COLUMNS,
    collect_social,
    deduplicate_social,
    normalize_social_item,
)
from src.ingestion.exa_news import fetch_news
from src.ingestion.price_data import (
    ASSETS,
    PROJECT_ROOT,
    fetch_all,
    filter_completed_sessions,
)
from src.models.train import train_and_predict
from src.sentiment.scoring import classify_sentiment, normalize_social, score_news

DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
REPORTS = PROJECT_ROOT / "reports"


def _read_naver_posts() -> list[dict]:
    path = DATA_RAW / "naver_normalized.csv"
    if not path.exists():
        logging.warning("Existing normalized Naver data not found: %s", path)
        return []
    try:
        frame = pd.read_csv(path, dtype={"ticker": str}, encoding="utf-8-sig")
    except (OSError, pd.errors.ParserError, UnicodeError) as exc:
        logging.error("Unable to read normalized Naver data: %s", type(exc).__name__)
        return []

    posts = []
    for row in frame.to_dict(orient="records"):
        raw_ticker = str(row.get("ticker") or "").strip()
        if raw_ticker.endswith(".KS"):
            ticker = raw_ticker
        elif raw_ticker.isdigit():
            ticker = raw_ticker.zfill(6) + ".KS"
        else:
            logging.warning("Skipping Naver row with invalid stock code")
            continue
        if ticker not in ASSETS["KRX"]:
            continue
        posts.append(
            {
                **row,
                "ticker": ticker,
                "source": "Naver Finance",
                "_collection_label": "kr_naver",
            }
        )
    return posts


def _read_telegram_posts() -> list[dict]:
    path = DATA_RAW / "social" / "hk_telegram.json"
    if not path.exists():
        logging.warning("Telegram data not found: %s", path)
        return []

    try:
        with path.open("r", encoding="utf-8") as file:
            posts = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        logging.error("Unable to read Telegram data: %s", type(exc).__name__)
        return []

    if not isinstance(posts, list):
        logging.warning("Telegram data must contain a list of posts")
        return []

    valid_posts = []
    for post in posts:
        if not isinstance(post, dict):
            continue
        valid_posts.append({**post, "_collection_label": "hk_telegram"})
    return valid_posts


def _normalize_social_posts(items: list[dict]) -> pd.DataFrame:
    normalized = []
    for item in items:
        row = normalize_social_item(item)
        if row is not None:
            normalized.append(row)
    if not normalized:
        return pd.DataFrame(columns=SOCIAL_COLUMNS)
    return pd.DataFrame(normalized, columns=SOCIAL_COLUMNS)


def _sum_observed(values: pd.Series) -> float | int | None:
    numeric = pd.to_numeric(values, errors="coerce").dropna()
    if numeric.empty:
        return None
    value = numeric.sum()
    return int(value) if float(value).is_integer() else float(value)


def _sentiment_label(values: list[float]) -> str:
    return classify_sentiment(sum(values) / len(values)) if values else "No data"


def _build_sentiment_summary(
    social: pd.DataFrame, news: pd.DataFrame
) -> pd.DataFrame:
    columns = [
        "exchange",
        "ticker",
        "source",
        "data_type",
        "item_count",
        "mention_count",
        "article_count",
        "average_sentiment",
        "sentiment",
        "engagement",
        "views",
    ]
    rows = []
    if not social.empty:
        for (exchange, ticker, source), group in social.groupby(
            ["exchange", "ticker", "source"], dropna=False
        ):
            rows.append(
                {
                    "exchange": exchange,
                    "ticker": ticker,
                    "source": source,
                    "data_type": "Social",
                    "item_count": len(group),
                    "mention_count": len(group),
                    "article_count": 0,
                    "average_sentiment": group["sentiment_score"].mean(),
                    "sentiment": _sentiment_label(group["sentiment_score"].dropna().tolist()),
                    "engagement": _sum_observed(group["engagement"]),
                    "views": _sum_observed(group["views"]),
                }
            )
    if not news.empty:
        for (exchange, ticker, source), group in news.groupby(
            ["exchange", "ticker", "source"], dropna=False
        ):
            rows.append(
                {
                    "exchange": exchange,
                    "ticker": ticker,
                    "source": source,
                    "data_type": "News",
                    "item_count": len(group),
                    "mention_count": 0,
                    "article_count": len(group),
                    "average_sentiment": group["sentiment_score"].mean(),
                    "sentiment": _sentiment_label(group["sentiment_score"].dropna().tolist()),
                    "engagement": None,
                    "views": None,
                }
            )
    return pd.DataFrame(rows, columns=columns)


def _load_prices(downloaded: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for exchange, assets in ASSETS.items():
        for ticker in assets:
            fresh = (
                downloaded.loc[downloaded["ticker"].eq(ticker)].copy()
                if not downloaded.empty and "ticker" in downloaded
                else pd.DataFrame()
            )
            if fresh.empty:
                cached_path = DATA_RAW / "prices" / f"{ticker.replace('.', '_')}.csv"
                if cached_path.exists():
                    try:
                        fresh = pd.read_csv(cached_path)
                        logging.warning("Using cached price history for %s", ticker)
                    except (OSError, pd.errors.ParserError, UnicodeError) as exc:
                        logging.error(
                            "Unable to read cached prices for %s: %s",
                            ticker,
                            type(exc).__name__,
                        )
            if not fresh.empty:
                fresh = filter_completed_sessions(fresh, ticker)
            if not fresh.empty:
                fresh["ticker"] = ticker
                fresh["exchange"] = exchange
                fresh["asset_name"] = assets[ticker]
                frames.append(fresh)
    if not frames:
        return pd.DataFrame()
    prices = pd.concat(frames, ignore_index=True)
    prices["date"] = pd.to_datetime(prices["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    prices = prices.dropna(subset=["date", "close"])
    return prices.drop_duplicates(["ticker", "date"], keep="last").sort_values(
        ["ticker", "date"]
    )


def _build_reports(
    prices: pd.DataFrame,
    social: pd.DataFrame,
    news: pd.DataFrame,
    predictions: pd.DataFrame,
) -> None:
    summaries = []
    for ticker, group in prices.groupby("ticker"):
        group = group.sort_values("date")
        latest = group.iloc[-1]
        social_ticker = social.loc[social["ticker"].eq(ticker)] if not social.empty else pd.DataFrame()
        news_ticker = news.loc[news["ticker"].eq(ticker)] if not news.empty else pd.DataFrame()
        scores = []
        if not social_ticker.empty:
            scores.extend(social_ticker["sentiment_score"].dropna().tolist())
        if not news_ticker.empty:
            scores.extend(news_ticker["sentiment_score"].dropna().tolist())
        score = sum(scores) / len(scores) if scores else None
        summaries.append(
            {
                "exchange": latest.get("exchange"),
                "ticker": ticker,
                "asset_name": latest.get("asset_name"),
                "price_date": latest["date"],
                "current_close": float(latest["close"]),
                "predicted_next_close": None,
                "predicted_return_pct": None,
                "direction": "Unavailable",
                "sentiment_score": score,
                "sentiment_direction": classify_sentiment(score) if score is not None else "No data",
                "social_mentions": len(social_ticker),
                "social_engagement": _sum_observed(social_ticker["engagement"])
                if not social_ticker.empty
                else None,
                "news_articles": len(news_ticker),
                "last_social_timestamp_utc": (
                    social_ticker["timestamp_utc"].dropna().max()
                    if not social_ticker.empty
                    else None
                ),
                "last_news_published_date": (
                    news_ticker["published_date"].dropna().max()
                    if not news_ticker.empty
                    else None
                ),
            }
        )
    summary = pd.DataFrame(summaries)
    if not predictions.empty:
        model_columns = [
            column
            for column in (
                "ticker",
                "predicted_next_close",
                "predicted_return_pct",
                "direction",
                "trained_through",
            )
            if column in predictions.columns
        ]
        summary = summary.drop(
            columns=["predicted_next_close", "predicted_return_pct", "direction"]
        ).merge(predictions[model_columns], on="ticker", how="left")
        summary["direction"] = summary["direction"].fillna("Unavailable")
    summary.to_csv(REPORTS / "ticker_summary.csv", index=False)

    exchange_rows = []
    for exchange, group in summary.groupby("exchange", dropna=False):
        scores = pd.to_numeric(group["sentiment_score"], errors="coerce")
        exchange_rows.append(
            {
                "exchange": exchange,
                "stock_count": group["ticker"].nunique(),
                "social_mentions": int(group["social_mentions"].sum()),
                "news_articles": int(group["news_articles"].sum()),
                "average_sentiment": scores.mean() if scores.notna().any() else None,
                "sentiment": _sentiment_label(scores.dropna().tolist()),
                "latest_price_date": group["price_date"].max(),
            }
        )
    pd.DataFrame(
        exchange_rows,
        columns=[
            "exchange",
            "stock_count",
            "social_mentions",
            "news_articles",
            "average_sentiment",
            "sentiment",
            "latest_price_date",
        ],
    ).to_csv(REPORTS / "exchange_summary.csv", index=False)


def run_pipeline() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        force=True,
    )
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)

    logging.info("Downloading up to two years of prices for %s assets", sum(map(len, ASSETS.values())))
    downloaded = fetch_all(period="2y")
    prices = _load_prices(downloaded)
    tickers_with_prices = set(prices["ticker"]) if not prices.empty else set()
    missing_prices = sorted(set(t for group in ASSETS.values() for t in group) - tickers_with_prices)
    if missing_prices:
        logging.error("Price data unavailable for tickers: %s", ", ".join(missing_prices))
    if prices.empty:
        raise RuntimeError("No current or cached price data is available.")

    logging.info("Collecting configured social sources and loading existing Naver records")
    actor_items = collect_social()
    naver_items = _read_naver_posts()
    telegram_items = _read_telegram_posts()
    social_raw = _normalize_social_posts(actor_items + naver_items + telegram_items)
    social_raw = deduplicate_social(social_raw)

    social_raw.to_csv(DATA_PROCESSED / "social_normalized.csv", index=False)
    social_scored = normalize_social(social_raw.to_dict(orient="records"))
    social_scored.to_csv(DATA_PROCESSED / "social_scored.csv", index=False)
    logging.info(
        "Kept %s recent relevant social posts from %s unique sources",
        len(social_scored),
        social_scored["source"].nunique() if not social_scored.empty else 0,
    )

    logging.info("Collecting recent Exa news")
    news_raw = fetch_news()
    news_scored = score_news(news_raw)
    news_scored.to_csv(DATA_PROCESSED / "news_scored.csv", index=False)

    logging.info("Training price-only models with chronological holdout evaluation")
    predictions, metrics = train_and_predict(prices)
    logging.info(
        "Generated %s next-session predictions and %s evaluation rows",
        len(predictions),
        len(metrics),
    )

    sentiment_summary = _build_sentiment_summary(social_scored, news_scored)
    sentiment_summary.to_csv(REPORTS / "sentiment_summary.csv", index=False)
    _build_reports(prices, social_scored, news_scored, predictions)

    logging.info(
        "Pipeline complete. Prices available for %s/%s tickers; social=%s, news=%s. "
        "Outputs are under reports/ and data/processed/.",
        len(tickers_with_prices),
        sum(map(len, ASSETS.values())),
        len(social_scored),
        len(news_scored),
    )
