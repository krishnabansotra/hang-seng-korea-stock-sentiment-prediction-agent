import logging

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline

from src.ingestion.price_data import PROJECT_ROOT

PRICE_DIR = PROJECT_ROOT / "data" / "raw" / "prices"
REPORT_DIR = PROJECT_ROOT / "reports"
FEATURES = [
    "return_1d",
    "return_5d",
    "ma_5",
    "ma_20",
    "volatility_10",
    "volume_change",
]
METRIC_COLUMNS = [
    "ticker",
    "test_rows",
    "mae",
    "rmse",
    "directional_accuracy",
    "baseline_mae",
    "baseline_rmse",
    "baseline_directional_accuracy",
    "mae_return",
    "rmse_return",
    "model",
    "validation",
]


def build_features(prices: pd.DataFrame) -> pd.DataFrame:
    frame = prices.sort_values("date").drop_duplicates("date", keep="last").copy()
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce")
    frame["return_1d"] = frame["close"].pct_change()
    frame["return_5d"] = frame["close"].pct_change(5)
    frame["ma_5"] = frame["close"].rolling(5, min_periods=5).mean()
    frame["ma_20"] = frame["close"].rolling(20, min_periods=20).mean()
    frame["volatility_10"] = frame["return_1d"].rolling(10, min_periods=10).std()
    frame["volume_change"] = frame["volume"].pct_change()
    frame["target_return_next"] = frame["close"].shift(-1) / frame["close"] - 1
    return frame.replace([np.inf, -np.inf], np.nan)


def _new_model() -> Pipeline:
    return Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            (
                "rf",
                RandomForestRegressor(
                    n_estimators=250,
                    max_depth=5,
                    min_samples_leaf=4,
                    random_state=42,
                    n_jobs=-1,
                ),
            ),
        ]
    )


def _directional_accuracy(actual: np.ndarray, predicted: np.ndarray) -> float:
    return float(np.mean(np.sign(actual) == np.sign(predicted)))


def train_and_predict(prices: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    predictions = []
    metrics = []
    if prices.empty or not {"ticker", "date", "close", "volume"}.issubset(prices.columns):
        prediction_frame = pd.DataFrame(
            columns=[
                "ticker",
                "last_close",
                "predicted_return_pct",
                "predicted_next_close",
                "direction",
                "trained_through",
            ]
        )
        metric_frame = pd.DataFrame(columns=METRIC_COLUMNS)
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        prediction_frame.to_csv(REPORT_DIR / "predictions.csv", index=False)
        metric_frame.to_csv(REPORT_DIR / "model_metrics.csv", index=False)
        metric_frame.to_csv(REPORT_DIR / "validation_metrics.csv", index=False)
        return prediction_frame, metric_frame

    for ticker, group in prices.groupby("ticker"):
        frame = build_features(group).dropna(subset=["target_return_next"])
        frame = frame.dropna(subset=["close"])
        if len(frame) < 100:
            logging.warning("Prediction skipped for %s: only %s labeled rows", ticker, len(frame))
            continue

        X = frame[FEATURES]
        y = frame["target_return_next"].astype(float)
        split = int(len(frame) * 0.8)
        if split < 30 or len(frame) - split < 1:
            logging.warning("Prediction skipped for %s: insufficient chronological holdout", ticker)
            continue

        model = _new_model()
        model.fit(X.iloc[:split], y.iloc[:split])
        predicted_return = model.predict(X.iloc[split:])
        actual_return = y.iloc[split:].to_numpy()
        starting_close = frame["close"].iloc[split:].to_numpy(dtype=float)
        actual_close = starting_close * (1.0 + actual_return)
        predicted_close = starting_close * (1.0 + predicted_return)
        baseline_close = starting_close.copy()

        mae = mean_absolute_error(actual_close, predicted_close)
        rmse = float(np.sqrt(mean_squared_error(actual_close, predicted_close)))
        baseline_mae = mean_absolute_error(actual_close, baseline_close)
        baseline_rmse = float(np.sqrt(mean_squared_error(actual_close, baseline_close)))
        directional_accuracy = _directional_accuracy(actual_return, predicted_return)
        baseline_directional_accuracy = _directional_accuracy(
            actual_return, np.zeros_like(actual_return)
        )

        metrics.append(
            {
                "ticker": ticker,
                "test_rows": len(actual_return),
                "mae": float(mae),
                "rmse": rmse,
                "directional_accuracy": directional_accuracy,
                "baseline_mae": float(baseline_mae),
                "baseline_rmse": baseline_rmse,
                "baseline_directional_accuracy": baseline_directional_accuracy,
                "mae_return": float(mean_absolute_error(actual_return, predicted_return)),
                "rmse_return": float(
                    np.sqrt(mean_squared_error(actual_return, predicted_return))
                ),
                "model": "RandomForest price-only",
                "validation": "Chronological 80/20 holdout",
            }
        )

        # Refit only on labeled history, then forecast using the latest known row.
        model.fit(X, y)
        latest = build_features(group).dropna(subset=FEATURES).tail(1)
        if latest.empty:
            logging.warning("Next-session prediction skipped for %s: no usable latest row", ticker)
            continue
        next_return = float(model.predict(latest[FEATURES])[0])
        latest_row = group.sort_values("date").iloc[-1]
        last_close = float(latest_row["close"])
        predictions.append(
            {
                "ticker": ticker,
                "last_close": last_close,
                "predicted_return_pct": next_return * 100.0,
                "predicted_next_close": last_close * (1.0 + next_return),
                "direction": (
                    "Bullish" if next_return > 0 else "Bearish" if next_return < 0 else "Neutral"
                ),
                "trained_through": str(latest_row["date"]),
            }
        )

    prediction_frame = pd.DataFrame(predictions)
    metric_frame = pd.DataFrame(metrics, columns=METRIC_COLUMNS)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    prediction_frame.to_csv(REPORT_DIR / "predictions.csv", index=False)
    metric_frame.to_csv(REPORT_DIR / "model_metrics.csv", index=False)
    metric_frame.to_csv(REPORT_DIR / "validation_metrics.csv", index=False)
    return prediction_frame, metric_frame
