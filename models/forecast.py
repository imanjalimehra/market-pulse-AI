import warnings

import numpy as np
from scipy.stats import jarque_bera
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.stattools import acf, adfuller, pacf

from pipelines.features import future_dates

NAMES = ("Naive", "ARIMA", "SARIMAX")
SCENARIOS = {"bearish": -0.6, "neutral": 0.0, "bullish": 0.6}
VERSION = "2026.11.25-2"


def model_features(frame):
    """Each target session receives predictors from the preceding close."""
    return np.column_stack([
        frame["ewma"].shift().fillna(0).to_numpy(),
        frame["has_sentiment"].shift().fillna(0).to_numpy(),
    ])


def fit_candidates(y, exog, differences):
    candidates = []
    for p, q in ((0, 0), (1, 0), (0, 1), (1, 1), (2, 0)):
        order = (p, differences, q)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if exog is None:
                fit = ARIMA(y, order=order, trend="n").fit(method_kwargs={"maxiter": 75})
            else:
                fit = SARIMAX(y, exog=exog, order=order, trend="n").fit(disp=False, maxiter=75)
        if fit.mle_retvals.get("converged") and np.isfinite(fit.aic):
            candidates.append((fit.aic, order, fit))
    if not candidates:
        raise ValueError("No candidate model converged on the initial training window.")
    _, order, fit = min(candidates, key=lambda item: item[0])
    return list(order), fit


def interval_rows(fit, horizon, exog=None):
    forecast = fit.get_forecast(steps=horizon, exog=exog)
    return np.column_stack([forecast.predicted_mean, forecast.conf_int()]).tolist()


def frozen_exog(frame, origin, horizon, scenario=None):
    row = frame.iloc[origin]
    score = row["ewma"] if np.isfinite(row["ewma"]) else 0.0
    seen = int(row["has_sentiment"])
    if scenario is not None:
        score, seen = SCENARIOS[scenario], 1
    return np.tile([score, seen], (horizon, 1))


def metric(rows):
    actual = np.array([row["actual"] for row in rows])
    error = np.array([row["prediction"] for row in rows]) - actual
    origin = np.array([row["origin_close"] for row in rows])
    return {
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt(np.square(error).mean())),
        "mape": float((np.abs(error) / actual).mean() * 100),
        "direction": float(np.mean(np.sign(error + actual - origin) == np.sign(actual - origin)) * 100),
        "n": len(rows),
    }


