import os

import numpy as np
import pandas as pd

from config import IST


def prepare_prices(frame):
    required = ["date", "open", "high", "low", "close", "volume"]
    if not set(required).issubset(frame.columns):
        raise ValueError("Prices require date, open, high, low, close and volume columns.")
    df = frame.reindex(columns=required + ["adjusted_close"]).copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    for column in required[1:] + ["adjusted_close"]:
        df[column] = pd.to_numeric(df[column], errors="coerce").replace([np.inf, -np.inf], np.nan)
    df = df.dropna(subset=required).sort_values("date").drop_duplicates("date", keep="last")
    valid = (
        (df[["open", "high", "low", "close"]] > 0).all(axis=1)
        & (df["low"] <= df[["open", "close"]].min(axis=1))
        & (df["high"] >= df[["open", "close"]].max(axis=1))
        & (df["volume"] >= 0)
    )
    df = df.loc[valid].copy()
    df["adjusted_close"] = df["adjusted_close"].where(df["adjusted_close"] > 0)
    if df.empty:
        raise ValueError("No valid price rows found.")
    return df.set_index("date")


def indicators(prices):
    df = prices.copy()
    close = df["close"]
    df["return"] = close.pct_change()
    df["cumulative_return"] = close / close.iloc[0] - 1
    df["sma20"] = close.rolling(20).mean()
    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["volatility"] = df["return"].rolling(20).std() * np.sqrt(252)
    delta = close.diff()
    gains = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    losses = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    df["rsi"] = (100 * gains / (gains + losses)).mask((gains == 0) & (losses == 0), 50)
    df["macd"] = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    sd = close.rolling(20).std()
    df["upper"], df["lower"] = df["sma20"] + 2 * sd, df["sma20"] - 2 * sd
    df["volume_change"] = df["volume"].pct_change().replace([np.inf, -np.inf], np.nan)
    df["drawdown"] = close / close.cummax() - 1
    df["return_lag1"] = df["return"].shift(1)
    return df


def exchange_sessions(start, end):
    """Return known sessions in an optional override, otherwise the XBOM proxy."""
    path = os.getenv("MARKETPULSE_SESSIONS")
    if path:
        sessions = pd.read_csv(path, dtype={"close_time": str})
        sessions["date"] = pd.to_datetime(sessions["date"], format="%Y-%m-%d")
        sessions = sessions.set_index("date").sort_index()
        if (sessions.empty or not sessions.index.is_unique or not
                sessions["close_time"].str.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d").fillna(False).all()):
            raise ValueError("NSE sessions CSV requires unique dates and HH:MM close times.")
        return sessions.loc[start:end, "close_time"]
    if start.year == 2026:
        # NSE/CMTR/71775 and the exchange holiday page give the 2026 schedule.
        holidays = pd.to_datetime([
            "2026-01-15", "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31",
            "2026-04-03", "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26",
            "2026-09-14", "2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25",
        ])
        dates = pd.bdate_range(start, min(end, pd.Timestamp("2026-12-31"))).difference(holidays)
        sessions = pd.Series("15:30", index=dates, dtype=object)
        special = pd.Timestamp("2026-11-08")
        if start <= special <= end:
            # Cash market continuous trading end, used as the news cutoff.
            sessions.loc[special] = "15:20"
        if len(sessions) >= 10 or end.year == 2026:
            return sessions.sort_index()
    import exchange_calendars as calendars

    proxy_start = pd.Timestamp("2027-01-01") if start.year == 2026 else start
    calendar = calendars.get_calendar("XBOM", start=proxy_start, end=end)
    dates = calendar.sessions_in_range(proxy_start, end)
    proxy = pd.Series("15:30", index=dates, dtype=object)
    return pd.concat([sessions, proxy]).sort_index() if start.year == 2026 else proxy


def closing_times(dates, mode):
    cutoffs = pd.Series("15:30", index=dates)
    if mode == "real" and pd.Timestamp("2026-11-08") in dates:
        cutoffs.loc["2026-11-08"] = "15:20"
    if mode == "real" and os.getenv("MARKETPULSE_SESSIONS"):
        overrides = exchange_sessions(dates[0], dates[-1])
        if not dates.isin(overrides.index).all():
            raise ValueError("NSE sessions CSV is missing a historical price session.")
        cutoffs.update(overrides)
    labels = dates.strftime("%Y-%m-%d") + " " + cutoffs.to_numpy()
    return pd.DatetimeIndex(pd.to_datetime(labels)).tz_localize(IST).tz_convert("UTC")


def future_dates(last, horizon, mode):
    first = last + pd.Timedelta(days=1)
    if mode == "demo":
        return pd.bdate_range(first, periods=horizon)
    sessions = exchange_sessions(first, last + pd.Timedelta(days=75)).index
    if len(sessions) < horizon:
        raise ValueError("The exchange calendar does not cover the selected forecast horizon.")
    return sessions[:horizon]


def aggregate(prices, scored, mode):
    df = indicators(prices)
    closes = closing_times(df.index, mode)
    daily = pd.DataFrame(index=df.index)
    counts = ["count", "articles", "social", "positive_count", "negative_count", "neutral_count"]
    daily[counts] = 0
    daily[["sentiment", "sentiment_volatility"]] = np.nan
    aligned = scored.copy()
    aligned["session"] = pd.NaT
    if not scored.empty:
        times = pd.to_datetime(scored["published"], utc=True)
        offset = closes.searchsorted(times)
        first_day = df.index[0].tz_localize(IST).tz_convert("UTC")
        keep = (offset < len(df)) & (times >= first_day)
        aligned.loc[keep, "session"] = df.index[offset[keep]]
        groups = aligned.dropna(subset=["session"]).groupby("session")
        daily.update(groups["score"].agg(sentiment="mean", sentiment_volatility="std"))
        daily.update(groups.size().rename("count"))
        daily.update(groups["kind"].agg(articles=lambda s: s.eq("news").sum(), social=lambda s: s.eq("x").sum()))
        for label in ("positive", "negative", "neutral"):
            daily.update(groups["label"].agg(lambda s: s.eq(label).sum()).rename(label + "_count"))
    for label in ("positive", "negative", "neutral"):
        daily[label + "_share"] = daily[label + "_count"] / daily["count"].replace(0, np.nan)
    daily["has_sentiment"] = daily["count"].gt(0).astype(int)
    daily["sentiment_rolling"] = daily["sentiment"].rolling(10, min_periods=1).mean()
    # A missing observation has a separate indicator and never becomes a neutral label.
    daily["ewma"] = daily["sentiment"].ewm(span=7, adjust=False, ignore_na=True).mean()
    daily["sentiment_lag1"] = daily["sentiment"].shift(1)
    daily["news_lag1"] = daily["count"].shift(1)
    return df.join(daily), aligned


def lag_correlations(features):
    values = []
    for lag in range(1, 11):
        sample = pd.concat(
            [features["sentiment"].rename("sentiment"), features["return"].shift(-lag)], axis=1
        ).dropna()
        varied = len(sample) >= 5 and sample.nunique().min() > 1
        values.append({
            "lag": lag, "n": len(sample),
            "pearson": float(sample.corr().iloc[0, 1]) if varied else None,
            "spearman": float(sample.corr(method="spearman").iloc[0, 1]) if varied else None,
        })
    return values
