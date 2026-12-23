#!/usr/bin/env python3
"""Measured cost shares of energy, fertilizer, plastics resin and transport in US food
industries, from the official BEA 2017 benchmark input-output tables (detail
level, 402 industries, after redefinitions, producers' prices).

Usage (from any directory):
    python -I calibration/io/bea_io_shares.py [--accept-new-files]

Downloads the official files into calibration/io/cache/ (gitignored), checks
their SHA-256 against the values recorded below, computes the shares with the
Leontief price model and writes:
    industry_shares.csv, food_mapping.csv, food_shares.csv,
    consumer_price_shares.csv, checks.txt
Standard library plus numpy, pandas and openpyxl only.
"""
import csv
import hashlib
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
REPO = HERE.parents[1]

BEA_ZIP = "https://apps.bea.gov/industry/release/zip/"
BEA_XLSX = "https://apps.bea.gov/industry/release/xlsx/"
# member file -> (source url, zip member name or None, size in bytes, sha256)
FILES = {
    "IOUse_After_Redefinitions_PRO_Detail.xlsx": (
        BEA_ZIP + "MAKE-USE-IMPORTS%20%28AFTER%20REDEFINITIONS%29.zip",
        "MAKE-USE-IMPORTS (AFTER REDEFINITIONS).zip", 2113284,
        "ee0f977ccc6b884d3e3b912596e39c1036f513880531dda33be947e68fb03fe4"),
    "IOMake_After_Redefinitions_PRO_Detail.xlsx": (
        BEA_ZIP + "MAKE-USE-IMPORTS%20%28AFTER%20REDEFINITIONS%29.zip",
        "MAKE-USE-IMPORTS (AFTER REDEFINITIONS).zip", 1472556,
        "96fb70a032e3ab81514231f49c2eae888b7ef8b741b00f352f2fc0fa8776db67"),
    "CxC_TR_Detail.xlsx": (
        BEA_ZIP + "TOTAL%20AND%20DOMESTIC%20REQUIREMENTS.zip",
        "TOTAL AND DOMESTIC REQUIREMENTS.zip", 3816117,
        "869199d77fc48b70c5d38f4d7ba0a3f18ae6577be0420c33d1d7dddcec55e949"),
    "PCEBridge_Detail.xlsx": (
        BEA_XLSX + "PCEBridge_Detail.xlsx", None, 191847,
        "c22cfdfd36927514a3fd82b444b6708c792d3d017494c0eb2478f2988129ed9f"),
}

# Exogenous input groups (BEA detail commodity codes).
GROUPS = {
    "refined_petroleum": ["324110"],
    "crude_oil_gas_extraction": ["211000"],
    "gas_distribution": ["221200"],
    "electricity": ["221100"],
    "fertilizer": ["325310"],
    # Plastics are measured at the resin stage, the stage of Tare's price series
    # (PPI for plastics material and resin manufacturing). Plastics products are
    # endogenous, so the energy their makers use reaches the energy groups.
    "plastics_resin": ["325211"],
    # The product-stage definition used before 23 December 2026, reported as variant p.
    "plastics_packaging_film": ["326110"],
    "plastics_bottles": ["326160"],
    "plastics_other": ["326120", "326130", "326140", "326150", "326190"],
    "truck": ["484000"],
    "rail": ["482000"],
    "water": ["483000"],
    "air": ["481000"],
}
ENERGY_ETC = ["refined_petroleum", "crude_oil_gas_extraction", "gas_distribution",
              "electricity", "fertilizer", "plastics_resin"]
PRODUCTS = ["plastics_packaging_film", "plastics_bottles", "plastics_other"]
TRANSPORT = ["truck", "rail", "water", "air"]
# a: the shares Tare uses. b: transport exogenous too, for the freight columns only.
# p: plastics products instead of resin, kept to show what the earlier definition gave.
VARIANTS = {"a": ENERGY_ETC, "b": ENERGY_ETC + TRANSPORT,
            "p": ENERGY_ETC[:-1] + PRODUCTS}
