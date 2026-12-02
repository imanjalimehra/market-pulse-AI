import csv
import hmac
import logging
import math
import os
from io import StringIO
from pathlib import Path
from tempfile import gettempdir
from secrets import token_urlsafe

import pandas as pd
from dotenv import load_dotenv
from flask import Flask, Response, abort, jsonify, render_template, request
from plotly.offline import get_plotlyjs

from config import COMPANIES, HORIZONS, PERIODS, ROOT

from pipelines.features import lag_correlations
from pipelines.ingest import csv_content
from pipelines.nlp import DEMO_MODEL, LABELS, MODEL, clean, content_key, demo_scores, finbert_scores
from services.store import Store, frame_records
from services.workbench import Workbench

PAGES = {
    "overview": ("Market Overview", "pulse"),
    "sentiment": ("Sentiment Intelligence", "wave"),
    "forecast": ("Stock Forecasting", "forecast"),
    "performance": ("Model Performance Lab", "flask"),
    "drivers": ("Market Drivers & Analytics", "bars"),
    "news": ("News Explorer", "sheet"),
    "methodology": ("Methodology", "book"),
}


def create_app(database=None):
    load_dotenv(ROOT / ".env")
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
    hosts = os.getenv("MARKETPULSE_TRUSTED_HOSTS", "127.0.0.1,localhost,[::1]").split(",")
    database_dir = ROOT / "instance"
    if os.getenv("VERCEL") == "1":
        database_dir = Path(gettempdir()) / "marketpulse"
        hosts.extend(os.environ.get(name, "") for name in (
            "VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"
        ))
    app.config["TRUSTED_HOSTS"] = [host.strip() for host in hosts if host.strip()]
    store = Store(database or database_dir / "marketpulse.sqlite3")
    workbench = Workbench(store)
    app.extensions["marketpulse"] = workbench
    csrf = token_urlsafe(32)

    @app.before_request
    def validate_write():
        if request.method == "POST" and not hmac.compare_digest(request.headers.get("X-MarketPulse", ""), csrf):
            abort(403)

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.errorhandler(ValueError)
    def bad_request(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(500)
    def http_error(error):
        messages = {400: "Invalid request.", 403: "Reload the page and try again.",
                    404: "This page or result could not be found.", 413: "Upload limit is 5 MB.",
                    500: "Unexpected error. See the local application log."}
        message = messages[error.code]
        if request.path.startswith("/api/"):
            return jsonify(error=message), error.code
        return render_template("error.html", message=message), error.code

    @app.get("/")
    @app.get("/<page>")
    def dashboard(page="overview"):
        if page not in PAGES:
            abort(404)
        return render_template("dashboard.html", page=page, pages=PAGES, company_list=COMPANIES, csrf=csrf)

    @app.get("/assets/plotly.js")
    def plotly():
        response = Response(get_plotlyjs(), mimetype="application/javascript")
        response.cache_control.public = True
        response.cache_control.max_age = 86400
        return response

    def selection():
        mode, company, period = [request.args.get(key, default) for key, default in (
            ("mode", "demo"), ("company", "reliance"), ("period", "6m"))]
        if mode not in ("demo", "real") or company not in COMPANIES or period not in PERIODS:
            raise ValueError("Choose a valid company, data mode and period.")
        return mode, company, period

    def horizon_from_request():
        value = request.args.get("horizon", "5")
        if value not in {str(horizon) for horizon in HORIZONS}:
            raise ValueError("Horizon must be 1, 5 or 10 sessions.")
        return int(value)

    @app.get("/api/data")
    def analytics():
        mode, company, period = selection()
        data = workbench.dataset(mode, company, period)
        market = data.market
        raw = data.unscored
        coverage = [] if raw.empty else [raw["published"].min(), raw["published"].max()]
        filtered, sources, topic_options = news_filter(data)
        page = max(1, request.args.get("page", 1, type=int))
        total_pages = max(1, math.ceil(len(filtered) / 12))
        page = min(page, total_pages)
        last = {} if market.empty else frame_records(market.tail(1).reset_index())[0]
        distribution = {label: int(data.news["label"].eq(label).sum()) for label in LABELS}
        correlations, matrix, week = [], {}, []
        if not market.empty:
            correlations = lag_correlations(market)
            columns = ["sentiment", "ewma", "return", "volatility", "count", "volume"]
            matrix = market[columns].corr().to_json()
            weekly = market.resample("W-FRI").agg(
                count=("count", "sum"), positive=("positive_count", "sum"),
                negative=("negative_count", "sum"), neutral=("neutral_count", "sum"),
            )
            weekly["sentiment"] = (market["sentiment"].mul(market["count"]).resample("W-FRI")
                                   .sum(min_count=1).div(weekly["count"].replace(0, float("nan"))))
            week = frame_records(weekly.rename_axis("date").reset_index())
        comparison = []
        peer = request.args.get("peer")
        if peer and peer in COMPANIES and peer != company:
            peer_data = workbench.dataset(mode, peer, period)
            if not peer_data.market.empty and not market.empty:
                common = market.index.intersection(peer_data.market.index)
                if len(common) > 1:
                    comparison = frame_records(pd.DataFrame({
                        "selected": market.loc[common, "close"] / market.loc[common[0], "close"] - 1,
                        "peer": peer_data.market.loc[common, "close"] / peer_data.market.loc[common[0], "close"] - 1,
                        "selected_ewma": market.loc[common, "ewma"],
                        "peer_ewma": peer_data.market.loc[common, "ewma"],
                    }).rename_axis("date").reset_index())
        return jsonify(
            metadata=data.metadata, mode=mode, coverage=coverage, latest=last,
            market=frame_records(market.rename_axis("date").reset_index()) if not market.empty else [],
            distribution=distribution, average=None if data.news.empty else float(data.news["score"].mean()),
            topics=data.topics, keywords=data.keywords, source_counts=raw["source"].value_counts().to_dict(),
            lag=correlations, correlation=matrix, weekly=week, comparison=comparison,
            news=frame_records(filtered.iloc[12 * (page - 1):12 * page]),
            recent=frame_records(data.news.sort_values("published", ascending=False).head(4)),
            tone_headlines={label: frame_records(data.news.loc[data.news["label"].eq(label)]
                                                 .sort_values("published", ascending=False).head(4))
                            for label in ("positive", "negative")},
            count=len(filtered), total_pages=total_pages, page=page, sources=sources, topic_options=topic_options,
            insights=insights(data, correlations),
        )

    @app.get("/api/forecast")
    @app.post("/api/forecast")
    def forecast():
        mode, company, period = selection()
        horizon = horizon_from_request()
        dataset = workbench.dataset(mode, company, period)
        key = dataset.key
        result = store.run(key)
        if request.method == "POST" and result is None:
            if len(dataset.market) < 85:
                raise ValueError("Training needs at least 85 observed sessions. Select six months or more.")
            workbench.schedule(key, lambda update: workbench.train(dataset, mode, update))
        return jsonify(result=for_horizon(result, horizon), job=workbench.status(key))

    @app.get("/api/status")
    def status():
        _, company, _ = selection()
        return jsonify(refresh=workbench.status(f"refresh:{company}"), score=workbench.status(f"score:{company}"))

    @app.post("/api/refresh")
    @app.post("/api/score")
    def refresh_or_score():
        mode, company, _ = selection()
        if mode != "real":
            raise ValueError("Switch to historical mode to refresh or score imported data.")
        is_refresh = request.path.endswith("/refresh")
        kind = "refresh" if is_refresh else "score"
        task = workbench.refresh if is_refresh else workbench.score
        return jsonify(job=workbench.schedule(f"{kind}:{company}", lambda update: task(company, update)))

    @app.post("/api/import")
    def import_news():
        mode, company, _ = selection()
        upload = request.files.get("file")
        if mode != "real" or upload is None:
            raise ValueError("Switch to historical mode and choose a CSV file.")
        records, warnings = csv_content(upload.read(), company)
        store.save_content(company, records)
        workbench.invalidate(company)
        return jsonify(message=f"Accepted {len(records)} unique rows. Existing duplicates were skipped.", warnings=warnings)

    @app.get("/api/playground")
    @app.post("/api/playground")
    def playground():
        mode, _, _ = selection()
        if request.method == "GET":
            return jsonify(job=workbench.status(request.args.get("job", "")))
        payload = request.get_json(silent=True) or {}
        raw = payload.get("text") if isinstance(payload, dict) else None
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 2000 or not clean(raw):
            raise ValueError("Enter a financial headline or paragraph between 1 and 2,000 characters.")
        text = clean(raw)
        model, classify = (DEMO_MODEL, demo_scores) if mode == "demo" else (MODEL, finbert_scores)
        key = content_key(text)
        if mode == "demo":
            return jsonify(result={**next(demo_scores([text])), "model": model})
        def task(update):
            update("Running FinBERT on CPU")
            try:
                result = store.predict([{"digest": key, "text": text}], model, classify)[0]
            except Exception as error:
                logging.warning("FinBERT playground unavailable (%s)", type(error).__name__)
                raise ValueError("FinBERT is unavailable. Install the optional dependencies and allow the first model download.") from error
            return {**{column: result[column] for column in (*LABELS, "score", "label")}, "model": model}
        job = "playground:" + token_urlsafe(18)
        workbench.schedule(job, task)
        return jsonify(id=job)

    @app.get("/api/export/<kind>")
    def export(kind):
        mode, company, period = selection()
        data = workbench.dataset(mode, company, period)
        if kind == "market":
            records = frame_records(data.market.rename_axis("date").reset_index())
        elif kind == "news":
            records = frame_records(news_filter(data)[0])
        elif kind == "template":
            records = [{key: "" for key in ("published", "headline", "text", "company", "source", "kind", "url")}]
        elif kind in ("backtest", "metrics", "forecast"):
            horizon = horizon_from_request()
            result = for_horizon(store.run(data.key), horizon)
            if result is None:
                raise ValueError("Train the selected model window before exporting.")
            if kind == "metrics":
                records = result["metrics"] + [
                    {"model": "Same-order control", **row} for row in result["ablation"]
                ]
            elif kind == "forecast":
                records = [
                    {"scenario_or_model": model, "date": day, "prediction": row[0], "lower": row[1], "upper": row[2]}
                    for model, values in result["forecasts"].items() for day, row in zip(result["dates"], values, strict=True)
                ]
            else:
                records = result["rows"]
        else:
            abort(404)
        if kind != "template":
            records = [{"dataset_mode": mode, "company": company, **record} for record in records]
        output = StringIO()
        if records:
            writer = csv.DictWriter(output, fieldnames=list(dict.fromkeys(key for row in records for key in row)))
            writer.writeheader()
            for record in records:
                writer.writerow({key: csv_cell(value) for key, value in record.items()})
        return Response(output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{mode}-{company}-{kind}.csv"'})

    return app


def for_horizon(result, horizon):
    if result is None:
        return None
    return {**result, "dates": result["dates"][:horizon],
            "forecasts": {name: rows[:horizon] for name, rows in result["forecasts"].items()}}


def csv_cell(value):
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def news_filter(data):
    df = data.unscored.copy()
    scored = data.news
    result_columns = ["digest", "label", "score", *LABELS, "topic"]
    df = df.drop(columns=[column for column in result_columns[1:] if column in df], errors="ignore")
    df = df.merge(scored[result_columns], on="digest", how="left")
    sources = sorted(df["source"].unique())
    options = sorted(scored["topic"].unique())
    q = request.args.get("q", "").strip()[:200]
    if q:
        df = df.loc[(df["headline"] + " " + df["text"]).str.contains(q, case=False, regex=False)]
    for column in ("source", "topic", "label", "kind"):
        value = request.args.get(column, "")
        if value:
            df = df.loc[df[column].eq(value)]
    local = pd.to_datetime(df["published"], utc=True).dt.tz_convert("Asia/Kolkata").dt.strftime("%Y-%m-%d")
    for key, compare in (("from", local.ge), ("to", local.le)):
        value = request.args.get(key, "")
        if value:
            if not pd.notna(pd.to_datetime(value, format="%Y-%m-%d", errors="coerce")) or len(value) != 10:
                raise ValueError("Use valid date filters.")
            df = df.loc[compare(value).reindex(df.index)]
    sort = request.args.get("sort")
    if sort == "score":
        df = df.sort_values(["score", "published"], ascending=[False, False], na_position="last")
    else:
        df = df.sort_values("published", ascending=sort == "oldest")
    return df, sources, options


def insights(data, correlations):
    if data.market.empty:
        return []
    df = data.market
    result = [f"Maximum drawdown in this window was {df['drawdown'].min():.1%}."]
    paired = df.dropna(subset=["sentiment", "return"])
    if not paired.empty:
        last = paired.iloc[-1]
        if abs(last["sentiment"]) >= 0.15 and (last["sentiment"] > 0) != (last["return"] > 0):
            result.append(f"On {paired.index[-1]:%d %b}, sentiment ({last['sentiment']:+.2f}) and the close-to-close return ({last['return']:+.2%}) moved in opposite directions.")
        prior = paired["sentiment"].iloc[:-1].tail(20)
        if len(prior) >= 10 and prior.std() > 0:
            z = (last["sentiment"] - prior.mean()) / prior.std()
            if abs(z) >= 2:
                result.append(f"The latest scored session was {abs(z):.1f} standard deviations from the prior 20 scored sessions.")
    if correlations and correlations[0]["pearson"] is not None:
        one = correlations[0]
        result.append(f"Next-session return correlation was {one['pearson']:+.2f} across {one['n']} paired observations.")
    return result


app = create_app()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "8000")))
