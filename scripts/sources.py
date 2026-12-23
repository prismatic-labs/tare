"""
sources.py: fetch the published price series that Tare reads.

Every route returns a Fetched record: rows of [period, value] in date order,
where period is YYYY-MM-DD for daily series and YYYY-MM for monthly ones, the
periods the publisher marks as provisional, and the name of the route used.
Values stay in the publisher's unit. Nothing here fills gaps or converts
currencies.

Routes, tried in the order config/series.json gives:
  bls_api     BLS public API (the original publisher of the producer price indices)
  fred_api    FRED API, when FRED_API_KEY is set
  fred_csv    FRED's CSV download (it can hang for scripted clients)
  fred_table  FRED's HTML data table, the last resort for FRED series
  world_bank  World Bank Pink Sheet monthly workbook, Monthly Prices sheet
  world_bank_index  the same workbook, Monthly Indices sheet (the fertilizer index)
  eurostat    Eurostat dissemination API (JSON-stat), one series per request

`provisional` is None when a route cannot say which periods are provisional
(FRED copies of BLS series, the World Bank workbook). The store then keeps or
infers the flags instead of reading the absence as "final".
"""

from __future__ import annotations

import csv
import io
import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

import requests

log = logging.getLogger("sources")

FRED_API = "https://api.stlouisfed.org/fred/series/observations"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_TABLE = "https://fred.stlouisfed.org/data/{}"
BLS_API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
EUROSTAT_API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{}"
# Eurostat status flags read as "may still change": provisional and estimated.
EUROSTAT_PROVISIONAL = {"p", "e"}
WB_PAGE = "https://www.worldbank.org/en/research/commodity-markets"
WB_XLSX = re.compile(r"https://thedocs\.worldbank\.org/[^\"'\s]+CMO-Historical-Data-Monthly\.xlsx")
HEADERS = {"User-Agent": "tare-data-refresh/2 (+https://github.com/prismatic-labs/tare)"}

Rows = list[list]


class SourceError(Exception):
    """A route failed or returned something we cannot use. The message never contains a key."""


@dataclass
class Fetched:
    rows: Rows
    route: str
    provisional: list[str] | None = None  # None: the route does not report provisional status
    note: str = ""


def _get(url: str, timeout: int, **kwargs) -> requests.Response:
    resp = requests.get(url, timeout=timeout, headers=HEADERS, **kwargs)
    resp.raise_for_status()
    return resp


# FRED ---------------------------------------------------------------------------

def fred_api(series_id: str, start: str) -> Fetched:
    key = os.environ.get("FRED_API_KEY")
    if not key:
        raise SourceError("no FRED_API_KEY")
    try:
        resp = _get(FRED_API, 30, params={"series_id": series_id, "api_key": key,
                                         "file_type": "json", "observation_start": start})
        observations = resp.json()["observations"]
        rows = [[o["date"], float(o["value"])] for o in observations if o["value"] != "."]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        # The request URL contains the key, so report only the kind of error.
        raise SourceError(f"FRED API failed ({type(exc).__name__})") from None
    return Fetched(rows, "fred_api")


def fred_csv(series_id: str, start: str) -> Fetched:
    try:
        resp = _get(FRED_CSV, 45, params={"id": series_id, "cosd": start})
    except requests.RequestException as exc:
        raise SourceError(f"FRED CSV failed ({type(exc).__name__})") from None
    rows = list(csv.reader(io.StringIO(resp.text)))
    if not rows or rows[0][:2] != ["observation_date", series_id]:
        raise SourceError(f"FRED CSV for {series_id} has an unexpected header")
    return Fetched([[d, float(v)] for d, v in rows[1:] if v not in ("", ".")], "fred_csv")


def parse_fred_table(html: str, series_id: str, start: str) -> Rows:
    """FRED puts the first rows in a table and long series in #extra-rows."""
    if not re.search(rf"<td[^>]*>\s*{re.escape(series_id)}\s*</td>", html):
        raise SourceError(f"FRED table does not identify {series_id}")
    rows = re.findall(r"<th[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</th>\s*<td[^>]*>\s*([\d.]+)\s*</td>", html)
    rows.extend(re.findall(r"#(\d{4}-\d{2}-\d{2})\|\s*([\d.]+)", html))
    seen: dict[str, float] = {}
    for d, v in rows:
        if d < start or v == ".":
            continue
        if d in seen and seen[d] != float(v):
            raise SourceError(f"FRED table gives two values for {d}")
        seen[d] = float(v)
    return sorted(seen.items())


def fred_table(series_id: str, start: str) -> Fetched:
    try:
        resp = _get(FRED_TABLE.format(series_id), 45)
    except requests.RequestException as exc:
        raise SourceError(f"FRED table failed ({type(exc).__name__})") from None
    return Fetched([list(r) for r in parse_fred_table(resp.text, series_id, start)], "fred_table")


# BLS ----------------------------------------------------------------------------

