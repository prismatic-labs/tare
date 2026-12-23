"""Offline tests for retrieval, validation, the observation store and the refresh policy."""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import observations as obs  # noqa: E402
import refresh  # noqa: E402
import sources  # noqa: E402

SPECS = obs.load_specs()["series"]


def read(path):
    return json.loads(path.read_text())


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Point the store and revision log at a temporary folder."""
    monkeypatch.setattr(obs, "STORE_FILE", tmp_path / "observations.json")
    monkeypatch.setattr(obs, "REVISIONS_FILE", tmp_path / "revisions.json")
    monkeypatch.setattr(obs, "load_revisions", lambda *a: [])
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return tmp_path


def at(day):
    return Mock(now=lambda _: datetime.fromisoformat(day).replace(tzinfo=timezone.utc))


# Retrieval routes -------------------------------------------------------------------

def test_fred_falls_back_without_leaking_the_key(monkeypatch, caplog):
    monkeypatch.setenv("FRED_API_KEY", "secret-value")
    table = Mock(text="""<td>DCOILBRENTEU</td>
        <th scope="row">2026-01-31</th><td>66</td>
        <th scope="row">2026-02-02</th><td>70.2</td>
        <div id="extra-rows">#2026-02-03| .  #2026-02-04| 71.50</div>""")
    get = Mock(side_effect=[requests.Timeout("api_key=secret-value"), requests.HTTPError("403"), table])
    monkeypatch.setattr(requests, "get", get)
    errors = []
    fetched = next(sources.candidates("brent", dict(SPECS["brent"], start="2026-02-01"), errors))
    assert fetched.route == "fred_table" and fetched.rows == [["2026-02-02", 70.2], ["2026-02-04", 71.5]]
    assert len(errors) == 2 and "secret-value" not in " ".join(errors) + caplog.text
    with pytest.raises(sources.SourceError):
        sources.parse_fred_table(table.text, "OTHER", "2026-02-01")


def test_bls_keeps_provisional_flags_and_skips_annual_averages():
    payload = {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"seriesID": "X", "data": [
        {"year": "2026", "period": "M13", "value": "1"},
        {"year": "2026", "period": "M11", "value": "340.0", "footnotes": [{"code": "P"}]},
        {"year": "2026", "period": "M10", "value": "-", "footnotes": [{}]},
        {"year": "2026", "period": "M09", "value": "330.5", "footnotes": [{}]},
    ]}]}}
    rows, provisional = sources.parse_bls(payload, "X")
    assert rows == [["2026-09", 330.5], ["2026-11", 340.0]] and provisional == ["2026-11"]
    with pytest.raises(sources.SourceError):
        sources.parse_bls({"status": "REQUEST_NOT_PROCESSED", "message": ["daily threshold"]}, "X")


def test_bls_is_requested_in_ten_year_windows(monkeypatch):
    assert sources.bls_windows(2022, 2026) == [(2022, 2026)]
    assert sources.bls_windows(2022, 2032) == [(2023, 2032), (2022, 2022)]
    bodies = []

    def post(url, json, **_):
        bodies.append(json)
        year = json["endyear"]
        return Mock(raise_for_status=lambda: None, json=lambda: {"status": "REQUEST_SUCCEEDED", "Results": {
            "series": [{"seriesID": "X", "data": [{"year": year, "period": "M01", "value": "1.5", "footnotes": [{}]}]}]}})

    monkeypatch.setattr(requests, "post", post)
    fetched = sources.bls_api("X", "2022-01-01", today=date(2032, 3, 1))
    assert [(b["startyear"], b["endyear"]) for b in bodies] == [("2023", "2032"), ("2022", "2022")]
    assert fetched.rows == [["2022-01", 1.5], ["2032-01", 1.5]]


