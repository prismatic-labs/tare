"""The offline build: monthly aggregation, reconstruction, reports, downloads and integrity."""
import csv
import hashlib
import io
import json
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build  # noqa: E402
import observations as obs  # noqa: E402

SPECS = obs.load_specs()["series"]


def test_daily_months_are_means_and_nothing_is_carried_forward():
    entry = {"observations": [["2026-01-05", 10.0], ["2026-01-06", 20.0], ["2026-03-02", 30.0]]}
    spec = dict(SPECS["brent"], min_days_per_month=2)
    out = build.monthly(entry, spec, ["2026-01", "2026-02", "2026-03"], date(2026, 4, 10))
    assert out["value"] == [15.0, None, 30.0]
    assert out["status"] == ["observed", "missing", "partial"]  # March has one day, fewer than required
    assert out["days"] == [2, 0, 1]
    current = build.monthly({"observations": [["2026-04-01", 9.0], ["2026-04-02", 11.0]]}, spec, ["2026-04"],
                            date(2026, 4, 10))
    assert current["status"] == ["partial"]  # the month has not ended


def test_a_daily_month_is_observed_only_once_settled():
    """The last days of a month can arrive a week later. Until a later day is published or the
    publisher's usual lag has passed, the month stays partial."""
    spec = dict(SPECS["brent"], min_days_per_month=2)
    nov = [["2026-11-26", 60.0], ["2026-11-27", 62.0]]
    early = build.monthly({"observations": nov}, spec, ["2026-11"], date(2026, 12, 1))
    assert early["status"] == ["partial"]
    later_day = build.monthly({"observations": nov + [["2026-12-01", 61.0]]}, spec, ["2026-11"], date(2026, 12, 3))
    assert later_day["status"] == ["observed"]
    waited = spec["publication_lag_days"] + spec["grace_days"] + 1
    late = build.monthly({"observations": nov}, spec, ["2026-11"], date(2026, 11, 30) + timedelta(days=waited))
    assert late["status"] == ["observed"]


