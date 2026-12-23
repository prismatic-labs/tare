"""
report.py: a short factual report for each complete month, built from the data alone.

Every sentence comes from a fixed template filled with numbers, so the same data
always gives the same words. The reports describe what the published prices
did and how the modelled input index moved. They make no claim about causes:
nothing here says that a disruption caused a price change.
"""

from __future__ import annotations

import re
import statistics
from pathlib import Path
from typing import Any

from tare_model import (CATEGORY_SERIES, MODEL_VERSION, category_series, contributions, cost_push, fixed, signed_fixed,
                        write_json)

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
CATEGORY_NAME = {"fuel": "oil", "gas": "gas", "electricity": "electricity", "fertilizer": "fertilizer",
                 "petrochemical": "plastics resin"}
SERIES_PHRASE = {
    "brent": "Brent crude oil averaged {value} a barrel",
    "gas": "European gas (TTF) averaged {value} per million Btu",
    "electricity": "The EU producer price index for electricity, gas and steam supply was {value}",
    "fertilizer_index": "The World Bank fertilizer price index was {value}",
    "urea": "Middle East urea averaged {value} a tonne",
    "plastics": "The US producer price index for plastics resins was {value}",
    "ocean_freight": "The US producer price index for deep sea freight was {value}",
}
COMPLETE = ("observed", "provisional")


def subject(key: str) -> str:
    """The series as a sentence subject: the words of its phrase before the verb."""
    return re.split(r" (?:averaged|was) ", SERIES_PHRASE[key])[0]


def month_name(m: str) -> str:
    return f"{MONTHS[int(m[5:7]) - 1]} {m[:4]}"


def signed(v: float, digits: int = 1) -> str:
    return signed_fixed(v, digits) + "%"


def money(key: str, v: float) -> str:
    return f"${v:,.2f}" if key in ("brent", "gas", "urea") else f"{v:,.2f}"


def move(v: float) -> str:
    text = fixed(v)
    return "unchanged from" if float(text.lstrip("−")) == 0 else \
        f"{text.lstrip('−')}% {'lower' if text.startswith('−') else 'higher'} than"


def versus(v: float) -> str:
    text = fixed(v)
    return "level with" if float(text.lstrip("−")) == 0 else \
        f"{text.lstrip('−')}% {'below' if text.startswith('−') else 'above'}"


def printed(v: float) -> float:
    """The value as the reports print it, to one decimal, for comparisons and JSON."""
    text = fixed(v)
    return -float(text[1:]) if text.startswith("−") else float(text)


def tied(values: dict[str, float], key: str) -> list[str]:
    """Every food whose value, as printed, equals the value printed for key."""
    target = printed(values[key])
    return sorted(k for k, v in values.items() if printed(v) == target)


def who(ids: list[str], names: dict[str, str]) -> str:
    """'apples', or 'apples and 3 other foods' when several share the printed value. The first
    food in alphabetical order of its id is named, so the wording never depends on sort order."""
    others = len(ids) - 1
    name = names[ids[0]].lower()
    return name if not others else f"{name} and {others} other food{'s' if others != 1 else ''}"


def input_lines(c: dict, i: int) -> tuple[list[dict], list[str]]:
    months, base = c["months"], c["baseline_month"]
    rows, lines = [], []
    for key in c["keys"]:
        s = c["series"][key]
        v = s["value"][i]
        if s["status"][i] not in COMPLETE:
            # Only a comparison series (urea) can be incomplete in a month the report covers.
            rows.append({"key": key, "value": None, "status": s["status"][i]})
            lines.append(f"{subject(key)} has no complete figure for {month_name(months[i])}.")
            continue
        # A month before this one is compared only when it is complete itself.
        p = s["value"][i - 1] if s["status"][i - 1] in COMPLETE else None
        row = {"key": key, "value": v, "previous": p, "previous_status": s["status"][i - 1],
               "status": s["status"][i], "days": s["days"][i],
               "change_vs_previous_pct": None if p is None else round((v / p - 1) * 100, 2),
               "change_vs_baseline_pct": s["change_pct"][i]}
        rows.append(row)
        text = SERIES_PHRASE[key].format(value=money(key, v)) + f" in {month_name(months[i])}"
        if p is not None:
            text += f", {move(row['change_vs_previous_pct'])} in {month_name(months[i - 1])}"
        text += f" and {versus(row['change_vs_baseline_pct'])} the {month_name(base)} baseline."
        if s["status"][i] == "provisional":
            text += " The publisher marks this figure as provisional."
        if s["days"][i]:
            text += f" The average covers {s['days'][i]} trading days."
        lines.append(text)
    return rows, lines


