import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUT = PROJECT_ROOT / "data" / "raw" / "prices"

ASSETS = {
    "HKEX": {
        "0700.HK": "Tencent",
        "9988.HK": "Alibaba",
        "1810.HK": "Xiaomi",
        "3690.HK": "Meituan",
        "1211.HK": "BYD",
    },
    "KRX": {
        "005930.KS": "Samsung Electronics",
        "000660.KS": "SK Hynix",
        "005380.KS": "Hyundai Motor",
        "373220.KS": "LG Energy Solution",
        "035420.KS": "NAVER",
    },
}

ASSET_ALIASES = {
    "0700.HK": ("tencent", "腾讯", "騰訊"),
    "9988.HK": ("alibaba", "阿里巴巴", "阿里"),
    "1810.HK": ("xiaomi", "小米"),
    "3690.HK": ("meituan", "美团", "美團"),
    "1211.HK": ("byd", "比亚迪", "比亞迪"),
    "005930.KS": ("samsung electronics", "samsung", "삼성전자"),
    "000660.KS": ("sk hynix", "hynix", "sk하이닉스", "하이닉스"),
    "005380.KS": ("hyundai motor", "hyundai", "현대차", "현대자동차"),
    "373220.KS": (
        "lg energy solution",
        "lg에너지솔루션",
        "lg엔솔",
        "엘지에너지솔루션",
        "엘지엔솔",
    ),
    "035420.KS": ("naver", "네이버"),
}


def market_local_today(ticker: str, now: datetime | None = None) -> date:
    offset_hours = 8 if ticker.endswith(".HK") else 9 if ticker.endswith(".KS") else None
    if offset_hours is None:
        raise ValueError(f"Unsupported exchange ticker: {ticker}")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    return (current_time.astimezone(timezone.utc) + timedelta(hours=offset_hours)).date()


def filter_completed_sessions(
    prices: pd.DataFrame,
    ticker: str,
    now: datetime | None = None,
) -> pd.DataFrame:
    if prices.empty or "date" not in prices:
        return prices.copy()
    session_dates = pd.to_datetime(prices["date"], errors="coerce")
    cutoff = market_local_today(ticker, now)
    return prices.loc[session_dates.dt.date < cutoff].copy()


def normalize_price_history(
    history: pd.DataFrame,
    ticker: str,
    asset_name: str,
    now: datetime | None = None,
) -> pd.DataFrame:
    if history.empty:
        return pd.DataFrame()
    frame = history.reset_index()
    date_col = "Date" if "Date" in frame.columns else "Datetime"
    local_dates = pd.to_datetime(frame[date_col], errors="coerce").dt.date
    frame["date"] = local_dates.astype("string")
    frame = filter_completed_sessions(frame, ticker, now)
    frame["ticker"] = ticker
    frame["asset_name"] = asset_name
    frame["exchange"] = "HKEX" if ticker.endswith(".HK") else "KRX"
    frame = frame.rename(
        columns={
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Volume": "volume",
        }
    )
    keep = [
        "date",
        "ticker",
        "asset_name",
        "exchange",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    return frame[keep].dropna(subset=["date", "close"])


def fetch_all(period: str = "2y") -> pd.DataFrame:
    OUT.mkdir(parents=True, exist_ok=True)
    frames = []
    for exchange, assets in ASSETS.items():
        for ticker, name in assets.items():
            logging.info("Downloading prices for %s (%s)", ticker, name)
            try:
                history = yf.Ticker(ticker).history(
                    period=period, interval="1d", auto_adjust=True
                )
                if history.empty:
                    logging.warning("No price rows returned for %s", ticker)
                    continue
                history = normalize_price_history(history, ticker, name)
                if history.empty:
                    logging.warning("No completed price sessions returned for %s", ticker)
                    continue
                history["exchange"] = exchange
                history.to_csv(
                    OUT / f"{ticker.replace('.', '_')}.csv", index=False
                )
                frames.append(history)
                logging.info("Saved %s price rows for %s", len(history), ticker)
            except Exception as exc:
                logging.error("Price download failed for %s: %s", ticker, type(exc).__name__)

    if not frames:
        return pd.DataFrame()
    combined = pd.concat(frames, ignore_index=True)
    combined.to_csv(OUT / "all_prices.csv", index=False)
    return combined
