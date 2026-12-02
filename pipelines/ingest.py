import csv
import os
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from io import StringIO
from urllib.parse import urlsplit

import pandas as pd
import requests
from defusedxml import ElementTree
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import COMPANIES, IST
from pipelines.features import prepare_prices
from pipelines.nlp import clean, content_key


def public_link(value):
    value = str(value or "").strip()
    try:
        url = urlsplit(value)
        if url.scheme in ("https", "http") and url.hostname and not url.username and not url.password:
            return value
    except ValueError:
        pass
    return ""


def relevant(company, text):
    _, candidates, aliases = COMPANIES[company]
    words = aliases + tuple(symbol.split(".")[0].lower() for symbol in candidates)
    return any(re.search(r"\b" + re.escape(word) + r"\b", text, re.I) for word in words)


def normalize(record, company, verify_company=True):
    headline = clean(record.get("headline"))
    body = clean(record.get("text"))
    text = " ".join(dict.fromkeys(value for value in (headline, body) if value))
    if not text or (verify_company and not relevant(company, text)):
        raise ValueError("Missing text or no matching company mention.")
    published = pd.Timestamp(record.get("published"))
    if pd.isna(published) or published.tzinfo is None or published > pd.Timestamp.now(tz="UTC"):
        raise ValueError("Publication must be a nonfuture timestamp with a UTC offset.")
    kind = (record.get("kind") or "news").strip().lower()
    if kind not in ("news", "x"):
        raise ValueError("Content kind must be news or x.")
    text = text[:6000]
    return {
        "headline": (headline or body)[:350], "text": text, "digest": content_key(text),
        "published": published.tz_convert("UTC").isoformat(timespec="microseconds"),
        "source": (clean(record.get("source")) or "CSV import")[:100], "kind": kind,
        "url": public_link(record.get("url")),
    }


def csv_content(raw, company):
    try:
        reader = csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        columns = set(reader.fieldnames or [])
        if "published" not in columns or not columns.intersection(("headline", "text")):
            raise ValueError("CSV needs published and at least one of headline or text.")
        records, errors = {}, []
        for index, row in enumerate(reader, start=2):
            if index > 10001:
                raise ValueError("CSV may contain up to 10,000 records.")
            try:
                if row.get("company") and row["company"].strip().casefold() not in {
                    company, COMPANIES[company][0].casefold(), *[symbol.casefold() for symbol in COMPANIES[company][1]]
                }:
                    raise ValueError("Company column does not match the selected company.")
                record = normalize(row, company)
                records.setdefault(record["digest"], record)
            except (ValueError, TypeError, OverflowError) as error:
                if len(errors) < 8:
                    errors.append(f"Row {index}: {error}")
        if not records:
            raise ValueError("No matching valid rows. " + " ".join(errors))
        return list(records.values()), errors
    except (UnicodeError, csv.Error) as error:
        raise ValueError("Upload a valid UTF-8 CSV.") from error


def http():
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(
        total=2, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504),
        respect_retry_after_header=False,
    )))
    return session


def fetch_prices(company):
    import yfinance as yf

    for ticker in COMPANIES[company][1]:
        for attempt in range(2):
            try:
                listing = yf.Ticker(ticker)
                raw = listing.history(period="5y", interval="1d", auto_adjust=False, timeout=9, raise_errors=True)
                metadata = listing.history_metadata
                if (raw.empty or metadata.get("symbol", ticker) != ticker or
                        metadata.get("currency") != "INR" or metadata.get("instrumentType") != "EQUITY"):
                    continue
                today = pd.Timestamp.now(tz=IST).normalize().tz_localize(None)
                index = raw.index
                if index.tz is not None:
                    index = index.tz_convert(IST).tz_localize(None)
                raw.index = index
                # A full prior session is required even if the provider publishes an intraday daily bar.
                raw = raw.loc[raw.index.normalize() < today]
                raw = raw.rename_axis("date").reset_index().rename(columns={
                    "Open": "open", "High": "high", "Low": "low", "Close": "close",
                    "Adj Close": "adjusted_close", "Volume": "volume",
                })
                return prepare_prices(raw), ticker
            except Exception:
                if attempt == 0:
                    time.sleep(0.6)
    raise ValueError("No validated INR equity history was returned by Yahoo Finance. Cached prices remain available.")


def rss_records(company, feeds):
    records = []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    with http() as session:
        for feed in feeds:
            if not public_link(feed).startswith("https://"):
                raise ValueError("Configured RSS feeds must use HTTPS.")
            with session.get(feed, timeout=(4, 8), stream=True) as response:
                response.raise_for_status()
                buffer = bytearray()
                for chunk in response.iter_content(32768):
                    buffer.extend(chunk)
                    if len(buffer) > 2_000_000:
                        raise ValueError("Configured RSS feed exceeds 2 MB.")
            root = ElementTree.fromstring(buffer)
            source = root.findtext("channel/title") or root.findtext("a:title", namespaces=ns) or "RSS"
            for node in root.findall(".//item") + root.findall("a:entry", ns):
                date = node.findtext("pubDate") or node.findtext("a:published", namespaces=ns) or node.findtext("a:updated", namespaces=ns)
                link = node.find("a:link", ns)
                try:
                    try:
                        date = parsedate_to_datetime(date)
                    except (TypeError, ValueError):
                        pass
                    records.append(normalize({
                        "headline": node.findtext("title") or node.findtext("a:title", namespaces=ns),
                        "text": node.findtext("description") or node.findtext("a:summary", namespaces=ns),
                        "published": date, "url": node.findtext("link") or (link.get("href") if link is not None else ""),
                        "source": source, "kind": "news",
                    }, company))
                except (ValueError, TypeError, OverflowError):
                    continue
    return records


def x_records(company, token):
    name, _, aliases = COMPANIES[company]
    query = "(" + " OR ".join(f'"{word}"' for word in (name,) + aliases[:2]) + ") lang:en -is:retweet"
    with http() as session:
        response = session.get(
            "https://api.x.com/2/tweets/search/recent",
            headers={"Authorization": f"Bearer {token}"},
            params={"query": query, "max_results": 50, "tweet.fields": "created_at"}, timeout=(4, 10),
        )
        response.raise_for_status()
        data = response.json()
    records = []
    for post in data.get("data", []):
        try:
            records.append(normalize({
                "text": post["text"], "published": post["created_at"], "source": "X",
                "kind": "x", "url": "https://x.com/i/web/status/" + post["id"],
            }, company))
        except (KeyError, TypeError, ValueError):
            continue
    return records
