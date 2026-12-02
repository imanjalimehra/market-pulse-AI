"""Database setup and historical provider operations for the local installation."""

import argparse

from app import create_app
from config import COMPANIES
from pipelines.ingest import csv_content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "refresh", "import", "score", "train"])
    parser.add_argument("--company", default="reliance", choices=COMPANIES)
    parser.add_argument("--mode", default="demo", choices=["demo", "real"])
    parser.add_argument("--period", default="6m", choices=["1m", "3m", "6m", "1y", "2y", "5y"])
    parser.add_argument("--file", type=argparse.FileType("rb"))
    args = parser.parse_args()
    workbench = create_app().extensions["marketpulse"]
    if args.action == "init":
        print("SQLite is ready.")
    elif args.action == "refresh":
        print(workbench.refresh(args.company, print))
    elif args.action == "import":
        if args.file is None:
            parser.error("--file is required for import")
        with args.file:
            raw = args.file.read(5 * 1024 * 1024 + 1)
        if len(raw) > 5 * 1024 * 1024:
            parser.error("Upload limit is 5 MB.")
        records, warnings = csv_content(raw, args.company)
        workbench.store.save_content(args.company, records)
        print(f"Accepted {len(records)} unique rows.")
        for warning in warnings:
            print(warning)
    elif args.action == "score":
        print(workbench.score(args.company, print))
    else:
        data = workbench.dataset(args.mode, args.company, args.period)
        print(workbench.train(data, args.mode, print))


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error)) from None