def analyze(frame, mode, horizon, progress=lambda message: None):
    if len(frame) < 85:
        raise ValueError("Training needs at least 85 observed sessions. Select six months or more.")
    frame = frame.tail(650)
    y = np.log(frame["close"].to_numpy())
    x = model_features(frame)
    train = int(len(frame) * 0.8)
    adf = adfuller(y[:train], autolag="AIC")
    differences = 1 if adf[1] >= 0.05 else 0
    series = np.diff(y[:train]) if differences else y[:train]
    use_sentiment = (
        frame["has_sentiment"].iloc[:train - 1].sum() >= 12
        and np.unique(x[:train, 0]).size >= 3
        and np.unique(x[:train, 1]).size >= 2
    )
    progress("Fitting ARIMA on the initial training window")
    order, arima = fit_candidates(y[:train], None, differences)
    sarimax_order, sarimax, ablation = None, None, None
    if use_sentiment:
        progress("Fitting SARIMAX with lagged sentiment")
        sarimax_order, sarimax = fit_candidates(y[:train], x[:train], differences)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            control = SARIMAX(y[:train], order=tuple(sarimax_order), trend="n").fit(disp=False, maxiter=100)
        if control.mle_retvals.get("converged"):
            ablation = control
    model_names = NAMES if use_sentiment else NAMES[:2]
    rows, ablation_rows = [], []
    horizons = (1, 5, 10)
    # Keep identical origins across models and horizons. State updates consume only observations through the origin.
    progress("Running rolling-origin backtests")
    for origin in range(train - 1, len(y) - max(horizons)):
        if origin >= train:
            arima = arima.extend(y[origin:origin + 1])
            if sarimax is not None:
                sarimax = sarimax.extend(y[origin:origin + 1], exog=x[origin:origin + 1])
            if ablation is not None:
                ablation = ablation.extend(y[origin:origin + 1])
        values = {"Naive": [[y[origin], None, None]] * 10, "ARIMA": interval_rows(arima, 10)}
        if sarimax is not None:
            values["SARIMAX"] = interval_rows(sarimax, 10, frozen_exog(frame, origin, 10))
        control_values = interval_rows(ablation, 10) if ablation is not None else None
        for step in horizons:
            target = origin + step
            if control_values is not None:
                ablation_rows.append({
                    "horizon": step, "origin_close": float(np.exp(y[origin])),
                    "actual": float(np.exp(y[target])), "prediction": float(np.exp(control_values[step - 1][0])),
                })
            for name in model_names:
                point, low, high = values[name][step - 1]
                rows.append({
                    "model": name, "horizon": step, "origin": str(frame.index[origin].date()),
                    "date": str(frame.index[target].date()), "origin_close": float(np.exp(y[origin])),
                    "actual": float(np.exp(y[target])), "prediction": float(np.exp(point)),
                    "lower": float(np.exp(low)) if low is not None else None,
                    "upper": float(np.exp(high)) if high is not None else None,
                })
    progress("Building future forecasts and diagnostics")
    # Re-filter the full series with the training-window parameters for a genuine final-origin forecast.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        final_arima = ARIMA(y, order=tuple(order), trend="n").filter(arima.params)
        final_sarimax = (
            SARIMAX(y, exog=x, order=tuple(sarimax_order), trend="n").filter(sarimax.params)
            if sarimax is not None else None
        )
    dates = list(future_dates(frame.index[-1], horizon, mode).strftime("%Y-%m-%d"))
    forecasts = {"ARIMA": np.exp(interval_rows(final_arima, horizon)).tolist()}
    if final_sarimax is not None:
        for scenario in (None, *SCENARIOS):
            forecasts[scenario or "SARIMAX"] = np.exp(
                interval_rows(final_sarimax, horizon, frozen_exog(frame, len(y) - 1, horizon, scenario))
            ).tolist()
    metrics = []
    for step in horizons:
        for name in model_names:
            sample = [row for row in rows if row["model"] == name and row["horizon"] == step]
            metrics.append({"model": name, "horizon": step, **metric(sample)})
    ablation_metrics = [{"horizon": step, **metric([row for row in ablation_rows if row["horizon"] == step])}
                        for step in horizons] if ablation_rows else []
    diagnostics = {}
    for name in model_names:
        errors = np.array([row["actual"] - row["prediction"] for row in rows
                           if row["model"] == name and row["horizon"] == 1])
        diagnostics[name] = {
            "residuals": errors.tolist(),
            "ljung_box_p": float(acorr_ljungbox(errors, lags=[min(5, len(errors) // 3)], return_df=True)["lb_pvalue"].iloc[0]),
            "jarque_bera_p": float(jarque_bera(errors).pvalue),
        }
    return {
        "dates": dates, "forecasts": forecasts, "rows": rows, "metrics": metrics, "ablation": ablation_metrics,
        "training_start": str(frame.index[0].date()), "training_end": str(frame.index[train - 1].date()),
        "origin": str(frame.index[-1].date()), "adf_p": float(adf[1]), "adf_stat": float(adf[0]),
        "acf": acf(series, nlags=16).tolist(), "pacf": pacf(series, nlags=16).tolist(),
        "orders": {"ARIMA": order, "SARIMAX": sarimax_order}, "diagnostics": diagnostics,
        "note": "" if use_sentiment else "SARIMAX needs sufficient varied sentiment before the train/test split.",
    }
