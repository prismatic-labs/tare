#!/usr/bin/env python3
"""
evaluate.py: reproduce the diagnostics in MODEL_EVALUATION.md from the config and the built data.

It checks every food on both pages, every Red Sea country and every month of
the reconstructed history, and writes validation/evaluation.json. The output
has no timestamps, so the same inputs always give the same file. Validation
against real food prices is a separate script, validation/validate.py.

Run:  python3 scripts/evaluate.py
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from datetime import date

import observations as obs
from build import monthly as monthly_values
from tare_model import (CATEGORY_SERIES, DATA_DIR, REPO_ROOT, category_series, contributions, cost_push, input_change,
                        load_config, pct_change)

OUT = REPO_ROOT / "validation" / "evaluation.json"
IO_SHARES = REPO_ROOT / "calibration" / "io" / "industry_shares.csv"
CATS = list(CATEGORY_SERIES)
STEP = {"high": 1, "medium": 5, "low": 10}


def ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(a: list[float], b: list[float]) -> float | None:
    """Rank correlation, or None when one side has no variation (every food the same)."""
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    var = sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)
    return round(cov / var ** 0.5, 3) if var else None


def summary(values: list[float]) -> dict[str, float]:
    return {"min": round(min(values), 2), "median": round(statistics.median(values), 2),
            "mean": round(statistics.fmean(values), 2), "max": round(max(values), 2)}


def scale(share: float, mult: float) -> float:
    return 100 * share * mult / (share * mult + 100 - share)


def ordinal(food: dict) -> dict:
    return {"drivers": food["drivers"]}


def equal(food: dict) -> dict:
    return {"cost_share": {"total_pct": 1.0, "by_category_pct": {c: 1.0 for c in CATS}}}


def with_weights(weights: dict[str, float]) -> dict:
    return {"cost_share": {"total_pct": sum(weights.values()), "by_category_pct": weights}}


def io_shares() -> dict[tuple[str, str, str], float]:
    """(BEA code, variant, input group) -> total share in % of the producer price."""
    with open(IO_SHARES, newline="", encoding="utf-8") as fh:
        return {(r["bea_code"], r["variant"], r["input_group"]): 100 * float(r["total_share"]) for r in csv.DictReader(fh)}


def largest_counts(foods: list[dict], changes: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for f in foods:
        parts = contributions(f, changes)
        top = max(parts, key=lambda k: (abs(parts[k]), k))
        counts[top] = counts.get(top, 0) + 1
    return dict(sorted(counts.items()))


def compare(foods: list[dict], base: dict[str, float], other: dict[str, float]) -> dict:
    diffs = {k: other[k] - base[k] for k in base}
    worst = max(diffs, key=lambda k: (abs(diffs[k]), k))
    return {"mean_abs_difference_pp": round(statistics.fmean(abs(v) for v in diffs.values()), 2),
            "largest": {"food": worst, "difference_pp": round(diffs[worst], 2)},
            "rank_correlation_with_measured": spearman([base[k] for k in base], [other[k] for k in base])}


def sensitivities(foods: list[dict], now: dict, urea_now: dict) -> dict:
    """The reference month under other choices of proxy and input definition."""
    io = io_shares()
    base = {f["id"]: input_change(f, now) for f in foods}
    cases: dict[str, tuple[list[dict], dict]] = {
        # Version 2.0 priced fertilizer with Middle East urea; the page offers it as a comparison.
        "fertilizer_priced_by_urea": (foods, urea_now),
        # The version 2.0 draft priced electricity with European gas.
        "electricity_priced_by_ttf": (foods, {**now, "electricity": now["gas"]}),
        "electricity_unchanged": (foods, {**now, "electricity": 0.0}),
    }
    # Crude oil and gas extraction (211000) sits in the oil category, priced by Brent. Priced by TTF instead:
    moved = []
    for f in foods:
        w = dict(f["cost_share"]["by_category_pct"])
        crude = io[(f["cost_share"]["bea_code"], "a", "crude_oil_gas_extraction")]
        w["fuel"], w["gas"] = w["fuel"] - crude, w["gas"] + crude
        moved.append({**with_weights(w), "id": f["id"]})
    cases["crude_extraction_priced_by_ttf"] = (moved, now)
    # Variant p: plastics products (3261xx) as the plastics input instead of resin, as in the first draft.
    products = []
    for f in foods:
        c = f["cost_share"]["bea_code"]
        w = {"fuel": io[(c, "p", "fuel")], "gas": io[(c, "p", "gas")], "electricity": io[(c, "p", "electricity")],
             "fertilizer": io[(c, "p", "fertilizer")], "petrochemical": io[(c, "p", "petrochemical_products")]}
        products.append({**with_weights(w), "id": f["id"]})
    cases["plastics_products_instead_of_resin"] = (products, now)
    out = {}
    for name, (fs, changes) in cases.items():
        values = {f["id"]: input_change(f, changes) for f in fs}
        out[name] = {"input_change_pct": summary(list(values.values())),
                     "full_pass_through_pct": summary([cost_push(f, changes) for f in fs]),
                     "largest_contribution_counts": largest_counts(fs, changes),
                     "versus_measured": compare(fs, base, values)}
        if name == "plastics_products_instead_of_resin":
            out[name]["cost_share_pct"] = summary([f["cost_share"]["total_pct"] for f in fs])
    return out


def annual_baseline(page: dict, today: date) -> dict:
    """The reference month against the mean of the 12 months of 2025, from the stored observations."""
    store, specs = obs.load_store(), obs.load_specs()["series"]
    months = [f"2025-{m:02d}" for m in range(1, 13)]
    ref = page["reference_month"]
    out, change = {}, {}
    for item in page["inputs"]:
        key = item["key"]
        year = monthly_values(store["series"][key], specs[key], months, today)
        complete = [v for v, st in zip(year["value"], year["status"]) if st in ("observed", "provisional")]
        latest = monthly_values(store["series"][key], specs[key], [ref], today)["value"][0]
        mean = statistics.fmean(complete)
        out[key] = {"months_in_2025_mean": len(complete), "mean_2025": round(mean, 4),
                    "reference_value": latest, "change_pct": round(pct_change(latest, mean), 2)}
        change[key] = pct_change(latest, mean)
    result = {"reference_month": ref, "inputs": out}
    for option, label in (("index", ""), ("urea", "_with_urea")):
        row = {cat: change[k] for cat, k in category_series(option).items()}
        result[f"input_change_pct{label}"] = summary([input_change(f, row) for f in page["foods"]])
        result[f"full_pass_through_pct{label}"] = summary([cost_push(f, row) for f in page["foods"]])
    return result


def hormuz(page: dict, monthly: dict, today: date) -> dict:
    foods = page["foods"]
    now = page["changes"]["current"]
    measured = [f["cost_share"]["total_pct"] for f in foods]
    handset = [f["handset_share_v1_pct"] for f in foods]
    fit = [i for i, f in enumerate(foods) if f["cost_share"]["match"] != "poor"]
    match = {m: sum(f["cost_share"]["match"] == m for f in foods) for m in ("good", "partial", "poor")}
    groups: dict[str, list[str]] = {}
    for f in foods:
        groups.setdefault(f["cost_share"]["bea_code"], []).append(f["id"])
    ratio = [f["handset_share_v1_pct"] / f["cost_share"]["total_pct"] for f in foods if f["cost_share"]["match"] != "poor"]

    weighted = {f["id"]: input_change(f, now) for f in foods}
    alt = {"version_1_ranks": {f["id"]: input_change(ordinal(f), now) for f in foods},
           "equal_weights": {f["id"]: input_change(equal(f), now) for f in foods}}
    sensitivity = {}
    for name, values in alt.items():
        diffs = {k: abs(values[k] - weighted[k]) for k in weighted}
        worst = max(diffs, key=lambda k: (diffs[k], k))
        sensitivity[name] = {"mean_abs_difference_pp": round(statistics.fmean(diffs.values()), 2),
                             "largest": {"food": worst, "difference_pp": round(diffs[worst], 2)},
                             "rank_correlation_with_measured": spearman([weighted[k] for k in weighted],
                                                                        [values[k] for k in weighted])}
    dominant = largest_counts(foods, now)
    push = [cost_push(f, now) for f in foods]

    # Reconstruction: which months have every input of the default model, and how stable the food ranking is.
    keys = list(CATEGORY_SERIES.values())
    complete = [i for i, _ in enumerate(monthly["months"])
                if all(monthly["inputs"][k]["status"][i] in ("observed", "provisional") for k in keys)]
    by_month, counts_by_month = {}, {}
    for i in complete:
        row = {c: monthly["inputs"][CATEGORY_SERIES[c]]["change_pct"][i] for c in CATS}
        by_month[monthly["months"][i]] = [input_change(f, row) for f in foods]
        if monthly["months"][i] > page["baseline_month"]:
            counts_by_month[monthly["months"][i]] = largest_counts(foods, row)
    after = [m for m in by_month if m > page["baseline_month"]]
    ref = by_month[page["reference_month"]]
    stability = {m: spearman(by_month[m], ref) for m in after if m != page["reference_month"]}

    scenarios = {}
    for name, changes in page["changes"].items():
        values = [input_change(f, changes) for f in foods]
        alt = page["changes_urea"][name]
        scenarios[name] = {"input_change_pct": summary(values),
                           "full_pass_through_pct": summary([cost_push(f, changes) for f in foods]),
                           "input_change_pct_with_urea": summary([input_change(f, alt) for f in foods]),
                           "full_pass_through_pct_with_urea": summary([cost_push(f, alt) for f in foods])}
    monotone = all(input_change(f, page["changes"]["full_closure"]) >= input_change(f, page["changes"]["escalated"]) - 1e-9
                   and input_change(f, page["changes"]["escalated"]) >= input_change(f, now) - 1e-9 for f in foods)
    return {
        "foods": len(foods),
        "reference_month": page["reference_month"],
        "baseline_month": page["baseline_month"],
        "measured_share_pct": summary(measured),
        "handset_v1_share_pct": summary(handset),
        "handset_to_measured_ratio_good_or_partial": summary(ratio),
        "rank_correlation_handset_vs_measured": {
            "all_foods": spearman(handset, measured),
            "good_or_partial_match": spearman([handset[i] for i in fit], [measured[i] for i in fit]),
            "foods_good_or_partial": len(fit)},
        "match_quality": match,
        "industries": len(groups),
        "foods_sharing_an_industry_figure": sum(len(v) for v in groups.values() if len(v) > 1),
        "input_change_pct_reference_month": summary(list(weighted.values())),
        "weight_sensitivity": sensitivity,
        "largest_contribution_counts": dominant,
        "largest_contribution_counts_by_month": counts_by_month,
        "largest_share_counts": largest_counts(foods, {c: 1.0 for c in CATS}),
        "sensitivity": sensitivities(foods, now, page["changes_urea"]["current"]),
        "against_the_2025_mean": annual_baseline(page, today),
        "full_pass_through_pct_reference_month": summary(push),
        "scenarios": scenarios,
        "scenarios_never_milder": monotone,
        "months_reconstructed": len(complete),
        "months_missing_an_input": len(monthly["months"]) - len(complete),
        "ranking_stability_vs_reference_month": stability,
    }


def red_sea(page: dict, config: dict) -> dict:
    foods, countries = page["foods"], page["countries"]
    spread = page["share_uncertainty_pct"] / 100
    shares, widths, plus20, ordering = [], [], [], set()
    for c in countries:
        values = []
        for f in foods:
            s = f["exposure_share_pct"]
            raw = scale(s, c["impact_multiplier"])
            step = STEP[c["data_confidence"]]
            lo = (scale(s * (1 - spread), c["impact_multiplier"]) // step) * step
            hi = -(-scale(min(99, s * (1 + spread)), c["impact_multiplier"]) // step) * step
            shares.append(raw)
            widths.append(hi - lo)
            plus20.append(scale(s, c["impact_multiplier"] * 1.2) - raw)
            values.append(raw)
        ordering.add(tuple(sorted(range(len(foods)), key=lambda i: (-values[i], i))))
    return {"foods": len(foods), "countries": len(countries), "cases": len(shares),
            "assumed_share_pct": summary(shares), "range_width_pp": summary(widths),
            "multiplier_plus_20pct_effect_pp": summary(plus20),
            "distinct_food_orderings_across_countries": len(ordering),
            "freight_change_pct_reference_month": page["changes"]["current"]["freight"],
            "reference_month": page["reference_month"], "baseline_month": page["baseline_month"]}


def main() -> int:
    hz = json.loads((DATA_DIR / "foods.json").read_text(encoding="utf-8"))
    rs = json.loads((DATA_DIR / "red-sea.json").read_text(encoding="utf-8"))
    monthly = json.loads((DATA_DIR / "monthly" / "hormuz.json").read_text(encoding="utf-8"))
    assert hz["foods"] == load_config("hormuz")["foods"], "data/foods.json is out of date: run scripts/build.py"
    ids = sorted(f["id"] for f in hz["foods"])
    assert ids == sorted(f["id"] for f in rs["foods"]) and len(set(ids)) == len(ids)
    # Months are judged complete as of the store's last refresh, as in the reproducible build.
    today = date.fromisoformat(obs.load_store()["refreshed_at"][:10])
    result = {"model_version": hz["model_version"], "hormuz": hormuz(hz, monthly, today),
              "red_sea": red_sea(rs, load_config("red-sea"))}
    OUT.write_text(json.dumps(result, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
