import numpy as np
import pandas as pd

from pipelines.features import prepare_prices

THEMES = {
    "Quarterly earnings": ("profit revenue margin quarterly results", "analysts review quarterly results and operating margin"),
    "Retail expansion": ("retail stores expansion consumer demand", "management updates retail store network plans"),
    "Capital investment": ("investment infrastructure capital spending", "the company outlines infrastructure spending priorities"),
    "Regulatory review": ("regulatory policy compliance disclosures", "market participants review compliance disclosures"),
    "Industry competition": ("market competition pricing industry share", "analysts examine competition and market share"),
}
TONE = {
    1: ("strong growth lifts outlook", "improved revenue and higher earnings support growth"),
    0: ("management shares update", "the statement describes operations for the upcoming period"),
    -1: ("weak demand puts pressure on outlook", "losses and reduced forecasts reflect a slowdown"),
}


def generate(company_index, company):
    rng = np.random.default_rng(714 + company_index)
    dates = pd.bdate_range(end="2026-06-30", periods=1260)
    signal = np.zeros(len(dates))
    for index in range(1, len(dates)):
        signal[index] = 0.51 * signal[index - 1] + rng.normal(0, 0.8)
    lagged = np.r_[0, signal[:-1]]
    close = (1060 + company_index * 120) * np.exp(np.cumsum(0.00012 + 0.0018 * lagged + rng.normal(0, 0.011, len(dates))))
    opening = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0, 0.003, len(dates)))
    prices = prepare_prices(pd.DataFrame({
        "date": dates, "open": opening, "close": close,
        "high": np.maximum(close, opening) * (1 + rng.uniform(0.002, 0.013, len(dates))),
        "low": np.minimum(close, opening) * (1 - rng.uniform(0.002, 0.013, len(dates))),
        "volume": rng.integers(3_000_000, 15_000_000, len(dates)),
    }))
    records = []
    for i in range(600, len(dates)):
        if rng.random() < 0.24:
            continue
        count = int(rng.integers(1, 4))
        day = dates[i]
        for j in range(count):
            theme = list(THEMES)[int(rng.integers(len(THEMES)))]
            keywords, detail = THEMES[theme]
            tilt = signal[i] + rng.normal(0, 0.53)
            tone = 1 if tilt > 0.32 else -1 if tilt < -0.32 else 0
            headline, explanation = TONE[tone]
            local = (day + pd.Timedelta(hours=10 + j * 3)).tz_localize("Asia/Kolkata")
            records.append({
                "headline": f"{theme} | {headline}",
                "text": f"Synthetic {company} example for {day.date()}, item {j+1}. {detail}. {keywords}. {explanation}.",
                "published": local.tz_convert("UTC").isoformat(),
                "source": ("Demo Wire", "Demo Briefing", "Demo Social")[j],
                "kind": "x" if j == 2 else "news", "url": "",
            })
    return prices, records
