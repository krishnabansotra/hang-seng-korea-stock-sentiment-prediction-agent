import re

import pandas as pd
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

analyzer = SentimentIntensityAnalyzer()

KOREAN_POSITIVE = (
    "상승",
    "급등",
    "호재",
    "매수",
    "긍정",
    "성장",
    "수익",
    "강세",
    "좋다",
    "좋아요",
    "추천",
    "반등",
    "돌파",
    "실적 개선",
    "흑자",
    "배당",
    "저평가",
)

KOREAN_NEGATIVE = (
    "하락",
    "급락",
    "악재",
    "매도",
    "부정",
    "손실",
    "약세",
    "나쁘다",
    "위험",
    "폭락",
    "실적 악화",
    "적자",
    "고평가",
    "하락세",
    "불안",
    "손해",
)

CHINESE_POSITIVE = (
    "上升",
    "升幅",
    "大升",
    "急升",
    "上漲",
    "上扬",
    "利好",
    "買入",
    "买入",
    "看好",
    "盈利",
    "增長",
    "增长",
    "回升",
    "反彈",
    "反弹",
    "突破",
    "派息",
    "好消息",
)

CHINESE_NEGATIVE = (
    "下跌",
    "暴跌",
    "急跌",
    "大跌",
    "下滑",
    "利淡",
    "沽出",
    "看淡",
    "虧損",
    "亏损",
    "跌穿",
    "爆煲",
    "唔掂",
    "蝕",
    "损失",
    "走勢弱",
)


def classify_sentiment(score: float, threshold: float = 0.15) -> str:
    if score > threshold:
        return "Bullish"
    if score < -threshold:
        return "Bearish"
    return "Neutral"


def score_text(text: object) -> float | None:
    if not isinstance(text, str) or not text.strip():
        return None

    if re.search(r"[\uac00-\ud7a3]", text):
        lowered = text.lower()
        positive = sum(lowered.count(word) for word in KOREAN_POSITIVE)
        negative = sum(lowered.count(word) for word in KOREAN_NEGATIVE)
        total = positive + negative
        if not total:
            return 0.0
        return float(max(-1.0, min(1.0, (positive - negative) / total)))

    if re.search(r"[\u3400-\u9fff]", text):
        lowered = text.lower()
        positive = sum(lowered.count(word) for word in CHINESE_POSITIVE)
        negative = sum(lowered.count(word) for word in CHINESE_NEGATIVE)
        total = positive + negative
        if not total:
            return 0.0
        return float(max(-1.0, min(1.0, (positive - negative) / total)))

    return float(analyzer.polarity_scores(text)["compound"])


def normalize_social(items: list[dict], assets: dict | None = None) -> pd.DataFrame:
    del assets  # Ticker mapping and relevance checks happen during ingestion.
    frame = pd.DataFrame(items)
    if frame.empty:
        frame["sentiment_score"] = pd.Series(dtype=float)
        frame["sentiment"] = pd.Series(dtype=str)
        return frame

    frame["text"] = frame["text"].fillna("").astype(str).str.strip()
    frame = frame.loc[frame["text"].ne("")].copy()
    frame["sentiment_score"] = frame["text"].map(score_text)
    frame = frame.dropna(subset=["sentiment_score"])
    frame["sentiment"] = frame["sentiment_score"].map(classify_sentiment)
    return frame.reset_index(drop=True)


def score_news(news: pd.DataFrame) -> pd.DataFrame:
    if news.empty:
        result = news.copy()
        result["sentiment_score"] = pd.Series(dtype=float)
        result["sentiment"] = pd.Series(dtype=str)
        return result

    result = news.copy()
    title = result.get("title", pd.Series("", index=result.index)).fillna("").astype(str)
    highlights = result.get("highlights", pd.Series("", index=result.index)).fillna("").astype(str)
    result["sentiment_score"] = (title + ". " + highlights).map(score_text)
    result = result.dropna(subset=["sentiment_score"])
    result["sentiment"] = result["sentiment_score"].map(classify_sentiment)
    return result.reset_index(drop=True)
