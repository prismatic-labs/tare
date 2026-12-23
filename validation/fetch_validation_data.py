#!/usr/bin/env python3
"""
fetch_validation_data.py: download the series used to check Tare's model against
independent producer prices, and write a small cleaned panel to validation/data/.

Inputs (what the model uses, plus alternatives)
  World Bank Pink Sheet monthly workbook: Brent, natural gas (Europe, Japan LNG, US),
      urea, DAP, and the fertilizer price index
  FRED (HTML data table): Brent daily (DCOILBRENTEU), averaged by month as Tare does
  US BLS producer price indices (public API, no key): plastics material and resin
      (PCU325211325211, the series Tare uses) and some US alternatives
  Eurostat sts_inppd_m (EU27_2020, domestic producer prices, NSA, 2021=100):
      refined petroleum, energy supply, fertilisers, plastics, plastic packing goods

Outcomes (not used to set any Tare parameter)
  Eurostat sts_inppd_m: food and drink industry classes (NACE C10, C11)
  Eurostat apri_pi_outq: agricultural output price indices (quarterly, nominal, 2020=100)
  US BLS industry and commodity PPIs for matching food industries

Run:  python3 validation/fetch_validation_data.py --raw-dir /some/cache/dir [--refresh]
Needs: requests, pandas, openpyxl

Raw responses are cached in --raw-dir (default: a folder in the system temp dir) and
reused unless --refresh is given. Every series written to data/ is listed in
data/series_catalogue.csv with its source, code, unit and retrieval date.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
START = "2005-01"  # leaves room for 12 monthly lags before the 2010 training window

WB_PAGE = "https://www.worldbank.org/en/research/commodity-markets"
WB_XLSX = re.compile(r"https://thedocs\.worldbank\.org/[^\"'\s]+CMO-Historical-Data-Monthly\.xlsx")
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
BLS_API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
FRED_TABLE = "https://fred.stlouisfed.org/data/{}"

# Pink Sheet column -> panel column
WB_PRICES = {
    "Crude oil, Brent": ("wb_brent", "$/bbl"),
    "Natural gas, Europe": ("wb_gas_europe", "$/mmbtu"),
    "Liquefied natural gas, Japan": ("wb_lng_japan", "$/mmbtu"),
    "Natural gas, US": ("wb_gas_us", "$/mmbtu"),
    "Urea": ("wb_urea", "$/mt"),
    "DAP": ("wb_dap", "$/mt"),
}

# Eurostat food and drink industries (outcomes) and input-side industries (alternative proxies)
EU_PPI_OUTCOMES = {
    "C10": "Food products (all)", "C1011": "Processing and preserving of meat",
    "C1012": "Processing and preserving of poultry meat", "C1013": "Meat and poultry meat products",
    "C102": "Processing and preserving of fish, crustaceans and molluscs",
    "C1031": "Processing and preserving of potatoes", "C1032": "Fruit and vegetable juice",
    "C1039": "Other processing and preserving of fruit and vegetables", "C1041": "Oils and fats",
    "C1051": "Dairies and cheese making", "C1061": "Grain mill products",
    "C1071": "Bread, fresh pastry goods and cakes", "C1072": "Rusks, biscuits, preserved pastry and cakes",
    "C1073": "Macaroni, noodles, couscous", "C1081": "Sugar", "C1082": "Cocoa, chocolate and confectionery",
    "C1083": "Tea and coffee", "C1084": "Condiments and seasonings", "C1085": "Prepared meals and dishes",
    "C1086": "Homogenised food preparations and dietetic food", "C1089": "Other food products n.e.c.",
    "C1091": "Prepared feeds for farm animals", "C1105": "Beer",
    "C1107": "Soft drinks, mineral waters and other bottled waters",
}
EU_PPI_INPUTS = {
    "C192": "Refined petroleum products", "D35": "Electricity, gas, steam and air conditioning supply",
    "C2015": "Fertilisers and nitrogen compounds", "C2016": "Plastics in primary forms",
    "C2222": "Plastic packing goods",
}

EU_FARM = {
    "AM011100": "Common wheat and spelt", "AM011200": "Durum wheat", "AM013200": "Malting barley",
    "AM014000": "Oats and summer cereal mixtures", "AM016000": "Rice", "AM021000": "Oilseeds",
    "AM022000": "Protein crops", "AM024000": "Sugar beet", "AM041000": "Fresh vegetables",
    "AM041200": "Tomatoes", "AM041900": "Other fresh vegetables", "AM041920": "Lettuce",
    "AM041940": "Cucumbers", "AM041950": "Carrots", "AM041960": "Onions", "AM041990": "Fresh peas",
    "AM041999": "Other fresh vegetables - other", "AM051000": "Potatoes for consumption",
    "AM061100": "Apples for fresh consumption", "AM062100": "Sweet oranges",
    "AM063000": "Fruits from subtropical and tropical zones", "AM080000": "Olive oil",
    "AM111100": "Cattle excluding calves", "AM112000": "Live pigs", "AM114000": "Live sheep and goats",
    "AM115100": "Live chicken", "AM115900": "Other live poultry", "AM121100": "Raw cows' milk",
    "AM122000": "Eggs", "AM140000": "Agricultural goods (all)",
}

# BLS series: code -> description. Two batches of at most 25 series (the API limit).
BLS_SERIES = {
    "PCU325211325211": "Plastics material and resin manufacturing",
    "PCU311615311615": "Poultry processing", "PCU311611311611": "Animal (except poultry) slaughtering",
    "PCU311612311612": "Meat processed from carcasses", "PCU311511311511": "Fluid milk manufacturing",
    "PCU311512311512": "Creamery butter manufacturing", "PCU311513311513": "Cheese manufacturing",
    "PCU311514311514": "Dry, condensed and evaporated dairy products",
    "PCU311211311211": "Flour milling", "PCU311212311212": "Rice milling",
    "PCU311230311230": "Breakfast cereal manufacturing", "PCU311812311812": "Commercial bakeries",
    "PCU311821311821": "Cookie and cracker manufacturing",
    "PCU311824311824": "Dry pasta, dough and flour mixes from purchased flour",
    "PCU311351311351": "Chocolate and confectionery from cacao beans",
    "PCU311313311313": "Beet sugar manufacturing", "PCU311314311314": "Cane sugar manufacturing",
    "PCU311224311224": "Soybean and other oilseed processing", "PCU311225311225": "Fats and oils refining and blending",
    "PCU311411311411": "Frozen fruit, juice and vegetables", "PCU311412311412": "Frozen specialty food",
    "PCU311421311421": "Fruit and vegetable canning", "PCU311422311422": "Specialty canning",
    "PCU311710311710": "Seafood product preparation and packaging",
    "PCU311911311911": "Roasted nuts and peanut butter",
    "PCU311919311919": "Other snack food manufacturing", "PCU311920311920": "Coffee and tea manufacturing",
    "PCU311941311941": "Mayonnaise, dressing and other prepared sauces",
    "PCU311991311991": "Perishable prepared food", "PCU312111312111": "Soft drink manufacturing",
    "PCU312120312120": "Breweries", "WPU017107": "Eggs for fresh use",
    "WPU0113": "Fresh and dry vegetables", "WPU0111": "Fresh fruits and melons",
    "PCU311---311---": "Food manufacturing (all)", "WPU057303": "No. 2 diesel fuel",
    "PCU325311325311": "Nitrogenous fertilizer manufacturing", "WPU0531": "Natural gas",
    "PCU326160326160": "Plastics bottle manufacturing",
}
BLS_YEAR_WINDOWS = [("2005", "2014"), ("2015", "2024"), ("2025", "2026")]


def get(url: str, *, params=None, timeout=120, tries=3, **kw) -> requests.Response:
    last = None
    for i in range(tries):
        try:
            resp = requests.get(url, params=params, timeout=timeout, headers={"User-Agent": "tare-validation/1.0"}, **kw)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last = exc
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def cached(raw: Path, name: str, refresh: bool, fetch) -> bytes:
    path = raw / name
    if path.exists() and not refresh:
        return path.read_bytes()
    content = fetch()
    path.write_bytes(content)
    return content


# ---------------------------------------------------------------- World Bank

def world_bank(raw: Path, refresh: bool) -> tuple[pd.DataFrame, dict]:
    def fetch():
        page = get(WB_PAGE, timeout=60).text
        match = WB_XLSX.search(page)
        if not match:
            raise RuntimeError("no monthly workbook link on the World Bank commodity page")
        (raw / "CMO-Historical-Data-Monthly.url").write_text(match.group(0))
        return get(match.group(0), timeout=180).content

    content = cached(raw, "CMO-Historical-Data-Monthly.xlsx", refresh, fetch)
    url_file = raw / "CMO-Historical-Data-Monthly.url"
    url = url_file.read_text() if url_file.exists() else WB_PAGE

    sheet = pd.read_excel(io.BytesIO(content), sheet_name="Monthly Prices", header=None)
    header = next(i for i in range(12) if "Crude oil, Brent" in [str(c).strip() for c in sheet.iloc[i]])
    names = [str(c).strip() for c in sheet.iloc[header]]
    updated = next((str(sheet.iloc[i, 0]) for i in range(header) if "Updated" in str(sheet.iloc[i, 0])), "")
    cols = {}
    for wb_name, (col, _) in WB_PRICES.items():
        j = names.index(wb_name)
        series = {}
        for _, row in sheet.iloc[header + 2:].iterrows():
            m = re.fullmatch(r"(\d{4})M(\d{2})", str(row.iloc[0]))
            if not m:
                continue
            try:
                series[f"{m[1]}-{m[2]}"] = float(row.iloc[j])
            except (TypeError, ValueError):
                pass  # the workbook marks missing months with an ellipsis
        cols[col] = series

    idx = pd.read_excel(io.BytesIO(content), sheet_name="Monthly Indices", header=None)
    # The fertilizer index sits under the 'Fertilizers' heading in one of the header rows.
    fcol = None
    for i in range(4, 10):
        for j, c in enumerate(idx.iloc[i]):
            if str(c).strip().startswith("Fertilizers"):
                fcol = j
    if fcol is None:
        raise RuntimeError("World Bank workbook: fertilizer index column not found")
    series = {}
    for _, row in idx.iterrows():
        m = re.fullmatch(r"(\d{4})M(\d{2})", str(row.iloc[0]))
        if m:
            try:
                series[f"{m[1]}-{m[2]}"] = float(row.iloc[fcol])
            except (TypeError, ValueError):
                pass
    cols["wb_fertilizer_index"] = series

    meta = {col: dict(source="World Bank Commodity Price Data (Pink Sheet), monthly", code=wb_name,
                      unit=unit, url=url, note=updated)
            for wb_name, (col, unit) in WB_PRICES.items()}
    meta["wb_fertilizer_index"] = dict(source="World Bank Commodity Price Data (Pink Sheet), monthly indices",
                                       code="Fertilizers index", unit="index, 2010=100", url=url, note=updated)
    df = pd.DataFrame(cols)
    df.index.name = "month"
    return df.sort_index(), meta


# ---------------------------------------------------------------- FRED (HTML table)

def fred_table(raw: Path, refresh: bool, series_id: str) -> pd.Series:
    content = cached(raw, f"fred_{series_id}.html", refresh,
                     lambda: get(FRED_TABLE.format(series_id), timeout=180).content)
    html = content.decode("utf-8", "replace")
    if not re.search(rf"<td[^>]*>\s*{re.escape(series_id)}\s*</td>", html):
        raise RuntimeError(f"FRED table does not identify {series_id}")
    rows = re.findall(r"<th[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</th>\s*<td[^>]*>\s*([\d.]+)\s*</td>", html)
    rows += re.findall(r"#(\d{4}-\d{2}-\d{2})\|\s*([\d.]+)", html)
    # FRED writes "." for days with no observation (holidays)
    return pd.Series({d: float(v) for d, v in rows if v != "."}).sort_index()


# ---------------------------------------------------------------- Eurostat (JSON-stat 2.0)

def jsonstat_frame(doc: dict, series_dim: str) -> pd.DataFrame:
    ids, sizes = doc["id"], doc["size"]
    cats = {d: doc["dimension"][d]["category"]["index"] for d in ids}
    pos = {d: {v: k for k, v in cats[d].items()} for d in ids}
    values = doc.get("value", {})
    out: dict[str, dict[str, float]] = {}
    for flat, v in (values.items() if isinstance(values, dict) else enumerate(values)):
        if v is None:
            continue
        rem, coord = int(flat), {}
        for d, n in zip(reversed(ids), reversed(sizes)):
            coord[d] = pos[d][rem % n]
            rem //= n
        others = [d for d in ids if d not in (series_dim, "time") and len(cats[d]) > 1]
        if others:
            raise RuntimeError(f"unexpected free dimensions {others}")
        out.setdefault(coord[series_dim], {})[coord["time"]] = float(v)
    return pd.DataFrame(out).sort_index()


def eurostat(raw: Path, refresh: bool, dataset: str, name: str, params: list[tuple[str, str]],
             series_dim: str) -> tuple[pd.DataFrame, str, str]:
    url = EUROSTAT + dataset

    def fetch():
        return get(url, params=[("format", "JSON"), ("lang", "EN")] + params, timeout=240).content

    content = cached(raw, name, refresh, fetch)
    doc = json.loads(content)
    if "error" in doc:
        raise RuntimeError(f"Eurostat {dataset}: {doc['error']}")
    return jsonstat_frame(doc, series_dim), doc.get("updated", ""), url


# ---------------------------------------------------------------- BLS

def bls(raw: Path, refresh: bool) -> tuple[pd.DataFrame, dict]:
    codes = list(BLS_SERIES)
    batches = [codes[i:i + 25] for i in range(0, len(codes), 25)]
    out: dict[str, dict[str, float]] = {}
    prelim: dict[str, set] = {}
    for b, batch in enumerate(batches):
        for y0, y1 in BLS_YEAR_WINDOWS:
            name = f"bls_batch{b + 1}_{y0}_{y1}.json"

            def fetch(batch=batch, y0=y0, y1=y1):
                resp = requests.post(BLS_API, json={"seriesid": batch, "startyear": y0, "endyear": y1},
                                     timeout=180, headers={"User-Agent": "tare-validation/1.0"})
                resp.raise_for_status()
                doc = resp.json()
                if doc.get("status") != "REQUEST_SUCCEEDED":
                    raise RuntimeError(f"BLS: {doc.get('status')} {doc.get('message')}")
                return resp.content

            doc = json.loads(cached(raw, name, refresh, fetch))
            for msg in doc.get("message", []):
                print(f"  BLS note ({name}): {msg}", file=sys.stderr)
            for s in doc["Results"]["series"]:
                sid = s["seriesID"]
                for row in s["data"]:
                    if not re.fullmatch(r"M(0[1-9]|1[0-2])", row["period"]):
                        continue
                    try:
                        v = float(row["value"])
                    except ValueError:
                        continue
                    month = f"{row['year']}-{row['period'][1:]}"
                    out.setdefault(sid, {})[month] = v
                    if any(f.get("code") == "P" for f in row.get("footnotes", []) if f):
                        prelim.setdefault(sid, set()).add(month)
    df = pd.DataFrame(out).sort_index()
    meta = {}
    for sid in df.columns:
        p = sorted(prelim.get(sid, []))
        meta[sid] = dict(source="US Bureau of Labor Statistics, Producer Price Index (public API v2)",
                         code=sid, unit="index (BLS base period)", url=f"https://data.bls.gov/timeseries/{sid}",
                         note=f"{BLS_SERIES.get(sid, '')}; preliminary months: {p[0]} to {p[-1]}" if p
                         else BLS_SERIES.get(sid, ""))
    return df, meta


# ---------------------------------------------------------------- main

def trim(df: pd.DataFrame, start: str) -> pd.DataFrame:
    df = df[df.index >= start]
    return df.dropna(how="all")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--raw-dir", default=str(Path(tempfile.gettempdir()) / "tare-validation-raw"))
    ap.add_argument("--refresh", action="store_true", help="download again even if a cached file exists")
    args = ap.parse_args()
    raw = Path(args.raw_dir)
    raw.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    retrieved = {}  # file name -> modification date of the cached raw file

    def stamp(name: str) -> str:
        p = raw / name
        return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).date().isoformat() if p.exists() else ""

    catalogue = []

    # Inputs: World Bank
    wb, wb_meta = world_bank(raw, args.refresh)
    for col, m in wb_meta.items():
        catalogue.append(dict(column=col, table="inputs_monthly.csv", frequency="monthly",
                              retrieved=stamp("CMO-Historical-Data-Monthly.xlsx"), **m))

    # Inputs: Brent daily from FRED, averaged by month (each trading day counted once)
    brent_daily = fred_table(raw, args.refresh, "DCOILBRENTEU")
    brent_m = brent_daily.groupby(brent_daily.index.str[:7]).mean()
    brent_n = brent_daily.groupby(brent_daily.index.str[:7]).size()
    catalogue.append(dict(column="brent", table="inputs_monthly.csv", frequency="daily, averaged by month",
                          source="US EIA via FRED (HTML data table)", code="DCOILBRENTEU", unit="$/bbl",
                          url=FRED_TABLE.format("DCOILBRENTEU"), retrieved=stamp("fred_DCOILBRENTEU.html"),
                          note=f"last daily observation {brent_daily.index[-1]}; the last month may be partial"))

    # US dollars per euro, monthly average (to restate dollar input prices in euros for EU outcomes)
    fx = fred_table(raw, args.refresh, "EXUSEU")
    fx.index = fx.index.str[:7]
    if not fx.index.is_unique or fx.empty or not (fx > 0).all():
        raise ValueError("EXUSEU needs one positive value per published month")
    catalogue.append(dict(column="usd_per_eur", table="inputs_monthly.csv", frequency="monthly",
                          source="Board of Governors of the Federal Reserve System via FRED (HTML data table)",
                          code="EXUSEU", unit="US dollars per euro, monthly average",
                          url=FRED_TABLE.format("EXUSEU"), retrieved=stamp("fred_EXUSEU.html"), note=""))

    # Inputs and US outcomes: BLS
    us, us_meta = bls(raw, args.refresh)
    bls_stamp = stamp(f"bls_batch1_{BLS_YEAR_WINDOWS[-1][0]}_{BLS_YEAR_WINDOWS[-1][1]}.json")

    # Cross-check the plastics PPI against the FRED copy Tare reads.
    try:
        fred_pl = fred_table(raw, args.refresh, "PCU325211325211")
        fred_pl.index = fred_pl.index.str[:7]
        both = pd.concat([fred_pl, us["PCU325211325211"]], axis=1).dropna()
        gap = float((both.iloc[:, 0] - both.iloc[:, 1]).abs().max())
        print(f"plastics PPI: BLS vs FRED max abs difference {gap:.3f} over {len(both)} months")
    except Exception as exc:  # the BLS copy is the one used
        print(f"plastics PPI FRED cross-check skipped: {exc}", file=sys.stderr)

    # EU input proxies and EU food outcomes: Eurostat sts_inppd_m
    base = [("geo", "EU27_2020"), ("indic_bt", "PRC_PRR_DOM"), ("s_adj", "NSA"), ("unit", "I21"),
            ("sinceTimePeriod", START)]
    eu_ppi, eu_upd, eu_url = eurostat(raw, args.refresh, "sts_inppd_m", "eurostat_sts_inppd_m.json",
                                      base + [("nace_r2", c) for c in {**EU_PPI_OUTCOMES, **EU_PPI_INPUTS}],
                                      "nace_r2")
    eu_stamp = stamp("eurostat_sts_inppd_m.json")

    # EU farm-gate outcomes: apri_pi_outq
    farm, farm_upd, farm_url = eurostat(raw, args.refresh, "apri_pi_outq", "eurostat_apri_pi_outq.json",
                                        [("geo", "EU27_2020"), ("p_adj", "NI"), ("unit", "I20"),
                                         ("sinceTimePeriod", "2005-Q1")] + [("am_item", c) for c in EU_FARM],
                                        "am_item")
    farm_stamp = stamp("eurostat_apri_pi_outq.json")

    # ---- write the inputs table
    inputs = pd.DataFrame(index=sorted(set(wb.index) | set(brent_m.index) | set(us.index) | set(eu_ppi.index)))
    inputs["brent"] = brent_m.round(3)
    inputs["brent_trading_days"] = brent_n
    for col in wb.columns:
        inputs[col] = wb[col]
    inputs["plastics_ppi"] = us["PCU325211325211"]
    inputs["usd_per_eur"] = fx
    catalogue.append(dict(column="plastics_ppi", table="inputs_monthly.csv", frequency="monthly",
                          retrieved=bls_stamp, **us_meta["PCU325211325211"]))
    for code in ["WPU057303", "PCU325311325311", "WPU0531", "PCU326160326160"]:
        if code in us:
            col = "us_ppi_" + code
            inputs[col] = us[code]
            catalogue.append(dict(column=col, table="inputs_monthly.csv", frequency="monthly",
                                  retrieved=bls_stamp, **us_meta[code]))
    for code, desc in EU_PPI_INPUTS.items():
        if code in eu_ppi:
            col = "eu_ppi_" + code
            inputs[col] = eu_ppi[code]
            catalogue.append(dict(column=col, table="inputs_monthly.csv", frequency="monthly",
                                  source="Eurostat sts_inppd_m (EU27_2020, domestic producer prices, NSA)",
                                  code=code, unit="index, 2021=100", url=eu_url, retrieved=eu_stamp,
                                  note=f"{desc}; dataset updated {eu_upd}"))
    inputs.index.name = "month"
    panel = trim(inputs, START).copy()
    # Preserve the published FX precision, including the fourth decimal above 1.
    panel["usd_per_eur"] = panel["usd_per_eur"].map(lambda x: "" if pd.isna(x) else str(x))
    panel.to_csv(DATA / "inputs_monthly.csv", float_format="%.4g")

    # ---- EU food PPI outcomes
    eu_out = eu_ppi[[c for c in EU_PPI_OUTCOMES if c in eu_ppi]]
    eu_out.index.name = "month"
    trim(eu_out, START).to_csv(DATA / "outcomes_eu_ppi_monthly.csv", float_format="%.4g")
    for code in eu_out.columns:
        catalogue.append(dict(column=code, table="outcomes_eu_ppi_monthly.csv", frequency="monthly",
                              source="Eurostat sts_inppd_m (EU27_2020, domestic producer prices, NSA)",
                              code=code, unit="index, 2021=100", url=eu_url, retrieved=eu_stamp,
                              note=f"{EU_PPI_OUTCOMES[code]}; dataset updated {eu_upd}"))
    missing = sorted(set(EU_PPI_OUTCOMES) - set(eu_out.columns))
    if missing:
        print(f"Eurostat PPI codes with no data: {missing}", file=sys.stderr)

    # ---- EU farm-gate outcomes
    farm = farm[[c for c in EU_FARM if c in farm]]
    farm.index.name = "quarter"
    farm = farm[farm.index >= "2005-Q1"].dropna(how="all")
    farm.to_csv(DATA / "outcomes_eu_farm_quarterly.csv", float_format="%.4g")
    for code in farm.columns:
        catalogue.append(dict(column=code, table="outcomes_eu_farm_quarterly.csv", frequency="quarterly",
                              source="Eurostat apri_pi_outq (EU27_2020, nominal, output prices)",
                              code=code, unit="index, 2020=100", url=farm_url, retrieved=farm_stamp,
                              note=f"{EU_FARM[code]}; dataset updated {farm_upd}"))

    # ---- US food PPI outcomes
    us_food = us[[c for c in BLS_SERIES if c in us and c not in
                  ("PCU325211325211", "WPU057303", "PCU325311325311", "WPU0531", "PCU326160326160")]]
    us_food.index.name = "month"
    trim(us_food, START).to_csv(DATA / "outcomes_us_ppi_monthly.csv", float_format="%.4g")
    for code in us_food.columns:
        catalogue.append(dict(column=code, table="outcomes_us_ppi_monthly.csv", frequency="monthly",
                              retrieved=bls_stamp, **us_meta[code]))
    missing = sorted(set(BLS_SERIES) - set(us.columns))
    if missing:
        print(f"BLS codes with no data: {missing}", file=sys.stderr)

    # ---- catalogue with coverage
    tables = {t: pd.read_csv(DATA / t, index_col=0) for t in
              ["inputs_monthly.csv", "outcomes_eu_ppi_monthly.csv", "outcomes_eu_farm_quarterly.csv",
               "outcomes_us_ppi_monthly.csv"]}
    for row in catalogue:
        s = tables[row["table"]][row["column"]].dropna()
        row["first"], row["last"], row["observations"] = s.index[0], s.index[-1], len(s)
    cat = pd.DataFrame(catalogue)[["table", "column", "source", "code", "unit", "frequency", "first", "last",
                                   "observations", "retrieved", "url", "note"]]
    cat.to_csv(DATA / "series_catalogue.csv", index=False)
    print(cat[["table", "column", "first", "last", "observations"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