# Reported only: computed in a separate run with paper packaging added to X,
# so that energy embodied in paper does not leave the main shares.
PAPER = ("paper_packaging", ["322210", "322220"])
SUMS = {
    "fuel": ["refined_petroleum", "crude_oil_gas_extraction"],
    "gas": ["gas_distribution"],
    "petrochemical": ["plastics_resin"],
    "petrochemical_products": PRODUCTS,
    "freight": TRANSPORT,
    "total_hormuz": ENERGY_ETC,
    "total_hormuz_products": ENERGY_ETC[:-1] + PRODUCTS,
}
CATEGORIES = ["fuel", "gas", "electricity", "fertilizer", "petrochemical"]

# Match quality, applied to every food:
#   good     the food is the main product of the BEA commodity, made in the US with the
#            technology the commodity describes, and no input of uncertain relevance
#            dominates its share;
#   partial  the food is one of several pooled products, or it differs from the commodity's
#            main product in technology, packaging or origin, or one input of uncertain
#            relevance dominates the share;
#   poor     the food is a minor or absent product of the commodity, or it is made with a
#            technology the commodity lacks.

# Tare food id -> (BEA detail code, match quality, note)
MAPPING = [
    ("chicken", "311615", "good", "Poultry processing (NAICS 311615); includes turkey."),
    ("bread", "311810", "good", "Bread and bakery products (NAICS 31181)."),
    ("tomatoes", "111200", "poor", "Field vegetable and melon farming. Heated-greenhouse tomatoes, which Tare's note stresses, are not represented; greenhouse food crops sit in 111400, which is mostly nursery and flowers (poor match), and is reported in industry_shares.csv."),
    ("salmon", "311700", "partial", "Seafood preparation and packaging; US output is mostly wild catch, so farmed-salmon feed is under-represented."),
    ("rice", "311210", "partial", "Flour milling, rice milling and malt (NAICS 31121); rice milling is one part."),
    ("pasta", "3118A0", "partial", "Cookies, crackers, pasta and tortillas (NAICS 31182-3) pooled."),
    ("flour", "311210", "good", "Flour milling dominates NAICS 31121 (also rice milling and malt)."),
    ("oats", "311230", "partial", "Breakfast cereal manufacturing, where rolled oats are made; mostly ready-to-eat cereals."),
    ("cornflakes", "311230", "good", "Breakfast cereal manufacturing."),
    ("couscous", "3118A0", "partial", "Dry pasta and flour mixes are inside 3118A0, pooled with cookies and tortillas."),
    ("noodles", "3118A0", "partial", "Dry pasta and noodles are inside 3118A0; instant (fried) noodles are not separated."),
    ("crackers", "3118A0", "partial", "Cookie and cracker manufacturing is inside 3118A0, pooled with pasta and tortillas."),
    ("beef", "31161A", "partial", "Animal (except poultry) slaughtering and processing pools beef, pork and lamb."),
    ("pork", "31161A", "partial", "Animal (except poultry) slaughtering and processing pools beef, pork and lamb."),
    ("lamb", "31161A", "partial", "Pooled with beef and pork; US lamb is a very small part."),
    ("turkey", "311615", "partial", "Poultry processing, where chicken is the larger part."),
    ("sausages", "31161A", "partial", "Meat processed from carcasses (NAICS 311612) is inside 31161A, pooled with slaughtering and rendering."),
    ("milk", "31151A", "good", "Fluid milk and butter (NAICS 311511-2)."),
    ("cheese", "311513", "good", "Cheese manufacturing."),
    ("butter", "31151A", "partial", "Butter (311512) is pooled with fluid milk, the larger part."),
    ("yoghurt", "31151A", "partial", "Fluid milk manufacturing (311511) includes cultured products; pooled with milk."),
    ("eggs", "112300", "partial", "Poultry and egg production; pools egg farms with broiler and turkey farms."),
    ("cream", "31151A", "partial", "Cream is a fluid milk product (311511), a smaller part of the commodity than milk."),
    ("potatoes", "111200", "partial", "Vegetable and melon farming (NAICS 1112) pools potatoes with other vegetables."),
    ("onions", "111200", "partial", "Vegetable and melon farming, pooled."),
    ("bananas", "111300", "poor", "Fruit and tree nut farming; bananas are almost all imported into the US."),
    ("apples", "111300", "partial", "Fruit and tree nut farming, pooled (includes nuts and citrus)."),
    ("oranges", "111300", "partial", "Fruit and tree nut farming, pooled."),
    ("lettuce", "111200", "partial", "Vegetable and melon farming, pooled."),
    ("peppers", "111200", "poor", "Field vegetables; Tare's note is about heated greenhouses, which this industry does not capture."),
    ("carrots", "111200", "partial", "Vegetable and melon farming, pooled."),
    ("avocado", "111300", "partial", "Fruit and tree nut farming, pooled; most US avocados are imported."),
    ("garlic", "111200", "partial", "Vegetable and melon farming, pooled."),
    ("cucumber", "111200", "poor", "Field vegetables; heated-greenhouse production is not captured."),
    ("shrimp", "311700", "partial", "Seafood preparation and packaging; most US shrimp is imported and farmed."),
    ("canned_sardines", "311700", "partial", "Seafood preparation and packaging, pooled."),
    ("cod", "311700", "partial", "Seafood preparation and packaging, pooled; wild fish like cod is closer to its structure."),
    ("canned_tuna", "311700", "partial", "Seafood preparation and packaging, pooled; can-making is inside it as a purchased input."),
    ("cooking_oil", "311225", "good", "Fats and oils refining and blending."),
    ("frozen_pizza", "311410", "partial", "Frozen food manufacturing; frozen specialty foods (311412) include pizza, pooled with frozen fruit and vegetables."),
    ("chocolate", "311300", "partial", "Sugar and confectionery (NAICS 3113) pools chocolate with sugar and sweets."),
    ("crisps", "311910", "good", "Snack food manufacturing (NAICS 31191)."),
    ("biscuits", "3118A0", "partial", "Cookie and cracker manufacturing is inside 3118A0, pooled with crackers, pasta and tortillas."),
    ("soft_drinks", "312110", "good", "Soft drink and ice manufacturing (includes bottled water)."),
    ("beer", "312120", "good", "Breweries."),
    ("coffee", "311920", "partial", "Coffee and tea manufacturing; plastics bought by the industry dominate its share, and the tables do not say which products use them."),
    ("sugar", "311300", "partial", "Sugar manufacturing is pooled with confectionery."),
    ("peanut_butter", "311910", "partial", "Roasted nuts and peanut butter (311911) are inside snack food manufacturing, pooled with crisps and other snacks."),
    ("orange_juice", "311420", "partial", "Fruit and vegetable canning (juices); frozen concentrate sits in 311410."),
    ("mayonnaise", "311940", "partial", "Seasoning and dressing manufacturing, pooled with spices and sauces; plastics are a large part of its share."),
    ("tomato_sauce", "311420", "partial", "Fruit and vegetable canning, pickling and drying, pooled with juices, fruit and pickles."),
    ("baby_formula", "311514", "partial", "Dry, condensed and evaporated dairy products, which include infant formula among milk powders."),
    ("lentils", "1111B0", "poor", "Grain farming includes dry peas and beans but is dominated by maize and wheat, which use far more nitrogen."),
    ("chickpeas", "1111B0", "poor", "As for lentils."),
    ("tofu", "311990", "poor", "No soy-food industry at BEA detail; all other food manufacturing is the residual."),
    ("beans", "1111B0", "poor", "As for lentils."),
    ("quinoa", "1111B0", "poor", "Grain farming; quinoa is Andean and barely grown in the US."),
    ("olive_oil", "311225", "poor", "Fats and oils refining; US olive oil is mostly imported and pressing differs from seed-oil refining."),
    ("frozen_peas", "311410", "partial", "Frozen fruit and vegetables (311411) pooled with frozen specialty foods."),
]
CALIBRATION_FOODS = ["chicken", "beef", "milk", "eggs", "bread", "rice", "pasta",
                     "tomatoes", "potatoes", "cooking_oil", "canned_tuna", "shrimp"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (data-calibration script)"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
            return
        except Exception as e:  # the BEA server resets connections now and then
            print(f"  download failed ({e}); retry {attempt + 1}")
            time.sleep(5 * (attempt + 1))
    raise SystemExit(f"could not download {url}")


def fetch(accept_new):
    CACHE.mkdir(exist_ok=True)
    paths = {}
    for name, (url, zipname, size, digest) in FILES.items():
        dest = CACHE / name
        if not dest.exists():
            if zipname:
                zpath = CACHE / zipname
                if not zpath.exists():
                    print(f"downloading {url}")
                    download(url, zpath)
                with zipfile.ZipFile(zpath) as z:
                    dest.write_bytes(z.read(name))
            else:
                print(f"downloading {url}")
                download(url, dest)
        got = sha256(dest)
        if got != digest or dest.stat().st_size != size:
            msg = (f"{name}: size {dest.stat().st_size} sha256 {got}; expected "
                   f"size {size} sha256 {digest}. BEA may have revised the file.")
            if not accept_new:
                raise SystemExit(msg + " Rerun with --accept-new-files to proceed.")
            print("WARNING " + msg)
        paths[name] = dest
    return paths


def code(x):
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return str(x).strip()


def read_matrix(path, row_stop, col_stop):
    """Return (row codes, row names, col codes, DataFrame with all rows/cols)."""
    raw = pd.read_excel(path, sheet_name="2017", header=None, dtype=object)
    h = next(i for i in range(15) if str(raw.iat[i, 0]).strip() == "Code")
    df = raw.iloc[h + 1:].copy()
    df = df[df[0].notna()]
    df.index = [code(c) for c in df[0]]
    names = dict(zip(df.index, df[1]))
    df.columns = ["_code", "_name"] + [code(c) if pd.notna(c) else f"_c{j}"
                                       for j, c in enumerate(raw.iloc[h, 2:])]
    body = df.drop(columns=["_code", "_name"]).apply(pd.to_numeric, errors="coerce").fillna(0.0)
    rows = list(body.index[: list(body.index).index(row_stop)])
    cols = list(body.columns[: list(body.columns).index(col_stop)])
    return rows, names, cols, body


def is_food(c):
    return c[:3] in ("111", "112", "114", "311") or c[:4] == "3121"


def main():
    accept_new = "--accept-new-files" in sys.argv
    p = fetch(accept_new)
    checks = []

    # --- make and use, after redefinitions, producers' prices, millions of dollars
    com, names, ind, use = read_matrix(p["IOUse_After_Redefinitions_PRO_Detail.xlsx"], "T005", "T001")
    ind_m, _, com_m, make = read_matrix(p["IOMake_After_Redefinitions_PRO_Detail.xlsx"], "T007", "T008")
    U = use.loc[com, ind].to_numpy()
    g = use.loc["T008", ind].to_numpy()
    V = make.loc[ind_m, com_m].reindex(index=ind, columns=com, fill_value=0.0).to_numpy()
    q = make.loc["T007", com_m].reindex(com, fill_value=0.0).to_numpy()
    g_make = make.loc[ind_m, "T008"].reindex(ind).to_numpy()
    checks.append(f"commodities {len(com)}, industries {len(ind)}")
    checks.append(f"industry output in use vs make table: max abs diff {np.abs(g - g_make).max():.1f} $m")

    B = U / np.where(g == 0, np.nan, g)
    B = np.nan_to_num(B)
    D = np.nan_to_num(V / np.where(q == 0, np.nan, q))
    A = B @ D  # commodity-by-commodity direct requirements (industry technology)
    n = len(com)
    pos = {c: i for i, c in enumerate(com)}

    colsum = A.sum(axis=0)
    over = [f"{com[i]} ({colsum[i]:.3f})" for i in np.where(colsum >= 1)[0]]
    food_max = max(colsum[pos[c]] for c in com if is_food(c))
    checks.append(f"column sums of A: max over food commodities {food_max:.4f}; "
                  f"columns >= 1: {over or 'none'} (government enterprises with negative value added)")
    checks.append(f"negative entries in A: {int((A < 0).sum())} (min {A.min():.5f}; scrap and similar rows)")

    # --- reconciliation with BEA's published commodity-by-commodity total requirements
    raw =pd.read_excel(p["CxC_TR_Detail.xlsx"], sheet_name="2017", header=None, dtype=object)
    h = next(i for i in range(15) if str(raw.iat[i, 0]).strip() == "Code")
    tr = raw.iloc[h + 1:]
    tr = tr[tr[0].notna()]
    tr.index = [code(c) for c in tr[0]]
    tr = tr.iloc[:, 2:]
    tr.columns = [code(c) for c in raw.iloc[h, 2:]]
    tr = tr.drop(index=[c for c in tr.index if c.startswith("T0")], errors="ignore")
    tr = tr.loc[:, [c for c in tr.columns if c in pos]].apply(pd.to_numeric).reindex(index=com, columns=com)
    L_bea = tr.to_numpy()
    L = np.linalg.inv(np.eye(n) - A)
    checks.append(f"(I - BD)^-1 vs BEA published CxC total requirements: max abs diff "
                  f"{np.nanmax(np.abs(L - L_bea)):.2e}; food columns "
                  f"{max(np.nanmax(np.abs(L - L_bea)[:, pos[c]]) for c in com if is_food(c)):.2e} "
                  f"(published make and use tables are rounded to $1m; BEA computes from unrounded data)")

    food = [c for c in com if is_food(c)]

    def shares(X):
        xi = [pos[c] for c in X]
        ni = [i for i in range(n) if i not in set(xi)]
        Ann = A[np.ix_(ni, ni)]
        Axn = A[np.ix_(xi, ni)]
        T = np.linalg.solve((np.eye(len(ni)) - Ann).T, Axn.T).T  # A_XN (I - A_NN)^-1
        Tb = np.linalg.solve(L_bea[np.ix_(xi, xi)], L_bea[np.ix_(xi, ni)])  # same from BEA's L
        full = np.zeros((len(xi), n))
        full[:, ni] = T
        full_b = np.zeros((len(xi), n))
        full_b[:, ni] = Tb
        return {c: k for k, c in enumerate(X)}, full, full_b

    results = {}  # (variant, group) -> (direct vector, total vector)
    for v, groups in VARIANTS.items():
        X = [c for gname in groups for c in GROUPS[gname]]
        idx, T, Tb = shares(X)
        fi = [pos[c] for c in food]
        checks.append(f"variant {v}: partitioned shares from our A vs from BEA's published L "
                      f"(L_XX^-1 L_XN), food columns: max abs diff {np.abs(T - Tb)[:, fi].max():.2e}")
        for gname in groups:
            rows = [idx[c] for c in GROUPS[gname]]
            results[(v, gname)] = (A[[pos[c] for c in GROUPS[gname]]].sum(axis=0),
                                   T[rows].sum(axis=0),
                                   B[[pos[c] for c in GROUPS[gname]]].sum(axis=0))
        # paper packaging, reported from a run with paper added to X
        Xp = X + PAPER[1]
        idxp, Tp, _ = shares(Xp)
        results[(v, PAPER[0])] = (A[[pos[c] for c in PAPER[1]]].sum(axis=0),
                                  Tp[[idxp[c] for c in PAPER[1]]].sum(axis=0),
                                  B[[pos[c] for c in PAPER[1]]].sum(axis=0))
        for sname, members in SUMS.items():
            if all((v, m) in results for m in members):
                results[(v, sname)] = tuple(sum(results[(v, m)][k] for m in members) for k in range(3))

    # --- industry_shares.csv
    ind_pos = {c: i for i, c in enumerate(ind)}
    viol = 0
    with open(HERE / "industry_shares.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bea_code", "bea_name", "variant", "input_group", "input_codes",
                    "direct_share", "total_share", "direct_share_industry", "note"])
        for c in food:
            for (v, gname), (d, t, b) in results.items():
                codes = GROUPS.get(gname) or (PAPER[1] if gname == PAPER[0] else
                                              [x for m in SUMS[gname] for x in GROUPS[m]])
                note = ("computed with paper packaging added to the exogenous set"
                        if gname == PAPER[0] else ("sum of groups" if gname in SUMS else ""))
                bi = b[ind_pos[c]] if c in ind_pos else ""
                if t[pos[c]] < d[pos[c]] - 1e-12:
                    viol += 1
                w.writerow([c, names[c], v, gname, " ".join(codes), f"{d[pos[c]]:.6f}",
                            f"{t[pos[c]]:.6f}", f"{bi:.6f}" if bi != "" else "", note])
    checks.append(f"rows where total share < direct share: {viol}")

    # --- food_mapping.csv and food_shares.csv
    tare = json.loads((REPO / "config" / "hormuz.json").read_text())["foods"]
    tare_ids = [x["id"] for x in tare]
    mapped = {m[0] for m in MAPPING}
    missing = [x for x in tare_ids if x not in mapped]
    extra = [x for x in mapped if x not in tare_ids]
    checks.append(f"Tare foods {len(tare_ids)}, mapped {len(MAPPING)}, missing {missing}, extra {extra}")
    order = {fid: k for k, fid in enumerate(tare_ids)}
    mapping = sorted(MAPPING, key=lambda m: order.get(m[0], 999))
    with open(HERE / "food_mapping.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["food_id", "bea_code", "bea_name", "match_quality", "note"])
        for fid, c, qual, note in mapping:
            w.writerow([fid, c, names[c], qual, note])

    def pct(v, gname, c):
        return 100 * results[(v, gname)][1][pos[c]]

    # Category shares at four decimals; the total is their sum, so the identity holds exactly.
    # freight_b and water_freight_b come from variant b and must not be added to fuel or
    # total_hormuz (variant a), which already count the diesel burnt by lorries.
    with open(HERE / "food_shares.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["food_id", "bea_code", "match_quality"] + CATEGORIES +
                    ["total_hormuz", "freight_b", "water_freight_b"])
        for fid, c, qual, _ in mapping:
            parts = [round(pct("a", g_, c), 4) for g_ in CATEGORIES]
            w.writerow([fid, c, qual] + [f"{x:.4f}" for x in parts] + [f"{sum(parts):.4f}",
                       f"{pct('b', 'freight', c):.4f}", f"{pct('b', 'water', c):.4f}"])

    # --- consumer (purchasers') price, food at home, from the PCE bridge
    pb = pd.read_excel(p["PCEBridge_Detail.xlsx"], sheet_name="2017", header=None, dtype=object).iloc[5:]
    pb = pb[pd.to_numeric(pb[0], errors="coerce").between(77, 102)]
    pb = pd.DataFrame({"line": pb[0].astype(int), "code": [code(c) for c in pb[2]],
                       "pv": pd.to_numeric(pb[4]), "tr": pd.to_numeric(pb[5]),
                       "wh": pd.to_numeric(pb[6]), "rt": pd.to_numeric(pb[7]),
                       "pp": pd.to_numeric(pb[8])})
    cols = [("a", "fuel"), ("a", "gas"), ("a", "electricity"), ("a", "fertilizer"),
            ("a", "petrochemical"), ("a", "total_hormuz"), ("b", "freight"), ("b", "water")]

    def S(v, gname, c):  # total share of group in commodity c (exogenous commodity: 1 if in group)
        members = SUMS.get(gname, [gname])
        if any(c in GROUPS[m] for m in members):
            return 1.0
        return results[(v, gname)][1][pos[c]] if c in pos else 0.0

    def consumer(df):
        pv, tr_, wh, rt, pp = (df[k].sum() for k in ("pv", "tr", "wh", "rt", "pp"))
        out = {"producers_value": pv, "transport": tr_, "wholesale": wh, "retail": rt,
               "purchasers_value": pp, "producer_share_of_purchaser": pv / pp}
        for v, gname in cols:
            prod = sum(r.pv * S(v, gname, r.code) for r in df.itertuples())
            # margins: transport priced as truck, wholesale as grocery wholesalers (424400),
            # retail as food and beverage stores (445000)
            if v == "b" and gname == "freight":
                t_part = tr_
            elif v == "b":
                t_part = 0.0  # mode split of margins not available; water margin left out
            else:
                t_part = tr_ * S(v, gname, "484000")
            marg = t_part + wh * S(v, gname, "424400") + rt * S(v, gname, "445000")
            label = "water_freight" if gname == "water" else gname
            out[f"{label}_producer_price"] = 100 * prod / pv
            out[f"{label}_consumer_price"] = 100 * (prod + marg) / pp
        return out

    rows_out = [{"scope": "food_at_home_basket (PCE lines 77-98)", **consumer(pb[pb.line <= 98])}]
    for c in sorted({m[1] for m in MAPPING}):
        sub = pb[pb.code == c]
        if len(sub) and sub.pp.sum() > 0:
            rows_out.append({"scope": c, **consumer(sub)})
    pd.DataFrame(rows_out).round(4).to_csv(HERE / "consumer_price_shares.csv", index=False)

    (HERE / "checks.txt").write_text("\n".join(checks) + "\n")
    print("\n".join(checks))
    print("\ncalibration foods (percent of producer price):")
    fs = pd.read_csv(HERE / "food_shares.csv", dtype={"bea_code": str}).set_index("food_id")
    print(fs.loc[CALIBRATION_FOODS].to_string())


if __name__ == "__main__":
    main()