def parse_bls(payload: dict, series_id: str) -> tuple[Rows, list[str]]:
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise SourceError(f"BLS API: {payload.get('status')} {' '.join(payload.get('message', []))[:200]}")
    for series in payload.get("Results", {}).get("series", []):
        if series.get("seriesID") != series_id:
            continue
        rows, provisional = [], []
        for item in series.get("data", []):
            period = item.get("period", "")
            if not re.fullmatch(r"M(0[1-9]|1[0-2])", period):
                continue  # M13 is an annual average
            month = f"{item['year']}-{period[1:]}"
            try:
                rows.append([month, float(item["value"])])
            except (KeyError, ValueError):
                continue  # BLS marks unavailable values with a dash
            if any(f.get("code") == "P" for f in item.get("footnotes", []) if f):
                provisional.append(month)
        return sorted(rows), sorted(provisional)
    raise SourceError(f"BLS API returned no data for {series_id}")


def bls_windows(first: int, last: int) -> list[tuple[int, int]]:
    """Ten-year request windows from the newest back, so the newest window always holds a full year."""
    out, end = [], last
    while end >= first:
        out.append((max(first, end - 9), end))
        end -= 10
    return out


def bls_api(series_id: str, start: str, today: date | None = None) -> Fetched:
    # Without a key the API serves at most 10 years per request and 25 requests a day,
    # so a longer series is requested in ten-year windows.
    today = today or datetime.now(timezone.utc).date()
    key = os.environ.get("BLS_API_KEY")
    rows: dict[str, float] = {}
    provisional: set[str] = set()
    for first, last in bls_windows(int(start[:4]), today.year):
        body = {"seriesid": [series_id], "startyear": str(first), "endyear": str(last)}
        if key:
            body["registrationkey"] = key
        try:
            resp = requests.post(BLS_API, json=body, timeout=45, headers=HEADERS)
            resp.raise_for_status()
            part, flags = parse_bls(resp.json(), series_id)
        except (requests.RequestException, ValueError) as exc:
            raise SourceError(f"BLS API failed ({type(exc).__name__})") from None
        rows.update((p, v) for p, v in part)
        provisional.update(flags)
    return Fetched([[p, v] for p, v in sorted(rows.items()) if p >= start[:7]], "bls_api",
                   sorted(p for p in provisional if p >= start[:7] and p in rows))


# Eurostat -----------------------------------------------------------------------

def parse_eurostat(payload: dict, start: str) -> tuple[Rows, list[str]]:
    """Read a JSON-stat response filtered to one series: every dimension but time has one value."""
    try:
        dims = payload["dimension"]
        for name, size in zip(payload["id"], payload["size"]):
            if name != "time" and size != 1:
                raise SourceError(f"Eurostat response has {size} values for {name}; the filter is too wide")
        index = dims["time"]["category"]["index"]
        period_at = {pos: period for period, pos in index.items()}
        values = payload.get("value", {})
        status = payload.get("status", {})
    except (KeyError, TypeError) as exc:
        raise SourceError(f"Eurostat response is not JSON-stat ({type(exc).__name__})") from None
    rows, provisional = [], []
    for pos, value in values.items():
        period = period_at.get(int(pos))
        if period is None or not re.fullmatch(r"\d{4}-\d{2}", period) or period < start[:7] or value is None:
            continue
        rows.append([period, float(value)])
        if status.get(pos) in EUROSTAT_PROVISIONAL:
            provisional.append(period)
    return sorted(rows), sorted(provisional)


def eurostat(spec: dict) -> Fetched:
    params = {"format": "JSON", "lang": "EN", "sinceTimePeriod": spec["start"][:7], **spec["eurostat_filters"]}
    try:
        resp = _get(EUROSTAT_API.format(spec["series_id"]), 60, params=params)
        rows, provisional = parse_eurostat(resp.json(), spec["start"])
    except (requests.RequestException, ValueError) as exc:
        raise SourceError(f"Eurostat API failed ({type(exc).__name__})") from None
    return Fetched(rows, "eurostat", provisional)


# World Bank ---------------------------------------------------------------------

_WORKBOOK: dict[str, object] = {}


def world_bank_sheet(name: str = "Monthly Prices"):
    """Download the Pink Sheet workbook once per run and read one of its sheets.

    The file moves to a new address every year, so the link is read from the
    World Bank page instead of being hard-coded.
    """
    if "content" not in _WORKBOOK:
        try:
            page = _get(WB_PAGE, 60)
            match = WB_XLSX.search(page.text)
            if not match:
                raise SourceError("no monthly workbook link on the World Bank commodity page")
            book = _get(match.group(0), 120)
        except requests.RequestException as exc:
            raise SourceError(f"World Bank download failed ({type(exc).__name__})") from None
        _WORKBOOK["content"] = book.content
        _WORKBOOK["url"] = match.group(0)
    if name not in _WORKBOOK:
        import pandas as pd

        _WORKBOOK[name] = pd.read_excel(io.BytesIO(_WORKBOOK["content"]), sheet_name=name, header=None)
    return _WORKBOOK[name]


