"""Evaluate the six-month Reliance demo without Flask or external providers."""
import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

from models.forecast import analyze
from pipelines.demo import generate
from pipelines.features import aggregate
from pipelines.ingest import normalize
from pipelines.nlp import demo_scores


def sample():
    prices, raw = generate(0, "Reliance Industries")
    docs = [normalize(row, "reliance", verify_company=False) for row in raw]
    scored = [{**row, **score} for row, score in zip(docs, demo_scores([row["text"] for row in docs]), strict=True)]
    frame, _ = aggregate(prices, pd.DataFrame(scored), "demo")
    return frame.loc[frame.index[-1] - pd.DateOffset(months=6):]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("outputs"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    result = analyze(sample(), "demo", 10, print)
    metrics = [dict(dataset_mode="demo", **row) for row in result["metrics"]]
    metrics.extend(dict(dataset_mode="demo", model="Same-order control", **row) for row in result["ablation"])
    with (args.output / "demo_benchmark.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows(metrics)
    print(pd.DataFrame(metrics).to_string(index=False, float_format=lambda value: f"{value:.3f}"))
    frame = pd.DataFrame(result["rows"])
    fig, axes = plt.subplots(nrows=2, figsize=(10, 7), layout="constrained")
    fig.suptitle("Reliance Industries · synthetic demonstration", fontweight="bold")
    sample_rows = frame.loc[frame["horizon"] == 5]
    actual = sample_rows.loc[sample_rows["model"] == "Naive"]
    axes[0].plot(pd.to_datetime(actual["date"]), actual["actual"], color="#16263a", label="Actual", linewidth=2)
    for name, group in sample_rows.groupby("model"):
        axes[0].plot(pd.to_datetime(group["date"]), group["prediction"], label=name)
    axes[0].set(title="Five-session rolling-origin backtest", ylabel="Closing price (INR)")
    axes[0].legend(ncol=4, frameon=False)
    p = pd.DataFrame(metrics).pivot(index="horizon", columns="model", values="rmse")
    p.plot.bar(ax=axes[1], rot=0, color=["#426ad4", "#7b8ea8", "#0d9b72", "#cc8d53"][:len(p.columns)])
    axes[1].set(xlabel="Trading sessions ahead", ylabel="RMSE (INR)")
    axes[1].legend(ncol=2, frameon=False)
    fig.savefig(args.output / "demo_backtest.png", dpi=160)


if __name__ == "__main__":
    main()
