import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from models.forecast import analyze, frozen_exog, metric, model_features
from pipelines.features import aggregate, exchange_sessions, prepare_prices
from pipelines.ingest import csv_content, fetch_prices, normalize, rss_records, x_records
from pipelines.nlp import clean, demo_scores, prediction, tokens, topics
from scripts.demo_report import sample


class PipelineTests(unittest.TestCase):
    def test_csv_dedup_and_missing_timezone(self):
        raw = b"""published,headline,kind,source
2026-06-11T11:00:00+05:30,Reliance Industries reports strong growth,news,Test
2026-06-11T11:00:00+05:30,Reliance Industries reports strong growth,news,Test
2026-06-11,Reliance Industries posts result,news,Test
2026-06-11T11:00:00+05:30,Unrelated item,news,Test
"""
        rows, warnings = csv_content(raw, "reliance")
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(warnings), 2)
        self.assertTrue(rows[0]["published"].startswith("2026-06-11T05:30"))
        with self.assertRaises(ValueError):
            csv_content(b"headline\nmissing timestamp", "reliance")

    def test_rss_and_x_ingestion(self):
        response = Mock()
        response.iter_content.return_value = [b"""<rss><channel><title>Fixture</title><item>
<title>Reliance Industries expands</title><pubDate>Fri, 26 Jun 2026 10:00:00 +0530</pubDate>
<link>https://example.org/news</link></item></channel></rss>"""]
        context = Mock()
        context.__enter__ = Mock(return_value=response)
        context.__exit__ = Mock(return_value=False)
        session = Mock()
        session.get.return_value = context
        http = Mock()
        http.__enter__ = Mock(return_value=session)
        http.__exit__ = Mock(return_value=False)
        with patch("pipelines.ingest.http", return_value=http):
            news = rss_records("reliance", ["https://example.org/feed"])
            self.assertEqual(news[0]["source"], "Fixture")
            response.json.return_value = {"data": [{"text": "RIL reports earnings", "created_at": "2026-06-26T05:00:00Z", "id": "123"}]}
            session.get.return_value = response
            posts = x_records("reliance", "fixture-token")
            self.assertEqual(posts[0]["kind"], "x")
            self.assertEqual(session.get.call_args.kwargs["timeout"], (4, 10))

    def test_price_provider_normalization(self):
        day = (pd.Timestamp.now(tz="Asia/Kolkata").normalize() - pd.Timedelta(days=1))
        index = pd.DatetimeIndex([day, day + pd.Timedelta(days=1)])
        listing = Mock()
        listing.history.return_value = pd.DataFrame({
            "Open": [12, 12], "High": [14, 14], "Low": [11, 11],
            "Close": [13, 13], "Adj Close": [12.8, 12.8], "Volume": [100, 110],
        }, index=index)
        listing.history_metadata = {"symbol": "RELIANCE.NS", "currency": "INR", "instrumentType": "EQUITY"}
        with patch.dict("sys.modules", {"yfinance": Mock(Ticker=Mock(return_value=listing))}):
            prices, ticker = fetch_prices("reliance")
        self.assertEqual(ticker, "RELIANCE.NS")
        self.assertEqual(list(prices["adjusted_close"]), [12.8])

    def test_text_processing_and_probabilities(self):
        result = clean(" <p>Beats &amp; expands!</p> https://example.com  ")
        self.assertEqual(result, "Beats & expands!")
        self.assertEqual(tokens(result), ["beats", "expands"])
        result = prediction([0.8, 0.1, 0.1])
        self.assertEqual(result["label"], "positive")
        self.assertAlmostEqual(result["score"], 0.7)
        self.assertAlmostEqual(sum(result[key] for key in ("positive", "negative", "neutral")), 1)
        for row in demo_scores(["The company reports today.", "Earnings miss estimates"]):
            self.assertLessEqual(abs(row["score"]), 1)

    def test_finbert_batch_and_label_mapping(self):
        from pipelines.nlp import finbert_scores

        tokenizer = Mock(return_value={"input_ids": "fixture"})
        model = Mock()
        model.config.id2label = {0: "negative", 1: "neutral", 2: "positive"}
        model.return_value.logits.softmax.return_value.tolist.side_effect = [
            [[0.1, 0.2, 0.7]] * 16, [[0.4, 0.5, 0.1]],
        ]
        from contextlib import nullcontext
        with patch("pipelines.nlp.finbert", return_value=(tokenizer, model)), \
                patch.dict("sys.modules", {"torch": Mock(inference_mode=nullcontext)}):
            result = list(finbert_scores(["fixture"] * 17))
        self.assertEqual(len(result), 17)
        self.assertEqual(model.call_count, 2)
        self.assertAlmostEqual(result[0]["score"], 0.6)
        self.assertEqual(result[-1]["label"], "neutral")

    def test_topics_empty_and_derived(self):
        empty, groups, keywords = topics(pd.DataFrame())
        self.assertIn("topic", empty)
        self.assertEqual(groups, [])
        frame = pd.DataFrame([{
            "headline": kind, "text": "distinct commentary", "score": 0.2, "label": "positive",
        } for kind in ["pharmacy growth", "battery export"] * 5])
        _, summary, words = topics(frame)
        self.assertTrue("pharmacy" in words or "battery" in words)
        self.assertEqual(sum(row["count"] for row in summary), 10)

    def test_aggregation_cutoffs_holidays_ewma_and_lags(self):
        dates = ["2026-06-19", "2026-06-22", "2026-06-24", "2026-06-25"]
        prices = prepare_prices(pd.DataFrame(dict(
            date=dates + ["bad", "2026-06-29"], open=10, high=11, low=9,
            close=[10, 10, 10, 10, 10, None], volume=20,
        )))
        docs = pd.DataFrame([
            dict(published="2026-06-19T15:30:00+05:30", score=0.8, label="positive", kind="news"),
            dict(published="2026-06-19T15:31:00+05:30", score=-0.4, label="negative", kind="x"),
            dict(published="2026-06-20T10:00:00+05:30", score=0.0, label="neutral", kind="news"),
            dict(published="2026-06-23T10:00:00+05:30", score=0.0, label="neutral", kind="news"),
        ])
        frame, aligned = aggregate(prices, docs, "demo")
        self.assertEqual(len(prices), 4)
        self.assertEqual(list(aligned["session"].dt.strftime("%Y-%m-%d")), [dates[0], dates[1], dates[1], dates[2]])
        self.assertEqual(list(frame["count"]), [1, 2, 1, 0])
        self.assertAlmostEqual(frame["ewma"].iloc[1], 0.55)
        self.assertEqual(frame["sentiment"].iloc[2], 0)
        self.assertTrue(np.isnan(frame["sentiment"].iloc[3]))
        self.assertEqual(frame["sentiment_lag1"].iloc[3], 0)
        self.assertAlmostEqual(model_features(frame)[2, 0], 0.55)

    def test_authoritative_calendar_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            calendar = Path(tmp) / "sessions.csv"
            calendar.write_text("date,close_time\n2026-06-19,15:00\n2026-06-22,15:30\n")
            with patch.dict(os.environ, {"MARKETPULSE_SESSIONS": str(calendar)}):
                sessions = exchange_sessions(pd.Timestamp("2026-06-19"), pd.Timestamp("2026-06-22"))
        self.assertEqual(list(sessions), ["15:00", "15:30"])

    def test_published_nse_holiday(self):
        start, end = pd.Timestamp("2026-11-06"), pd.Timestamp("2026-11-26")
        dates = exchange_sessions(start, end)
        self.assertNotIn(pd.Timestamp("2026-11-24"), dates.index)
        self.assertIn(pd.Timestamp("2026-11-08"), dates.index)

    def test_no_future_sentiment(self):
        frame = sample()
        origin = 100
        known = frozen_exog(frame, origin, 10)
        changed = frame.copy()
        changed.iloc[origin + 1:, changed.columns.get_loc("ewma")] = -999
        np.testing.assert_array_equal(known, frozen_exog(changed, origin, 10))
        np.testing.assert_array_equal(model_features(frame)[:origin + 2], model_features(changed)[:origin + 2])
        np.testing.assert_array_equal(frozen_exog(frame, origin, 5, "bullish"), np.tile([.6, 1], (5, 1)))

    def test_forecast_benchmark_and_temporal_isolation(self):
        frame = sample()
        a = analyze(frame, "demo", 5)
        self.assertEqual(set(a["forecasts"]), {"ARIMA", "SARIMAX", "bearish", "neutral", "bullish"})
        self.assertEqual(len(a["forecasts"]["ARIMA"]), 5)
        self.assertEqual(len(a["ablation"]), 3)
        origins = {(row["origin"], row["date"]) for row in a["rows"] if row["horizon"] == 5 and row["model"] == "Naive"}
        for name in ("ARIMA", "SARIMAX"):
            other = {(r["origin"], r["date"]) for r in a["rows"] if r["horizon"] == 5 and r["model"] == name}
            self.assertEqual(origins, other)
        origin = min(row["origin"] for row in a["rows"])
        changed = frame.copy()
        changed.loc[changed.index > origin, "ewma"] = -999
        changed.loc[changed.index > origin, "has_sentiment"] = 1
        b = analyze(changed, "demo", 5)
        for result in (a,b):
            json.dumps(result, allow_nan=False)
        first = lambda result: [row["prediction"] for row in result["rows"] if row["origin"] == origin]
        np.testing.assert_allclose(first(a), first(b))
        self.assertTrue(all(row["lower"] <= row["prediction"] <= row["upper"]
                            for row in a["rows"] if row["model"] != "Naive"))

    def test_evaluation_metric_math(self):
        results = metric([{"actual": 100, "prediction": 90, "origin_close": 80},
                          {"actual": 100, "prediction": 110, "origin_close": 100}])
        self.assertEqual(results, {"mae": 10, "rmse": 10, "mape": 10, "direction": 50, "n": 2})


if __name__ == "__main__":
    unittest.main()
