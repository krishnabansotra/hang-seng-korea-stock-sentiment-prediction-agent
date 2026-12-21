# HKEX & KRX Stock Sentiment and Price Prediction Agent

A Python research pipeline that combines public discussion posts, recent company
news, and adjusted daily prices for five Hong Kong and five South Korean
equities. The project keeps current sentiment analysis separate from
price-only historical forecasts. Its objective is to compare observed market
sentiment with experimental next-session price estimates, not to provide
investment advice.

> LIHKG and DCInside are configured using their published actor-specific input
> schemas. Each pipeline run uses strict result caps and pay-per-event billing.
> Only records successfully returned and validated by the collector count as
> collected.

## Assets

| Exchange | Ticker | Company |
|---|---|---|
| HKEX | `0700.HK` | Tencent |
| HKEX | `9988.HK` | Alibaba |
| HKEX | `1810.HK` | Xiaomi |
| HKEX | `3690.HK` | Meituan |
| HKEX | `1211.HK` | BYD |
| KRX | `005930.KS` | Samsung Electronics |
| KRX | `000660.KS` | SK Hynix |
| KRX | `005380.KS` | Hyundai Motor |
| KRX | `373220.KS` | LG Energy Solution |
| KRX | `035420.KS` | NAVER |

## Architecture

1. `src/ingestion/price_data.py` downloads adjusted daily OHLCV history via
   yfinance, preserves the exchange-local session date, excludes the current
   incomplete session, and stores per-ticker and combined CSV files.
2. `src/ingestion/apify_scraper.py` runs only configured Apify actors with
   non-empty, actor-specific JSON input. It saves raw actor datasets, validates
   timestamps and ticker relevance, normalizes available engagement metadata,
   and de-duplicates normalized posts.
3. `collect_telegram.py` reads the public `@StockIntelligence` channel preview,
   retaining post URLs, timestamps, exact displayed views, and matched HK
   ticker mentions. The pipeline normalizes this cached raw data using the same
   validation path as other social posts.
4. `src/ingestion/exa_news.py` requests recent search results for each company,
   applies a publication-date window and issuer relevance checks, then
   de-duplicates articles by ticker and URL.
5. `src/sentiment/scoring.py` scores English with VADER and Korean/Chinese with
   small, transparent financial vocabularies.
6. `src/models/train.py` evaluates chronological price-only forecasts against
   a previous-close baseline and forecasts the next session.
7. `src/pipeline.py` joins current information with predictions and generates
   report CSVs. `dashboard/app.py` renders the reports and local datasets.

## Technologies

Python 3.12, pandas, NumPy, yfinance, scikit-learn, VADER Sentiment,
Apify Python Client, Exa Python SDK, Streamlit, and Plotly.

## Installation (Windows PowerShell)

From the project directory:

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

If PowerShell blocks activation, use the venv interpreter directly:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Environment configuration

Set credentials in the local `.env` file:

```dotenv
APIFY_API_TOKEN=
EXA_API_KEY=
APIFY_LIHKG_ACTOR_ID=claude_code_reviewer~lihkg-scraper-en
APIFY_TELEGRAM_ACTOR_ID=
APIFY_NAVER_ACTOR_ID=
APIFY_DCINSIDE_ACTOR_ID=monkey.d.scraping~dcinside-scraper
APIFY_LIHKG_INPUT_JSON={"mode":"search","keywords":["騰訊","阿里巴巴","小米","美團","比亞迪"],"maxItems":2,"dateFrom":"10d","order":"desc_create_time","aiLabels":false}
APIFY_DCINSIDE_INPUT_JSON={"keywords":["삼성전자","SK하이닉스","현대차","LG에너지솔루션","네이버"],"maxPosts":3,"startDate":"10 days","includeComments":false,"includePostDetails":true,"sortBy":"latest"}
APIFY_TELEGRAM_HK_INPUT_JSON={}
APIFY_TELEGRAM_KR_INPUT_JSON={}
APIFY_NAVER_INPUT_JSON={}
```

Never put credentials in source code, reports, screenshots, or version control.
`.env` and other `.env.*` files are ignored. `.env.example` leaves credential
values blank; its actor IDs and input JSON are non-secret defaults.
An absent credential is reported as an explicit skipped source, not a successful
empty collection.

## Apify actor configuration

The LIHKG and DCInside inputs were checked against their published Apify Store
Input schema pages:

