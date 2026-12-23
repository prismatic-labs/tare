"""
tare_model.py: the calculation behind both Tare pages.

Two quantities, kept apart:

  cost share       The part of a food's producer price spent on the disrupted
                   inputs, directly and through its supply chain. On the
                   Hormuz page it is measured from the US input-output tables
                   (config/hormuz.json, cost_share). On the Red Sea page it is
                   still an assumption set by hand (exposure_share_pct).

  input change     How much the prices of those inputs have moved, weighted by
                   the measured cost share of each input category (Hormuz), or
                   one freight index (Red Sea). Built from observed prices.

Their product, cost_push(), is arithmetic: what the input changes alone would
add to the producer price if every cost were passed on in full and nothing
else changed. It is not a forecast. Pass-through is partial and slow, and the
validation in validation/README.md found no convincing evidence that the shares
rank later food producer price changes.

Nothing here reads a previous result. The same prices always give the same
answer, so history can be recomputed from the price series at any time.
model.js holds the browser version; tests/test_model.py checks that they agree.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"

# Fertilizer can be priced two ways. The default is the World Bank fertilizer price index, which
# covers nitrogen, phosphate and potash. Middle East urea, the nitrogen fertilizer shipped through
# the strait, is the comparison readers can switch to; it is what version 2.0 used.
FERTILIZER_SERIES = {"index": "fertilizer_index", "urea": "urea"}
DEFAULT_FERTILIZER = "index"
# Input category in config/hormuz.json -> the price series that stands for it.
# Crude oil stands for oil products, European wholesale gas for gas supply, EU producer
# prices for electricity, the fertilizer index for fertilizer and the US resin PPI for plastics.
CATEGORY_SERIES = {"fuel": "brent", "gas": "gas", "electricity": "electricity",
                   "fertilizer": FERTILIZER_SERIES[DEFAULT_FERTILIZER], "petrochemical": "plastics"}
CATEGORIES = tuple(CATEGORY_SERIES)
# Changes are kept at this precision for every calculation; pages round for display only.
CHANGE_DECIMALS = 4
MODEL_VERSION = "2.1.0"


def category_series(fertilizer: str = DEFAULT_FERTILIZER) -> dict[str, str]:
    """Input category -> price series, with fertilizer priced by the chosen option ("index" or "urea")."""
    return {**CATEGORY_SERIES, "fertilizer": FERTILIZER_SERIES[fertilizer]}


def fixed(value: float, digits: int = 1) -> str:
    """The rounding rule for every figure Tare prints, shared with model.js (fixed()).

    The value is cleaned to 9 decimals, which removes the floating-point noise that
    averaging leaves, then rounded half away from zero. Python's own round() rounds
    half to even, so it would sometimes print a different figure from the pages.
    """
    units = math.floor(abs(value) * 1e9 + 0.5)
    step = 10 ** (9 - digits)
    r = (units + step // 2) // step
    text = f"{r / 10 ** digits:.{digits}f}"
    return "−" + text if value < 0 and r else text


def signed_fixed(value: float, digits: int = 1) -> str:
    """fixed() with a plus sign for a rise; a value that rounds to zero has no sign."""
    text = fixed(value, digits)
    return text if text.startswith("−") or float(text) == 0 else "+" + text


def load_config(name: str) -> dict[str, Any]:
    return json.loads((CONFIG_DIR / f"{name}.json").read_text(encoding="utf-8"))


def pct_change(latest: float, baseline: float) -> float:
    if baseline <= 0:
        raise ValueError(f"baseline must be positive, got {baseline}")
    return (latest / baseline - 1.0) * 100.0


def category_changes(series_changes: dict[str, float], fertilizer: str = DEFAULT_FERTILIZER) -> dict[str, float]:
    """Turn % changes per price series into % changes per input category."""
    return {cat: None if series_changes.get(key) is None else round(series_changes[key], CHANGE_DECIMALS)
            for cat, key in category_series(fertilizer).items()}


def driver_weight(driver: dict[str, Any]) -> float:
    """A version 1 driver's weight: a measured share when the config gives one, otherwise its 3/2/1 rank."""
    return driver.get("weight", driver["importance"])


def category_weights(food: dict[str, Any]) -> dict[str, float]:
    """The weight of each input category: the measured cost share if there is one, else the summed ranks."""
    measured = food.get("cost_share")
    if measured:
        return dict(measured["by_category_pct"])
    weights: dict[str, float] = {}
    for d in food["drivers"]:
        weights[d["category"]] = weights.get(d["category"], 0.0) + driver_weight(d)
    return weights


def contributions(food: dict[str, Any], changes: dict[str, float | None]) -> dict[str, float] | None:
    """How much each input category adds to the food's weighted input change, in percentage points.

    The values add up exactly to input_change(). They describe the modelled input
    index, not the food's retail price. None when any required change is missing.
    """
    weights = category_weights(food)
    total = sum(weights.values())
    if not total:
        return None
    out: dict[str, float] = {}
    for category, weight in weights.items():
        change = changes.get(category)
        if change is None:
            return None
        out[category] = weight * change / total
    return out


def input_change(food: dict[str, Any], changes: dict[str, float | None]) -> float | None:
    """Weighted average price change of a food's exposed inputs, in %. None when an input is missing."""
    parts = contributions(food, changes)
    return None if parts is None else sum(parts.values())


def cost_push(food: dict[str, Any], changes: dict[str, float | None]) -> float | None:
    """What the input changes would add to the producer price with full pass-through, in %.

    Equal to the sum over categories of cost share times price change. First order:
    it ignores substitution, margins, wages and every other cost. Only defined for a
    measured cost share.
    """
    measured = food.get("cost_share")
    change = input_change(food, changes)
    if not measured or change is None:
        return None
    return measured["total_pct"] * change / 100.0


def write_json(path: Path, data: Any, compact: bool = False) -> None:
    """Write through a temp file so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")) if compact \
        else json.dumps(data, ensure_ascii=False, indent=2)
    tmp.write_text(text + "\n", encoding="utf-8")
    tmp.replace(path)
