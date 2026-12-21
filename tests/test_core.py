import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from collect_telegram import parse_telegram_html
from normalize_naver import normalize_posts as normalize_naver_posts
import src.ingestion.apify_scraper as apify_scraper
from src.ingestion.apify_scraper import (
    _run_value,
    deduplicate_social,
    normalize_social_item,
)
from src.ingestion.price_data import normalize_price_history
from src.models import train
from src.sentiment.scoring import classify_sentiment, score_text


class SocialNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

    def test_normalizes_timestamp_and_does_not_invent_engagement(self):
        post = normalize_social_item(
            {
                "_collection_label": "hk_telegram",
                "ticker": "0700.HK",
                "text": "Tencent outlook remains mixed",
                "createdAt": "2026-12-20T08:30:00+08:00",
            },
            now=self.now,
        )
        self.assertIsNotNone(post)
        self.assertEqual(post["timestamp_utc"], "2026-12-20T00:30:00+00:00")
        self.assertEqual(post["exchange"], "HKEX")
        self.assertIsNone(post["engagement"])
        self.assertIsNone(post["followers"])

    def test_reads_apify_run_model_fields(self):
        run = SimpleNamespace(status="SUCCEEDED", default_dataset_id="dataset-123")
        self.assertEqual(_run_value(run, "status"), "SUCCEEDED")
        self.assertEqual(_run_value(run, "defaultDatasetId"), "dataset-123")
        self.assertEqual(
            _run_value({"defaultDatasetId": "dataset-456"}, "defaultDatasetId"),
            "dataset-456",
        )

    def test_empty_input_environment_placeholder_uses_dotenv_value(self):
        name = "APIFY_LIHKG_INPUT_JSON"
        dotenv_input = '{"mode":"search","keywords":["issuer"]}'
        with patch.object(apify_scraper, "DOTENV_SETTINGS", {name: dotenv_input}):
            with patch.dict(os.environ, {name: "{}"}):
                self.assertEqual(apify_scraper._setting(name), dotenv_input)

    def test_rejects_unrelated_invalid_and_stale_posts(self):
        base = {
            "_collection_label": "hk_telegram",
            "ticker": "0700.HK",
            "text": "General market discussion",
            "timestamp": "2026-12-20T08:30:00Z",
        }
        self.assertIsNone(normalize_social_item(base, now=self.now))
        invalid = {**base, "text": "Tencent shares", "timestamp": "not-a-date"}
        self.assertIsNone(normalize_social_item(invalid, now=self.now))
        stale = {
            **base,
            "text": "Tencent shares",
            "timestamp": "2026-12-01T08:30:00Z",
        }
        self.assertIsNone(normalize_social_item(stale, now=self.now))

    def test_trusts_stock_specific_naver_board_assignment(self):
        post = normalize_social_item(
            {
                "_collection_label": "kr_naver",
                "ticker": "005930.KS",
                "text": "Discussion of market conditions",
                "timestamp_utc": "2026-12-20T08:30:00Z",
            },
            now=self.now,
        )
        self.assertIsNotNone(post)
        self.assertEqual(post["ticker"], "005930.KS")

    def test_normalizes_lihkg_thread_fields(self):
        post = normalize_social_item(
            {
                "_collection_label": "hk_lihkg",
                "title": "騰訊業績討論",
                "own_text": "近期走勢如何？",
                "created_at": "2026-12-20T10:00:00+08:00",
                "thread_url": "https://lihkg.com/thread/123",
                "like_count": 4,
                "dislike_count": 1,
                "reply_count": 7,
            },
            now=self.now,
        )
        self.assertIsNotNone(post)
        self.assertEqual(post["ticker"], "0700.HK")
        self.assertEqual(post["source"], "LIHKG")
        self.assertEqual(post["engagement"], 12)
        self.assertEqual(post["url"], "https://lihkg.com/thread/123")

    def test_normalizes_explicit_ticker_from_multi_stock_telegram_post(self):
        post = normalize_social_item(
            {
                "_collection_label": "hk_telegram",
                "ticker": "0700.HK",
                "text": "00700.HK and 09988.HK market update",
                "timestamp_utc": "2026-12-20T08:30:00Z",
            },
            now=self.now,
        )
        self.assertIsNotNone(post)
        self.assertEqual(post["ticker"], "0700.HK")
        ambiguous = normalize_social_item(
            {
                "_collection_label": "hk_telegram",
                "text": "00700.HK and 09988.HK market update",
                "timestamp_utc": "2026-12-20T08:30:00Z",
            },
            now=self.now,
        )
        self.assertIsNone(ambiguous)

    def test_telegram_parser_keeps_message_url_and_observed_views(self):
        html = """
        <div class="tgme_widget_message_wrap js-widget_message_wrap">
          <div class="tgme_widget_message" data-post="StockIntelligence/42">
            <div class="tgme_widget_message_text js-message_text">
              00700.HK and 09988.HK market update
            </div>
            <span class="tgme_widget_message_views">123</span>
            <time datetime="2026-12-20T08:30:00+00:00"></time>
          </div>
        </div>
        """
        posts = parse_telegram_html(html, now=self.now)
        self.assertEqual(len(posts), 2)
        self.assertEqual(
            {post["url"] for post in posts},
            {"https://t.me/StockIntelligence/42"},
        )
        self.assertEqual({post["views"] for post in posts}, {123})
        self.assertTrue(all(post["engagement"] is None for post in posts))
        self.assertTrue(all(post["followers"] is None for post in posts))

    def test_normalizes_dcinside_korean_fields(self):
        post = normalize_social_item(
            {
                "_collection_label": "kr_dcinside",
                "title": "삼성전자 실적 전망",
                "text": "삼성전자 주가 흐름이 궁금합니다",
                "date": "2026-12-20T10:00:00+09:00",
                "postUrl": "https://gall.dcinside.com/board/view/?id=stock&no=1",
                "views": 120,
                "upvotes": 5,
                "downvotes": 1,
                "commentCount": 8,
            },
            now=self.now,
        )
        self.assertIsNotNone(post)
        self.assertEqual(post["ticker"], "005930.KS")
        self.assertEqual(post["exchange"], "KRX")
        self.assertEqual(post["source"], "DCInside")
        self.assertEqual(post["views"], 120)
        self.assertEqual(post["engagement"], 14)

    def test_deduplicates_by_url_or_text_without_url(self):
        frame = pd.DataFrame(
            [
                {"ticker": "0700.HK", "source": "Telegram", "url": "https://x/p/1", "text": "post"},
                {"ticker": "0700.HK", "source": "Telegram", "url": "https://x/p/1", "text": "post"},
                {"ticker": "0700.HK", "source": "Telegram", "url": None, "text": "same text"},
                {"ticker": "0700.HK", "source": "Telegram", "url": None, "text": "same   text"},
            ]
        )
        self.assertEqual(len(deduplicate_social(frame)), 2)

    def test_shared_channel_url_does_not_collapse_distinct_messages(self):
        frame = pd.DataFrame(
            [
                {"ticker": "0700.HK", "source": "Telegram", "url": "https://t.me/channel", "text": "first"},
                {"ticker": "0700.HK", "source": "Telegram", "url": "https://t.me/channel", "text": "second"},
                {"ticker": "0700.HK", "source": "Telegram", "url": "https://t.me/channel", "text": "first"},
            ]
        )
        self.assertEqual(len(deduplicate_social(frame)), 2)