def complete_row(c: dict, i: int, fertilizer: str = "index") -> dict[str, float | None]:
    """Changes per input category for month i, with None for an input that is not complete."""
    return {cat: c["series"][k]["change_pct"][i] if c["series"][k]["status"][i] in COMPLETE else None
            for cat, k in category_series(fertilizer).items()}


def food_section(c: dict, i: int) -> tuple[dict, list[str]]:
    row, prev = complete_row(c, i), complete_row(c, i - 1)
    foods = c["config"]["foods"]
    now, before, dominant = {}, {}, {}
    for f in foods:
        parts = contributions(f, row)
        if parts is None:
            continue
        now[f["id"]] = sum(parts.values())
        top = max(parts, key=lambda k: (abs(parts[k]), k))
        dominant[f["id"]] = top
        old = contributions(f, prev)
        if old is not None:
            before[f["id"]] = sum(old.values())
    names = {f["id"]: f["name"] for f in foods}
    ranked = sorted(now, key=lambda k: (-now[k], k))
    deltas = {k: now[k] - before[k] for k in now if k in before}
    risers = sorted(deltas, key=lambda k: (-deltas[k], k))
    up_ids = [k for k in risers if printed(deltas[k]) > 0]
    down_ids = [k for k in risers[::-1] if printed(deltas[k]) < 0]
    counts = {cat: sum(1 for v in dominant.values() if v == cat) for cat in CATEGORY_SERIES}
    section = {
        "foods_with_complete_inputs": len(now),
        "highest": [{"id": k, "change_pct": printed(now[k])} for k in ranked[:5]],
        "lowest": [{"id": k, "change_pct": printed(now[k])} for k in ranked[-5:][::-1]],
        "median_change_pct": printed(statistics.median(now.values())) if now else None,
        "compared_with_previous_month": len(deltas),
        "largest_rise_pp": [{"id": k, "change_pp": printed(deltas[k])} for k in up_ids[:3]],
        "largest_fall_pp": [{"id": k, "change_pp": printed(deltas[k])} for k in down_ids[:3]],
        "rose": len(up_ids),
        "fell": len(down_ids),
        "largest_contribution_counts": counts,
    }
    push = {f["id"]: cost_push(f, row) for f in foods}
    push = {k: v for k, v in push.items() if v is not None}
    # The same month with Middle East urea as the fertilizer price, for comparison.
    alt_row = complete_row(c, i, "urea")
    alt = {}
    for f in foods:
        parts = contributions(f, alt_row)
        if parts is not None:
            alt[f["id"]] = sum(parts.values())
    if alt:
        alt_rank = sorted(alt, key=lambda k: (-alt[k], k))
        alt_push = [cost_push(f, alt_row) for f in foods if f["id"] in alt]
        section["with_urea"] = {"highest": {"id": alt_rank[0], "change_pct": printed(alt[alt_rank[0]])},
                                "lowest": {"id": alt_rank[-1], "change_pct": printed(alt[alt_rank[-1]])},
                                "median_change_pct": printed(statistics.median(alt.values())),
                                "full_pass_through_median_pct": printed(statistics.median(alt_push))}
    if push:
        order = sorted(push, key=lambda k: (push[k], k))
        section["full_pass_through_pct"] = {"lowest": {"id": order[0], "pct": printed(push[order[0]])},
                                            "highest": {"id": order[-1], "pct": printed(push[order[-1]])},
                                            "median": printed(statistics.median(push.values()))}
    lines = []
    if ranked:
        hi, lo = ranked[0], ranked[-1]
        lines.append(f"Across the {len(now)} foods, the modelled input change against {month_name(c['baseline_month'])} "
                     f"ranged from {signed(now[lo])} for {who(tied(now, lo), names)} to {signed(now[hi])} for "
                     f"{who(tied(now, hi), names)}, with a median of {signed(section['median_change_pct'])}. "
                     "Fertilizer is priced with the World Bank fertilizer index.")
    if alt:
        hi, lo = alt_rank[0], alt_rank[-1]
        lines.append(f"With Middle East urea as the fertilizer price instead, the modelled change would range from "
                     f"{signed(alt[lo])} for {who(tied(alt, lo), names)} to {signed(alt[hi])} for "
                     f"{who(tied(alt, hi), names)}, with a median of {signed(section['with_urea']['median_change_pct'])}.")
    prev_name = month_name(c["months"][i - 1])
    if deltas:
        pts = lambda k: f"{fixed(abs(deltas[k]))} points"  # noqa: E731
        named = lambda k: who(tied(deltas, k), names)  # noqa: E731
        n, rose, fell = len(deltas), section["rose"], section["fell"]
        if fell == n:
            small, large = down_ids[-1], down_ids[0]
            lines.append(f"Compared with {prev_name}, the modelled change fell for all {n} foods, by between "
                         f"{pts(small)} ({named(small)}) and {pts(large)} ({named(large)}).")
        elif rose == n:
            small, large = up_ids[-1], up_ids[0]
            lines.append(f"Compared with {prev_name}, the modelled change rose for all {n} foods, by between "
                         f"{pts(small)} ({named(small)}) and {pts(large)} ({named(large)}).")
        else:
            text = f"Compared with {prev_name}, the modelled change rose for {rose} foods and fell for {fell}"
            text += f", and was unchanged for {n - rose - fell}." if n - rose - fell else "."
            if rose:
                text += f" The largest rise was {pts(up_ids[0])}, for {named(up_ids[0])}."
            if fell:
                text += f" The largest fall was {pts(down_ids[0])}, for {named(down_ids[0])}."
            lines.append(text)
    else:
        lines.append(f"{prev_name} has no complete figure for every input, so this report makes no comparison "
                     "with it.")
    if push:
        fp = section["full_pass_through_pct"]
        lo, hi = fp["lowest"]["id"], fp["highest"]["id"]
        lines.append("If every cost were passed on in full and nothing else changed, these input prices alone would "
                     f"change producer prices with US cost structures by between {signed(fp['lowest']['pct'])} "
                     f"({who(tied(push, lo), names)}) and {signed(fp['highest']['pct'])} "
                     f"({who(tied(push, hi), names)}), with a median of {signed(fp['median'])}. Pass-through is "
                     "in practice partial and delayed, so this is arithmetic, not an estimate of price changes.")
    order = sorted((n, cat) for cat, n in counts.items() if n)
    if len(order) == 1:
        lines.append(f"{CATEGORY_NAME[order[0][1]].capitalize()} made the largest single contribution to the "
                     f"modelled change for all {order[0][0]} foods.")
    elif order:
        parts = [f"{CATEGORY_NAME[cat]} for {n}" for n, cat in sorted(order, key=lambda t: (-t[0], t[1]))]
        lines.append("The largest single contribution to a food's modelled change came from "
                     + ", ".join(parts[:-1]) + " and " + parts[-1] + ".")
    return section, lines


