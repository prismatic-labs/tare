"""
observations.py: the store of published observations, and the checks that guard it.

data/observations.json keeps, for each series, every observation as currently
published, plus what we know about it:

  observations         [[period, value], ...] in date order
  provisional          periods the publisher marks as provisional (inferred from the
                       publisher's revision window when a fallback route has no flags)
  first_seen           period -> the date Tare first retrieved it (absent for periods
                       that were already published at the first load)
  retrieved_at         the last time a retrieval passed every check
  attempted_at         the last time a retrieval was attempted
  new_observation_at   the last time a new period appeared
  route                the route that delivered the stored observations
  status               what the last attempt did: new, revised, unchanged,
                       failed (nothing usable came back) or rejected (a
                       response came back but failed a check)
  messages             the reasons behind that status

A retrieval that fails or is rejected never changes stored observations. A
retrieval that is accepted replaces the stored vintage, and every changed value
is written to data/revisions.json with the date it was detected, so value
revisions after the first load can be traced. Changes to provisional flags and
the values at the first load are not logged.
"""

from __future__ import annotations

import calendar
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tare_model import CONFIG_DIR, DATA_DIR, write_json

STORE_FILE = DATA_DIR / "observations.json"
REVISIONS_FILE = DATA_DIR / "revisions.json"
SCHEMA = 1
# A published value that moves by more than this between vintages is more
# likely a changed unit or a broken feed than a revision.
MAX_REVISION_PCT = 15.0


def load_specs() -> dict[str, Any]:
    return json.loads((CONFIG_DIR / "series.json").read_text(encoding="utf-8"))


def load_store(path: Path = STORE_FILE) -> dict[str, Any]:
    if not path.exists():
        return {"schema": SCHEMA, "series": {}}
    store = json.loads(path.read_text(encoding="utf-8"))
    if store.get("schema") != SCHEMA:
        raise ValueError(f"{path.name}: unknown schema {store.get('schema')}")
    return store


def load_revisions(path: Path = REVISIONS_FILE) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


# Periods ------------------------------------------------------------------------

def period_end(period: str) -> date:
    """The last day a period covers: the day itself, or the last day of the month."""
    if len(period) == 10:
        return date.fromisoformat(period)
    y, m = int(period[:4]), int(period[5:7])
    return date(y, m, calendar.monthrange(y, m)[1])


def month_add(month: str, n: int) -> str:
    y, m = int(month[:4]), int(month[5:7]) - 1 + n
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def months_between(first: str, last: str) -> list[str]:
    out, m = [], first
    while m <= last:
        out.append(m)
        m = month_add(m, 1)
    return out


def expected_latest(spec: dict[str, Any], today: date) -> str:
    """The newest period the publisher should have released by `today`, allowing for its lag."""
    allowed = today - timedelta(days=spec["publication_lag_days"] + spec["grace_days"])
    if spec["frequency"] == "daily":
        return allowed.isoformat()
    month = allowed.strftime("%Y-%m")
    return month if period_end(month) <= allowed else month_add(month, -1)


def valid_through(spec: dict, latest: str) -> str:
    """Last UTC date before the next observation becomes overdue."""
    lag = timedelta(days=spec["publication_lag_days"] + spec["grace_days"])
    if spec["frequency"] == "daily":
        return (period_end(latest) + lag).isoformat()
    return (period_end(month_add(latest, 1)) + lag - timedelta(days=1)).isoformat()


def is_overdue(spec: dict[str, Any], latest: str | None, today: date) -> bool:
    return latest is None or latest < expected_latest(spec, today)


# Checks -------------------------------------------------------------------------

def well_formed(period: Any, daily: bool) -> bool:
    if not isinstance(period, str) or len(period) != (10 if daily else 7):
        return False
    try:
        date.fromisoformat(period if daily else period + "-01")
    except ValueError:
        return False
    return True


def check(key: str, spec: dict[str, Any], rows: list, saved: list | None, today: date) -> tuple[list, list[str], list[str]]:
    """Validate a fetched series. Returns (sorted rows, errors, warnings).

    Errors mean the response must not replace the stored series. Warnings are
    reported but do not block it.
    """
    errors: list[str] = []
    warnings: list[str] = []
    daily = spec["frequency"] == "daily"
    lo, hi = spec["plausible"]
    seen: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            errors.append(f"malformed row {row!r:.60}")
            continue
        period, value = row
        if not well_formed(period, daily):
            errors.append(f"malformed period {period!r}")
            continue
        if period in seen:
            errors.append(f"repeated period {period}")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            errors.append(f"non-numeric value on {period}")
            continue
        if (period if daily else period + "-01") > today.isoformat():
            errors.append(f"period {period} is in the future")
        elif not daily and period >= today.strftime("%Y-%m"):
            errors.append(f"month {period} has not ended")
        if not lo <= value <= hi:
            errors.append(f"{value} on {period} is outside {lo} to {hi}; the unit may have changed")
        seen[period] = float(value)
    if errors:
        return [], errors[:5], warnings
    if not seen:
        return [], ["the source returned no observations"], warnings

    ordered = sorted(seen.items())
    if saved:
        start = spec["start"][: 10 if daily else 7]
        lost = [p for p, _ in saved if p >= start and p not in seen]
        if lost:
            errors.append(f"the response lost {len(lost)} saved observations, for example {lost[-1]}")
        for period, old in saved:
            new = seen.get(period)
            if new is not None and old and abs(new - old) > abs(old) * MAX_REVISION_PCT / 100 + 1e-9:
                errors.append(f"{period} moved from {old} to {new}, more than {MAX_REVISION_PCT:.0f}%")
                break

    limit = spec.get("max_step_pct")
    if limit:
        for (p0, v0), (p1, v1) in zip(ordered, ordered[1:]):
            if abs(v1 / v0 - 1) * 100 > limit:
                warnings.append(f"{p0} to {p1}: {v0} to {v1}, a move of more than {limit}%")
    if daily and spec.get("min_days_per_month"):
        counts: dict[str, int] = {}
        for p, _ in ordered:
            counts[p[:7]] = counts.get(p[:7], 0) + 1
        current = today.strftime("%Y-%m")
        thin = [m for m, n in counts.items() if n < spec["min_days_per_month"] and m != current and m > ordered[0][0][:7]]
        if thin:
            warnings.append(f"few daily observations in {', '.join(thin[-3:])}")
    return [[p, v] for p, v in ordered], errors, warnings