def test_eurostat_json_stat_is_read_with_flags():
    payload = {"id": ["freq", "geo", "time"], "size": [1, 1, 3],
               "dimension": {"time": {"category": {"index": {"2026-08": 0, "2026-09": 1, "2026-10": 2}}}},
               "value": {"0": 170.1, "1": 173.0, "2": 183.8}, "status": {"2": "p"}}
    rows, provisional = sources.parse_eurostat(payload, "2026-09-01")
    assert rows == [["2026-09", 173.0], ["2026-10", 183.8]] and provisional == ["2026-10"]
    with pytest.raises(sources.SourceError, match="too wide"):
        sources.parse_eurostat(dict(payload, size=[1, 2, 3]), "2026-01-01")
    with pytest.raises(sources.SourceError, match="not JSON-stat"):
        sources.parse_eurostat({"value": {}}, "2026-01-01")


def test_the_world_bank_index_is_found_by_its_heading():
    import pandas as pd
    sheet = pd.DataFrame([
        ["World Bank Commodity Price Data (The Pink Sheet)", None, None, None],
        ["Updated on December 02, 2026", None, None, None],
        [None, "Energy", "Agriculture", None],
        [None, None, "Food", "Fertilizers **"],
        ["2026M01", 90.1, 120.0, 136.1],
        ["2026M02", 91.0, 121.0, 145],
        ["2026M03", 99.0, 122.0, "…"],
        ["2026M04", 98.0, 123.0, 208.7],
    ])
    got = sources.parse_world_bank_index(sheet, "Fertilizers", "2026-02-01")
    assert got.rows == [["2026-02", 145.0], ["2026-04", 208.7]]  # the ellipsis marks a missing month
    assert got.route == "world_bank_index" and got.note == "Updated on December 02, 2026"
    with pytest.raises(sources.SourceError, match="0 index columns"):
        sources.parse_world_bank_index(sheet, "Fertilizer", "2026-01-01")
    twice = sheet.copy()
    twice.iloc[2, 3] = "Fertilizers"
    with pytest.raises(sources.SourceError, match="2 index columns"):
        sources.parse_world_bank_index(pd.concat([twice, twice[[3]].rename(columns={3: 4})], axis=1), "Fertilizers",
                                       "2026-01-01")
    with pytest.raises(sources.SourceError, match="no monthly rows"):
        sources.parse_world_bank_index(sheet.iloc[:4], "Fertilizers", "2026-01-01")


def test_fred_table_refuses_two_values_for_one_day():
    html = '<td>X</td><th scope="row">2026-02-02</th><td>70.2</td><div>#2026-02-02| 71.0</div>'
    with pytest.raises(sources.SourceError, match="two values"):
        sources.parse_fred_table(html, "X", "2026-01-01")


def test_freight_index_uses_fred_base_period():
    spec = SPECS["ocean_freight"]
    assert spec["series_id"] == "PCU483111483111"
    assert spec["unit"] == "index, June 1988 = 100"


# Validation -------------------------------------------------------------------------

@pytest.mark.parametrize("rows,reason", [
    ([["2026-02", 10], ["2026-02", 11]], "repeated"),
    ([["2026-13", 10]], "malformed"),
    ([["2026-02", float("nan")]], "non-numeric"),
    ([["2026-02", 5000]], "outside"),
    ([["2027-01", 10]], "future"),
    ([], "no observations"),
])
def test_malformed_and_implausible_responses_are_rejected(rows, reason):
    _, errors, _ = obs.check("gas", SPECS["gas"], rows, None, date(2026, 12, 21))
    assert errors and reason in " ".join(errors)


def test_a_truncated_response_cannot_replace_the_stored_history():
    saved = [["2026-01", 10.0], ["2026-02", 11.0], ["2026-03", 12.0]]
    _, errors, _ = obs.check("gas", SPECS["gas"], saved[1:], saved, date(2026, 12, 21))
    assert "lost 1 saved" in " ".join(errors)
    _, errors, _ = obs.check("gas", SPECS["gas"], [saved[0], saved[1], ["2026-03", 20.0]], saved, date(2026, 12, 21))
    assert "more than 15%" in " ".join(errors)


