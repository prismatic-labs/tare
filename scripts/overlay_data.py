#!/usr/bin/env python3
"""
overlay_data.py: bring the data branch into a site build without losing newer observations.

The `data` branch holds what the scheduled refresh stored, and the version 1
archive. The copy of data/ committed to main is only as recent as its last
commit. Every file on the branch is copied over main's copy, except two that
are merged:

  observations.json  merged series by series and period by period. Every period
                     either side holds is kept. Where both hold a period, the
                     value comes from the vintage retrieved later (the branch on
                     a tie). If the two values differ by more than the revision
                     limit and the revision log does not record that change, the
                     overlay stops with an error, so nothing is deployed.
  revisions.json     the union of both logs, in detection order.

A side whose observations fail validation (malformed, implausible, in the
future) is not used for that series; if neither side passes, the overlay stops.

Everything else in data/ is rebuilt afterwards by build.py, so a page file
copied from the branch never reaches readers unless the build reproduces it.

Exit codes: 0 when the merge is complete, 1 when it found a conflict it cannot resolve.

Run:  python3 scripts/overlay_data.py [branch_data_dir] [dest_data_dir] [--today YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import observations as obs
from tare_model import DATA_DIR, REPO_ROOT, write_json

MERGED = ("observations.json", "revisions.json")


class OverlayError(Exception):
    pass


def read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def valid(key: str, spec: dict, entry: dict, today: date) -> tuple[bool, str]:
    rows = entry.get("observations")
    if not rows:
        return False, "no observations"
    checked, errors, _ = obs.check(key, spec, rows, None, today)
    if errors or checked != rows:
        return False, "observations fail validation: " + ("; ".join(errors[:2]) or "not in date order")
    return True, ""


def explained(revisions: list[dict], key: str, period: str, value: float) -> bool:
    """Whether the revision log records a change of this period to this value."""
    return any(r["series"] == key and r["period"] == period and r["new"] == value for r in revisions)


def merge_entry(key: str, spec: dict, main: dict, branch: dict, revisions: list[dict],
                today: date) -> tuple[dict | None, list[str]]:
    """Merge one series. Returns the merged entry (None when neither side has one) and notes."""
    notes = []
    main_ok, main_why = valid(key, spec, main, today) if main else (False, "")
    branch_ok, branch_why = valid(key, spec, branch, today) if branch else (False, "")
    if main and not main_ok:
        notes.append(f"{key}: main's entry not used, {main_why}")
    if branch and not branch_ok:
        notes.append(f"{key}: the branch's entry not used, {branch_why}")
    if not main_ok and not branch_ok:
        if main or branch:
            raise OverlayError(f"{key}: neither main nor the branch has valid observations")
        return None, notes
    if not main_ok:
        return branch, notes
    if not branch_ok:
        return main, notes

    # The newer vintage is the one retrieved later; the branch wins a tie.
    branch_newer = (branch.get("retrieved_at") or "") >= (main.get("retrieved_at") or "")
    new, old = (branch, main) if branch_newer else (main, branch)
    new_values, old_values = dict(map(tuple, new["observations"])), dict(map(tuple, old["observations"]))
    for period in sorted(set(new_values) & set(old_values)):
        a, b = old_values[period], new_values[period]
        if a != b and a and abs(b - a) > abs(a) * obs.MAX_REVISION_PCT / 100 + 1e-9 \
                and not explained(revisions, key, period, b):
            raise OverlayError(f"{key} {period}: main and the branch disagree ({a} and {b}), by more than "
                               f"{obs.MAX_REVISION_PCT:.0f}%, and the revision log does not record the change")
    values = {**old_values, **new_values}
    only_old = sorted(set(old_values) - set(new_values))
    if only_old:
        notes.append(f"{key}: kept {len(only_old)} period(s) that only the older vintage holds, from {only_old[0]}")
    new_flags, old_flags = set(new.get("provisional", [])), set(old.get("provisional", []))
    flags = {p for p in values if (p in new_flags if p in new_values else p in old_flags)}
    first_seen = dict(old.get("first_seen", {}))
    for p, d in new.get("first_seen", {}).items():
        first_seen[p] = min(d, first_seen.get(p, d))

    merged: dict[str, Any] = {k: v for k, v in new.items() if k not in ("observations", "provisional", "first_seen")}
    merged["observations"] = [[p, values[p]] for p in sorted(values)]
    merged["provisional"] = sorted(flags)
    merged["first_seen"] = first_seen
    # What the last attempt did comes from whichever side attempted last.
    last = max((main, branch), key=lambda e: e.get("attempted_at") or "")
    for field in ("attempted_at", "status", "messages"):
        if field in last:
            merged[field] = last[field]
    newest = max(main.get("new_observation_at") or "", branch.get("new_observation_at") or "")
    if newest:
        merged["new_observation_at"] = newest
    return merged, notes


def merge_store(branch: Path, dest: Path, revisions: list[dict], today: date) -> list[str]:
    """Merge the branch's observation store into dest's. Return notes about the merge."""
    remote_path, local_path = branch / "observations.json", dest / "observations.json"
    if not remote_path.exists():
        return ["the branch has no observations.json yet (first version 2 deployment)"]
    specs = obs.load_specs()["series"]
    remote = obs.load_store(remote_path)
    local = obs.load_store(local_path) if local_path.exists() else {"schema": obs.SCHEMA, "series": {}}
    notes = []
    series: dict[str, dict] = {}
    from_branch = set()
    for key in sorted(set(remote["series"]) | set(local["series"])):
        if key not in specs:
            notes.append(f"{key}: not in config/series.json, ignored")
            continue
        m, b = local["series"].get(key, {}), remote["series"].get(key, {})
        entry, more = merge_entry(key, specs[key], m, b, revisions, today)
        notes += more
        if entry is not None:
            series[key] = entry
            if b and entry.get("retrieved_at") == b.get("retrieved_at"):
                from_branch.add(key)
    local["series"] = series
    # Keep each cross-check with the vintage it compared.
    local["cross_checks"] = [c for c in local.get("cross_checks", []) if c["series"] not in from_branch]
    local["cross_checks"] += [c for c in remote.get("cross_checks", []) if c["series"] in from_branch]
    local["refreshed_at"] = max(local.get("refreshed_at") or "", remote.get("refreshed_at") or "") or None
    write_json(local_path, local, compact=True)
    return notes


def merged_revisions(branch: Path, dest: Path) -> list[dict]:
    def ident(r):
        return (r["detected"], r["series"], r["period"], r["old"], r["new"])

    merged, seen = [], set()
    for r in read(dest / "revisions.json", []) + read(branch / "revisions.json", []):
        if ident(r) not in seen:
            seen.add(ident(r))
            merged.append(r)
    merged.sort(key=lambda r: (r["detected"], r["series"], r["period"]))
    return merged


def overlay(branch: Path, dest: Path, today: date | None = None) -> list[str]:
    if not branch.is_dir():
        raise OverlayError(f"{branch} is not a directory")
    today = today or datetime.now(timezone.utc).date()
    revisions = merged_revisions(branch, dest)
    notes = merge_store(branch, dest, revisions, today)
    if revisions:
        write_json(dest / "revisions.json", revisions)
    shutil.copytree(branch, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*MERGED))
    return notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge the data branch into a site build.")
    parser.add_argument("branch", nargs="?", type=Path, default=REPO_ROOT / ".data-branch" / "data")
    parser.add_argument("dest", nargs="?", type=Path, default=DATA_DIR)
    parser.add_argument("--today", help="validate as of this date (YYYY-MM-DD)")
    args = parser.parse_args(argv)
    try:
        notes = overlay(args.branch, args.dest, date.fromisoformat(args.today) if args.today else None)
    except OverlayError as exc:
        print(f"::error title=Overlay failed::{exc}")
        return 1
    for note in notes:
        print(f"overlay: {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
