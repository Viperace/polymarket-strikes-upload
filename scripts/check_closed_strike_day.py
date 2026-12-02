"""Check the previous UTC day before publishing a strike master."""

import argparse
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import sys


DAY_SECONDS = 86_400
BUCKET_SECONDS = 300


def price(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("expected a finite positive price")
    return number


def same_price(a, b):
    return abs(a - b) <= 2 * max(math.ulp(a), math.ulp(b))


def check_day(path, asset, day):
    start = (day - date(1970, 1, 1)).days * DAY_SECONDS
    end = start + DAY_SECONDS
    expected = set(range(start, end + 1, BUCKET_SECONDS))
    boundaries = {}
    with path.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            timestamp = Decimal(row["bucket_start_ts"])
            if not start <= timestamp <= end:
                continue
            stamp = int(timestamp)
            if stamp != timestamp or stamp not in expected or stamp in boundaries:
                raise ValueError(f"unexpected or duplicate UTC boundary {timestamp}")
            slug = f"{asset}-updown-5m-{stamp}"
            audit = json.loads(row["crypto_price_response_json"])
            opening = price(row["strike"])
            close = price(row["close_price"])
            if (
                row["underlying"].lower() != asset or row["slug"] != slug
                or row["crypto_price_variant"] != "twap60_gamma_priceToBeat"
                or row["source"] not in ("gamma_field:priceToBeat", "gamma_field:price_to_beat")
                or audit.get("slug") != slug or audit.get("bucket_start_ts") != stamp
                or not same_price(opening, price(audit["priceToBeat"]))
            ):
                raise ValueError(f"missing or inconsistent audited Gamma price at {stamp}")
            boundaries[stamp] = (opening, close)
    missing = expected - boundaries.keys()
    if missing:
        raise ValueError(f"{len(boundaries)}/289 audited boundaries. First missing UTC epoch {min(missing)}")
    for stamp in range(start, end, BUCKET_SECONDS):
        if not same_price(boundaries[stamp][1], boundaries[stamp + BUCKET_SECONDS][0]):
            raise ValueError(f"close disagrees with the following strike at UTC epoch {stamp}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--asset-mode", choices=("both", "btc", "eth"), default="both")
    args = parser.parse_args()
    assets = ("btc", "eth") if args.asset_mode == "both" else (args.asset_mode,)
    failed = False
    for asset in assets:
        try:
            check_day(args.data_dir / f"{asset}_5m_strikes.csv", asset, args.date)
        except (OSError, InvalidOperation, KeyError, TypeError, ValueError) as exc:
            print(f"{asset.upper()} {args.date}: {exc}", file=sys.stderr)
            failed = True
        else:
            print(f"{asset.upper()} {args.date}: all 289 audited boundaries including the final close")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
