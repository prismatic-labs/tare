"""Compare input weights with producer prices once per outcome code.

One code gets one vote per panel. Keep periods aligned, even across gaps.
This retrospective diagnostic does not validate exposure shares or forecast retail prices.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent / "data"
INPUTS = {"fuel": "brent", "gas": "wb_gas_europe", "fertilizer": "wb_urea", "petrochemical": "plastics_ppi"}
PANELS = {"eu_ppi": "outcomes_eu_ppi_monthly", "us_ppi": "outcomes_us_ppi_monthly",
          "eu_farm": "outcomes_eu_farm_quarterly"}


def read_calendar(name, frequency):
    frame = pd.read_csv(DATA / f"{name}.csv", index_col=0)
    frame.index = pd.PeriodIndex(frame.index, freq=frequency)
    if not frame.index.is_unique:
        raise ValueError(f"{name}: repeated periods")
    return frame.reindex(pd.period_range(frame.index.min(), frame.index.max(), freq=frequency))


def signals(inputs, foods, panel):
    levels = inputs[list(INPUTS.values())].rename(columns={v: k for k, v in INPUTS.items()})
    levels.loc[inputs.brent_trading_days < 15, "fuel"] = np.nan
    if panel.startswith("eu_"):
        # Convert the three dollar prices before taking changes. Keep the US PPI as an index.
        fx = inputs["usd_per_eur"].where(inputs.usd_per_eur > 0)
        for key in ("fuel", "gas", "fertilizer"):
            levels[key] = levels[key] / fx
    if panel == "eu_farm":
        quarters = levels.groupby(levels.index.asfreq("Q"))
        levels = quarters.mean().where(quarters.count() == 3)
    yearly = 4 if panel == "eu_farm" else 12
    moves = levels.pct_change(yearly, fill_method=None).shift(yearly // 4) * 100
    result = {}
    for food in foods:
        drivers = food["drivers"]
        values = moves[[d["category"] for d in drivers]]
        weights = np.array([d["importance"] for d in drivers])
        result[food["id"]] = pd.DataFrame({
            "weighted": values.to_numpy() @ weights / weights.sum(),
            "equal": values.mean(axis=1, skipna=False),
        }, index=moves.index)
    return result


def score(group, observed, quarterly):
    # Each period needs every mapped food. A changing mix creates artificial moves.
    prediction = sum(group) / len(group)
    yearly = 4 if quarterly else 12
    outcome = observed.pct_change(yearly, fill_method=None) * 100
    pairs = prediction.join(outcome.rename("outcome"), how="inner").dropna()
    cutoff = 2024 if quarterly else 2020
    train = pairs[(pairs.index.year >= 2010) & (pairs.index.year < cutoff)]
    test = pairs[pairs.index.year >= cutoff]
    if len(train) < (8 if quarterly else 36) or len(test) < (4 if quarterly else 12):
        return None
    # Fit only a scale and intercept on earlier outcomes, separately for each variant.
    errors = {"baseline": (test.outcome - train.outcome.mean()).abs().mean()}
    for variant in ("weighted", "equal"):
        slope, intercept = np.polyfit(train[variant], train.outcome, 1)
        errors[variant] = (test.outcome - (slope * test[variant] + intercept)).abs().mean()
    return {"train_periods": len(train), "test_periods": len(test), **errors}


def evaluate():
    foods = json.loads((DATA.parents[1] / "config/hormuz.json").read_text())["foods"]
    mapping = pd.read_csv(DATA / "food_mapping.csv", dtype=str).set_index("food_id")
    if not mapping.index.is_unique or set(mapping.index) != {f["id"] for f in foods}:
        raise ValueError("Food mapping and Hormuz config disagree")
    inputs = read_calendar("inputs_monthly", "M")
    rows = []
    for panel, table in PANELS.items():
        quarterly = panel == "eu_farm"
        observed = read_calendar(table, "Q" if quarterly else "M")
        predictors = signals(inputs, foods, panel)
        for sample in ("good", "all"):
            selected = mapping if sample == "all" else mapping[mapping[panel + "_quality"] == "good"]
            for code, group in selected.groupby(panel):
                metrics = score([predictors[f] for f in group.index], observed[code], quarterly)
                rows.append({"panel": panel, "sample": sample, "code": code,
                             "foods": len(group), "included": metrics is not None, **(metrics or {})})
    return pd.DataFrame(rows).set_index(["panel", "sample", "code"])


if __name__ == "__main__":
    scores = evaluate()
    scores.to_csv(DATA / "grouped_scores.csv", float_format="%.5f")
    included = scores[scores.included]
    print(included.groupby(level=["panel", "sample"]).agg(
        outcomes=("included", "size"), foods=("foods", "sum"), weighted=("weighted", "mean"),
        equal=("equal", "mean"), baseline=("baseline", "mean")).round(3))
    print(f"{len(scores) - len(included)} code/sample pairs excluded for insufficient coverage")
