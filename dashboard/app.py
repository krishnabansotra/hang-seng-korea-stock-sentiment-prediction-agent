from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from src.ingestion.price_data import filter_completed_sessions

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
PROCESSED = ROOT / "data" / "processed"
PRICES = ROOT / "data" / "raw" / "prices"

st.set_page_config(
    page_title="HKEX & KRX Market Sentiment",
    layout="wide",
)
st.markdown(
    """
    <style>
    .block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1440px;}
    [data-testid="stMetric"] {
      background: #f5f7fa; border: 1px solid #e3e8ef;
      padding: 14px 16px; border-radius: 6px;
    }
    h1, h2, h3 {color: #162b46;}
    </style>
    """,
    unsafe_allow_html=True,
)


def read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except (OSError, pd.errors.ParserError, UnicodeError) as exc:
        st.error(f"Could not read {path.relative_to(ROOT)}: {type(exc).__name__}")
        return pd.DataFrame()


summary = read_csv(REPORTS / "ticker_summary.csv")
sentiment = read_csv(REPORTS / "sentiment_summary.csv")
exchange_summary = read_csv(REPORTS / "exchange_summary.csv")
metrics = read_csv(REPORTS / "model_metrics.csv")
social = read_csv(PROCESSED / "social_scored.csv")
news = read_csv(PROCESSED / "news_scored.csv")

st.title("HKEX & KRX Equity Sentiment Monitor")
st.caption(
    "Current public discussion and recent news are analyzed separately from "
    "historical, price-only next-session estimates."
)
if summary.empty:
    st.warning("No ticker report is available. Run `python main.py` from the project root.")
    st.stop()

price_dates = summary.get("price_date", pd.Series(dtype=str)).dropna()
freshness = f"Latest price data: {price_dates.max()}" if not price_dates.empty else "Price freshness unavailable"
social_times = social.get("timestamp_utc", pd.Series(dtype=str)).dropna()
news_times = news.get("published_date", pd.Series(dtype=str)).dropna()
social_freshness = social_times.max() if not social_times.empty else "no social timestamps"
news_freshness = news_times.max() if not news_times.empty else "no dated news"
st.caption(
    f"{freshness} · Latest social post: {social_freshness} · Latest news: {news_freshness}"
)

exchange_filter = st.selectbox("Exchange", ["All", "HKEX", "KRX"])
if exchange_filter == "All":
    visible = summary.copy()
else:
    visible = summary.loc[summary["exchange"].eq(exchange_filter)].copy()

social_count = int(visible["social_mentions"].fillna(0).sum())
news_count = int(visible["news_articles"].fillna(0).sum())
average_score = pd.to_numeric(visible["sentiment_score"], errors="coerce").mean()
coverage = f"{visible['ticker'].nunique()} / 10 stocks"
col1, col2, col3, col4 = st.columns(4)
col1.metric("Stocks with price history", coverage)
col2.metric("Recent social mentions", f"{social_count:,}")
col3.metric("Recent relevant news", f"{news_count:,}")
col4.metric("Average sentiment", f"{average_score:+.2f}" if pd.notna(average_score) else "No data")

st.subheader("Exchange overview")
if not exchange_summary.empty:
    st.dataframe(
        exchange_summary,
        width="stretch",
        hide_index=True,
    )
else:
    st.info("Exchange summaries are not available yet.")

st.subheader(f"{exchange_filter} stock monitor")
display_columns = [
    column
    for column in (
        "exchange",
        "ticker",
        "asset_name",
        "price_date",
        "current_close",
        "predicted_next_close",
        "predicted_return_pct",
        "direction",
        "sentiment_direction",
        "sentiment_score",
        "social_mentions",
        "social_engagement",
        "news_articles",
    )
    if column in visible.columns
]
st.dataframe(
    visible[display_columns].sort_values(["exchange", "ticker"]),
    width="stretch",
    hide_index=True,
)

left, right = st.columns(2)
with left:
    st.subheader("Sentiment by stock")
    if not visible.empty:
        fig = px.bar(
            visible,
            x="ticker",
            y="sentiment_score",
            color="sentiment_direction",
            color_discrete_map={
                "Bullish": "#26836b",
                "Bearish": "#b34c4c",
                "Neutral": "#8290a3",
                "No data": "#c8ced6",
            },
            hover_data=["social_mentions", "news_articles"],
        )
        fig.update_layout(
            yaxis_title="Average score (-1 to +1)",
            xaxis_title="",
            legend_title="Sentiment",
            margin=dict(t=20, b=20),
        )
        st.plotly_chart(fig, width="stretch")
