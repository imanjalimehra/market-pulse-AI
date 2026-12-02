# MarketPulse AI

MarketPulse AI is a Flask research workspace for Indian equities. It combines end-of-day prices and timestamped financial text to test whether sentiment improves short-horizon closing-price forecasts. Reliance Industries is the default case study, with six other NSE listings available.

## Run on macOS

Use Python 3.11 or 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m scripts.manage init
python app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Demo mode uses generated data and requires no API credentials, external chart assets or model downloads. Open **Stock Forecasting**, keep the six-month period, and select **Run models**. One run covers all three horizons. **Model Performance Lab** explores the same cached run. Theme and watchlist preferences are stored in the browser.

## Workspace

| Page | Workflow |
| --- | --- |
| Market Overview | Pick a company and period, inspect candles and volume, review tone and coverage, export market data |
| Sentiment Intelligence | Explore EWMA, weekly label counts, topics, keywords, sources and the text playground |
| Stock Forecasting | Train in a background worker, select 1, 5 or 10 sessions, view forecast intervals and hypothetical sentiment scenarios |
| Model Performance Lab | Compare naive, ARIMA and SARIMAX, inspect the matched-order ablation, backtests, stationarity and residual checks |
| Market Drivers & Analytics | Inspect technical indicators, return and tone comparisons, lag correlations and news-volume relationships |
| News Explorer | Search, paginate, filter by dates, topic, source or sentiment, import or export CSV |
| Methodology | Review the research question, data pipeline, evaluation methods and limitations |

## Historical mode and FinBERT

```bash
cp .env.example .env
python -m pip install -r requirements-finbert.txt
python -m scripts.manage refresh --company reliance
python -m scripts.manage import --company reliance --file /path/to/headlines.csv
python -m scripts.manage score --company reliance
python -m scripts.manage train --company reliance --mode real --period 1y
```

The same operations are available in the app. Switch to **Historical mode** and refresh in **Market Overview**. In **News Explorer**, download the CSV template, import genuine historical text, and select **Score with FinBERT**. Expect the first model load to download weights. The optional model runs on CPU. A real-data evaluation needs a timestamped archive that covers the initial training window.

