import logging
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
                history = history.reset_index()
                date_col = "Date" if "Date" in history.columns else "Datetime"
                history["date"] = (
                    pd.to_datetime(history[date_col], utc=True)
                    .dt.tz_convert(None)
                    .dt.date.astype(str)
                )
                history["ticker"] = ticker
                history["asset_name"] = name
                history["exchange"] = exchange
                history = history.rename(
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
                history = history[keep].dropna(subset=["close"])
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