with right:
    st.subheader("Source-wise sentiment")
    sources = sentiment.loc[sentiment["data_type"].eq("Social")] if not sentiment.empty and "data_type" in sentiment else pd.DataFrame()
    if exchange_filter != "All" and not sources.empty:
        sources = sources.loc[sources["exchange"].eq(exchange_filter)]
    if not sources.empty:
        fig = px.bar(
            sources,
            x="ticker",
            y="average_sentiment",
            color="source",
            barmode="group",
            hover_data=["mention_count", "engagement"],
        )
        fig.update_layout(
            yaxis_title="Average score (-1 to +1)",
            xaxis_title="",
            margin=dict(t=20, b=20),
        )
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No source-level social sentiment is available.")

st.subheader("Price history")
tickers = visible["ticker"].dropna().astype(str).tolist()
if tickers:
    selected_ticker = st.selectbox("Stock", tickers)
    price_file = PRICES / f"{selected_ticker.replace('.', '_')}.csv"
    price_history = read_csv(price_file)
    if not price_history.empty:
        price_history = filter_completed_sessions(price_history, selected_ticker)
        price_history["date"] = pd.to_datetime(price_history["date"], errors="coerce")
        price_history["close"] = pd.to_numeric(price_history["close"], errors="coerce")
        price_history = price_history.dropna(subset=["date", "close"])
        if not price_history.empty:
            fig = px.line(
                price_history,
                x="date",
                y="close",
                title=f"{selected_ticker} adjusted daily close",
                labels={"date": "Date", "close": "Price"},
            )
            fig.update_traces(line_color="#315b83")
            fig.update_layout(margin=dict(t=45, b=20))
            st.plotly_chart(fig, width="stretch")
    else:
        st.info(f"No local price file is available for {selected_ticker}.")

st.subheader("Prediction performance")
if not metrics.empty:
    metric_display = metrics.copy()
    for column in ("directional_accuracy", "baseline_directional_accuracy"):
        if column in metric_display:
            metric_display[column] = metric_display[column].map(
                lambda value: f"{value:.1%}" if pd.notna(value) else "—"
            )
    st.dataframe(metric_display, width="stretch", hide_index=True)
    st.caption(
        "The baseline predicts no price change; its direction match rate is not "
        "a useful up/down benchmark. Compare MAE and RMSE within each ticker."
    )
    score_columns = [
        column
        for column in ("ticker", "mae", "baseline_mae", "rmse", "baseline_rmse")
        if column in metrics.columns
    ]
    if len(score_columns) > 1:
        chart_data = metrics[score_columns].melt(
            id_vars="ticker", var_name="measure", value_name="price error"
        )
        fig = px.bar(
            chart_data,
            x="ticker",
            y="price error",
            color="measure",
            barmode="group",
            title="Price-only model vs. previous-close baseline (lower error is better)",
        )
        st.plotly_chart(fig, width="stretch")
else:
    st.info("Model evaluation metrics are unavailable.")
st.caption(
    "Forecasts use price-only features and a chronological holdout; recent "
    "sentiment is not used for training. The price date is the last completed "
    "session; an exact next-session calendar date is not inferred. Estimates "
    "are experimental, not investment advice."
)

st.subheader("Latest collected social posts")
if not social.empty:
    latest_posts = social.copy()
    if exchange_filter != "All":
        latest_posts = latest_posts.loc[latest_posts["exchange"].eq(exchange_filter)]
    if not latest_posts.empty:
        latest_posts = latest_posts.sort_values("timestamp_utc", ascending=False).head(20)
        st.dataframe(
            latest_posts[
                [
                    column
                    for column in (
                        "timestamp_utc",
                        "exchange",
                        "ticker",
                        "source",
                        "sentiment",
                        "sentiment_score",
                        "text",
                        "likes",
                        "views",
                        "engagement",
                        "followers",
                        "url",
                    )
                    if column in latest_posts.columns
                ]
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No social posts match the selected exchange.")
else:
    st.info("No social posts have been collected.")

st.subheader("Latest collected news")
if not news.empty:
    latest_news = news.copy()
    if exchange_filter != "All":
        latest_news = latest_news.loc[latest_news["exchange"].eq(exchange_filter)]
    if not latest_news.empty:
        latest_news = latest_news.sort_values("published_date", ascending=False).head(20)
        st.dataframe(
            latest_news[
                [
                    column
                    for column in (
                        "published_date",
                        "exchange",
                        "ticker",
                        "source",
                        "sentiment",
                        "sentiment_score",
                        "title",
                        "highlights",
                        "url",
                    )
                    if column in latest_news.columns
                ]
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No news articles match the selected exchange.")
else:
    st.info("No relevant recent news has been collected.")
