# Resume bullets

**MarketPulse AI | Python, Flask, SQLAlchemy, FinBERT, scikit-learn, statsmodels, Plotly**

- Built a seven-page Flask research workspace with historical NSE prices, configurable financial-news feeds, optional X ingestion and CSV imports across seven equities.
- Implemented batched FinBERT sentiment scoring, TF-IDF/NMF topic discovery, and session-aware feature engineering with EWMA smoothing, one-session lags and explicit coverage flags.
- Benchmarked ARIMA and SARIMAX against a naive baseline with matched rolling origins, conditional forecast intervals, same-order sentiment ablation, and 1-, 5- and 10-session evaluation.
- Evaluated 18 matched origins per horizon on a reproducible synthetic Reliance dataset. SARIMAX yielded ₹15.44 versus ₹15.81 one-session RMSE and ₹35.81 versus ₹35.63 five-session RMSE against ARIMA.
- Designed a responsive Plotly UI with historical/demo provenance, searchable news, hypothetical sentiment scenarios, company comparison and CSV exports.
