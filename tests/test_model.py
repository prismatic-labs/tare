"""The calculation, its parameters, and agreement between the Python and browser versions."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tare_model  # noqa: E402

CONFIG = tare_model.load_config("hormuz")
PAGE = json.loads((ROOT / "data" / "foods.json").read_text())
# Every set of changes the page carries: the default (fertilizer index) and the urea comparison.
ALL_CHANGES = {**PAGE["changes"], **{f"{k} with urea": v for k, v in PAGE["changes_urea"].items()}}


def test_config_carries_the_measured_shares_from_the_calibration():
    run = subprocess.run([sys.executable, str(ROOT / "calibration" / "apply_io_shares.py"), "--check"],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stdout
    for food in CONFIG["foods"]:
        cs = food["cost_share"]
        assert cs["match"] in ("good", "partial", "poor") and cs["bea_code"] and cs["year"] == 2017
        assert set(cs["by_category_pct"]) == set(tare_model.CATEGORY_SERIES)
        assert "exposure_share_pct" not in food and food["handset_share_v1_pct"] > 0


def test_ranked_weights_still_work_for_foods_without_a_measured_share():
    food = {"drivers": [{"category": "fuel", "importance": 3}, {"category": "gas", "importance": 1}]}
    assert tare_model.input_change(food, {"fuel": 10.0, "gas": 50.0}) == pytest.approx(20.0)
    assert tare_model.cost_push(food, {"fuel": 10.0, "gas": 50.0}) is None


def test_measured_weights_and_full_pass_through():
    food = {"cost_share": {"total_pct": 8.0, "by_category_pct": {"fuel": 2.0, "gas": 6.0}}}
    changes = {"fuel": 10.0, "gas": 50.0}
    parts = tare_model.contributions(food, changes)
    assert parts == pytest.approx({"fuel": 2.5, "gas": 37.5})
    assert tare_model.input_change(food, changes) == pytest.approx(40.0)
    assert tare_model.cost_push(food, changes) == pytest.approx(3.2)  # 2% x 10% + 6% x 50%
    assert tare_model.input_change(food, {"fuel": 10.0}) is None


def test_fertilizer_is_priced_by_the_index_unless_urea_is_chosen():
    assert tare_model.CATEGORY_SERIES["fertilizer"] == "fertilizer_index"
    assert tare_model.category_series("urea") == {**tare_model.CATEGORY_SERIES, "fertilizer": "urea"}
    with pytest.raises(KeyError):
        tare_model.category_series("dap")
    assert set(PAGE["changes_urea"]) == set(PAGE["changes"])
    for name in PAGE["changes"]:
        index, urea = PAGE["changes"][name], PAGE["changes_urea"][name]
        assert {k: v for k, v in index.items() if k != "fertilizer"} == {k: v for k, v in urea.items() if k != "fertilizer"}
    assert PAGE["changes"]["current"]["fertilizer"] != PAGE["changes_urea"]["current"]["fertilizer"]


def test_contributions_reconcile_for_every_food_and_scenario():
    for name, changes in ALL_CHANGES.items():
        for food in PAGE["foods"]:
            parts = tare_model.contributions(food, changes)
            assert sum(parts.values()) == pytest.approx(tare_model.input_change(food, changes)), (name, food["id"])


def test_the_rounding_rule_is_half_away_from_zero_after_cleaning():
    fixed, signed = tare_model.fixed, tare_model.signed_fixed
    assert [fixed(v) for v in (6.85, 6.65, 6.8500000000000005, 12.34995, 0.25, 0.04)] == \
        ["6.9", "6.7", "6.9", "12.3", "0.3", "0.0"]
    assert [signed(v) for v in (-2.5, 2.5, -0.04, 0.0)] == ["−2.5", "+2.5", "0.0", "0.0"]
    assert [signed(v, 0) for v in (2.5, -2.5, 0.4)] == ["+3", "−3", "0"]


def test_a_baseline_must_be_positive():
    with pytest.raises(ValueError):
        tare_model.pct_change(10, 0)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_python_and_browser_print_the_same_figures():
    values = [food["cost_share"]["total_pct"] for food in CONFIG["foods"]]
    for changes in ALL_CHANGES.values():
        values += [tare_model.input_change(f, changes) for f in CONFIG["foods"]]
        values += [tare_model.cost_push(f, changes) for f in CONFIG["foods"]]
        values += [v for v in changes.values()]
    values += [6.85, 6.65, -2.5, 2.5, 0.25, -0.04, 12.34995, 99.95, -0.05]
    script = ("const T = require('./model.js'); const v = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              "console.log(JSON.stringify(v.map(x => [T.fixed(x, 1), T.fixed(x, 2), T.signedFixed(x, 0)])));")
    run = subprocess.run(["node", "-e", script], cwd=ROOT, input=json.dumps(values), capture_output=True, text=True,
                         check=True)
    browser = json.loads(run.stdout)
    for v, (one, two, whole) in zip(values, browser):
        assert (one, two, whole) == (tare_model.fixed(v, 1), tare_model.fixed(v, 2), tare_model.signed_fixed(v, 0)), v


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_python_and_browser_agree_on_every_food_and_scenario():
    script = (
        "const T = require('./model.js');"
        "const d = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const out = {};"
        "for (const [s, ch] of Object.entries(d.changes)) out[s] = d.foods.map(f => [T.inputChange(f, ch), T.costPush(f, ch), T.contributions(f, ch)]);"
        "console.log(JSON.stringify(out));"
    )
    page = dict(PAGE, changes=ALL_CHANGES)
    run = subprocess.run(["node", "-e", script], cwd=ROOT, input=json.dumps(page), capture_output=True, text=True, check=True)
    browser = json.loads(run.stdout)
    for scenario, changes in ALL_CHANGES.items():
        for food, (change, push, parts) in zip(PAGE["foods"], browser[scenario]):
            assert change == pytest.approx(tare_model.input_change(food, changes), abs=1e-12)
            assert push == pytest.approx(tare_model.cost_push(food, changes), abs=1e-12)
            assert parts == pytest.approx(tare_model.contributions(food, changes), abs=1e-12)
