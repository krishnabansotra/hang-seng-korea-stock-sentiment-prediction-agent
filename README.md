# HKEX & KRX Stock Sentiment and Price Prediction Agent

A Python research pipeline that combines public discussion posts, recent company
news, and adjusted daily prices for five Hong Kong and five South Korean
equities. The project keeps current sentiment analysis separate from
price-only historical forecasts.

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
   yfinance and stores per-ticker and combined CSV files.
2. `src/ingestion/apify_scraper.py` runs only configured Apify actors with
   non-empty, actor-specific JSON input. It saves raw actor datasets, validates
   timestamps and ticker relevance, normalizes available engagement metadata,
   and de-duplicates normalized posts.
3. `src/ingestion/exa_news.py` requests recent search results for each company,
   applies a publication-date window and issuer relevance checks, then
   de-duplicates articles by ticker and URL.
4. `src/sentiment/scoring.py` scores English with VADER and Korean/Chinese with
   small, transparent financial vocabularies.
5. `src/models/train.py` evaluates chronological price-only forecasts against
   a previous-close baseline and forecasts the next session.
6. `src/pipeline.py` joins current information with predictions and generates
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
Copy-Item .env.example .env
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
`.env` and other `.env.*` files are ignored; `.env.example` contains placeholders.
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

Raw LIHKG and DCInside actor datasets are saved separately under
`data/raw/social/`. Normalization combines titles with post-authored text,
converts timestamps to UTC, maps issuer aliases to the approved tickers, and
keeps only records within the latest 10 days. Posts with ambiguous or
unmatched stock mentions are filtered. Available views, likes, dislikes,
replies/comments, and URLs are mapped; missing values stay blank. Raw data
omits author profile IDs and IP addresses when an actor exposes them.

### Latest source verification (2026-12-21)

Real capped actor runs returned six LIHKG threads and eleven DCInside posts
across two runs. After the 10-day, text-relevance, ticker-mapping, and
deduplication filters, three LIHKG posts remained (Xiaomi: 1; BYD: 2) and
three DCInside posts remained (Samsung Electronics: 1; Hyundai Motor: 1;
NAVER: 1). The other collected records were not counted as stock-relevant
social data. The original 500 Naver records remained in the scored dataset
(100 per ticker). The resulting dataset has 506 scored posts from three
sources.

South Korea has two verified discussion sources: Naver Finance and DCInside.
Hong Kong currently has only one verified discussion source: LIHKG. A public
Telegram preview checked during source discovery contained no mentions of the
five target Hong Kong stocks; an official market-announcement channel is not a
discussion source. No Telegram actor run is counted. Therefore the required
second Hong Kong discussion source is still unavailable, and the project is
**not ready for submission** against the two-sources-per-exchange requirement.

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
streamlit run dashboard/app.py
```

The pipeline uses project-root-relative paths, so it can also be started with
the current directory set to the project root from an activated venv. It keeps
existing raw price files if a refresh for a ticker fails, and logs when cached
prices are used.

To run the tests:

```powershell
python -m unittest discover -v
```

## Data sources and outputs

- Prices: yfinance (adjusted daily history; unofficial interface).
- Hong Kong public discussions: LIHKG (one verified source; second source
  unavailable as of the latest verification).
- South Korea public discussions: Naver Finance and DCInside.
- News: Exa search.

The pipeline generates:

- `data/raw/prices/`: per-stock history and combined prices.
- `data/raw/social/`: raw output for successfully run Apify actors.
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

Generated raw data and CSV reports are local outputs and are excluded by
`.gitignore`; rerun the pipeline to regenerate them.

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
not inferred from a generic weekday calendar. These experimental outputs are
not investment advice and should not be used without independent validation.

## Dashboard screenshots

Start Streamlit as above, open the local URL printed by Streamlit, and capture
screenshots with the exchange filter set to **All**, **HKEX**, and **KRX**.
Do not include `.env` contents or credential-bearing terminal output in
screenshots.
