#!/usr/bin/env python3
"""
build.py: derive every published file from config/ and data/observations.json.

It never touches the network, so a code deployment rebuilds exactly the data
the scheduled refresh stored. It never writes to the version 1 archive.

Writes
  data/foods.json, data/red-sea.json        what the two pages load
  data/monthly/<crisis>.json                 monthly history, observed values only
  data/reports/<crisis>/<YYYY-MM>.json       one factual report per complete month
  data/reports/index.json
  data/downloads/*.csv, manifest.json        the datasets for readers
  data/health.json                           freshness and retrieval status per source
  data/archive-v1/*.json                     the last version 1 page data, copied once

Exit codes: 0 when the build is complete, 1 when a page cannot be built
(missing observations, a missing baseline, an inconsistent output).
Late or cached sources are reported in data/health.json and on the pages,
but they do not stop a build.

Run:  python3 scripts/build.py [--today YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import date, datetime, timezone
from typing import Any

import observations as obs
import report
from tare_model import (CATEGORY_SERIES, CHANGE_DECIMALS, DATA_DIR, FERTILIZER_SERIES, MODEL_VERSION,
                        category_series, contributions, cost_push, input_change, load_config, pct_change, write_json)

# series: every price the page shows. model: the prices its default figures use, which set the
# reference month. Urea is shown on the Hormuz page as a comparison for the fertilizer index.
CRISES = {
    "hormuz": {"page": "foods.json", "series": ["brent", "gas", "electricity", "fertilizer_index", "urea", "plastics"],
               "model": list(CATEGORY_SERIES.values())},
    "red-sea": {"page": "red-sea.json", "series": ["ocean_freight"], "model": ["ocean_freight"]},
}
# The fertilizer options other than the default, each published as changes_<option> on the Hormuz page.
COMPARISONS = [k for k in FERTILIZER_SERIES if FERTILIZER_SERIES[k] != CATEGORY_SERIES["fertilizer"]]
# Paths that belong to the version 1 archive. The build must never write here.
PAGE_NAMES = {"hormuz": "Hormuz", "red-sea": "Red Sea"}
V1_PATHS = ("history/", "red-sea-history/", "history-summary.json", "red-sea-history-summary.json", "gaps.json")


class BuildError(Exception):
    pass


# Monthly values ------------------------------------------------------------------

def monthly(entry: dict[str, Any], spec: dict[str, Any], months: list[str], today: date) -> dict[str, list]:
    """One value per month: the published monthly figure, or the mean of the days published.

    status is observed, provisional (the publisher may still revise it), partial
    (a daily series for a month that has not ended, has too few days, or may still
    receive late days) or missing. Nothing is carried forward.

    A daily month counts as settled once the publisher has released a day after
    it, or once its usual lag has passed, so a weekly release cannot leave the
    last days of a month out of an "observed" average.
    """
    daily = spec["frequency"] == "daily"
    by_month: dict[str, list[float]] = {}
    for period, value in entry.get("observations", []):
        by_month.setdefault(period[:7], []).append(value)
    provisional = set(entry.get("provisional", []))
    last_obs = entry["observations"][-1][0] if entry.get("observations") else ""
    values, status, days = [], [], []
    for m in months:
        xs = by_month.get(m)
        if not xs:
            values.append(None), status.append("missing"), days.append(0)
            continue
        if daily:
            values.append(round(sum(xs) / len(xs), 4))
            end = obs.period_end(m)
            settled = last_obs > end.isoformat() or (today - end).days > spec["publication_lag_days"] + spec["grace_days"]
            enough = len(xs) >= spec.get("min_days_per_month", 1)
            status.append("observed" if end < today and settled and enough else "partial")
            days.append(len(xs))
        else:
            values.append(xs[-1])
            status.append("provisional" if m in provisional else "observed")
            days.append(None)
    return {"value": values, "status": status, "days": days}


def complete(status: str) -> bool:
    return status in ("observed", "provisional")


# Building one crisis --------------------------------------------------------------

def build_crisis(name: str, store: dict, specs: dict, today: date) -> dict[str, Any]:
    config = load_config(name)
    keys = CRISES[name]["series"]
    base_month = config["baseline_month"]
    for key in keys:
        if not store["series"].get(key, {}).get("observations"):
            raise BuildError(f"{name}: no stored observations for {key}")
    last = max(obs.latest(store["series"][k])[0][:7] for k in keys)
    months = obs.months_between(config["context_start"], last)
    if base_month not in months:
        raise BuildError(f"{name}: baseline month {base_month} is outside the stored history")
    series = {k: monthly(store["series"][k], specs["series"][k], months, today) for k in keys}
    i0 = months.index(base_month)
    base = {}
    for k in keys:
        if not complete(series[k]["status"][i0]):
            raise BuildError(f"{name}: no complete {k} observation for the baseline month {base_month}")
        base[k] = series[k]["value"][i0]
        series[k]["change_pct"] = [None if v is None else round(pct_change(v, base[k]), CHANGE_DECIMALS)
                                   for v in series[k]["value"]]

    # The reference month is the latest month in which every input of the default model is complete.
    model = CRISES[name]["model"]
    ref_i = max((i for i in range(len(months)) if all(complete(series[k]["status"][i]) for k in model)), default=None)
    if ref_i is None or ref_i <= i0:
        raise BuildError(f"{name}: no complete month after the baseline")
    reference = months[ref_i]
    return {"name": name, "config": config, "keys": keys, "model_keys": model, "months": months, "series": series,
            "base": base, "baseline_month": base_month, "reference_month": reference, "ref_i": ref_i}


def category_row(c: dict, i: int, fertilizer: str = "index") -> dict[str, float | None]:
    """Changes per input category for month index i, with fertilizer priced by the chosen option.
    A month in which any input is not complete gives None for that input, so no food figure is
    computed from partial data."""
    return {cat: c["series"][k]["change_pct"][i] if complete(c["series"][k]["status"][i]) else None
            for cat, k in category_series(fertilizer).items()}


def input_record(key: str, c: dict, specs: dict, store: dict, health: dict, today: date) -> dict[str, Any]:
    spec, entry, s = specs["series"][key], store["series"][key], c["series"][key]
    i = c["ref_i"]
    record = {
        "key": key, "label": spec["label"], "detail": spec["detail"], "unit": spec["unit_short"],
        "unit_full": spec["unit"], "frequency": spec["frequency"], "monthly_method": spec["monthly_method"],
        "source": f"{spec['publisher']}, via {spec['via']}" if spec.get("via") else spec["publisher"],
        "publisher": spec["publisher"], "series_id": spec["series_id"], "url": spec["url"],
        "geography": spec["geography"], "proxy_for": spec["proxy_for"],
        # A comparison series (urea) can lack the reference month; it then shows no latest value.
        "baseline": round(c["base"][key], 2), "latest": None if s["value"][i] is None else round(s["value"][i], 2),
        "latest_period": c["months"][i], "change_pct": s["change_pct"][i] if complete(s["status"][i]) else None,
        "provisional": s["status"][i] == "provisional",
        "observed_through": obs.latest(entry)[0],
        "valid_through": obs.valid_through(spec, obs.latest(entry)[0]),
        "status": entry.get("status"), "retrieved_at": entry.get("retrieved_at"),
        "new_observation_at": entry.get("new_observation_at"),
        "overdue": health["series"][key]["overdue"],
        "stale": entry.get("status") in ("failed", "rejected"),
    }
    # A month after the reference month that is not complete yet, such as oil so far this month.
    later = [j for j in range(i + 1, len(c["months"])) if s["value"][j] is not None]
    if later:
        j = later[-1]
        record["partial"] = {"month": c["months"][j], "value": round(s["value"][j], 2), "days": s["days"][j],
                             "status": s["status"][j], "change_pct": s["change_pct"][j]}
    return record


def page_data(c: dict, specs: dict, store: dict, health: dict, today: date, built_at: str) -> dict[str, Any]:
    config = c["config"]
    inputs = [input_record(k, c, specs, store, health, today) for k in c["keys"]]
    ref_i = c["ref_i"]
    reference = {k: c["series"][k]["value"][ref_i] if complete(c["series"][k]["status"][ref_i]) else None
                 for k in c["keys"]}
    changes, scenarios, comparisons = {}, {}, {}
    if c["name"] == "hormuz":
        # A scenario meant to be worse than now never uses a price below the reference month.
        assumed = {key: {k: None if reference[k] is None else max(reference[k], sc[k]) if k in sc else reference[k]
                         for k in c["keys"]} for key, sc in config.get("scenarios", {}).items()}
        for option in ["index"] + COMPARISONS:
            out = {"current": category_row(c, ref_i, option)}
            for key, prices in assumed.items():
                out[key] = {cat: None if prices[k] is None else round(pct_change(prices[k], c["base"][k]), CHANGE_DECIMALS)
                            for cat, k in category_series(option).items()}
            if option == "index":
                changes = out
            else:
                comparisons[f"changes_{option}"] = out
        for key, sc in config.get("scenarios", {}).items():
            scenarios[key] = {"label": sc["label"], "basis": sc["basis"],
                              "assumed": {k: None if v is None else round(v, 2) for k, v in assumed[key].items()}}
    else:
        changes["current"] = {"freight": c["series"]["ocean_freight"]["change_pct"][c["ref_i"]]}
    retrieved = [store["series"][k].get("retrieved_at") for k in c["keys"] if store["series"][k].get("retrieved_at")]
    return {
        "model_version": MODEL_VERSION,
        "built_at": built_at,
        "last_updated": max(retrieved)[:10] if retrieved else None,
        "crisis_start": config["crisis_start"],
        "baseline_month": c["baseline_month"],
        "reference_month": c["reference_month"],
        "share_uncertainty_pct": config["share_uncertainty_pct"],
        "inputs": inputs,
        "changes": changes,
        **comparisons,
        "scenarios": scenarios,
        "stale_sources": [i["key"] for i in inputs if i["stale"]],
        "overdue_sources": [i["key"] for i in inputs if i["overdue"]],
        "countries": config["countries"],
        "foods": config["foods"],
    }


def monthly_file(c: dict, specs: dict) -> dict[str, Any]:
    return {
        "crisis": c["name"], "model_version": MODEL_VERSION, "measure": "percentage change against the baseline month",
        "baseline_month": c["baseline_month"], "crisis_start": c["config"]["crisis_start"],
        "reference_month": c["reference_month"], "months": c["months"],
        "inputs": {k: {"label": specs["series"][k]["label"], "unit": specs["series"][k]["unit_short"],
                       "baseline": round(c["base"][k], 4), **c["series"][k]} for k in c["keys"]},
    }


# Downloads ------------------------------------------------------------------------

def csv_text(header: list[str], rows: list[list]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(header)
    w.writerows(["" if v is None else v for v in r] for r in rows)
    return out.getvalue()


def downloads(built: dict[str, dict], store: dict, specs: dict, revisions: list[dict]) -> dict[str, tuple[str, str]]:
    files: dict[str, tuple[str, str]] = {}
    rows = []
    for key, entry in store["series"].items():
        prov = set(entry.get("provisional", []))
        seen = entry.get("first_seen", {})
        for period, value in entry["observations"]:
            rows.append([key, period, value, specs["series"][key]["unit"], "yes" if period in prov else "no",
                         seen.get(period)])
    files["observations.csv"] = ("Every observation Tare stores, as currently published, with the unit, the "
                                 "publisher's provisional flag and the date Tare first retrieved it (blank when "
                                 "it was already published before Tare began tracking it).",
                                 csv_text(["series", "period", "value", "unit", "provisional", "first_retrieved"], rows))
    for name, c in built.items():
        rows = []
        for k in c["keys"]:
            s = c["series"][k]
            for i, m in enumerate(c["months"]):
                rows.append([m, k, s["value"][i], specs["series"][k]["unit"], s["days"][i], s["status"][i],
                             s["change_pct"][i]])
        files[f"{name}-inputs-monthly.csv"] = (
            f"Monthly input prices for the {PAGE_NAMES[name]} page from {c['months'][0]}: the published monthly value, or the "
            "mean of the days published for oil. status is observed, provisional, partial or missing. "
            f"change_vs_baseline_pct compares with {c['baseline_month']}. Nothing is carried forward or filled in.",
            csv_text(["month", "series", "value", "unit", "days_observed", "status", "change_vs_baseline_pct"], rows))
    c = built["hormuz"]
    rows = []
    cats = list(CATEGORY_SERIES)
    r4 = lambda v: None if v is None else round(v, 4)  # noqa: E731
    for i, m in enumerate(c["months"]):
        row, alt = category_row(c, i), category_row(c, i, "urea")
        for food in c["config"]["foods"]:
            parts, alt_parts = contributions(food, row), contributions(food, alt)
            total = None if parts is None else round(sum(parts.values()), 4)
            alt_total = None if alt_parts is None else round(sum(alt_parts.values()), 4)
            rows.append([m, food["id"], food["name"], total, r4(cost_push(food, row))] +
                        [None if parts is None else round(parts[cat], 4) for cat in cats] +
                        [alt_total, r4(cost_push(food, alt)), None if alt_parts is None else round(alt_parts["fertilizer"], 4)] +
                        ["complete" if parts is not None else "incomplete", MODEL_VERSION])
    files["hormuz-foods-monthly.csv"] = (
        "Weighted input change for each food and month, reconstructed with the current model "
        f"(version {MODEL_VERSION}), against {c['baseline_month']}, and the contribution of each input category in "
        "percentage points; before rounding, the contributions add up to the total. Fertilizer is priced with the "
        "World Bank fertilizer index. The three columns that end in _urea repeat the total, the full pass-through and "
        "the fertilizer contribution with Middle East urea as the fertilizer price instead. Months in which any input "
        "is partial or missing are left empty; status refers to the index columns. full_pass_through_pct is the "
        "measured cost share (2017 US cost structure) times that change: what the inputs alone would add to the "
        "producer price if every cost were passed on in full and nothing else changed. No column is a food price or "
        "a forecast, and every month is a reconstruction with the current model.",
        csv_text(["month", "food_id", "food", "weighted_input_change_pct", "full_pass_through_pct"] +
                 [f"contribution_{cat}_pp" for cat in cats] +
                 ["weighted_input_change_urea_pct", "full_pass_through_urea_pct", "contribution_fertilizer_urea_pp"] +
                 ["status", "model_version"], rows))
    hz, rs = built["hormuz"]["config"], built["red-sea"]["config"]
    red = {f["id"]: f for f in rs["foods"]}
    rows = []
    for f in hz["foods"]:
        cs = f["cost_share"]
        rows.append([f["id"], f["name"], f["category"], " ".join(f["dietary"]), cs["total_pct"]] +
                    [cs["by_category_pct"][cat] for cat in cats] +
                    [cs["bea_code"], cs["bea_industry"], cs["match"], f.get("handset_share_v1_pct"),
                     red[f["id"]]["exposure_share_pct"]])
    files["foods.csv"] = (
        "The parameters for each food. hormuz_cost_share_pct is measured: the share of the US producer price "
        "spent, directly and through the supply chain, on oil products, gas, electricity, fertilizer and "
        "plastics resin, from the BEA 2017 input-output tables, split by category; bea_code is the industry used and "
        "match says how well it fits the food (see CALIBRATION.md). hormuz_handset_share_v1_pct is the version 1 "
        "estimate, kept for comparison and not used. red_sea_exposure_share_pct is an assumption set by hand, "
        "with no measured source.",
        csv_text(["food_id", "food", "category", "dietary", "hormuz_cost_share_pct"] +
                 [f"hormuz_cost_share_{cat}_pct" for cat in cats] +
                 ["bea_code", "bea_industry", "match", "hormuz_handset_share_v1_pct", "red_sea_exposure_share_pct"],
                 rows))
    rows = []
    for crisis, cfg in (("hormuz", hz), ("red-sea", rs)):
        for co in cfg["countries"]:
            extra = {k: v for k, v in co.items() if k.endswith("_pct")}
            rows.append([crisis, co["code"], co["name"], co["impact_multiplier"], co["data_confidence"],
                         json.dumps(extra, sort_keys=True)])
    files["countries.csv"] = ("Country multipliers and the route dependencies behind them, for each page. All are "
                              "assumptions set by hand. The Red Sea page uses them; the Hormuz page no longer does "
                              "(its shares are measured for the US only) and they are kept for the record.",
                              csv_text(["crisis", "code", "country", "multiplier", "data_confidence",
                                        "dependencies_pct"], rows))
    files["revisions.csv"] = ("Every change Tare has detected to a value it had already stored: the date it was "
                              "detected, the series, the period, the old and new values.",
                              csv_text(["detected", "series", "period", "old", "new", "change_pct", "route"],
                                       [[r["detected"], r["series"], r["period"], r["old"], r["new"],
                                         r["change_pct"], r.get("route")] for r in revisions]))
    return files


def write_downloads(files: dict[str, tuple[str, str]], built_at: str) -> None:
    folder = DATA_DIR / "downloads"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"model_version": MODEL_VERSION, "built_at": built_at, "licence": "Apache-2.0 for Tare's own "
                "parameters and calculations; observations remain subject to each publisher's terms.", "files": []}
    for name, (about, text) in files.items():
        (folder / name).write_text(text, encoding="utf-8")
        lines = text.splitlines()
        manifest["files"].append({"file": name, "about": about, "columns": lines[0].split(","),
                                  "rows": len(lines) - 1, "sha256": hashlib.sha256(text.encode()).hexdigest()})
    for stale in folder.glob("*.csv"):
        if stale.name not in files:
            stale.unlink()
    write_json(folder / "manifest.json", manifest)


# Migration ------------------------------------------------------------------------

def preserve_v1_pages() -> list[str]:
    """Copy the last version 1 page data into the archive before version 2 replaces it."""
    kept = []
    for name in ("foods.json", "red-sea.json"):
        path, target = DATA_DIR / name, DATA_DIR / "archive-v1" / name
        if path.exists() and not target.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if "model_version" not in data:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                kept.append(name)
    return kept


# Main -----------------------------------------------------------------------------

def build(today: date, built_at: str) -> dict[str, Any]:
    specs = obs.load_specs()
    store = obs.load_store()
    revisions = obs.load_revisions()
    used_by = {k: [n for n, c in CRISES.items() if k in c["series"]] for k in specs["series"]}
    health = obs.health(store, specs, today, used_by)
    kept = preserve_v1_pages()
    built = {name: build_crisis(name, store, specs, today) for name in CRISES}
    pages = {}
    for name, c in built.items():
        pages[name] = page_data(c, specs, store, health, today, built_at)
        write_json(DATA_DIR / CRISES[name]["page"], pages[name])
        write_json(DATA_DIR / "monthly" / f"{name}.json", monthly_file(c, specs), compact=True)
    index = {}
    for name, c in built.items():
        index[name] = report.write_reports(c, pages[name], revisions, specs, DATA_DIR / "reports" / name)
    write_json(DATA_DIR / "reports" / "index.json", index)
    write_downloads(downloads(built, store, specs, revisions), built_at)
    health["built_at"] = built_at
    health["model_version"] = MODEL_VERSION
    health["pages"] = {name: {"reference_month": c["reference_month"], "baseline_month": c["baseline_month"],
                              "months": [c["months"][0], c["months"][-1]]} for name, c in built.items()}
    health["archived_v1_files"] = kept
    write_json(DATA_DIR / "health.json", health)
    check_outputs(built, pages)
    return health


def check_outputs(built: dict, pages: dict) -> None:
    """Cross-check what was written, so an inconsistent build never ships."""
    for name, c in built.items():
        page = json.loads((DATA_DIR / CRISES[name]["page"]).read_text(encoding="utf-8"))
        hist = json.loads((DATA_DIR / "monthly" / f"{name}.json").read_text(encoding="utf-8"))
        i = hist["months"].index(page["reference_month"])
        for item in page["inputs"]:
            if hist["inputs"][item["key"]]["change_pct"][i] != item["change_pct"]:
                raise BuildError(f"{name}: {item['key']} differs between the page and its monthly history")
            if hist["inputs"][item["key"]]["change_pct"][hist["months"].index(page["baseline_month"])] != 0:
                raise BuildError(f"{name}: {item['key']} is not zero in the baseline month")
        if name == "hormuz":
            for food in page["foods"]:
                for scenario, changes in page["changes"].items():
                    if input_change(food, changes) is None:
                        raise BuildError(f"hormuz: {food['id']} has no input change for {scenario}")
            # A comparison may lack the reference month (the page then shows none), but never a scenario key.
            for option in COMPARISONS:
                if set(page[f"changes_{option}"]) != set(page["changes"]):
                    raise BuildError(f"hormuz: changes_{option} does not cover the same scenarios as changes")


def summary_markdown(health: dict) -> str:
    lines = ["## Build", "", f"Model {health['model_version']}, built {health['built_at']}.", "",
             "| Series | Level | Latest | Expected by now | Last retrieval | Notes |", "|---|---|---|---|---|---|"]
    for key, s in health["series"].items():
        note = "; ".join(s["messages"])[:160].replace("|", "/")
        lines.append(f"| {key} | {s['level']} | {s['latest_period']} | {s['expected_period']} | "
                     f"{(s['retrieved_at'] or '')[:10]} | {note} |")
    for name, p in health["pages"].items():
        lines.append(f"\n{name}: reference month {p['reference_month']}, history {p['months'][0]} to {p['months'][1]}.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build every published file from stored observations.")
    parser.add_argument("--today", help="build as of this date (YYYY-MM-DD), for tests and replays")
    args = parser.parse_args(argv)
    # With --today the build is a replay: its timestamp is that date, so the output is byte-identical.
    if args.today:
        today = date.fromisoformat(args.today)
        built_at = f"{today.isoformat()}T00:00:00Z"
    else:
        now = datetime.now(timezone.utc)
        today, built_at = now.date(), obs.stamp(now)
    try:
        health = build(today, built_at)
    except BuildError as exc:
        print(f"::error title=Build failed::{exc}" if os.environ.get("GITHUB_ACTIONS") else f"Build failed: {exc}")
        return 1
    text = summary_markdown(health)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)
    for key, s in health["series"].items():
        if s["level"] != "ok":
            msg = "; ".join(s["messages"]) or s["status"]
            print(f"::warning title={key} {s['status']}::{msg}" if os.environ.get("GITHUB_ACTIONS")
                  else f"warning: {key}: {msg}")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