def test_a_month_that_has_not_ended_is_rejected():
    _, errors, _ = obs.check("gas", SPECS["gas"], [["2026-11", 10.0], ["2026-12", 11.0]], None, date(2026, 12, 23))
    assert "month 2026-12 has not ended" in " ".join(errors)
    _, errors, _ = obs.check("gas", SPECS["gas"], [["2026-11", 10.0]], None, date(2026, 12, 23))
    assert not errors


def test_the_revision_limit_is_inclusive_despite_floating_point():
    saved = [["2026-10", 0.3]]
    _, errors, _ = obs.check("plastics", dict(SPECS["plastics"], plausible=[0, 1000]), [["2026-10", 0.3 * 1.15]],
                             saved, date(2026, 12, 23))
    assert not errors  # exactly 15% is allowed
    _, errors, _ = obs.check("plastics", dict(SPECS["plastics"], plausible=[0, 1000]), [["2026-10", 0.346]],
                             saved, date(2026, 12, 23))
    assert "more than 15%" in " ".join(errors)


def test_a_fallback_without_flags_keeps_values_provisional():
    """FRED copies of BLS series carry no provisional flags. The latest months inside the
    publisher's revision window stay provisional instead of turning final."""
    now = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
    rows = [[f"2026-{m:02d}", 300.0 + m] for m in range(1, 12)]
    saved = {"observations": rows, "provisional": ["2026-08", "2026-09", "2026-10", "2026-11"]}
    fred = sources.Fetched([[p + "-01", v] for p, v in rows], "fred_csv")
    entry, _ = obs.apply("plastics", SPECS["plastics"], saved, fred, [], now)
    assert entry["provisional"] == ["2026-08", "2026-09", "2026-10", "2026-11"]
    no_window = {k: v for k, v in SPECS["plastics"].items() if k != "provisional_months"}
    entry, _ = obs.apply("plastics", no_window, dict(saved, provisional=["2026-11"]), fred, [], now)
    assert entry["provisional"] == ["2026-11"]  # without a window, the known flags are kept
    bls = sources.Fetched(rows, "bls_api", ["2026-10", "2026-11"])
    entry, _ = obs.apply("plastics", SPECS["plastics"], saved, bls, [], now)
    assert entry["provisional"] == ["2026-10", "2026-11"]  # the publisher's own flags win


def test_health_reports_validity_and_lags():
    store = obs.load_store()
    health = obs.health(store, obs.load_specs(), date(2026, 12, 23), {})
    for key, s in health["series"].items():
        assert {"valid_through", "publication_lag_days", "grace_days"} <= set(s), key
        assert s["valid_through"] == obs.valid_through(SPECS[key], s["latest_period"])


def test_a_new_period_and_a_revision_are_told_apart(isolated):
    now = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
    saved = {"observations": [["2026-09", 10.0], ["2026-10", 11.0]], "retrieved_at": "2026-12-01T06:00:00Z"}
    same = sources.Fetched([["2026-09", 10.0], ["2026-10", 11.0]], "world_bank")
    entry, revisions = obs.apply("gas", SPECS["gas"], saved, same, [], now)
    assert entry["status"] == "unchanged" and not revisions and entry["retrieved_at"].startswith("2026-12-21")
    revised = sources.Fetched([["2026-09", 10.0], ["2026-10", 11.5]], "world_bank")
    entry, revisions = obs.apply("gas", SPECS["gas"], saved, revised, [], now)
    assert entry["status"] == "revised" and [r["period"] for r in revisions] == ["2026-10"]
    assert not entry.get("new_observation_at")
    newer = sources.Fetched([["2026-09", 10.0], ["2026-10", 11.5], ["2026-11", 12.0]], "world_bank")
    entry, revisions = obs.apply("gas", SPECS["gas"], saved, newer, [], now)
    # A new period takes precedence in the status; the revision is still logged.
    assert entry["status"] == "new" and [r["period"] for r in revisions] == ["2026-10"]
    assert entry["new_observation_at"].startswith("2026-12-21") and entry["first_seen"]["2026-11"] == "2026-12-21"


