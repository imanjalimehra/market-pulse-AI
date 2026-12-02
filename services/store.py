import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import JSON, Column, Float, Integer, MetaData, String, Table, create_engine, event, select
from sqlalchemy.dialects.sqlite import insert

from config import COMPANIES

meta = MetaData()
companies = Table("companies", meta, Column("key", String, primary_key=True), Column("name", String, nullable=False))
prices = Table("stock_prices", meta,
               Column("company", String, primary_key=True), Column("date", String, primary_key=True),
               *[Column(column, Float) for column in ("open", "high", "low", "close", "adjusted_close", "volume")])
items = Table("content", meta,
              Column("company", String, primary_key=True), Column("digest", String, primary_key=True),
              Column("published", String, index=True), Column("kind", String), Column("payload", JSON))
scores = Table("sentiment_predictions", meta,
               Column("digest", String, primary_key=True), Column("model", String, primary_key=True),
               Column("payload", JSON))
daily = Table("daily_sentiment", meta,
              Column("dataset", String, primary_key=True), Column("date", String, primary_key=True),
              Column("payload", JSON))
features = Table("engineered_features", meta,
                 Column("dataset", String, primary_key=True), Column("date", String, primary_key=True),
                 Column("payload", JSON))
runs = Table("forecast_runs", meta,
             Column("key", String, primary_key=True), Column("created", String), Column("payload", JSON))
evaluations = Table("model_evaluations", meta,
                    Column("run", String, primary_key=True), Column("model", String, primary_key=True),
                    Column("horizon", Integer, primary_key=True), Column("payload", JSON))
refreshes = Table("refresh_logs", meta, Column("id", Integer, primary_key=True),
                  Column("company", String, index=True), Column("time", String),
                  Column("status", String), Column("detail", String), Column("ticker", String))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def frame_records(frame):
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def upsert(connection, table, rows):
    if not rows:
        return
    statement = insert(table)
    primary = [column.name for column in table.primary_key]
    connection.execute(statement.on_conflict_do_update(
        index_elements=primary,
        set_={column.name: statement.excluded[column.name] for column in table.columns if column.name not in primary},
    ), rows)


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine("sqlite:///" + str(path), connect_args={"timeout": 30})

        @event.listens_for(self.engine, "connect")
        def sqlite_settings(connection, _):
            connection.execute("PRAGMA journal_mode=WAL")

        meta.create_all(self.engine)
        with self.engine.begin() as db:
            upsert(db, companies, [{"key": key, "name": value[0]} for key, value in COMPANIES.items()])

    def save_prices(self, company, frame, ticker):
        data = frame.rename_axis("date").reset_index()
        data["date"] = data["date"].dt.strftime("%Y-%m-%d")
        with self.engine.begin() as db:
            upsert(db, prices, [{"company": company, **row} for row in frame_records(data)])
            db.execute(refreshes.insert().values(company=company, time=now(), status="success", detail="Yahoo Finance", ticker=ticker))

    def get_prices(self, company):
        with self.engine.connect() as db:
            frame = pd.read_sql(select(prices).where(prices.c.company == company).order_by(prices.c.date), db)
            status = db.execute(select(refreshes).where(
                refreshes.c.company == company, refreshes.c.status == "success"
            ).order_by(refreshes.c.id.desc()).limit(1)).mappings().first()
        return frame, dict(status) if status else {}

    def log(self, company, status, detail):
        with self.engine.begin() as db:
            db.execute(refreshes.insert().values(company=company, time=now(), status=status, detail=detail))

    def save_content(self, company, records):
        with self.engine.begin() as db:
            db.execute(insert(items).on_conflict_do_nothing(), [
                {"company": company, "digest": row["digest"], "published": row["published"], "kind": row["kind"], "payload": row}
                for row in records
            ]) if records else None

    def get_content(self, company):
        with self.engine.connect() as db:
            return list(db.execute(select(items.c.payload).where(items.c.company == company)
                                   .order_by(items.c.published.desc())).scalars())

    def predict(self, records, model, classifier=None):
        keys = {row["digest"]: row["text"] for row in records}
        cached = {}
        with self.engine.connect() as db:
            keys_list = list(keys)
            for start in range(0, len(keys_list), 500):
                statement = select(scores.c.digest, scores.c.payload).where(
                    scores.c.model == model, scores.c.digest.in_(keys_list[start:start + 500]))
                cached.update(db.execute(statement).all())
        missing = [key for key in keys if key not in cached]
        if missing and classifier is not None:
            generated = dict(zip(missing, classifier([keys[key] for key in missing]), strict=True))
            with self.engine.begin() as db:
                upsert(db, scores, [{"digest": key, "model": model, "payload": value} for key, value in generated.items()])
            cached.update(generated)
        return [{**row, **cached[row["digest"]]} for row in records if row["digest"] in cached]

    def save_features(self, key, frame):
        daily_columns = [column for column in frame if column in ("count", "articles", "social", "ewma", "sentiment")
                         or "sentiment" in column or column.endswith(("_count", "_share"))]
        with self.engine.begin() as db:
            for table, data in ((features, frame), (daily, frame[daily_columns])):
                view = data.rename_axis("date").reset_index()
                view["date"] = view["date"].dt.strftime("%Y-%m-%d")
                rows = [{"dataset": key, "date": row.pop("date"), "payload": row} for row in frame_records(view)]
                upsert(db, table, rows)

    def save_run(self, key, payload):
        # Reject NaN/Infinity so the run always serializes to valid JSON.
        json.dumps(payload, allow_nan=False)
        with self.engine.begin() as db:
            upsert(db, runs, [{"key": key, "created": now(), "payload": payload}])
            metrics = payload["metrics"] + [{"model": "Same-order control", **row} for row in payload["ablation"]]
            upsert(db, evaluations, [{"run": key, "model": row["model"], "horizon": row["horizon"], "payload": row}
                                     for row in metrics])

    def run(self, key):
        with self.engine.connect() as db:
            return db.execute(select(runs.c.payload).where(runs.c.key == key)).scalar_one_or_none()