# Merging ------------------------------------------------------------------------

def stamp(now: datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def apply(key: str, spec: dict[str, Any], entry: dict[str, Any] | None, fetched, failures: list[str],
          now: datetime) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fold one retrieval into a stored series. Returns the new entry and revision records."""
    entry = dict(entry or {"observations": [], "provisional": [], "first_seen": {}})
    entry["first_seen"] = dict(entry.get("first_seen", {}))
    entry.setdefault("provisional", [])
    entry["attempted_at"] = stamp(now)
    saved = entry.get("observations") or []
    if fetched is None:
        entry.update(status="failed", messages=failures[-3:] or ["no route returned data"])
        return entry, []
    rows, errors, warnings = check(key, spec, fetched.rows, saved, now.date())
    if errors:
        entry.update(status="rejected", messages=[f"{fetched.route}: {e}" for e in errors])
        return entry, []

    old = dict(map(tuple, saved))
    day = now.date().isoformat()
    revisions = [{"detected": day, "series": key, "period": p, "old": old[p], "new": v,
                  "change_pct": round((v / old[p] - 1) * 100, 3), "route": fetched.route}
                 for p, v in rows if p in old and old[p] != v]
    added = [p for p, _ in rows if p not in old]
    keep = [[p, v] for p, v in saved if p < rows[0][0] and p not in dict(rows)]
    entry["observations"] = keep + rows
    entry["provisional"] = provisional_flags(spec, entry, fetched)
    if saved:  # after a first full load, first_seen dates mean something
        for p in added:
            entry["first_seen"].setdefault(p, day)
    entry["route"] = fetched.route
    entry["retrieved_at"] = stamp(now)
    if added:
        entry["new_observation_at"] = stamp(now)
    entry["status"] = "new" if added else "revised" if revisions else "unchanged"
    entry["messages"] = warnings[:5] + ([f"earlier routes failed: {'; '.join(failures)}"] if failures else [])
    if fetched.note:
        entry["publisher_note"] = fetched.note
    return entry, revisions


def provisional_flags(spec: dict[str, Any], entry: dict[str, Any], fetched) -> list[str]:
    """The publisher's flags when the route reports them. A route without flags (a FRED
    copy of a BLS series) must not turn provisional values into final ones: the latest
    periods inside the publisher's revision window stay provisional."""
    if fetched.provisional is not None:
        return sorted(fetched.provisional)
    periods = [p for p, _ in entry["observations"]]
    window = spec.get("provisional_months")
    if window:
        return periods[-window:]
    present = set(periods)
    return sorted(p for p in entry.get("provisional", []) if p in present)


def latest(entry: dict[str, Any] | None) -> tuple[str, float] | tuple[None, None]:
    obs = (entry or {}).get("observations") or []
    return (obs[-1][0], obs[-1][1]) if obs else (None, None)


# Health -------------------------------------------------------------------------

def health(store: dict[str, Any], specs: dict[str, Any], today: date, used_by: dict[str, list[str]]) -> dict[str, Any]:
    """Summarise freshness and the last retrieval for every series, for readers and for CI."""
    out: dict[str, Any] = {}
    levels = []
    for key, spec in specs["series"].items():
        entry = store["series"].get(key)
        period, value = latest(entry)
        expected = expected_latest(spec, today)
        overdue = is_overdue(spec, period, today)
        status = (entry or {}).get("status", "missing")
        messages = list((entry or {}).get("messages", []))
        if entry is None or period is None:
            level = "error"
        elif status in ("failed", "rejected") or overdue:
            level = "warning"
        else:
            level = "ok"
        if overdue and period:
            messages.append(f"latest observation {period}; the publisher's usual lag means {expected} should be out")
        levels.append(level)
        out[key] = {
            "level": level,
            "status": status,
            "latest_period": period,
            "latest_value": value,
            "expected_period": expected,
            "overdue": overdue,
            "valid_through": valid_through(spec, period) if period else None,
            "publication_lag_days": spec["publication_lag_days"],
            "grace_days": spec["grace_days"],
            "provisional": (entry or {}).get("provisional", []),
            "retrieved_at": (entry or {}).get("retrieved_at"),
            "attempted_at": (entry or {}).get("attempted_at"),
            "new_observation_at": (entry or {}).get("new_observation_at"),
            "route": (entry or {}).get("route"),
            "messages": messages,
            "used_by": used_by.get(key, []),
        }
    if any(check.get("status") != "ok" or not check.get("months_compared")
           for check in store.get("cross_checks", [])):
        levels.append("warning")
    overall = "error" if "error" in levels else "warning" if "warning" in levels else "ok"
    return {"checked_on": today.isoformat(), "overall": overall, "series": out,
            "cross_checks": store.get("cross_checks", [])}
