"""Check that shared producer series have one vote and FX coverage is real."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "validation/data"


def read(name):
    with (ROOT / name).open() as stream:
        return list(csv.DictReader(stream))


def test_one_score_per_source_code_and_sample():
    mapping = read("food_mapping.csv")
    scores = read("grouped_scores.csv")
    for panel in ("eu_ppi", "us_ppi", "eu_farm"):
        for sample in ("all", "good"):
            rows = [r for r in scores if r["panel"] == panel and r["sample"] == sample]
            mapped = [r[panel] for r in mapping if r[panel] and
                      (sample == "all" or r[panel + "_quality"] == "good")]
            assert len(rows) == len(set(mapped))
            assert {r["code"] for r in rows} == set(mapped)
            assert sum(int(r["foods"]) for r in rows) == len(mapped)
            assert all(r["weighted"] and r["equal"] and r["baseline"] for r in rows if r["included"] == "True")


def test_fx_matches_publisher_and_catalogue():
    fx = {row["month"]: float(row["usd_per_eur"]) for row in read("inputs_monthly.csv") if row["usd_per_eur"]}
    assert fx["2026-11"] == 1.1086 and min(fx.values()) > 0
    source, = [r for r in read("series_catalogue.csv") if r["column"] == "usd_per_eur"]
    assert source["code"] == "EXUSEU" and int(source["observations"]) == len(fx)
    assert (source["first"], source["last"]) == (min(fx), max(fx))
