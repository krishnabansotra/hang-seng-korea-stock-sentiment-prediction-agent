import json
import logging
import os
import re
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
from apify_client import ApifyClient
from dotenv import dotenv_values, load_dotenv

from src.ingestion.price_data import ASSETS, ASSET_ALIASES, PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")
DOTENV_SETTINGS = dotenv_values(PROJECT_ROOT / ".env")

RAW_DIR = PROJECT_ROOT / "data" / "raw" / "social"
SOCIAL_COLUMNS = [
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

SOURCE_CONFIGS = (
    ("APIFY_LIHKG_ACTOR_ID", "APIFY_LIHKG_INPUT_JSON", "hk_lihkg"),
    ("APIFY_TELEGRAM_ACTOR_ID", "APIFY_TELEGRAM_HK_INPUT_JSON", "hk_telegram"),
    ("APIFY_NAVER_ACTOR_ID", "APIFY_NAVER_INPUT_JSON", "kr_naver"),
    ("APIFY_TELEGRAM_ACTOR_ID", "APIFY_TELEGRAM_KR_INPUT_JSON", "kr_telegram"),
    ("APIFY_DCINSIDE_ACTOR_ID", "APIFY_DCINSIDE_INPUT_JSON", "kr_dcinside"),
)

PRIVATE_AUTHOR_FIELDS = {
    "authorip",
    "authorid",
    "authorprofileid",
    "profileid",
    "userid",
}

SOURCE_NAMES = {
    "hk_lihkg": "LIHKG",
    "hk_telegram": "Telegram",
    "kr_naver": "Naver Finance",
    "kr_telegram": "Telegram",
    "kr_dcinside": "DCInside",
}


def _read_actor_input(env_name: str) -> dict[str, Any]:
    raw = (_setting(env_name) or "").strip()
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{env_name} must contain valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{env_name} must contain a JSON object")
    date_from = (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
    date_to = datetime.now(timezone.utc).date().isoformat()
    return {
        key: value.replace("{date_from}", date_from).replace("{date_to}", date_to)
        if isinstance(value, str)
        else value
        for key, value in payload.items()
    }


def run_configured_actor(actor_env: str, input_env: str, label: str) -> list[dict]:
    token = _setting("APIFY_API_TOKEN")
    legacy_env = actor_env.replace("LIHKG", "LIhKG")
    legacy_input_env = input_env.replace("LIHKG", "LIhKG")
    actor_id = _setting(actor_env) or _setting(legacy_env)
    if not _setting(input_env) and _setting(legacy_input_env):
        input_env = legacy_input_env
    actor_input = _read_actor_input(input_env)
    if not token:
        logging.warning("Social collection skipped for %s: APIFY_API_TOKEN is missing", label)
        return []
    if not actor_id:
        logging.warning("Social collection skipped for %s: %s is missing", label, actor_env)
        return []
    if not actor_input:
        logging.warning("Social collection skipped for %s: %s is empty", label, input_env)
        return []

    try:
        client = ApifyClient(token)
        logging.info("Starting configured Apify actor for %s", label)
        run = client.actor(actor_id).call(run_input=actor_input)
        if not run:
            logging.warning("Apify actor returned no run for %s", label)
            return []
        status = _run_value(run, "status")
        if status not in (None, "SUCCEEDED"):
            logging.error("Apify run for %s ended with status %s", label, status)
            return []
        dataset_id = _run_value(run, "defaultDatasetId")
        if not dataset_id:
            logging.warning("Apify run for %s returned no dataset", label)
            return []
        items = list(client.dataset(dataset_id).iterate_items())
    except Exception as exc:
        logging.error("Apify collection failed for %s: %s", label, type(exc).__name__)
        return []

    safe_items = [
        {
            key: value
            for key, value in item.items()
            if key.lower() not in PRIVATE_AUTHOR_FIELDS
        }
        for item in items
        if isinstance(item, dict)
    ]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / f"{label}.json").write_text(
        json.dumps(safe_items, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    logging.info("Collected %s raw records from %s", len(safe_items), label)
    return [{**item, "_collection_label": label} for item in safe_items]


def _run_value(run: Any, api_name: str) -> Any:
    if isinstance(run, Mapping):
        return run.get(api_name)
    attribute = re.sub(r"(?<!^)(?=[A-Z])", "_", api_name).lower()
    return getattr(run, attribute, None)


def _setting(name: str) -> str | None:
    value = os.getenv(name)
    if name.endswith("_INPUT_JSON") and value and value.strip() == "{}":
        value = None
    return value or DOTENV_SETTINGS.get(name)


def collect_social() -> list[dict]:
    records = []
    for actor_env, input_env, label in SOURCE_CONFIGS:
        records.extend(run_configured_actor(actor_env, input_env, label))
    return records


def _first(item: dict, *keys: str) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def normalize_timestamp(value: Any) -> str | None:
    if value in (None, ""):
        return None
    timestamp = pd.to_datetime(value, utc=True, errors="coerce")
    if pd.isna(timestamp):
        return None
    return timestamp.isoformat()


def _number(value: Any) -> float | int | None:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if not pd.notna(number) or number < 0:
        return None
    return int(number) if number.is_integer() else number


def _text_mentions_ticker(text: str, ticker: str, asset_name: str) -> bool:
    lowered = text.lower()
    code = ticker.split(".")[0]
    codes = [code]
    if ticker.endswith(".HK") and len(code) == 4:
        codes.append(f"0{code}")
    if any(
        re.search(rf"(?<!\d){re.escape(candidate)}(?!\d)", lowered)
        for candidate in codes
    ):
        return True
    aliases = ASSET_ALIASES.get(ticker, (asset_name.lower(),))
    return any(alias.lower() in lowered for alias in aliases)


def ticker_from_text(text: str, assets: dict = ASSETS) -> str | None:
    matches = set()
    for exchange_assets in assets.values():
        for ticker, name in exchange_assets.items():
            if _text_mentions_ticker(text, ticker, name):
                matches.add(ticker)
    return next(iter(matches)) if len(matches) == 1 else None


def normalize_social_item(
    item: dict,
    assets: dict = ASSETS,
    *,
    now: datetime | None = None,
) -> dict | None:
    if not isinstance(item, dict):
        return None
    body = _first(item, "own_text", "text", "post_text", "content", "message", "body")
    title = _first(item, "title", "postTitle", "post_title")
    text_parts = []
    for value in (title, body):
        cleaned = re.sub(r"\s+", " ", str(value or "")).strip()
        if cleaned and cleaned not in text_parts:
            text_parts.append(cleaned)
    text = " ".join(text_parts)
    if not text:
        return None

    label = str(item.get("_collection_label") or "")
    source = SOURCE_NAMES.get(label) or str(_first(item, "source", "platform") or "Unknown")
    explicit_ticker = _first(item, "ticker", "symbol", "stock_code", "stockCode")
    inferred_ticker = ticker_from_text(text, assets)
    ticker = str(explicit_ticker).strip().upper() if explicit_ticker is not None else ""
    if ticker.isdigit():
        ticker = ticker.zfill(6) + ".KS"
    if ticker and ticker not in {symbol for group in assets.values() for symbol in group}:
        ticker = ""
    if ticker:
        asset_name = next(
            (group[ticker] for group in assets.values() if ticker in group),
            "",
        )
        if label != "kr_naver" and not _text_mentions_ticker(text, ticker, asset_name):
            return None
    else:
        ticker = inferred_ticker
    if not ticker:
        return None

    timestamp = normalize_timestamp(
        _first(
            item,
            "timestamp_utc",
            "timestamp",
            "createdAt",
            "created_at",
            "writtenAt",
            "date",
            "publishedAt",
            "time",
        )
    )
    if not timestamp:
        return None
    current_time = now or datetime.now(timezone.utc)
    published = pd.Timestamp(timestamp).to_pydatetime()
    if published < current_time - timedelta(days=10) or published > current_time + timedelta(days=1):
        return None

    exchange = next(
        (name for name, group in assets.items() if ticker in group),
        None,
    )
    if exchange is None:
        return None
    asset_name = next(group[ticker] for group in assets.values() if ticker in group)
    likes = _first_number(item, "likes", "likeCount", "like_count", "upvotes", "recommends")
    dislikes = _first_number(item, "dislikes", "dislikeCount", "dislike_count", "downvotes")
    reposts = _first_number(item, "reposts", "shares", "shareCount", "retweets")
    comments = _first_number(
        item,
        "commentCount",
        "commentsCount",
        "comment_count",
        "replyCount",
        "reply_count",
        "replies",
    )
    interactions = [value for value in (likes, dislikes, reposts, comments) if value is not None]
    return {
        "exchange": exchange,
        "ticker": ticker,
        "asset_name": asset_name,
        "source": source,
        "text": text,
        "timestamp_utc": timestamp,
        "author": _first(item, "author", "username", "userName", "user", "authorName"),
        "views": _first_number(item, "views", "viewCount", "view_count"),
        "likes": likes,
        "dislikes": dislikes,
        "reposts": reposts,
        "comments": comments,
        "engagement": sum(interactions) if interactions else None,
        "followers": _first_number(
            item, "followers", "followersCount", "authorFollowers", "followerCount"
        ),
        "url": _first(item, "url", "link", "postUrl", "permalink", "thread_url", "threadUrl"),
    }


def _first_number(item: dict, *keys: str) -> float | int | None:
    for key in keys:
        number = _number(item.get(key))
        if number is not None:
            return number
    return None


def deduplicate_social(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame.reindex(columns=SOCIAL_COLUMNS)
    result = frame.copy()
    result["url_key"] = result["url"].fillna("").astype(str).str.strip().str.lower()
    result["text_key"] = (
        result["text"].fillna("").astype(str).str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    )
    text_counts_per_url = result.groupby(
        ["ticker", "source", "url_key"], dropna=False
    )["text_key"].transform("nunique")
    specific_urls = result["url_key"].ne("") & text_counts_per_url.eq(1)
    identifiable = result.loc[specific_urls].drop_duplicates(
        subset=["ticker", "source", "url_key"], keep="first"
    )
    shared_or_missing_urls = result.loc[~specific_urls].drop_duplicates(
        subset=["ticker", "source", "text_key"], keep="first"
    )
    result = pd.concat(
        [identifiable, shared_or_missing_urls], ignore_index=True
    ).drop_duplicates(subset=["ticker", "source", "text_key"], keep="first")
    return result.drop(columns=["url_key", "text_key"]).reindex(columns=SOCIAL_COLUMNS)