def report_for(c: dict, page: dict, revisions: list[dict], i: int) -> dict[str, Any]:
    month = c["months"][i]
    rows, lines = input_lines(c, i)
    out: dict[str, Any] = {"crisis": c["name"], "month": month, "previous_month": c["months"][i - 1],
                           "baseline_month": c["baseline_month"], "model_version": MODEL_VERSION, "inputs": rows}
    if c["name"] == "hormuz":
        out["foods"], more = food_section(c, i)
        lines += more
    else:
        lines.append("The same freight change applies to every food on the Red Sea page. The index covers all "
                     "routes and every reason for a change in freight rates.")
    later = [k for k in c["keys"] if any(c["series"][k]["status"][j] in ("observed", "provisional", "partial")
                                         for j in range(i + 1, len(c["months"])))]
    touched = [r for r in revisions if r["series"] in c["keys"] and r["period"][:7] in (month, c["months"][i - 1])]
    out["revisions"] = touched
    if touched:
        lines.append(f"Tare has recorded {len(touched)} revision{'s' if len(touched) != 1 else ''} by the publishers "
                     f"to the figures for {month_name(c['months'][i - 1])} or {month_name(month)}.")
    out["newer_data_for"] = later
    lines.append("These are prices of inputs and a modelled index built from them. They are not food prices, and "
                 "they do not show how much of any change was caused by the disruption.")
    out["lines"] = lines
    return out


def write_reports(c: dict, page: dict, revisions: list[dict], specs: dict, folder: Path) -> list[dict]:
    """Write a report for every complete month after the baseline. Returns the index entries."""
    folder.mkdir(parents=True, exist_ok=True)
    start = c["months"].index(c["baseline_month"]) + 1
    entries = []
    wanted = set()
    for i in range(start, c["ref_i"] + 1):
        if not all(c["series"][k]["status"][i] in ("observed", "provisional") for k in c["model_keys"]):
            continue
        r = report_for(c, page, revisions, i)
        name = f"{r['month']}.json"
        write_json(folder / name, r)
        wanted.add(name)
        entries.append({"month": r["month"], "file": f"data/reports/{c['name']}/{name}"})
    for old in folder.glob("*.json"):
        if old.name not in wanted:
            old.unlink()
    return entries[::-1]
