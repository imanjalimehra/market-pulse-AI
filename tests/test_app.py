import csv
from io import BytesIO, StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time
import unittest

try:
    from app import PAGES, create_app
    from pipelines.nlp import MODEL
except ModuleNotFoundError as error:
    if error.name not in ("flask", "sqlalchemy", "dotenv"):
        raise
    raise unittest.SkipTest(f"Application dependencies unavailable: {error.name}") from error


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.app = create_app(Path(cls.tmp.name) / "test.sqlite3")
        cls.app.testing = True
        cls.client = cls.app.test_client()
        response = cls.client.get("/")
        pattern = rb'<meta name="marketpulse-token" content="([^"]+)"'
        cls.header = {"X-MarketPulse": re.search(pattern, response.data).group(1).decode()}

    @classmethod
    def tearDownClass(cls):
        workbench = cls.app.extensions["marketpulse"]
        workbench.executor.shutdown(wait=True)
        workbench.store.engine.dispose()
        cls.tmp.cleanup()

    def test_all_pages_and_local_plotly(self):
        for page in PAGES:
            with self.subTest(page=page):
                result = self.client.get("/" + page)
                self.assertEqual(result.status_code, 200)
                self.assertIn(PAGES[page][0].replace("&", "&amp;").encode(), result.data)
        self.assertIn(b"plotly.js", self.client.get("/assets/plotly.js").data[:1000].lower())
        self.assertEqual(self.client.get("/missing").status_code, 404)

    def test_data_filters_peer_and_empty_real_mode(self):
        result = self.client.get("/api/data?company=reliance&period=6m&peer=tcs&q=quarterly").json
        self.assertGreater(len(result["market"]), 100)
        self.assertGreater(len(result["comparison"]), 100)
        self.assertEqual(result["mode"], "demo")
        self.assertTrue(all("quarterly" in row["text"].lower() for row in result["news"]))
        self.assertEqual(self.client.get("/api/data?company=unknown").status_code, 400)
        empty = self.client.get("/api/data?mode=real&company=sbi").json
        self.assertEqual(empty["market"], [])
        self.assertEqual(empty["news"], [])

    def test_csv_import_cache_and_export(self):
        payload = b"published,headline,source\n2026-06-01T13:00:00+05:30,TCS expands its services,Private sample\n"
        for _ in range(2):
            result = self.client.post("/api/import?mode=real&company=tcs",
                                      data={"file": (BytesIO(payload), "sample.csv")}, headers=self.header)
            self.assertEqual(result.status_code, 200)
        workbench = self.app.extensions["marketpulse"]
        raw = workbench.store.get_content("tcs")
        self.assertEqual(len(raw), 1)
        self.assertEqual(workbench.store.predict(raw, MODEL), [])
        download = self.client.get("/api/export/news?mode=real&company=tcs")
        row = next(csv.DictReader(StringIO(download.data.decode())))
        self.assertEqual(row["dataset_mode"], "real")
        self.assertEqual(row["source"], "Private sample")
        market = self.client.get("/api/export/market")
        self.assertIn(b"adjusted_close", market.data.splitlines()[0])

    def test_post_validation_and_demo_playground(self):
        endpoint = "/api/playground"
        self.assertEqual(self.client.post(endpoint, json={"text":"growth"}).status_code, 403)
        self.assertEqual(self.client.post(endpoint, json=["growth"], headers=self.header).status_code, 400)
        result = self.client.post(endpoint, json={"text":"The company reports strong revenue growth."}, headers=self.header)
        self.assertEqual(result.json["result"]["label"], "positive")
        self.assertEqual(result.json["result"]["model"], "Demo lexicon")

    def test_forecast_job_persistence_and_exports(self):
        path = "/api/forecast?period=6m&horizon=5"
        response = self.client.post(path, headers=self.header)
        self.assertEqual(response.status_code, 200)
        for _ in range(200):
            payload = self.client.get(path).json
            if payload["job"]["state"] != "running":
                break
            time.sleep(.05)
        self.assertEqual(payload["job"]["state"], "done", payload["job"])
        self.assertEqual(len(payload["result"]["dates"]), 5)
        other = self.client.get("/api/forecast?period=6m&horizon=10").json
        self.assertEqual(len(other["result"]["dates"]), 10)
        self.assertIn(b"SARIMAX", self.client.get("/api/export/metrics").data)
        self.assertIn(b"bullish", self.client.get("/api/export/forecast").data)
        self.assertIn(b"origin_close", self.client.get("/api/export/backtest").data)
        restored = create_app(Path(self.tmp.name) / "test.sqlite3")
        self.assertEqual(restored.test_client().get(path).json["result"]["dates"], payload["result"]["dates"])
        restored.extensions["marketpulse"].executor.shutdown(wait=True)
        restored.extensions["marketpulse"].store.engine.dispose()