- [LIHKG Scraper](https://apify.com/claude_code_reviewer/lihkg-scraper-en/input-schema)
  accepts `mode`, `keywords`, `maxItems`, `dateFrom`, `order`, and `aiLabels`.
  The configured search uses five Traditional-Chinese issuer names, at most
  two threads per keyword, `dateFrom=10d`, and disables optional AI labelling.
  Published event pricing is $0.002 per result plus a $0.005 run-start event.
- [DCInside Scraper](https://apify.com/monkey.d.scraping/dcinside-scraper/input-schema)
  accepts `keywords`, `maxPosts`, `startDate`, `includeComments`, and
  `includePostDetails`, and `sortBy`. It searches five Korean issuer names,
  caps results at three per keyword, uses `startDate=10 days`, sorts newest
  first, and disables comment collection.
  Its published Free-plan rate is $1.49 per 1,000 saved posts; rates vary by
  Apify plan.

The configured caps allow at most 10 LIHKG threads and 15 DCInside posts per
run; listed event charges are below $0.05 total. Actor prices, plan discounts,
proxy settings, and taxes can change. Recheck live pricing before increasing
caps or scheduling runs. These are public-forum discussions, not official
exchange data.

The existing 500 Naver Finance records are preserved; the pipeline does not
run a Naver refresh actor unless one is separately configured. The previous
`ownscraper/telegram-scraper` actor was not selected because its API metadata
provided only a generic HTTP-body example, not a source-specific schema.

Raw LIHKG, DCInside, and Telegram datasets are stored separately under
`data/raw/social/`. Normalization combines titles with post-authored text,
converts timestamps to UTC, maps issuer aliases to the approved tickers, and
keeps only records within the latest 10 days. Posts with ambiguous or
unmatched stock mentions are filtered. Available views, likes, dislikes,
replies/comments, and URLs are mapped; missing values stay blank. Raw data
omits author profile IDs and IP addresses when an actor exposes them.
Naver Finance normalization keeps views separate from interactions; its
engagement total uses observed likes/dislikes and does not treat views as
engagement. No source-specific follower count is assumed.

### Latest source verification (2026-12-21)

The capped Apify runs returned six LIHKG threads and eleven DCInside posts
across two runs. After the 10-day, relevance, ticker-mapping, and deduplication
filters, three LIHKG posts remained (Xiaomi: 1; BYD: 2) and three DCInside
posts remained (Samsung Electronics: 1; Hyundai Motor: 1; NAVER: 1). The
original 500 Naver posts remain (100 per ticker).

The public Telegram channel `@StockIntelligence` yielded twelve recent
ticker-mention rows from three distinct channel posts: three each for Tencent,
Alibaba, Xiaomi, and Meituan; none for BYD. The channel exposes per-post views,
which are stored when displayed as exact counts. It does not expose
per-author followers or likes/replies in the collected preview, so those
fields remain blank. These are ticker mentions from a broadcast market
information channel, not twelve independent discussion posts.

The Telegram channel links to `@StockIntelligenceDiscussion`, but the public
preview checked for this audit did not contain relevant stock discussion. Thus
the current evidence is LIHKG plus a Telegram broadcast channel for Hong Kong,
and Naver Finance plus DCInside for South Korea. If the assessment requires a
genuine Hong Kong discussion community rather than any second social source,
that requirement remains incomplete; do not describe the Telegram broadcast
as a discussion forum.

The current scored dataset contains 518 ticker-level social rows from four
source labels: LIHKG 3, Telegram 12, DCInside 3, and Naver Finance 500.
Telegram rows can refer to the same multi-stock message, so the twelve
ticker-level rows represent three distinct channel posts. There are ten
price histories, ten next-session predictions, ten holdout metric rows, and
48 scored recent news articles in the saved outputs. All ten forecasts are
trained through the latest completed price session, 2026-12-18; the active
2026-12-21 session was excluded. These counts describe the saved data as of
the date above and are not guarantees of future collection volume.

## Exa configuration

Set `EXA_API_KEY` in `.env`. The pipeline sends one search per ticker with Exa's
published-date bounds, and then independently validates each returned date and
issuer relevance. Articles without a valid recent publication date or issuer
mention are excluded. Raw article results and sentiment-scored articles are
stored separately.

## Run the pipeline and dashboard

Run both commands from the project root:

```powershell
python main.py
streamlit run dashboard\app.py
```

`python main.py` refreshes prices, runs configured Apify actors, and searches
Exa. Apify/Exa usage may incur charges. To refresh only the public Telegram
preview (no Apify or Exa call), run `python collect_telegram.py`; this writes
the raw channel messages to `data/raw/social/hk_telegram.json`. The normal
pipeline then validates and normalizes those messages along with the other
sources.

The pipeline uses project-root-relative paths, so it can also be started with
the current directory set to the project root from an activated venv. It keeps
existing raw price files if a refresh for a ticker fails, and logs when cached
prices are used.

The dashboard reads the saved local reports and processed datasets and does not
make API requests. On a clean checkout, the saved report CSVs populate the
summary and metric views, while price charts and post/article details require
the local raw-price and processed-data files. Those datasets are not included
in Git; regenerate them by running the pipeline after configuring credentials.
The five report CSVs listed below are submission outputs.

To run the tests:

```powershell
python -m unittest discover -v
```

## Data sources and outputs

- Prices: yfinance (adjusted daily history; unofficial interface).
- Hong Kong social sources: LIHKG and the Telegram market-information
  broadcast; the Telegram channel is not a discussion community.
- South Korea public discussions: Naver Finance and DCInside.
- News: Exa search.

The pipeline generates:

- `data/raw/prices/`: per-stock history and combined prices.
- `data/raw/social/`: raw output for successfully run Apify actors and the
  public Telegram preview.
- `data/raw/news/news.csv`: relevant, recent raw Exa articles.
- `data/processed/social_normalized.csv`: normalized, de-duplicated current
  social records.
- `data/processed/social_scored.csv`: social records with sentiment.
- `data/processed/news_scored.csv`: recent articles with sentiment.
- `reports/ticker_summary.csv`: latest price, prediction, sentiment, counts,
  and freshness by ticker.
- `reports/predictions.csv`: next-session price estimates.
- `reports/sentiment_summary.csv`: sentiment, counts, and observed engagement
  by ticker, exchange, and source.
- `reports/model_metrics.csv`: out-of-sample model and baseline metrics.
- `reports/exchange_summary.csv`: aggregated exchange view.

Raw and processed data are local outputs excluded by `.gitignore`. The five
current report CSVs listed above are retained as submission summaries and can
be regenerated by running the pipeline.

## Sentiment methodology and limitations

English text is scored using VADER's compound score. Korean and Chinese text
use small lexicons scored as the normalized difference between positive and
negative financial term counts. These lexicons are deliberately simple: they
do not understand context, negation, sarcasm, Cantonese slang, financial
idioms, or language nuance and must not be treated as production NLP models.
Scores are bounded from -1 to +1 and classified Bullish, Bearish, or Neutral
using thresholds of ±0.15. Empty or unmapped items are excluded rather than
counted as neutral sentiment.

Social posts and news are summarized by ticker, source, and exchange.
Engagement/follower fields are populated only when present in source data;
missing metrics are left blank. Views are reported separately from
interactions.

## Prediction methodology and limitations

The model forecasts next-session returns using lagged returns, trailing moving
averages, trailing volatility, and volume change. Features at date *t* predict
the return from *t* to the next observed trading date; no future features enter
training. Each ticker uses a chronological 80/20 holdout and a Random Forest
regressor, with a previous-close (zero-return) baseline. Reports include
price-unit MAE/RMSE, return MAE/RMSE, and directional accuracy for both model
and baseline.

The final forecast is refit on all labeled price history. Recent social/news
data is **not** used to train the historical model because matching historical
sentiment observations are not available. The next exchange trading date is
not inferred from a generic weekday calendar: `trained_through` is the latest
price date and the horizon is the next observed trading session, but the
calendar date of that session is not supplied. These experimental outputs are
not investment advice and should not be used without independent validation.

In the saved holdout, mean per-ticker directional accuracy was 46.7%. The
Random Forest had lower MAE than the previous-close baseline for 0 of 10
tickers and lower RMSE for 1 of 10. Price errors are in each ticker's local
currency, so averaging their absolute magnitudes across exchanges is not
meaningful. This single holdout is not evidence of reliable predictive
performance.

## Dashboard screenshots

Start Streamlit as above, open the local URL printed by Streamlit, and capture
screenshots with the exchange filter set to **All**, **HKEX**, and **KRX**.
Do not include `.env` contents or credential-bearing terminal output in
screenshots.
