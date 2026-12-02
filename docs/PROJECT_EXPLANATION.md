# Explain MarketPulse AI from data to dashboard

## The business question

A company can report good earnings and still see its stock price fall. The question is whether the tone of financial text improves short-horizon price forecasts after accounting for what past prices already tell us. The app puts a model using sentiment next to two models using prices alone.

## Follow a story through the workflow

Suppose a Reliance article appears at 16:00 IST on Friday. The ingestion pipeline records its timestamp, source, headline and text, checks for a company mention, and removes HTML and links. FinBERT might assign this example 0.72 positive, 0.08 negative and 0.20 neutral. The label is positive and the signed score is 0.64.

The article was published after the regular close. It enters the features at the next observed close. A Friday-origin forecast cannot use it. A forecast made at the next close can use its contribution for later sessions. The news table always shows when the article was published, independently of its assigned session.

## Major modules

1. **Configuration and price ingestion.** The registry stores company names, ticker candidates and text aliases. Yahoo Finance supplies OHLCV and adjusted close. The adapter validates the listing, drops incomplete or invalid bars and writes prices into a local cache.
2. **Text ingestion.** Configured RSS/Atom, X recent search and UTF-8 CSV all enter one normalization pipeline. The pipeline identifies relevance, validates timezone offsets, normalizes text, and hashes normalized content to prevent exact duplicates.
3. **Storage.** SQLAlchemy writes to SQLite. Composite keys prevent repeated prices and content. A separate prediction cache is keyed by model and text hash. The database persists model evaluations and records data refreshes.
4. **Natural language processing.** FinBERT uses a model-specific tokenizer, classifies batches on CPU and returns probabilities. Synthetic documents use a separate lexicon. TF-IDF weights informative terms and NMF groups recurring language patterns. Topic assignment uses each document's strongest component.
5. **Financial analytics.** Daily return measures the close-to-close move. Annualized rolling volatility describes recent variation. SMA, EMA and Bollinger Bands contextualize trend and range. RSI and MACD describe momentum. Drawdown measures the distance from the preceding peak.
6. **Sentiment features.** Aggregate labels, counts and continuous tone by trading session. The EWMA smooths uneven scores. A coverage flag distinguishes an absent observation from a genuinely neutral one. Market and sentiment features are aligned using observed market sessions.
7. **Forecasting.** The naive model repeats the latest close. ARIMA learns from historical log prices and forecast errors. SARIMAX adds the lagged EWMA and coverage flag. ADF and AIC guide model configuration. The horizon determines whether to forecast 1, 5 or 10 observed-session steps.
8. **Evaluation.** Fit on the first 80% of the series and replay later dates chronologically. Each model forecasts from the same origins. MAE and RMSE are in rupees and MAPE is a percentage. A same-order control isolates the effect of exogenous inputs.
9. **Web application.** Flask serves seven Jinja pages plus JSON and CSV endpoints. Plotly renders responsive charts. Long runs use a local thread pool, and the page polls for status. SQLite lets earlier forecast results survive a restart.
10. **Verification.** Unit tests check imports, preprocessing, timestamp alignment, model predictions and metrics. A repeatable Matplotlib report exercises the forecast pipeline independently of Flask.

## Recruiter walkthrough

Begin with Market Overview and show the demo badge and text coverage. Use News Explorer to filter to negative documents and open the text behind a score. In Forecasting, compare historical closes with model paths and change the scenario. In Performance Lab, describe why the five-session SARIMAX RMSE increased while the one-session result improved. Close with the Friday timing example to explain leakage prevention.

For a real study, collect a consistently sampled archive, account for edits and corporate actions, and extend the forward holdout across market regimes and companies.
