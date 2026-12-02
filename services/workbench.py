import hashlib
import os
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import pandas as pd

from config import COMPANIES, PERIODS
from models.forecast import VERSION, analyze
from pipelines.demo import generate
from pipelines.features import aggregate, prepare_prices
from pipelines.ingest import fetch_prices, normalize, rss_records, x_records
from pipelines.nlp import DEMO_MODEL, MODEL, demo_scores, finbert_scores, topics


@dataclass
class Dataset:
    market: pd.DataFrame
    news: pd.DataFrame
    unscored: pd.DataFrame
    metadata: dict
    topics: list
    keywords: list
    key: str


class Workbench:
    def __init__(self, store):
        self.store = store
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="marketpulse")
        self.lock = Lock()
        self.jobs = {}
        self.base = {}
        self.views = {}
        self.revisions = {}

    def invalidate(self, company):
        with self.lock:
            self.base.pop(("real", company), None)
            for period in PERIODS:
                self.views.pop(("real", company, period), None)
            self.revisions[company] = self.revisions.get(company, 0) + 1

    def inputs(self, mode, company):
        empty = pd.DataFrame(columns=["headline", "text", "published", "source", "kind", "url",
                                      "digest", "label", "score", "positive", "negative", "neutral", "topic"])
        with self.lock:
            cached = self.base.get((mode, company))
            revision = self.revisions.get(company, 0)
        if cached is not None:
            return cached
        name, tickers, _ = COMPANIES[company]
        metadata = {"name": name, "ticker": tickers[0], "source": "Synthetic demonstration",
                    "update": None, "model": DEMO_MODEL if mode == "demo" else MODEL}
        if mode == "demo":
            prices, raw = generate(list(COMPANIES).index(company), name)
            records = [normalize(row, company, verify_company=False) for row in raw]
            scored = self.store.predict(records, DEMO_MODEL, demo_scores)
        else:
            raw, status = self.store.get_prices(company)
            prices = prepare_prices(raw) if not raw.empty else pd.DataFrame()
            records = self.store.get_content(company)
            # Cache-only inspection keeps model downloads off the request path.
            scored = self.store.predict(records, MODEL) if records else []
            metadata.update(source="Yahoo Finance · Historical daily bars", update=status.get("time"),
                            ticker=status.get("ticker", tickers[0]), pending=len(records) - len(scored))
        frame = pd.DataFrame(scored) if scored else empty
        all_news = pd.DataFrame(records) if records else empty
        market, news = aggregate(prices, frame, mode) if not prices.empty else (prices, frame)
        result = market, news, all_news, metadata
        with self.lock:
            if mode == "demo" or self.revisions.get(company, 0) == revision:
                self.base[(mode, company)] = result
        return result

    def dataset(self, mode, company, period):
        identity = mode, company, period
        with self.lock:
            cached = self.views.get(identity)
            revision = self.revisions.get(company, 0)
        if cached is not None:
            return cached
        market, scored, all_news, metadata = self.inputs(mode, company)
        if not market.empty:
            end = market.index[-1]
        elif not all_news.empty:
            end = pd.to_datetime(all_news["published"], utc=True).max().tz_convert("Asia/Kolkata").tz_localize(None).normalize()
        else:
            end = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
        start = end - pd.DateOffset(months=PERIODS[period])
        market = market.loc[start:end] if not market.empty else market
        if not market.empty:
            market = market.assign(cumulative_return=market["close"] / market["close"].iloc[0] - 1,
                                   drawdown=market["close"] / market["close"].cummax() - 1)
        def in_window(frame):
            times = pd.to_datetime(frame["published"], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
            return frame.loc[times.ge(start)]
        scored = in_window(scored)
        all_news = in_window(all_news)
        scored, groups, words = topics(scored)
        values = pd.util.hash_pandas_object(market, index=True).to_numpy().tobytes()
        digest = hashlib.sha256(values)
        calendar = os.getenv("MARKETPULSE_SESSIONS") if mode == "real" else None
        if calendar:
            digest.update(Path(calendar).read_bytes())
        key = f"{VERSION}:{mode}:{company}:{period}:{digest.hexdigest()[:20]}"
        result = Dataset(market, scored, all_news, metadata, groups, words, key)
        with self.lock:
            if mode == "demo" or self.revisions.get(company, 0) == revision:
                self.views[identity] = result
        return result

    def schedule(self, key, task):
        with self.lock:
            current = self.jobs.get(key)
            if current and current["state"] == "running":
                return current.copy()
            self.jobs[key] = {"state": "running", "message": "Queued"}
        def update(message, state="running"):
            with self.lock:
                self.jobs[key] = {"state": state, "message": message}
        def run():
            try:
                message = task(update)
            except ValueError as error:
                update(str(error), "error")
            except Exception:
                logging.exception("MarketPulse background operation failed")
                update("Operation failed. See the local application log for details.", "error")
            else:
                update(message, "done")
        self.executor.submit(run)
        return self.status(key)

    def status(self, key):
        with self.lock:
            return self.jobs.get(key, {"state": "idle", "message": ""}).copy()

    def train(self, dataset, mode, update):
        self.store.save_features(dataset.key, dataset.market)
        result = analyze(dataset.market, mode, 10, update)
        self.store.save_run(dataset.key, result)
        return "Forecast and backtest saved"

    def score(self, company, update):
        records = self.store.get_content(company)
        if not records:
            raise ValueError("Import news or configure a provider first.")
        update(f"Scoring {len(records)} documents with FinBERT")
        try:
            result = self.store.predict(records, MODEL, finbert_scores)
        except Exception as error:
            logging.warning("FinBERT unavailable (%s)", type(error).__name__)
            raise ValueError("FinBERT is unavailable. Install requirements-finbert.txt and allow the first model download.") from error
        self.invalidate(company)
        return f"{len(result)} documents scored with FinBERT"

    def refresh(self, company, update):
        update("Downloading historical market data")
        issues = []
        try:
            frame, ticker = fetch_prices(company)
            self.store.save_prices(company, frame, ticker)
        except (ValueError, ImportError) as error:
            self.store.log(company, "error", "Price provider unavailable")
            issues.append(str(error))
        feeds = [feed.strip() for feed in os.getenv("MARKETPULSE_RSS_FEEDS", "").split(",") if feed.strip()]
        token = os.getenv("X_BEARER_TOKEN")
        providers = []
        if feeds:
            providers.append(("RSS", lambda: rss_records(company, feeds)))
        if token:
            providers.append(("X", lambda: x_records(company, token)))
        for label, provider in providers:
            update(f"Refreshing {label} headlines")
            try:
                self.store.save_content(company, provider())
            except Exception as error:
                logging.warning("Configured %s provider failed (%s)", label, type(error).__name__)
                issues.append(f"{label} provider unavailable.")
                self.store.log(company, "error", f"{label} provider unavailable")
        self.invalidate(company)
        if issues:
            raise ValueError(" ".join(issues))
        return "Historical data refreshed. Score any new news with FinBERT."

