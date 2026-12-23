#!/usr/bin/env python3
"""
refresh.py: retrieve every series in config/series.json and update data/observations.json.

    python3 scripts/refresh.py            fetch, check and store
    python3 scripts/refresh.py --only brent,gas

Each response must pass validation before the search stops. If every route
fails, keep the stored observations and mark the series failed or rejected.
Accepted responses replace the stored vintage. Every change to an existing
value goes to data/revisions.json.

Exit codes: 0 when at least one series was retrieved and accepted, 2 when
none was (the scheduled job then stops: nothing new was learned), 1 on a
programming error. A series that failed, was rejected or is overdue keeps its
stored observations, is reported as a warning here and in data/health.json,
and is shown to readers as cached or late. One late publisher does not hold
back the others.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import sys
from datetime import datetime, timezone

import observations as obs
import sources
from tare_model import write_json

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger("refresh")


def refresh_series(key: str, spec: dict, saved: dict | None, now: datetime) -> tuple[dict, list]:
    """Validate each candidate against the same saved vintage. Commit only the winner."""
    failures = []
    rejected = None
    overdue = None
    for fetched in sources.candidates(key, spec, failures):
        entry, revisions = obs.apply(key, spec, saved, fetched, failures, now)
        if entry["status"] != "rejected":
            period = obs.latest(entry)[0]
            if not obs.is_overdue(spec, period, now.date()):
                return entry, revisions
            failures.append(f"{fetched.route}: latest observation {period} overdue")
            # Keep the overdue response with the newest period; on a tie, the earlier
            # (higher-priority) route wins.
            if overdue is None or (period or "") > (obs.latest(overdue[0])[0] or ""):
                overdue = entry, revisions
            continue
        rejected = entry
        failures.extend(entry["messages"])
        log.warning("%s: %s", key, entry["messages"][0])
    if overdue is not None:
        entry, revisions = overdue
        entry["messages"] = failures
        return entry, revisions
    if rejected is not None:
        rejected["messages"] = failures
        return rejected, []
    return obs.apply(key, spec, saved, None, failures, now)


def cross_check(store: dict, specs: dict) -> list[dict]:
    """Compare monthly means of a daily series with a second publisher's monthly value."""
    results = []
    for check in specs.get("cross_checks", []):
        key = check["series"]
        spec = specs["series"][key]
        result = {"series": key, "against": f"{check['publisher']}: {check['against']}",
                  "months_compared": 0, "largest_gap_pct": None, "largest_gap_month": None,
                  "status": "unavailable"}
        results.append(result)
        rows = store["series"].get(key, {}).get("observations", [])
        if not rows:
            result["message"] = "No stored observations"
            continue
        try:
            other = sources.world_bank(check["against"], check.get("against_unit"), spec["start"]).rows
        except sources.SourceError as exc:
            result["message"] = str(exc)
            continue
        months: dict[str, list[float]] = {}
        for p, v in rows:
            months.setdefault(p[:7], []).append(v)
        gaps = []
        for month, value in other[-12:]:
            values = months.get(month, [])
            if len(values) >= spec.get("min_days_per_month", 15) and math.isfinite(value) and value > 0:
                gaps.append((month, (sum(values) / len(values) / value - 1) * 100))
        if not gaps:
            result["message"] = "No overlapping months with sufficient observations"
            continue
        month, gap = max(gaps, key=lambda g: abs(g[1]))
        result.update(months_compared=len(gaps), largest_gap_pct=round(gap, 2), largest_gap_month=month,
                      status="ok" if abs(gap) <= check["max_gap_pct"] else "warning")
    return results


def summary_markdown(store: dict, specs: dict, revisions: list[dict]) -> str:
    lines = ["## Data refresh", "", "| Series | Result | Latest observation | Route | Notes |", "|---|---|---|---|---|"]
    for key in specs["series"]:
        e = store["series"].get(key, {})
        period, value = obs.latest(e)
        note = "; ".join(e.get("messages", []))[:180].replace("|", "/")
        lines.append(f"| {key} | {e.get('status', 'missing')} | {period} = {value} | {e.get('route', '')} | {note} |")
    if revisions:
        lines += ["", f"{len(revisions)} published values were revised in this run."]
    for c in store.get("cross_checks", []):
        detail = (f"largest gap {c['largest_gap_pct']}% in {c['largest_gap_month']}"
                  if c.get("months_compared") else c.get("message", "no months compared"))
        lines.append(f"\nCross-check {c['series']} against {c['against']}: {c['status']}, {detail}.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", help="comma-separated series keys")
    args = parser.parse_args(argv)

    specs = obs.load_specs()
    store = obs.load_store()
    all_revisions = obs.load_revisions()
    now = datetime.now(timezone.utc)
    keys = args.only.split(",") if args.only else list(specs["series"])
    failed, accepted = [], 0
    new_revisions: list[dict] = []
    for key in keys:
        spec = specs["series"][key]
        entry, revisions = refresh_series(key, spec, store["series"].get(key), now)
        store["series"][key] = entry
        new_revisions += revisions
        period, value = obs.latest(entry)
        accepted += entry["status"] in ("new", "revised", "unchanged")
        if entry["status"] not in ("new", "revised", "unchanged") or obs.is_overdue(spec, period, now.date()):
            failed.append(key)
        log.info("%-13s %-9s latest %s = %s via %s%s", key, entry["status"], period, value, entry.get("route"),
                 ("  " + "; ".join(entry.get("messages", []))) if entry.get("messages") else "")
    store["cross_checks"] = cross_check(store, specs)
    store["refreshed_at"] = obs.stamp(now)

    write_json(obs.STORE_FILE, store, compact=True)
    if new_revisions:
        write_json(obs.REVISIONS_FILE, all_revisions + new_revisions)
    summary = summary_markdown(store, specs, new_revisions)
    if not accepted:
        summary += "\n**Nothing was retrieved. Publication stopped.**\n"
    elif failed:
        summary += "\n**Published with cached or late data for** " + ", ".join(failed) + ".\n"
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(summary)
    for check in store["cross_checks"]:
        if check["status"] != "ok":
            print(f"::warning::{check['series']} cross-check {check['status']}")
    for key in failed:
        entry = store["series"][key]
        expected = obs.expected_latest(specs["series"][key], now.date())
        print(f"::warning title={key} {entry['status']}::latest {obs.latest(entry)[0]}, expected at least "
              f"{expected}. {'; '.join(entry.get('messages', []))[:300]}")
    if not accepted:
        log.error("No series was retrieved and accepted. Stored observations are unchanged.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