def test_monthly_series_keep_provisional_flags():
    entry = {"observations": [["2026-10", 1.0], ["2026-11", 2.0]], "provisional": ["2026-11"]}
    out = build.monthly(entry, SPECS["plastics"], ["2026-09", "2026-10", "2026-11"], date(2026, 12, 20))
    assert out["status"] == ["missing", "observed", "provisional"] and out["value"] == [None, 1.0, 2.0]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Run the real build on a copy of the repository's stored observations."""
    work = tmp_path_factory.mktemp("repo")
    for name in ("config", "scripts", "calibration"):
        shutil.copytree(ROOT / name, work / name, ignore=shutil.ignore_patterns("__pycache__", "cache"))
    (work / "data").mkdir()
    for name in ("observations.json", "revisions.json"):
        if (ROOT / "data" / name).exists():
            shutil.copy2(ROOT / "data" / name, work / "data" / name)
    store = json.loads((work / "data" / "observations.json").read_text())
    run = subprocess.run([sys.executable, "scripts/build.py", "--today", store["refreshed_at"][:10]], cwd=work,
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    return work / "data"


def load(path):
    return json.loads(path.read_text())


def test_pages_monthly_files_and_reports_agree(built):
    for name, page_file in (("hormuz", "foods.json"), ("red-sea", "red-sea.json")):
        page, hist = load(built / page_file), load(built / "monthly" / f"{name}.json")
        i = hist["months"].index(page["reference_month"])
        assert hist["months"].index(page["baseline_month"]) >= 12  # at least a year of context
        for item in page["inputs"]:
            assert hist["inputs"][item["key"]]["change_pct"][i] == item["change_pct"]
            assert hist["inputs"][item["key"]]["status"][i] in ("observed", "provisional")
        reports = load(built / "reports" / "index.json")[name]
        assert reports[0]["month"] == page["reference_month"]
        latest = load(built / reports[0]["file"].replace("data/", "", 1))
        assert {r["key"]: r["change_vs_baseline_pct"] for r in latest["inputs"]} == {
            i["key"]: i["change_pct"] for i in page["inputs"]}


def test_reports_make_no_causal_or_forecast_claims(built):
    banned = ("caused by the", "because of the crisis", "will rise", "will fall", "forecast to", "expect prices")
    for path in (built / "reports").rglob("*.json"):
        if path.name == "index.json":
            continue
        text = " ".join(load(path)["lines"]).lower()
        disclaimer = "they do not show how much of any change was caused by the disruption."
        assert disclaimer in text
        assert not any(b in text.replace(disclaimer, "") for b in banned), path.name
        assert "—" not in text


def derived(data: Path) -> dict[str, bytes]:
    skip = {"observations.json", "revisions.json"}
    return {str(p.relative_to(data)): p.read_bytes() for p in sorted(data.rglob("*")) if p.is_file() and p.name not in skip}


def test_a_replayed_build_is_byte_identical(built):
    """With --today, every derived file, including the page data, health and manifest, is reproducible."""
    first = derived(built)
    assert {"foods.json", "red-sea.json", "health.json", "downloads/manifest.json"} <= set(first)
    day = load(built / "observations.json")["refreshed_at"][:10]
    run = subprocess.run([sys.executable, "scripts/build.py", "--today", day], cwd=built.parent,
                         capture_output=True, text=True)
    assert run.returncode == 0
    assert derived(built) == first


def test_downloads_match_their_manifest_and_the_page_data(built):
    manifest = load(built / "downloads" / "manifest.json")
    for f in manifest["files"]:
        text = (built / "downloads" / f["file"]).read_text()
        assert hashlib.sha256(text.encode()).hexdigest() == f["sha256"]
        rows = list(csv.reader(io.StringIO(text)))
        assert rows[0] == f["columns"] and len(rows) - 1 == f["rows"]
        assert "—" not in f["about"]
    page = load(built / "foods.json")
    foods = {r["food_id"]: r for r in csv.DictReader(open(built / "downloads" / "foods.csv"))}
    for food in page["foods"]:
        assert float(foods[food["id"]]["hormuz_cost_share_pct"]) == food["cost_share"]["total_pct"]
    monthly = [r for r in csv.DictReader(open(built / "downloads" / "hormuz-foods-monthly.csv"))
               if r["month"] == page["reference_month"]]
    assert len(monthly) == len(page["foods"])
    for r in monthly:
        parts = sum(float(r[f"contribution_{c}_pp"]) for c in build.CATEGORY_SERIES)
        # five parts and the total, each rounded to 4 decimals
        assert parts == pytest.approx(float(r["weighted_input_change_pct"]), abs=3e-4)
        assert r["status"] == "complete"
        # With urea only the fertilizer part changes.
        urea = parts - float(r["contribution_fertilizer_pp"]) + float(r["contribution_fertilizer_urea_pp"])
        assert urea == pytest.approx(float(r["weighted_input_change_urea_pct"]), abs=3e-4)


def test_food_figures_need_every_input_complete(built):
    """A month in which any input is partial or missing has no food figure, in the CSV as on the pages."""
    hist = load(built / "monthly" / "hormuz.json")
    complete = {m: all(hist["inputs"][k]["status"][i] in ("observed", "provisional") for k in build.CRISES["hormuz"]["model"])
                for i, m in enumerate(hist["months"])}
    assert not all(complete.values())  # the latest months wait for electricity
    for r in csv.DictReader(open(built / "downloads" / "hormuz-foods-monthly.csv")):
        assert (r["status"] == "complete") == complete[r["month"]]
        assert (r["weighted_input_change_pct"] == "") == (not complete[r["month"]])


def test_missing_months_stay_empty_in_the_downloads(built):
    rows = list(csv.DictReader(open(built / "downloads" / "hormuz-inputs-monthly.csv")))
    for r in rows:
        assert (r["status"] == "missing") == (r["value"] == "")
        if r["status"] == "missing":
            assert r["change_vs_baseline_pct"] == ""


def test_the_build_never_writes_version_1_paths(built):
    for rel in build.V1_PATHS:
        assert not (built / rel.rstrip("/")).exists(), rel


def test_a_missing_baseline_stops_the_build(tmp_path):
    work = tmp_path
    for name in ("config", "scripts"):
        shutil.copytree(ROOT / name, work / name, ignore=shutil.ignore_patterns("__pycache__"))
    store = load(ROOT / "data" / "observations.json")
    store["series"]["gas"]["observations"] = [r for r in store["series"]["gas"]["observations"] if r[0] != "2026-02"]
    (work / "data").mkdir()
    (work / "data" / "observations.json").write_text(json.dumps(store))
    run = subprocess.run([sys.executable, "scripts/build.py", "--today", "2026-12-22"], cwd=work, capture_output=True, text=True)
    assert run.returncode == 1 and "baseline month 2026-02" in run.stdout
    assert not (work / "data" / "foods.json").exists()


def test_a_late_comparison_price_never_holds_back_the_page(tmp_path):
    """Urea is a comparison. If it stops a month early, the page keeps its reference month,
    the default figures are unchanged, and the urea comparison is simply absent."""
    work = tmp_path
    for name in ("config", "scripts"):
        shutil.copytree(ROOT / name, work / name, ignore=shutil.ignore_patterns("__pycache__"))
    store = load(ROOT / "data" / "observations.json")
    today = store["refreshed_at"][:10]
    (work / "data").mkdir()
    (work / "data" / "observations.json").write_text(json.dumps(store))
    full = subprocess.run([sys.executable, "scripts/build.py", "--today", today], cwd=work, capture_output=True, text=True)
    assert full.returncode == 0, full.stdout
    before = load(work / "data" / "foods.json")
    ref = before["reference_month"]
    store["series"]["urea"]["observations"] = [r for r in store["series"]["urea"]["observations"] if r[0][:7] < ref]
    (work / "data" / "observations.json").write_text(json.dumps(store))
    run = subprocess.run([sys.executable, "scripts/build.py", "--today", today], cwd=work, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout
    page = load(work / "data" / "foods.json")
    assert page["reference_month"] == ref and page["changes"] == before["changes"]
    assert page["changes_urea"]["current"]["fertilizer"] is None
    urea = next(i for i in page["inputs"] if i["key"] == "urea")
    assert urea["latest"] is None and urea["change_pct"] is None
    report = load(work / "data" / "reports" / "hormuz" / f"{ref}.json")
    assert "with_urea" not in report["foods"]
    assert any(line.startswith("Middle East urea has no complete figure") for line in report["lines"])


def synthetic_crisis(now: float, before: float, before_status: str = "observed") -> dict:
    """Three foods, two of them measured with the same shares. Oil moves twice as far as the rest."""
    keys = list(build.CRISES["hormuz"]["series"])
    same = {"fuel": 2.0, "gas": 1.0, "electricity": 1.0, "fertilizer": 0.5, "petrochemical": 0.5}
    other = {"fuel": 1.0, "gas": 0.5, "electricity": 2.0, "fertilizer": 0.25, "petrochemical": 0.25}
    foods = [{"id": fid, "name": name, "cost_share": {"total_pct": sum(w.values()), "by_category_pct": w}}
             for fid, name, w in (("apples", "Apples", same), ("pears", "Pears", same), ("rice", "Rice", other))]
    series = {}
    for k in keys:
        n, b = (2 * now, 2 * before) if k == "brent" else (now, before)
        series[k] = {"change_pct": [0.0, b, n], "value": [100.0, 100 + b, 100 + n],
                     "status": ["observed", before_status if k == "electricity" else "observed", "observed"],
                     "days": [None, None, None]}
    return {"name": "hormuz", "keys": keys, "series": series, "config": {"foods": foods},
            "months": ["2026-02", "2026-03", "2026-04"], "baseline_month": "2026-02"}


def test_reports_name_ties_and_keep_signs():
    import report
    section, lines = report.food_section(synthetic_crisis(now=10.0, before=30.0), 2)
    text = " ".join(lines)
    assert "fell for all 3 foods" in text
    assert "(apples and 1 other food)" in text  # the two foods with the same shares are tied
    assert section["largest_rise_pp"] == [] and section["rose"] == 0
    assert all(r["change_pp"] < 0 for r in section["largest_fall_pp"])
    assert "would change producer prices with US cost structures by between +" in text


def test_reports_make_no_comparison_with_an_incomplete_previous_month():
    import report
    c = synthetic_crisis(now=10.0, before=30.0, before_status="partial")
    section, lines = report.food_section(c, 2)
    assert section["compared_with_previous_month"] == 0 and section["largest_fall_pp"] == []
    assert any("March 2026 has no complete figure for every input" in line for line in lines)
    rows, input_text = report.input_lines(c, 2)
    electricity = next(r for r in rows if r["key"] == "electricity")
    assert electricity["previous"] is None and electricity["previous_status"] == "partial"
    assert not any("than in March 2026" in t for t in input_text if t.startswith("The EU producer price index"))
