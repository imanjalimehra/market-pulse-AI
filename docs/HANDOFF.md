# MarketPulse AI handoff

The workspace was empty before this build. It now contains the Flask app, seven views, SQLite persistence, ingestion and FinBERT integrations, forecasting, a measured demo report, and recruiter documentation. The project has no public deployment. All measured results come from the synthetic demo.

## Run in a network-enabled macOS terminal

```bash
# Run these commands from the project directory.
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -v
python -m scripts.manage init
python app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The original session could not resolve PyPI and could not bind loopback. Twelve tests and the independent report ran. Flask/SQLite integration testing requires the missing packages. Browser testing against the Flask server, live provider calls and a real FinBERT model download remain open.

## Verify the app

1. Start in Demo mode. Check companies, periods, both themes, sidebar, watchlist, line/candle toggle and market CSV.
2. Check Sentiment Intelligence and its playground. In News Explorer, combine date, topic, source, kind and sentiment filters. Verify pagination and exports.
3. Train the default six-month window, select every horizon, compare scenarios, and check that Model Performance Lab reuses the stored run.
4. Install requirements-finbert.txt, switch to Historical mode, refresh Reliance, import timestamped CSV and run FinBERT. Confirm documents and price dates came from the expected sources.
5. Train on enough historical coverage, export metrics and compare the historical conclusions with those of the synthetic benchmark.

## Implementation notes

- The production entry point is app:create_app(). Job progress and request tokens assume one worker process. Long jobs run in background threads.
- The workbench handles providers and in-memory caching. SQLite stores reusable predictions and forecast runs. Increment the model version when modifying features or evaluation to invalidate old runs.
- Align unusual historical sessions or cross-year forecast windows with an authoritative NSE calendar override.
- Demo generation is deterministic. Run python -m scripts.demo_report to reproduce the measured CSV and Matplotlib figure without using Flask.
