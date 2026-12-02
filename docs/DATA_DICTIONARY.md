# Data dictionary

Document timestamps are stored and exported as UTC ISO 8601 strings. The UI displays publication times in Asia/Kolkata. Market dates identify trading sessions. Real-mode price fields are in INR. Demo values are simulated.

| SQLite table | Key | Content |
| --- | --- | --- |
| companies | key | Company name |
| stock_prices | company, date | Open, high, low, close, adjusted_close and volume as numeric values |
| content | company, digest | Publication timestamp index, kind (news or x), JSON containing headline, text, source, URL and timestamp |
| sentiment_predictions | digest, model | Positive, negative and neutral probabilities, predicted label and score |
| daily_sentiment | dataset, date | Per-session tone, coverage, class counts and shares |
| engineered_features | dataset, date | Full aligned feature snapshot used by training |
| forecast_runs | key | Creation timestamp and forecast paths, matched backtest records, model orders, ablation and diagnostics |
| model_evaluations | run, model, horizon | Metrics for the model and forecast horizon |
| refresh_logs | integer id | Company index, UTC timestamp, provider, status and validated ticker when available |

The content digest is a SHA-256 hash of case-folded normalized text. The forecast key includes the pipeline version, mode, company, period, and a fingerprint of the selected features. Synthetic fixtures are generated in memory and their scores have a separate classifier key.

| Feature | Definition |
| --- | --- |
| return, return_lag1 | Fractional close-to-close change and its one-session lag |
| cumulative_return, drawdown | Close relative to the window's first close or running peak, minus one |
| sma20, ema20 | Twenty-session simple and exponential moving averages |
| volatility | Sample standard deviation of 20 daily returns, annualized with the square root of 252 |
| rsi | Relative strength from smoothed positive and negative close changes, alpha 1/14 |
| macd, macd_signal | EMA12 minus EMA26, and the nine-session EMA of that difference |
| upper, lower | SMA20 plus or minus twice the rolling standard deviation of close |
| volume_change | Change in volume relative to the prior session |
| count, articles, social | Number of scored documents, or number of the selected content type |
| positive_count, negative_count, neutral_count | Count of scored documents with the named class |
| positive_share, negative_share, neutral_share | Class count divided by scored coverage. Empty when coverage is zero |
| sentiment | Mean of P(positive) minus P(negative) for the session |
| sentiment_volatility | Sample standard deviation of same-session document scores |
| sentiment_rolling | Average available tone across the latest 10 session positions |
| ewma | Exponentially weighted score with alpha 0.25, updated on observed values |
| has_sentiment | One when a session has scored text, otherwise zero |
| sentiment_lag1, news_lag1 | Previous session mean sentiment and count |
| weekly sentiment | Document-count-weighted weekly average, grouped by Friday end date |
| topic | Two high-loading TF-IDF terms describing the document's strongest NMF component |

Forecast records give origin and target dates, horizon, origin close, actual close, predicted close, and lower and upper conditional prediction bounds. The naive baseline omits bounds. Evaluation MAE and RMSE use INR. MAPE and direction are percentages. The n field counts origin-target pairs.