def parse_world_bank(sheet, column: str, unit: str | None, start: str) -> Fetched:
    header = next((i for i in range(12) if "Crude oil, Brent" in [str(c).strip() for c in sheet.iloc[i]]), None)
    if header is None:
        raise SourceError("World Bank workbook: header row not found")
    names = [str(c).strip() for c in sheet.iloc[header]]
    if column not in names:
        raise SourceError(f"World Bank workbook: no column {column!r}")
    col = names.index(column)
    found_unit = str(sheet.iloc[header + 1, col]).strip()
    if unit and found_unit != unit:
        raise SourceError(f"World Bank workbook: {column} is in {found_unit}, expected {unit}")
    updated = next((str(sheet.iloc[i, 0]) for i in range(header) if "Updated" in str(sheet.iloc[i, 0])), "")
    rows = []
    for value in sheet.iloc[header + 2:, [0, col]].itertuples(index=False):
        m = re.fullmatch(r"(\d{4})M(\d{2})", str(value[0]).strip())
        if not m or f"{m[1]}-{m[2]}" < start[:7]:
            continue
        try:
            number = float(value[1])
        except (TypeError, ValueError):
            continue  # the workbook marks missing months with an ellipsis
        if number == number:  # skip NaN
            rows.append([f"{m[1]}-{m[2]}", number])
    return Fetched(rows, "world_bank", note=updated.strip())


def world_bank(column: str, unit: str | None, start: str) -> Fetched:
    return parse_world_bank(world_bank_sheet(), column, unit, start)


def parse_world_bank_index(sheet, heading: str, start: str) -> Fetched:
    """One column of the Monthly Indices sheet, found by its group heading.

    The headings are spread over several rows (Energy, Agriculture, then Food, and
    so on), with "**" marking indices that exclude some items, so the column is the
    one whose heading, without the asterisks, is the given name in any row above the
    first month. Exactly one column must match.
    """
    first = next((i for i in range(len(sheet)) if re.fullmatch(r"\d{4}M\d{2}", str(sheet.iloc[i, 0]).strip())), None)
    if first is None:
        raise SourceError("World Bank workbook: no monthly rows in the index sheet")
    cols = {j for i in range(first) for j, c in enumerate(sheet.iloc[i])
            if str(c).strip().rstrip("*").strip() == heading}
    if len(cols) != 1:
        raise SourceError(f"World Bank workbook: {len(cols)} index columns headed {heading!r}")
    col = cols.pop()
    updated = next((str(sheet.iloc[i, 0]) for i in range(first) if "Updated" in str(sheet.iloc[i, 0])), "")
    rows = []
    for value in sheet.iloc[first:, [0, col]].itertuples(index=False):
        m = re.fullmatch(r"(\d{4})M(\d{2})", str(value[0]).strip())
        if not m or f"{m[1]}-{m[2]}" < start[:7]:
            continue
        try:
            number = float(value[1])
        except (TypeError, ValueError):
            continue
        if number == number:
            rows.append([f"{m[1]}-{m[2]}", number])
    return Fetched(rows, "world_bank_index", note=updated.strip())


def world_bank_index(heading: str, start: str) -> Fetched:
    return parse_world_bank_index(world_bank_sheet("Monthly Indices"), heading, start)


# Dispatch -----------------------------------------------------------------------

def candidates(key: str, spec: dict, errors: list[str]) -> Iterator[Fetched]:
    """Try routes lazily so a rejected response can fall through to the next source."""
    start = spec["start"]
    for route in spec["routes"]:
        try:
            if route == "world_bank":
                result = world_bank(spec["series_id"], spec.get("workbook_unit"), start)
            elif route == "world_bank_index":
                result = world_bank_index(spec["series_id"], start)
            elif route == "eurostat":
                result = eurostat(spec)
            else:
                result = {"fred_api": fred_api, "fred_csv": fred_csv, "fred_table": fred_table,
                          "bls_api": bls_api}[route](spec["series_id"], start)
            if spec["frequency"] == "monthly" and result.route.startswith("fred"):
                result.rows = [[d[:7], v] for d, v in result.rows]
            if not result.rows:
                raise SourceError(f"{route} returned no observations")
            yield result
        except SourceError as exc:
            errors.append(f"{route}: {exc}")
            log.warning("%s: %s", key, errors[-1])
        except Exception as exc:  # a parser surprise must not stop the other series
            errors.append(f"{route}: unexpected {type(exc).__name__}")
            log.warning("%s: %s", key, errors[-1])


def fetch(key: str, spec: dict) -> tuple[Fetched | None, list[str]]:
    """Fetch the first non-empty response for callers without a stored vintage."""
    errors: list[str] = []
    return next(candidates(key, spec, errors), None), errors
