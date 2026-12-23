"""The calibration files agree with each other and with the published config."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAL = ROOT / "calibration"

STATUSES = {"observed", "estimated", "assumed"}


def registry():
    return {s["id"]: s for s in json.loads((CAL / "sources.json").read_text())}


def test_registry_entries_are_complete():
    for sid, s in registry().items():
        for key in ("title", "publisher", "url", "accessed", "kind"):
            assert s.get(key), (sid, key)
        assert s["url"].startswith("https://"), sid


def test_every_evidence_row_cites_a_registered_source():
    sources = registry()
    rows = list(csv.DictReader((CAL / "evidence.csv").open()))
    assert rows
    ids = [r["parameter_id"] for r in rows]
    assert len(ids) == len(set(ids)), "parameter ids repeat"
    for r in rows:
        assert r["source_id"] in sources, r["parameter_id"]
        assert r["status"] in STATUSES, r["parameter_id"]
        assert r["value"].strip(), r["parameter_id"]
        assert r["table_or_page"].strip(), r["parameter_id"]


CATEGORIES = ("fuel", "gas", "electricity", "fertilizer", "petrochemical")


def test_measured_shares_match_the_input_output_file_exactly():
    config = json.loads((ROOT / "config" / "hormuz.json").read_text())
    shares = {r["food_id"]: r for r in csv.DictReader((CAL / "io" / "food_shares.csv").open())}
    assert len(config["foods"]) == 59
    for food in config["foods"]:
        cs = food["cost_share"]
        row = shares[food["id"]]
        parts = cs["by_category_pct"]
        assert tuple(parts) == CATEGORIES, food["id"]
        assert all(parts[c] == float(row[c]) for c in CATEGORIES), food["id"]
        # The total is the sum of the published parts, so S x C / 100 equals the sum of s_k x change_k / 100.
        assert cs["total_pct"] == float(row["total_hormuz"]) == round(sum(parts.values()), 4), food["id"]
        assert cs["match"] == row["match_quality"] and cs["match"] in ("good", "partial", "poor"), food["id"]


def test_match_grades_follow_the_criteria():
    """Foods measured with the same industry for the same reason share a grade."""
    config = json.loads((ROOT / "config" / "hormuz.json").read_text())
    grade = {f["id"]: f["cost_share"]["match"] for f in config["foods"]}
    # Greenhouse-grown vegetables sit with field vegetables, which misses heated greenhouses.
    assert grade["tomatoes"] == grade["peppers"] == grade["cucumber"] == "poor"
    # Pulses and quinoa sit with grain farming.
    assert {grade[k] for k in ("lentils", "chickpeas", "beans", "quinoa")} == {"poor"}
    counts = {g: sum(v == g for v in grade.values()) for g in ("good", "partial", "poor")}
    assert counts == {"good": 10, "partial": 39, "poor": 10}