- **Stock prices.** Yahoo Finance via yfinance. The adapter checks nonempty INR equity history before accepting a ticker. Tata Motors refers to TMPV.NS, its passenger-vehicle listing. Today's potentially incomplete bar is omitted. The app displays the last cache refresh. [yfinance reference](https://ranaroussi.github.io/yfinance/reference/index.html) · [NSE ticker circular](https://nsearchives.nseindia.com/content/circulars/CML70875.pdf)
- **News.** Configure comma-separated HTTPS RSS or Atom URLs in `MARKETPULSE_RSS_FEEDS` for publishers that permit this access. Import permitted historical archives by CSV.
- **Social data.** Optional `X_BEARER_TOKEN` requires developer access that supports recent search. A refresh fetches one recent page. Account access and quotas vary. Historical posts can be imported by CSV. [X recent search](https://docs.x.com/x-api/posts/search-recent-posts)
- **Sentiment.** Historical documents use ProsusAI FinBERT. The synthetic demo uses a labeled lexicon and a separate dataset and model cache. [FinBERT model card](https://huggingface.co/ProsusAI/finbert)
- **Session dates.** Historical alignment follows observed price sessions with a regular 15:30 IST cutoff, plus a conservative 15:20 cutoff for 8 November 2026. The bundled 2026 NSE calendar covers regular holidays and that special session. For forecasts outside the bundled calendar, the default XBOM calendar is an exchange proxy. Set `MARKETPULSE_SESSIONS` to a verified NSE CSV with `date,close_time` covering cached price dates and the forecast horizon for authoritative coverage. [NSE calendar](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) · [January amendment](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf) · [Muhurat schedule](https://nsearchives.nseindia.com/content/circulars/CMTR76941.pdf)

The following row illustrates the UTF-8 CSV format. Use authentic text and its real publication timestamp.

```csv
published,headline,text,source,kind,url,company
2026-06-11T14:00:00+05:30,Example headline mentioning Reliance Industries,,Example Publisher,news,,reliance
```

## Architecture

```mermaid
flowchart LR
  Price["Yahoo Finance"] --> Features["Session-aligned features"]
  Text["RSS / X / CSV"] --> NLP["FinBERT and topic analysis"]
  NLP --> Features
  Features --> Fit["Forecast and evaluate"]
  Features --> SQLite["SQLite cache"]
  Fit --> SQLite
  SQLite --> Flask["Flask and Plotly"]
```

| Path | Role |
| --- | --- |
| `app.py`, `config.py` | Flask factory, page and API routes, exports and company configuration |
| `pipelines/` | Price and news ingestion, demo generation, FinBERT, TF-IDF/NMF, market and sentiment features |
| `models/` | Forecasts, rolling-origin scoring, intervals, diagnostics and matched-order ablation |
| `services/` | SQLAlchemy and background task coordination |
| `templates/`, `static/` | Jinja pages, theme-aware styles, and Plotly delivered locally |
| `scripts/`, `tests/`, `outputs/`, `docs/` | CLI, tests, measured demo report and recruiter materials |

SQLite uses composite keys for company/date prices, company/digest content, digest/model predictions, dataset/date features, and run/model/horizon evaluations. A content-kind field distinguishes news from social posts. See the [data dictionary](docs/DATA_DICTIONARY.md) for the schema.

## Measured demo benchmark

Six months of **synthetic Reliance** data, ending 30 June 2026, with 18 matched rolling origins per horizon. The generator deliberately plants a relationship between lagged sentiment and returns.

| Horizon | Naive RMSE | ARIMA RMSE | SARIMAX RMSE | SARIMAX − ARIMA |
| --- | ---: | ---: | ---: | ---: |
| 1 session | ₹15.81 | ₹15.81 | ₹15.44 | −₹0.37 |
| 5 sessions | ₹35.63 | ₹35.63 | ₹35.81 | +₹0.17 |
| 10 sessions | ₹41.52 | ₹41.52 | ₹41.40 | −₹0.12 |

AIC selected a random-walk-equivalent ARIMA. The same-order no-sentiment control matches it. SARIMAX lowered RMSE at 1 and 10 sessions and raised it at 5 sessions. These overlapping synthetic test windows do not establish a real-market forecasting edge. [Metrics CSV](outputs/demo_benchmark.csv) · [Matplotlib report](outputs/demo_backtest.png)

```bash
python -m unittest discover -v
python -m scripts.demo_report
```

Twelve pipeline tests passed on Apple Silicon with Python 3.12. The restricted build session could not install Flask, SQLAlchemy or python-dotenv and denied loopback binding. The Flask/SQLite route suite and live browser smoke test remain unverified. Provider and FinBERT adapter tests used fixtures. Live refreshes and model downloads remain unverified.

## Modeling limits and hosting

Model order selection and parameter fitting use only the initial 80% of a selected window. The pipeline caps training at 650 sessions. Backtests freeze the last known exogenous inputs at each forecast origin. Intervals are conditional on the model and sentiment scenario. Prices use provider close, so splits and corporate actions can affect results. Revising news, sparse coverage, special sessions and overlapping test windows affect interpretation. A point-in-time archive and a longer forward holdout are needed for market-valid conclusions. This is an educational research tool with no investment recommendations.

For private hosting, run `gunicorn --workers 1 --threads 4 'app:create_app()'`. Keep SQLite on persistent storage, set `MARKETPULSE_TRUSTED_HOSTS` for your hostname, and use your host's authentication and TLS. No public deployment was created.

- [Project walkthrough](docs/PROJECT_EXPLANATION.md)
- [Interview preparation](docs/INTERVIEW_PREPARATION.md)
- [Resume bullets](docs/RESUME_BULLETS.md)
- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Model methodology](docs/MODEL_METHODOLOGY.md)
- [Handoff](docs/HANDOFF.md)
