#!/usr/bin/env python3
"""
validate.py: do Tare's model quantities carry information about how food producer
prices moved? Reads the cleaned panel in validation/data/ (built by
fetch_validation_data.py) and config/hormuz.json, and writes validation/results.json.

Tests (see README.md for the full method)
  1. Event windows (2021-01 to 2023-06, and 2026-02 to the latest month): realised change
     in each food's outcome series against the implied first-round cost push
     s_i * x_i / 100, for lags of 0, 3, 6 and 12 months, under several schemes.
  2. Time series: monthly log changes of the outcome regressed on distributed lags of the
     food's weighted input index (version 1 ordinal weights, and the measured weights from
     calibration/io/food_shares.csv), fitted on 2010-2020 only, scored on 2021-2024 and 2026
     against a random walk, a drift, an AR(1) and Brent alone. The regressions include the
     same month's input change and use realised, revised prices, so this explains history
     conditionally; it is not a forecast made with the information available at the time.
  3. Cross section: long-run sensitivities from the training window, each estimated with the
     same weights as the share it is compared with (hand-set with ordinal, measured with measured).

This is not a test against retail inflation, and producer prices are not ground truth for
exposure: they also move with crop prices, wages, margins, weather and demand.

Run:  python3 validation/validate.py     Needs: numpy, pandas, scipy
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DATA = HERE / "data"
IO_FILE = REPO / "calibration" / "io" / "food_shares.csv"

CATS = ["fuel", "gas", "electricity", "fertilizer", "petrochemical"]
# The proxies the site uses. Electricity is the EU producer price index for electricity, gas and
# steam supply in every variant, as on the site; "usd" names the other four. Fertilizer is the World
# Bank fertilizer index. Version 1 and version 2.0 priced fertilizer with Middle East urea, which the
# site now shows as a comparison: the version 1 schemes keep it, so they still test that calculation.
MODEL_PROXIES = {"fuel": "brent", "gas": "wb_gas_europe", "electricity": "eu_ppi_D35",
                 "fertilizer": "wb_fertilizer_index", "petrochemical": "plastics_ppi"}
UREA_PROXIES = {**MODEL_PROXIES, "fertilizer": "wb_urea"}
VERSION_1 = ("a_", "b_", "c_", "f_")  # schemes built on the version 1 shares or weights
EU_PROXIES = {"fuel": "eu_ppi_C192", "gas": "eu_ppi_D35", "electricity": "eu_ppi_D35", "fertilizer": "eu_ppi_C2015",
              "petrochemical": "eu_ppi_C2222"}
# Benchmarks that give every food the same prediction: their rank correlation is undefined.
CONSTANT = {"d_zero", "ref_oracle_mean"}
CRISIS_START = {"shock_2021_2023": "2021-01", "hormuz_2026": "2026-02"}
SETS = {  # outcome set -> (table, frequency, mapping column)
    "eu_ppi": ("outcomes_eu_ppi_monthly", "M", "eu_ppi"),
    "eu_farm": ("outcomes_eu_farm_quarterly", "Q", "eu_farm"),
    "us_ppi": ("outcomes_us_ppi_monthly", "M", "us_ppi"),
}
WINDOWS = {"shock_2021_2023": ("2021-01", "2023-06"), "hormuz_2026": ("2026-02", None)}
# Quarterly farm-gate prices: the same windows in quarters. 2025-Q4 is the last full quarter
# before the crisis (Q1 2026 contains March, after the 28 February start).
WINDOWS_Q = {"shock_2021_2023": ("2021Q1", "2023Q2"), "hormuz_2026": ("2025Q4", None)}
LAGS = [0, 3, 6, 12]  # months; quarterly sets use 0, 1, 2, 4 quarters
TRAIN = ("2010-01", "2020-12")
TESTS = {"2021_2024": ("2021-01", "2024-12"), "2026": ("2026-01", None)}
LAG_CHOICES = [0, 1, 2, 3, 6, 9, 12]


# ------------------------------------------------------------------ loading

def read(name: str, freq: str) -> pd.DataFrame:
    df = pd.read_csv(DATA / f"{name}.csv", index_col=0)
    df.index = pd.PeriodIndex(df.index, freq=freq)
    return df.reindex(pd.period_range(df.index.min(), df.index.max(), freq=freq))


def input_levels(inputs: pd.DataFrame, variant: str, freq: str) -> pd.DataFrame:
    """Category price levels. 'usd' is what Tare uses; 'usd_urea' prices fertilizer with urea,
    as version 1 and version 2.0 did; 'eur' restates the three dollar commodity prices of
    'usd_urea' in euros (the plastics PPI stays a US index, as in evaluate_grouped.py); 'eu_proxies'
    uses Eurostat producer price indices for the four categories. 'eur' and 'eu_proxies' are
    robustness checks for the version 1 weights only."""
    if variant == "eu_proxies":
        lv = pd.DataFrame({k: inputs[v] for k, v in EU_PROXIES.items()})
    else:
        lv = pd.DataFrame({k: inputs[v] for k, v in (MODEL_PROXIES if variant == "usd" else UREA_PROXIES).items()})
        if variant == "eur":
            fx = inputs["usd_per_eur"].where(inputs["usd_per_eur"] > 0)
            for k in ("fuel", "gas", "fertilizer"):
                lv[k] = lv[k] / fx
    # A month with fewer than 15 Brent trading days (the running month) is not a monthly mean.
    if variant != "eu_proxies":
        lv.loc[inputs["brent_trading_days"] < 15, "fuel"] = np.nan
    if freq == "Q":
        g = lv.groupby(lv.index.asfreq("Q"))
        lv = g.mean().where(g.count() == 3)
    return lv


def load_foods() -> list[dict]:
    foods = json.loads((REPO / "config" / "hormuz.json").read_text(encoding="utf-8"))["foods"]
    for f in foods:
        # Version 2 keeps the version 1 hand-set share under a new name; the schemes below test it.
        f.setdefault("exposure_share_pct", f.get("handset_share_v1_pct"))
        for mode in ("ordinal", "equal"):
            w = dict.fromkeys(CATS, 0.0)
            for d in f["drivers"]:
                w[d["category"]] += d["importance"] if mode == "ordinal" else 1.0
            tot = sum(w.values())
            f["w_" + mode] = {k: v / tot for k, v in w.items()}
    return foods


def load_io(foods: list[dict]) -> dict[str, dict[str, dict]]:
    """The measured shares the site uses: {"measured": {food_id: {"s": total, "w": {cat: weight}}}}."""
    if not IO_FILE.exists():
        return {}
    io = pd.read_csv(IO_FILE, dtype={"bea_code": str})
    table: dict[str, dict] = {}
    ids = {f["id"] for f in foods}
    for _, row in io.iterrows():
        if row["food_id"] not in ids:
            continue
        cat = {k: float(row[k]) for k in CATS}
        tot = sum(cat.values())
        if not np.isfinite(tot) or tot <= 0:
            continue
        table[row["food_id"]] = {"s": float(row["total_hormuz"]), "w": {k: v / tot for k, v in cat.items()}}
    return {"measured": table} if table else {}


# ------------------------------------------------------------------ helpers

def rnd(x, n=3):
    if x is None:
        return None
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else round(float(x), n)
    return x


def columnar(rows: list[dict], n: int) -> dict:
    cols = list(dict.fromkeys(k for r in rows for k in r))
    return {"columns": cols, "rows": [[rnd(r.get(c), n) for c in cols] for r in rows]}


def spearman(a, b):
    # Rounded for ranking only, so values that are equal up to floating-point noise stay tied.
    a, b = np.round(np.asarray(a, float), 10), np.round(np.asarray(b, float), 10)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 4 or np.ptp(a[ok]) == 0 or np.ptp(b[ok]) == 0:
        return None, None
    r = stats.spearmanr(a[ok], b[ok])
    return float(r.statistic), float(r.pvalue)


def ols(y: np.ndarray, X: np.ndarray, nw_lags: int | None = None):
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ beta
    n, k = X.shape
    xtx_inv = np.linalg.inv(X.T @ X)
    if nw_lags is None:
        cov = xtx_inv * (e @ e) / (n - k)
    else:  # Newey-West (Bartlett kernel)
        u = X * e[:, None]
        s = u.T @ u
        for lag in range(1, nw_lags + 1):
            g = u[lag:].T @ u[:-lag]
            s += (1 - lag / (nw_lags + 1)) * (g + g.T)
        cov = xtx_inv @ s @ xtx_inv * n / (n - k)
    return beta, cov, e


# ------------------------------------------------------------------ test 1: event windows

def scheme_table(foods, io):
    """Each scheme maps a food to (share in %, category weights) or None."""
    mean_s = float(np.mean([f["exposure_share_pct"] for f in foods]))
    schemes = {
        "a_handset_ordinal": lambda f: (f["exposure_share_pct"], f["w_ordinal"]),
        "b_handset_equal": lambda f: (f["exposure_share_pct"], f["w_equal"]),
        "c_flat_ordinal": lambda f: (mean_s, f["w_ordinal"]),
        "f_handset_brent_only": lambda f: (f["exposure_share_pct"], {"fuel": 1.0}),
    }
    for variant, table in io.items():
        schemes[f"e_io_{variant}"] = (lambda t: lambda f: (t[f["id"]]["s"], t[f["id"]]["w"])
                                      if f["id"] in t else None)(table)
    return schemes, mean_s


def implied(food_sw, changes: pd.Series) -> float:
    s, w = food_sw
    x = sum(w[k] * changes[k] for k in w if w[k] > 0)
    return s * x / 100


def window_metrics(df: pd.DataFrame, pcol: str) -> dict:
    d = df[["realised", pcol]].dropna()
    r, p = d["realised"].to_numpy(), d[pcol].to_numpy()
    if len(d) == 0:
        return {"n": 0}
    out = {"n": len(d), "mae_pp": float(np.mean(np.abs(r - p))), "mean_realised_pct": float(r.mean()),
           "mean_implied_pp": float(p.mean())}
    if pcol not in CONSTANT:
        rho, pv = spearman(p, r)
        out["spearman"], out["spearman_p"] = rho, pv
    if np.sum(p * p) > 0:
        out["slope_through_origin"] = float(np.sum(r * p) / np.sum(p * p))
    if abs(p.mean()) > 1e-9:
        out["ratio_of_means"] = float(r.mean() / p.mean())
    big = np.abs(p) >= 1
    if big.sum() >= 3:
        out["median_food_ratio"] = float(np.median(r[big] / p[big]))
        out["n_ratio"] = int(big.sum())
    return out


def event_windows(foods, mapping, inputs, outcomes, io):
    schemes, mean_s = scheme_table(foods, io)
    results, detail = {}, []
    for set_name, (table, freq, col) in SETS.items():
        out_df = outcomes[set_name]
        mapped = [f for f in foods if isinstance(mapping.loc[f["id"], col], str)]
        codes = sorted({mapping.loc[f["id"], col] for f in mapped})
        variants = ["usd", "usd_urea"] + (["eur"] if set_name.startswith("eu_") else []) + \
                   (["eu_proxies"] if set_name == "eu_ppi" else [])
        levels = {v: input_levels(inputs, v, freq) for v in variants}
        windows = WINDOWS_Q if freq == "Q" else WINDOWS
        res_set = {}
        for wname, (t0s, t1s) in windows.items():
            t0 = pd.Period(t0s, freq)
            if t1s is None:  # latest period with every mapped outcome and every lag-0 input
                last_out = min(out_df[c].last_valid_index() for c in codes)
                last_in = levels["usd"].dropna().index.max()
                t1 = min(last_out, last_in)
            else:
                t1 = pd.Period(t1s, freq)
            res_w = {"start": str(t0), "end": str(t1)}
            crisis = pd.Period(CRISIS_START[wname], "M")
            for lag_m in LAGS:
                lag = lag_m // 3 if freq == "Q" else lag_m
                rows = []
                ch = {v: (lv.loc[t1 - lag] / lv.loc[t0 - lag] - 1) * 100 for v, lv in levels.items()}
                # The months of input change that the lag compares, in months, and how many fall
                # before the episode began. Most of a lag-6 or lag-12 window in 2026 is pre-crisis.
                in_start, in_end = (t0 - lag).asfreq("M", "end"), (t1 - lag).asfreq("M", "end")
                span = max(1, (in_end - in_start).n)
                before = min(span, max(0, (crisis - in_start).n))
                for f in mapped:
                    code = mapping.loc[f["id"], col]
                    y0, y1 = out_df.at[t0, code], out_df.at[t1, code]
                    row = {"food_id": f["id"], "code": code, "quality": mapping.loc[f["id"], col + "_quality"],
                           "share": f["exposure_share_pct"],
                           "realised": (y1 / y0 - 1) * 100 if np.isfinite(y0) and np.isfinite(y1) else np.nan}
                    for sname, fn in schemes.items():
                        sw = fn(f)
                        row[sname] = implied(sw, ch["usd_urea" if sname.startswith(VERSION_1) else "usd"]) if sw else np.nan
                    for v in variants[2:]:
                        row[f"a_handset_ordinal_{v}"] = implied(schemes["a_handset_ordinal"](f), ch[v])
                    if "e_io_measured" in schemes:  # the measured shares with urea, as version 2.0 priced fertilizer
                        sw = schemes["e_io_measured"](f)
                        row["e_io_measured_usd_urea"] = implied(sw, ch["usd_urea"]) if sw else np.nan
                    row["d_zero"] = 0.0
                    rows.append(row)
                df = pd.DataFrame(rows)
                # Reference only, not a forecast: the cross-food mean of the realised changes.
                df["ref_oracle_mean"] = df["realised"].mean()
                pcols = [c for c in df.columns if c[:2] in ("a_", "b_", "c_", "d_", "e_", "f_")] + ["ref_oracle_mean"]
                res_lag = {"input_changes_pct": {v: {k: rnd(ch[v][k], 2) for k in CATS} for v in variants},
                           "input_window": {"start": str(t0 - lag), "end": str(t1 - lag),
                                            "months_before_episode": before, "months": span,
                                            "mostly_before_episode": before * 2 > span}}
                for level in ("food", "series"):
                    for sample in ("all", "good_fair"):
                        d = df if sample == "all" else df[df["quality"].isin(["good", "fair"])]
                        if level == "series":  # one vote per outcome code: mean prediction of its foods
                            d = d.groupby("code").agg({"realised": "first", "quality": "first",
                                                       **{c: "mean" for c in pcols}}).reset_index()
                        res_lag[f"{level}_{sample}"] = {
                            c: {k: rnd(v) for k, v in window_metrics(d, c).items()} for c in pcols}
                res_w[f"lag_{lag_m}"] = res_lag
                for _, r in df.iterrows():
                    detail.append({"set": set_name, "window": wname, "lag_months": lag_m, "food_id": r["food_id"],
                                   "code": r["code"], "quality": r["quality"], "realised_pct": rnd(r["realised"], 2),
                                   **{c: rnd(r[c], 2) for c in pcols if c[:2] in ("a_", "b_", "c_", "e_", "f_")}})
            res_set[wname] = res_w
        # Out of sample rescaling: the 2021-2023 pass-through slope (series level, all foods, same lag)
        # applied to the hormuz implied push.
        for lag_m in LAGS:
            slope = res_set["shock_2021_2023"][f"lag_{lag_m}"]["series_all"]["a_handset_ordinal"].get(
                "slope_through_origin")
            if slope is None:
                continue
            sub = [d for d in detail if d["set"] == set_name and d["window"] == "hormuz_2026"
                   and d["lag_months"] == lag_m]
            df = pd.DataFrame(sub)
            df["a_rescaled"] = df["a_handset_ordinal"] * slope
            df = df.rename(columns={"realised_pct": "realised"})
            for level in ("food", "series"):
                d = df if level == "food" else df.groupby("code").agg(
                    {"realised": "first", "a_rescaled": "mean"}).reset_index()
                m = window_metrics(d, "a_rescaled")
                res_set["hormuz_2026"][f"lag_{lag_m}"][f"{level}_all"]["a_rescaled_by_2021_slope"] = {
                    "slope_used": rnd(slope), "mae_pp": rnd(m.get("mae_pp")), "n": m.get("n")}
        results[set_name] = {"foods_mapped": len(mapped), "outcome_series": len(codes), **res_set}
    return results, detail, mean_s


# ------------------------------------------------------------------ test 2 and 3: time series

def dl_design(z: pd.Series, L: int) -> pd.DataFrame:
    return pd.concat({f"z{l}": z.shift(l) for l in range(L + 1)}, axis=1)


def fit_dl(y: pd.Series, z: pd.Series, train_idx, choose=True, fixed_L=12):
    """Distributed lag regression on the training months; lag length by BIC on a common sample."""
    full = dl_design(z, 12)
    base = pd.concat([y.rename("y"), full], axis=1).loc[train_idx].dropna()
    if len(base) < 48:
        return None
    best = None
    for L in (LAG_CHOICES if choose else [fixed_L]):
        X = np.column_stack([np.ones(len(base)), base[[f"z{l}" for l in range(L + 1)]].to_numpy()])
        beta, cov, e = ols(base["y"].to_numpy(), X, nw_lags=12)
        n, k = X.shape
        bic = n * np.log(e @ e / n) + k * np.log(n)
        if best is None or bic < best["bic"]:
            best = {"L": L, "beta": beta, "cov": cov, "bic": bic, "n": n}
    return best


def predict_dl(model, z: pd.Series, idx) -> pd.Series:
    X = dl_design(z, model["L"]).loc[idx]
    return model["beta"][0] + X.to_numpy() @ model["beta"][1:]


def window_idx(start, end, last):
    s = pd.Period(start, "M")
    e = pd.Period(end, "M") if end else last
    return pd.period_range(s, e, freq="M")


def time_series(foods, mapping, inputs, outcomes, io):
    res, food_rows, lr_rows, cat_rows = {}, [], [], []
    for set_name in ("eu_ppi", "us_ppi"):
        table, freq, col = SETS[set_name]
        out_df = outcomes[set_name]
        variants = ["usd", "usd_urea"] + (["eur", "eu_proxies"] if set_name == "eu_ppi" else [])
        dlog = {v: 100 * np.log(input_levels(inputs, v, "M")).diff() for v in variants}
        train_idx = pd.period_range(TRAIN[0], TRAIN[1], freq="M")
        mapped = [f for f in foods if isinstance(mapping.loc[f["id"], col], str)]
        codes = sorted({mapping.loc[f["id"], col] for f in mapped})
        series_models = {}
        for code in codes:  # models that do not depend on the food
            y = 100 * np.log(out_df[code]).diff()
            yt = y.loc[train_idx].dropna()
            ar_base = pd.concat([y.rename("y"), y.shift(1).rename("y1")], axis=1).loc[train_idx].dropna()
            b_ar, _, _ = ols(ar_base["y"].to_numpy(), np.column_stack([np.ones(len(ar_base)), ar_base["y1"]]))
            series_models[code] = {"y": y, "drift": float(yt.mean()), "ar": b_ar,
                                   "brent": fit_dl(y, dlog["usd"]["fuel"], train_idx)}
        for f in mapped:
            code = mapping.loc[f["id"], col]
            sm = series_models[code]
            y = sm["y"]
            last = y.last_valid_index()
            models = {}
            # Version 1 weights with version 1's prices (urea for fertilizer): in dollars, in euros,
            # or with Eurostat input producer price indices.
            for name, level in (("usd", "usd_urea"), ("eur", "eur"), ("eu_proxies", "eu_proxies")):
                if level in dlog:
                    z = sum(f["w_ordinal"][k] * dlog[level][k] for k in CATS if f["w_ordinal"][k] > 0)
                    models[f"weighted_{name}"] = (fit_dl(y, z, train_idx), z)
            z_eq = sum(f["w_equal"][k] * dlog["usd_urea"][k] for k in CATS if f["w_equal"][k] > 0)
            models["equal_usd"] = (fit_dl(y, z_eq, train_idx), z_eq)
            measured = io.get("measured", {}).get(f["id"])
            if measured:
                for v in ("usd", "usd_urea"):
                    z_m = sum(measured["w"][k] * dlog[v][k] for k in CATS if measured["w"][k] > 0)
                    models[f"measured_{v}"] = (fit_dl(y, z_m, train_idx), z_m)
            models["brent_only"] = (sm["brent"], dlog["usd"]["fuel"])
            row = {"set": set_name, "food_id": f["id"], "code": code,
                   "quality": mapping.loc[f["id"], col + "_quality"]}
            for tname, (ts, te) in TESTS.items():
                idx = window_idx(ts, te, last)
                actual = y.loc[idx]
                preds = {"random_walk": pd.Series(0.0, index=idx),
                         "drift": pd.Series(sm["drift"], index=idx),
                         "ar1": sm["ar"][0] + sm["ar"][1] * y.shift(1).loc[idx]}
                for m, (model, z) in models.items():
                    if model is not None:
                        preds[m] = pd.Series(predict_dl(model, z, idx), index=idx)
                # Every model is scored on the same months: those with an outcome and a
                # prediction from every model (an input published later, such as EU
                # electricity, would otherwise give its models a shorter window).
                ok = actual.notna()
                for p in preds.values():
                    ok &= p.notna()
                if ok.sum() >= 6:
                    for m, p in preds.items():
                        row[f"{tname}_{m}_mae"] = float((actual[ok] - p[ok]).abs().mean())
                        if m != "ar1":  # cumulative change error over the window (log points x 100)
                            row[f"{tname}_{m}_cum_err"] = float(abs(p[ok].sum() - actual[ok].sum()))
                    row[f"{tname}_n"] = int(ok.sum())
                    row[f"{tname}_end"] = str(actual[ok].index.max())
                row[f"{tname}_actual_cum"] = float(actual[ok].sum())
            w_model = models["weighted_usd"][0]
            row["lag_chosen"] = w_model["L"] if w_model else None
            food_rows.append(row)

            # Test 3 inputs: long-run sensitivity with all 13 lags, Newey-West standard error. Each
            # sensitivity is estimated with the weights of the share it is compared with.
            lr = fit_dl(y, models["weighted_usd"][1], train_idx, choose=False, fixed_L=12)
            if lr is not None:
                g = np.r_[0.0, np.ones(13)]
                lr_row = {"set": set_name, "food_id": f["id"], "code": code, "quality": row["quality"],
                          "share": f["exposure_share_pct"], "lr": float(g @ lr["beta"]),
                          "lr_se": float(np.sqrt(g @ lr["cov"] @ g)), "n_train": lr["n"]}
                if measured:
                    lr_m = fit_dl(y, models["measured_usd"][1], train_idx, choose=False, fixed_L=12)
                    lr_row.update({"measured_share": measured["s"], "lr_measured": float(g @ lr_m["beta"]),
                                   "lr_measured_se": float(np.sqrt(g @ lr_m["cov"] @ g))})
                lr_rows.append(lr_row)

        # Test 3 at series level: one regression per code on the mean weights of its foods,
        # and category elasticities with a uniform 12-month lag.
        lv = input_levels(inputs, "usd", "M")
        m12 = 100 * (np.log(lv) - np.log(lv.shift(12))) / 12
        table = io.get("measured", {})
        for code in codes:
            fs = [f for f in mapped if mapping.loc[f["id"], col] == code]
            w = {k: np.mean([f["w_ordinal"][k] for f in fs]) for k in CATS}
            z = sum(w[k] * dlog["usd_urea"][k] for k in CATS if w[k] > 0)
            y = series_models[code]["y"]
            lr = fit_dl(y, z, train_idx, choose=False, fixed_L=12)
            ms = [table[f["id"]] for f in fs if f["id"] in table]
            measured_cols = {}
            if ms:
                wm = {k: np.mean([m["w"][k] for m in ms]) for k in CATS}
                zm = sum(wm[k] * dlog["usd"][k] for k in CATS if wm[k] > 0)
                lr_m = fit_dl(y, zm, train_idx, choose=False, fixed_L=12)
                measured_cols = {"measured_share_mean": float(np.mean([m["s"] for m in ms])),
                                 "lr_measured": float(np.r_[0.0, np.ones(13)] @ lr_m["beta"]) if lr_m else np.nan,
                                 "lr_measured_se": float(np.sqrt(np.r_[0.0, np.ones(13)] @ lr_m["cov"]
                                                                 @ np.r_[0.0, np.ones(13)])) if lr_m else np.nan}
            base = pd.concat([y.rename("y"), m12], axis=1).loc[train_idx].dropna()
            beta, cov, _ = ols(base["y"].to_numpy(), np.column_stack([np.ones(len(base)), base[CATS].to_numpy()]),
                               nw_lags=12)
            g = np.r_[0.0, np.ones(13)]
            cat_rows.append({"set": set_name, "code": code, "foods": len(fs),
                             "share_mean": float(np.mean([f["exposure_share_pct"] for f in fs])),
                             "lr": float(g @ lr["beta"]) if lr else np.nan,
                             "lr_se": float(np.sqrt(g @ lr["cov"] @ g)) if lr else np.nan,
                             **{f"gamma_{k}": float(beta[i + 1]) for i, k in enumerate(CATS)},
                             **{f"gamma_{k}_se": float(np.sqrt(cov[i + 1, i + 1])) for i, k in enumerate(CATS)},
                             **{f"handset_{k}": float(np.mean([f["exposure_share_pct"] / 100 * f["w_ordinal"][k]
                                                               for f in fs])) for k in CATS},
                             **{f"io_{v}_{k}": float(np.mean([t[f["id"]]["s"] / 100 * t[f["id"]]["w"][k]
                                                              for f in fs if f["id"] in t]))
                                for v, t in io.items() for k in CATS if any(f["id"] in t for f in fs)},
                             **measured_cols})
    return pd.DataFrame(food_rows), pd.DataFrame(lr_rows), pd.DataFrame(cat_rows)


def summarise_ts(food_df: pd.DataFrame) -> dict:
    out = {}
    models = ["random_walk", "drift", "ar1", "brent_only", "equal_usd", "weighted_usd", "weighted_eur",
              "weighted_eu_proxies", "measured_usd", "measured_usd_urea"]
    for set_name, d in food_df.groupby("set"):
        out[set_name] = {}
        for tname in TESTS:
            res = {}
            # one vote per outcome code: average each model's error over the foods mapped to it
            cols = [c for c in d.columns if c.startswith(tname + "_") and (c.endswith("_mae") or c.endswith("_cum_err"))]
            by_code = d.groupby("code")[cols].mean()
            for metric in ("mae", "cum_err"):
                res[metric] = {}
                for m in models:
                    c = f"{tname}_{m}_{metric}"
                    if c in by_code:
                        res[metric][m] = {"median_over_series": rnd(by_code[c].median()),
                                          "mean_over_series": rnd(by_code[c].mean())}
                for label, model in (("weighted", "weighted_usd"), ("measured", "measured_usd"),
                                     ("measured_with_urea", "measured_usd_urea")):
                    w = f"{tname}_{model}_{metric}"
                    for m in ("random_walk", "drift", "ar1", "brent_only", "equal_usd"):
                        c = f"{tname}_{m}_{metric}"
                        if c in by_code and w in by_code:
                            ok = by_code[[w, c]].dropna()
                            res[metric][f"{label}_beats_{m}"] = f"{int((ok[w] < ok[c]).sum())} of {len(ok)} series"
                            res[metric][f"{label}_over_{m}_median_ratio"] = rnd((ok[w] / ok[c]).median())
            res["months"] = int(d[f"{tname}_n"].max()) if f"{tname}_n" in d else None
            res["last_month"] = str(d[f"{tname}_end"].dropna().max()) if f"{tname}_end" in d else None
            res["median_actual_cum_change"] = rnd(d.groupby("code")[f"{tname}_actual_cum"].first().median())
            out[set_name][tname] = res
        out[set_name]["lag_chosen_by_bic"] = d["lag_chosen"].value_counts().sort_index().to_dict()
    return out


def summarise_cross(lr_df, cat_df, foods, io) -> dict:
    out = {}
    for set_name in lr_df["set"].unique():
        d = lr_df[lr_df["set"] == set_name]
        c = cat_df[cat_df["set"] == set_name]
        res = {}
        for name, dd, s_col in (("food", d, "share"), ("series", c, "share_mean")):
            rho, p = spearman(dd["lr"], dd[s_col])
            inside = ((dd["lr"] - 1.96 * dd["lr_se"] <= dd[s_col] / 100) &
                      (dd[s_col] / 100 <= dd["lr"] + 1.96 * dd["lr_se"]))
            res[name] = {"n": len(dd), "spearman_lr_vs_share": rnd(rho), "p": rnd(p),
                         "mean_lr": rnd(dd["lr"].mean()), "median_lr": rnd(dd["lr"].median()),
                         "mean_share_as_fraction": rnd(dd[s_col].mean() / 100),
                         "share_inside_95pct_interval": f"{int(inside.sum())} of {len(dd)}",
                         "lr_significant_positive": f"{int((dd['lr'] - 1.96 * dd['lr_se'] > 0).sum())} of {len(dd)}"}
        # Version 1 had no electricity category, so the hand-set comparison uses its four.
        v1 = [k for k in CATS if k != "electricity"]
        g = c[[f"gamma_{k}" for k in v1]].to_numpy()
        h = c[[f"handset_{k}" for k in v1]].to_numpy()
        rho, p = spearman(g.ravel(), h.ravel())
        top_hit = int((g.argmax(1) == h.argmax(1)).sum())
        within = [spearman(g[i], h[i])[0] for i in range(len(c))]
        within = [x for x in within if x is not None]
        res["category"] = {"pooled_spearman_gamma_vs_handset_category_share": rnd(rho), "p": rnd(p),
                           "n_pairs": int(g.size), "top_category_match": f"{top_hit} of {len(c)} series",
                           "mean_within_series_spearman": rnd(float(np.mean(within))) if within else None,
                           "gamma_mean": {k: rnd(c[f"gamma_{k}"].mean()) for k in CATS},
                           "gamma_significant_positive": {k: int((c[f"gamma_{k}"] - 1.96 * c[f"gamma_{k}_se"] > 0).sum())
                                                          for k in CATS}}
        if "lr_measured" in d:
            # Measured shares against sensitivities estimated with the measured weights. Series level
            # is primary: at food level, foods that share an outcome series are not independent.
            m = {}
            for name, dd, s_col in (("series", c, "measured_share_mean"), ("food", d, "measured_share")):
                dd = dd.dropna(subset=["lr_measured", s_col])
                rho, p = spearman(dd["lr_measured"], dd[s_col])
                m[name] = {"n": len(dd), "spearman_lr_vs_share": rnd(rho), "p": rnd(p),
                           "median_lr": rnd(dd["lr_measured"].median()),
                           "median_share_as_fraction": rnd(dd[s_col].median() / 100),
                           "lr_significant_positive": f"{int((dd['lr_measured'] - 1.96 * dd['lr_measured_se'] > 0).sum())} "
                                                      f"of {len(dd)}"}
            cols = [f"io_measured_{k}" for k in CATS]
            if all(cc in c for cc in cols):
                cc = c.dropna(subset=cols)
                rho, p = spearman(cc[[f"gamma_{k}" for k in CATS]].to_numpy().ravel(), cc[cols].to_numpy().ravel())
                m["category"] = {"pooled_spearman_gamma_vs_measured_category_share": rnd(rho), "p": rnd(p),
                                 "n_pairs": int(cc[cols].size)}
            res["measured"] = m
        out[set_name] = res
    return out


def comparison_counts(ev: dict) -> dict:
    """How many event-window rank correlations were computed and how many look significant.

    The comparisons are heavily dependent (foods share outcome series, lags overlap), so the
    nominal p-values overstate the evidence. Series level is primary, and lags whose input
    window lies mostly before the episode began say little about the episode.
    """
    rows = []
    for set_name, windows in ev.items():
        for wname in WINDOWS:
            for lag in LAGS:
                block = windows[wname][f"lag_{lag}"]
                pre = block["input_window"]["mostly_before_episode"]
                for key, schemes in block.items():
                    if not key.startswith(("food_", "series_")):
                        continue
                    for scheme, m in schemes.items():
                        if m.get("spearman") is not None:
                            rows.append({"level": key.split("_")[0], "rho": m["spearman"], "p": m["spearman_p"],
                                         "pre": pre})

    def count(sub: list[dict]) -> dict:
        n = len(sub)
        return {"comparisons": n,
                "nominal_p_below_0_05_negative": sum(r["p"] < 0.05 and r["rho"] < 0 for r in sub),
                "nominal_p_below_0_05_positive": sum(r["p"] < 0.05 and r["rho"] > 0 for r in sub),
                "smallest_p": min((r["p"] for r in sub), default=None),
                "bonferroni_threshold": rnd(0.05 / n, 6) if n else None,
                "survive_bonferroni": sum(r["p"] < 0.05 / n for r in sub) if n else 0}

    return {"all": count(rows),
            "series_level_without_mostly_pre_episode_lags": count(
                [r for r in rows if r["level"] == "series" and not r["pre"]])}


# ------------------------------------------------------------------ main

def main() -> int:
    foods = load_foods()
    mapping = pd.read_csv(DATA / "food_mapping.csv", dtype=str).set_index("food_id")
    if set(mapping.index) != {f["id"] for f in foods}:
        raise SystemExit("food_mapping.csv and config/hormuz.json list different foods")
    inputs = read("inputs_monthly", "M")
    outcomes = {s: read(t, fq) for s, (t, fq, _) in SETS.items()}
    io = load_io(foods)

    coverage = {}
    for s, (_, _, col) in SETS.items():
        q = mapping[col + "_quality"].fillna("none").value_counts().to_dict()
        coverage[s] = {"foods_mapped": int(mapping[col].notna().sum()), "outcome_series": int(mapping[col].nunique()),
                       "quality": q}

    ev, detail, mean_s = event_windows(foods, mapping, inputs, outcomes, io)
    food_ts, lr_df, cat_df = time_series(foods, mapping, inputs, outcomes, io)
    ts = summarise_ts(food_ts)
    cross = summarise_cross(lr_df, cat_df, foods, io)

    # The other analyst's grouped year-on-year check, reported alongside (not duplicated).
    grouped = None
    try:
        sys.path.insert(0, str(HERE))
        import evaluate_grouped  # noqa: E402
        g = evaluate_grouped.evaluate()
        gi = g[g.included]
        grouped = {f"{p}_{s}": {"outcomes": int(len(x)), "foods": int(x["foods"].sum()),
                                "mae_weighted": rnd(x["weighted"].mean()), "mae_equal": rnd(x["equal"].mean()),
                                "mae_baseline": rnd(x["baseline"].mean()),
                                "weighted_beats_baseline": int((x["weighted"] < x["baseline"]).sum())}
                   for (p, s), x in gi.groupby(level=["panel", "sample"])}
    except Exception as exc:
        grouped = {"error": str(exc)}

    results = {
        "generated": date.today().isoformat(),
        "about": "Validation of Tare model quantities against independent producer prices. "
                 "Implied push = share x weighted input change / 100, in percentage points. "
                 "Producer prices are not ground truth for exposure.",
        "data_last_period": {s: str(df.dropna(how="all").index.max()) for s, df in outcomes.items()},
        "inputs_last_full_month": str(input_levels(inputs, "usd", "M").dropna().index.max()),
        "io_shares_file": str(IO_FILE.relative_to(REPO)) if IO_FILE.exists() else None,
        "io_variants": sorted(io),
        "mean_handset_share_pct": rnd(mean_s, 2),
        "mapping_coverage": coverage,
        "event_windows": ev,
        "rank_comparisons": comparison_counts(ev),
        "time_series": ts,
        "cross_section": cross,
        "grouped_yoy_check": grouped,
        "tables": {  # per-food and per-series detail, stored as columns and rows
            "cross_section_series": columnar(cat_df.to_dict("records"), 4),
            "long_run_foods": columnar(lr_df.to_dict("records"), 4),
            "time_series_foods": columnar(food_ts.to_dict("records"), 3),
            "event_window_foods": columnar(detail, 2),
        },
    }
    text = json.dumps(results, indent=1, ensure_ascii=False)
    # one line per innermost array keeps the file small and still readable
    text = re.sub(r"\[\s*([^\[\]{}]*?)\s*\]", lambda m: "[" + re.sub(r"\s*\n\s*", " ", m.group(1)) + "]", text)
    (HERE / "results.json").write_text(text + "\n", encoding="utf-8")
    report(results)
    return 0


def report(r: dict) -> None:
    """Print the headline tables used in README.md."""
    for s in ("eu_ppi", "eu_farm", "us_ppi"):
        for w in WINDOWS:
            e = r["event_windows"][s][w]
            print(f"\n## {s} {w} {e['start']} to {e['end']}  (series level, all foods; food level in brackets)")
            print("| lag | scheme | MAE pp | Spearman | slope | realised/implied (means) |")
            for lag in LAGS:
                L = e[f"lag_{lag}"]
                for sc, m in L["series_all"].items():
                    fm = L["food_all"].get(sc, {})
                    print(f"| {lag} | {sc} | {m.get('mae_pp')} [{fm.get('mae_pp')}] | {m.get('spearman')} "
                          f"[{fm.get('spearman')}] | {m.get('slope_through_origin')} | {m.get('ratio_of_means')} |")
    print(json.dumps(r["time_series"], indent=1))
    print(json.dumps(r["cross_section"], indent=1))
    print(json.dumps(r["grouped_yoy_check"], indent=1))


if __name__ == "__main__":
    sys.exit(main())