class SentimentTests(unittest.TestCase):
    def test_scores_english_and_korean_with_bounded_direction(self):
        english = score_text("Strong growth and an excellent outlook!")
        korean = score_text("실적 개선과 상승 기대")
        chinese = score_text("業績增長，股價上升")
        negative = score_text("급락과 악재")
        chinese_negative = score_text("股價大跌，利淡消息")
        self.assertGreater(english, 0)
        self.assertGreater(korean, 0)
        self.assertGreater(chinese, 0)
        self.assertLess(negative, 0)
        self.assertLess(chinese_negative, 0)
        self.assertTrue(
            all(
                -1.0 <= value <= 1.0
                for value in (english, korean, chinese, negative, chinese_negative)
            )
        )
        self.assertEqual(classify_sentiment(0.0), "Neutral")
        self.assertIsNone(score_text("   "))

    def test_naver_normalization_does_not_invent_missing_metrics(self):
        rows = normalize_naver_posts(
            [
                {
                    "title": "Samsung discussion",
                    "text": "Company update",
                    "writtenAt": "2026-12-20T08:30:00+09:00",
                    "stockCode": "005930",
                    "stockName": "Samsung Electronics",
                }
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["views"])
        self.assertIsNone(rows[0]["likes"])
        self.assertIsNone(rows[0]["dislikes"])
        self.assertIsNone(rows[0]["engagement"])
        self.assertIsNone(rows[0]["followers"])

    def test_naver_engagement_excludes_views(self):
        rows = normalize_naver_posts(
            [
                {
                    "text": "Samsung discussion",
                    "writtenAt": "2026-12-20T08:30:00+09:00",
                    "stockCode": "005930",
                    "views": 500,
                    "likes": 3,
                    "dislikes": 1,
                }
            ]
        )
        self.assertEqual(rows[0]["views"], 500)
        self.assertEqual(rows[0]["engagement"], 4)


class PredictionTests(unittest.TestCase):
    def test_price_dates_keep_exchange_local_day_and_drop_incomplete_today(self):
        now = datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc)
        for ticker, asset, zone in (
            ("0700.HK", "Tencent", "Asia/Hong_Kong"),
            ("005930.KS", "Samsung Electronics", "Asia/Seoul"),
        ):
            with self.subTest(ticker=ticker):
                dates = pd.DatetimeIndex(
                    ["2026-12-18", "2026-12-21"],
                    tz=zone,
                    name="Date",
                )
                history = pd.DataFrame(
                    {
                        "Open": [10.0, 11.0],
                        "High": [10.5, 11.5],
                        "Low": [9.5, 10.5],
                        "Close": [10.2, 11.2],
                        "Volume": [100, 120],
                    },
                    index=dates,
                )
                normalized = normalize_price_history(
                    history,
                    ticker,
                    asset,
                    now=now,
                )
                self.assertEqual(normalized["date"].tolist(), ["2026-12-18"])

    def test_price_only_prediction_and_holdout_metrics(self):
        rng = np.random.default_rng(42)
        returns = rng.normal(0.0005, 0.01, 150)
        close = 100.0 * np.cumprod(1.0 + returns)
        prices = pd.DataFrame(
            {
                "date": pd.date_range("2025-01-01", periods=len(close), freq="B").astype(str),
                "ticker": "0700.HK",
                "close": close,
                "volume": rng.integers(1000, 10000, len(close)),
            }
        )
        with tempfile.TemporaryDirectory() as output:
            with patch.object(train, "REPORT_DIR", Path(output)):
                predictions, metrics = train.train_and_predict(prices)
            self.assertTrue((Path(output) / "model_metrics.csv").is_file())
            self.assertFalse((Path(output) / "validation_metrics.csv").exists())
        self.assertEqual(len(predictions), 1)
        self.assertEqual(predictions.iloc[0]["ticker"], "0700.HK")
        self.assertGreater(metrics.iloc[0]["test_rows"], 0)
        self.assertTrue(np.isfinite(metrics.iloc[0]["mae"]))
        self.assertTrue(np.isfinite(metrics.iloc[0]["baseline_mae"]))
        self.assertIn(predictions.iloc[0]["direction"], {"Bullish", "Bearish", "Neutral"})

    def test_empty_prices_write_only_canonical_metrics_report(self):
        with tempfile.TemporaryDirectory() as output:
            with patch.object(train, "REPORT_DIR", Path(output)):
                train.train_and_predict(pd.DataFrame())
            self.assertTrue((Path(output) / "model_metrics.csv").is_file())
            self.assertFalse((Path(output) / "validation_metrics.csv").exists())

    def test_next_return_target_uses_next_close(self):
        prices = pd.DataFrame(
            {
                "date": ["2026-01-01", "2026-01-02"],
                "close": [100.0, 105.0],
                "volume": [10, 12],
            }
        )
        features = train.build_features(prices)
        self.assertAlmostEqual(features.iloc[0]["target_return_next"], 0.05)
        self.assertTrue(pd.isna(features.iloc[-1]["target_return_next"]))


if __name__ == "__main__":
    unittest.main()