def test_a_failed_retrieval_keeps_the_stored_values(isolated):
    now = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
    saved = {"observations": [["2026-09", 10.0]], "retrieved_at": "2026-12-01T06:00:00Z", "route": "world_bank"}
    entry, revisions = obs.apply("gas", SPECS["gas"], saved, None, ["world_bank: timeout"], now)
    assert entry["status"] == "failed" and entry["observations"] == saved["observations"]
    assert entry["retrieved_at"] == saved["retrieved_at"] and entry["attempted_at"].startswith("2026-12-21")
    assert not revisions


@pytest.mark.parametrize("key,period", [("brent", "2026-12-15"), ("gas", "2026-11"),
                                        ("plastics", "2026-12"), ("ocean_freight", "2024-01")])
def test_browser_date_matches_publish_gate(key, period):
    spec = SPECS[key]
    last_ok = date.fromisoformat(obs.valid_through(spec, period))
    assert not obs.is_overdue(spec, period, last_ok)
    assert obs.is_overdue(spec, period, last_ok + timedelta(days=1))


def test_monthly_publication_lag_is_respected():
    # The World Bank publishes November early in December, so late November is not overdue for October.
    assert obs.expected_latest(SPECS["gas"], date(2026, 11, 30)) == "2026-10"
    assert not obs.is_overdue(SPECS["gas"], "2026-10", date(2026, 12, 14))
    assert obs.is_overdue(SPECS["gas"], "2026-09", date(2026, 12, 14))


# The refresh policy ---------------------------------------------------------------

@pytest.mark.parametrize("fallback_ok", [True, False])
def test_rejected_bls_tries_fred_before_using_cache(isolated, monkeypatch, fallback_ok):
    saved = [["2026-02", 300], ["2026-03", 310]]
    spec = dict(SPECS["plastics"], routes=["bls_api", "fred_api"])
    monkeypatch.setattr(obs, "load_specs", lambda: {"series": {"plastics": spec}})
    monkeypatch.setattr(obs, "load_store", lambda *a: {"schema": 1, "series": {
        "plastics": {"observations": saved, "route": "previous"}}})
    monkeypatch.setattr(sources, "bls_api", lambda *_: sources.Fetched(saved[:1], "bls_api"))
    fred = Mock(return_value=sources.Fetched([["2026-02-01", 300], ["2026-03-01", 311], ["2026-04-01", 320]], "fred_api"))
    if not fallback_ok:
        fred.side_effect = sources.SourceError("offline")
    monkeypatch.setattr(sources, "fred_api", fred)
    monkeypatch.setattr(refresh, "datetime", at("2026-05-18"))
    code = refresh.main([])
    fred.assert_called_once()
    entry = read(obs.STORE_FILE)["series"]["plastics"]
    assert "lost" in " ".join(entry["messages"])
    if fallback_ok:
        assert code == 0 and entry["status"] in ("new", "revised")
        assert entry["route"] == "fred_api" and entry["observations"][-1] == ["2026-04", 320]
        assert [r["period"] for r in read(obs.REVISIONS_FILE)] == ["2026-03"]
    else:
        # The only series was rejected: nothing was learned, so publication stops.
        assert code == 2 and entry["status"] == "rejected"
        assert entry["observations"] == saved and entry["route"] == "previous"
        assert not obs.REVISIONS_FILE.exists()


