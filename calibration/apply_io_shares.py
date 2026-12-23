#!/usr/bin/env python3
"""
apply_io_shares.py: copy the measured input-output cost shares into config/hormuz.json.

Reads calibration/io/food_shares.csv and food_mapping.csv (written by
calibration/io/bea_io_shares.py) and gives every Hormuz food a cost_share
record. The hand-set share of version 1 is kept, renamed
handset_share_v1_pct, so the two can be compared; the pages no longer use it.

Run:  python3 calibration/apply_io_shares.py [--check]
With --check it changes nothing and exits 1 if the config is out of date.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IO = ROOT / "calibration" / "io"
CONFIG = ROOT / "config" / "hormuz.json"
CATEGORIES = ("fuel", "gas", "electricity", "fertilizer", "petrochemical")
SOURCE = ("US Bureau of Economic Analysis, 2017 benchmark input-output accounts, detail level, use and make "
          "tables after redefinitions; total (direct and indirect) requirements, variant (a) in calibration/io/README.md")


def records() -> dict[str, dict]:
    with (IO / "food_mapping.csv").open(encoding="utf-8") as fh:
        mapping = {r["food_id"]: r for r in csv.DictReader(fh)}
    out = {}
    with (IO / "food_shares.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            m = mapping[r["food_id"]]
            parts = {c: float(r[c]) for c in CATEGORIES}
            total = round(sum(parts.values()), 4)
            if abs(total - float(r["total_hormuz"])) > 1e-9:
                raise SystemExit(f"{r['food_id']}: categories add to {total}, not {r['total_hormuz']}")
            out[r["food_id"]] = {
                "total_pct": total,
                "by_category_pct": parts,
                "bea_code": r["bea_code"],
                "bea_industry": m["bea_name"],
                "match": r["match_quality"],
                "note": m["note"],
                "year": 2017,
                "geography": "United States",
                "measure": "share of the producer price",
            }
    return out


def updated(config: dict, shares: dict[str, dict]) -> dict:
    config = json.loads(json.dumps(config))
    missing = [f["id"] for f in config["foods"] if f["id"] not in shares]
    if missing:
        raise SystemExit(f"no measured share for {', '.join(missing)}")
    for food in config["foods"]:
        if "exposure_share_pct" in food:
            food["handset_share_v1_pct"] = food.pop("exposure_share_pct")
        food["cost_share"] = shares[food["id"]]
    config["cost_share_source"] = SOURCE
    return config


def main(argv: list[str]) -> int:
    current = json.loads(CONFIG.read_text(encoding="utf-8"))
    new = updated(current, records())
    if "--check" in argv:
        if new != current:
            print("config/hormuz.json does not match calibration/io/food_shares.csv. "
                  "Run python3 calibration/apply_io_shares.py")
            return 1
        return 0
    CONFIG.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote measured cost shares for {len(new['foods'])} foods into {CONFIG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