@pytest.mark.parametrize("mode,code", [("unchanged", 0), ("one_failed", 0), ("one_overdue", 0), ("all_failed", 2)])
def test_one_late_source_does_not_stop_the_others(isolated, monkeypatch, mode, code):
    summary = isolated / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    series = {"brent": {"observations": [["2026-12-15", 80]]},
              "gas": {"observations": [["2026-08" if mode == "one_overdue" else "2026-11", 20]]}}
    monkeypatch.setattr(refresh, "datetime", at("2026-12-21"))
    monkeypatch.setattr(obs, "load_specs", lambda: {"series": {k: SPECS[k] for k in series}})
    monkeypatch.setattr(obs, "load_store", lambda *a: {"schema": 1, "series": json.loads(json.dumps(series))})
    monkeypatch.setattr(refresh, "cross_check", lambda *a: [])

    def candidates(key, spec, failures):
        if mode == "all_failed" or (key == "gas" and mode == "one_failed"):
            failures.append("test: offline")
            return
        yield sources.Fetched(series[key]["observations"], "test")

    monkeypatch.setattr(sources, "candidates", candidates)
    assert refresh.main([]) == code
    text = summary.read_text()
    if mode in ("one_failed", "one_overdue"):
        assert "Published with cached or late data for** gas" in text
    if mode == "all_failed":
        assert "Nothing was retrieved" in text
        assert read(obs.STORE_FILE)["series"]["brent"]["observations"] == series["brent"]["observations"]


def test_the_best_overdue_response_wins(monkeypatch):
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    better = [["2026-06", 300], ["2026-07", 305], ["2026-08", 310]]
    worse = better[:2]
    for order in ([better, worse], [worse, better]):
        monkeypatch.setattr(sources, "candidates", lambda *_, o=order: iter([
            sources.Fetched(o[0], "first"), sources.Fetched(o[1], "second")]))
        entry, _ = refresh.refresh_series("plastics", SPECS["plastics"], None, now)
        assert entry["observations"] == better, order


def test_overdue_response_tries_next_publisher(monkeypatch):
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    old = [["2026-09", 310]]
    current = old + [["2026-10", 320], ["2026-11", 325]]
    monkeypatch.setattr(sources, "candidates", lambda *_: iter([
        sources.Fetched(old, "delayed"), sources.Fetched(current, "current")]))
    entry, _ = refresh.refresh_series("plastics", SPECS["plastics"], None, now)
    assert entry["route"] == "current" and entry["observations"] == current
    assert "overdue" in entry["messages"][-1]


@pytest.mark.parametrize("month,days,other,status", [
    ("2026-01", 15, 70, "unavailable"),
    ("2026-02", 14, 70, "unavailable"),
    ("2026-02", 15, 70, "ok"),
    ("2026-02", 15, 60, "warning"),
])
def test_cross_check_requires_an_actual_comparison(monkeypatch, month, days, other, status):
    specs = obs.load_specs()
    specs["series"] = {"brent": specs["series"]["brent"]}
    rows = [[f"2026-02-{i:02d}", 70] for i in range(1, days + 1)]
    store = {"series": {"brent": {"observations": rows, "status": "unchanged"}}}
    monkeypatch.setattr(sources, "world_bank", lambda *_: sources.Fetched([[month, other]], "world_bank"))
    store["cross_checks"] = refresh.cross_check(store, specs)
    check, = store["cross_checks"]
    assert check["status"] == status
    assert check["months_compared"] == (0 if status == "unavailable" else 1)
    health = obs.health(store, specs, date(2026, 2, 16), {})
    assert health["overall"] == ("ok" if status == "ok" else "warning")
    assert "None%" not in refresh.summary_markdown(store, specs, [])


def test_the_live_store_is_valid():
    store = obs.load_store()
    today = datetime.now(timezone.utc).date()
    for key, spec in SPECS.items():
        rows = store["series"][key]["observations"]
        checked, errors, _ = obs.check(key, spec, rows, None, today)
        assert not errors and checked == rows, key
