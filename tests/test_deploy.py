"""Deployment: merging the data branch, packaging the site, and a rehearsal over version 1 data."""
import json
import os
from datetime import date
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import package_site  # noqa: E402
import simulate_deploy  # noqa: E402
from overlay_data import OverlayError, overlay  # noqa: E402
from overlay_data import main as overlay_main  # noqa: E402
from tare_model import write_json  # noqa: E402


TODAY = date(2026, 12, 23)


def read(path):
    return json.loads(path.read_text())


def store(root, stamp, series):
    write_json(root / "observations.json", {"schema": 1, "refreshed_at": stamp, "series": {
        k: {"observations": rows, "retrieved_at": stamp, "route": root.name} for k, rows in series.items()}})


def entry(rows, stamp, provisional=(), **extra):
    return {"observations": rows, "retrieved_at": stamp, "attempted_at": stamp, "provisional": list(provisional),
            "first_seen": {}, **extra}


def stores(local, remote, main, branch):
    write_json(local / "observations.json", {"schema": 1, "refreshed_at": None, "series": main})
    write_json(remote / "observations.json", {"schema": 1, "refreshed_at": None, "series": branch})


def test_overlay_merges_period_by_period_in_both_directions(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    oil = [["2026-02-02", 70], ["2026-02-03", 71]]
    gas = [["2026-02", 10], ["2026-03", 12]]
    store(local, "2026-04-01T06:00:00Z", {"brent": oil, "gas": gas[:1]})
    store(remote, "2026-04-02T06:00:00Z", {"brent": oil[:1], "gas": gas})
    notes = overlay(remote, local, TODAY)
    entries = read(local / "observations.json")["series"]
    # Nothing either side holds is lost, and the metadata comes from the newer vintage.
    assert entries["brent"]["observations"] == oil and entries["brent"]["route"] == "remote"
    assert entries["gas"]["observations"] == gas and entries["gas"]["route"] == "remote"
    assert any("brent: kept 1 period(s) that only the older vintage holds" in n for n in notes)


def test_case_a_an_older_vintage_with_more_history_cannot_undo_a_revision(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    main = {"gas": entry([["2026-10", 11.0], ["2026-11", 10.5]], "2026-12-20T06:00:00Z", provisional=["2026-11"])}
    branch = {"gas": entry([["2026-09", 9.0], ["2026-10", 11.0], ["2026-11", 10.0]], "2026-12-15T06:00:00Z")}
    stores(local, remote, main, branch)
    overlay(remote, local, TODAY)
    gas = read(local / "observations.json")["series"]["gas"]
    assert gas["observations"] == [["2026-09", 9.0], ["2026-10", 11.0], ["2026-11", 10.5]]
    assert gas["provisional"] == ["2026-11"] and gas["retrieved_at"] == "2026-12-20T06:00:00Z"


def test_case_b_a_newer_vintage_missing_an_old_period_keeps_both(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    main = {"gas": entry([["2026-10", 11.0], ["2026-11", 10.5]], "2026-12-15T06:00:00Z")}
    branch = {"gas": entry([["2026-11", 10.5], ["2026-12", 10.8]], "2027-01-08T06:00:00Z")}
    stores(local, remote, main, branch)
    overlay(remote, local, date(2027, 1, 10))
    gas = read(local / "observations.json")["series"]["gas"]
    assert gas["observations"] == [["2026-10", 11.0], ["2026-11", 10.5], ["2026-12", 10.8]]


def test_case_c_an_unexplained_large_disagreement_stops_the_overlay(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    main = {"gas": entry([["2026-10", 30.0]], "2026-12-15T06:00:00Z")}
    branch = {"gas": entry([["2026-10", 90.0]], "2026-12-20T06:00:00Z")}
    stores(local, remote, main, branch)
    with pytest.raises(OverlayError, match="by more than 15%"):
        overlay(remote, local, TODAY)
    assert overlay_main([str(remote), str(local), "--today", TODAY.isoformat()]) == 1
    # The same change recorded in the revision log is a revision, so it is accepted.
    write_json(remote / "revisions.json", [{"detected": "2026-12-20", "series": "gas", "period": "2026-10",
                                            "old": 30.0, "new": 90.0, "change_pct": 200.0}])
    overlay(remote, local, TODAY)
    assert read(local / "observations.json")["series"]["gas"]["observations"] == [["2026-10", 90.0]]


def test_overlay_ignores_a_side_that_fails_validation(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    saved = [["2026-02", 10], ["2026-03", 12]]
    store(local, "2026-04-05T00:00:00Z", {"gas": saved})
    store(remote, "2026-05-02T00:00:00Z", {"gas": [["2026-02", 10], ["2026-03", 1e6]]})
    notes = overlay(remote, local, TODAY)
    assert read(local / "observations.json")["series"]["gas"]["observations"] == saved
    assert any("the branch's entry not used" in n for n in notes)


def test_overlay_unions_revision_logs_and_copies_other_files(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    a = {"detected": "2026-04-01", "series": "gas", "period": "2026-02", "old": 1, "new": 2, "change_pct": 100}
    b = {"detected": "2026-05-01", "series": "gas", "period": "2026-03", "old": 3, "new": 4, "change_pct": 33}
    write_json(local / "revisions.json", [a])
    write_json(remote / "revisions.json", [b, a])
    write_json(remote / "history" / "2026-03-03.json", {"v1": True})
    overlay(remote, local, TODAY)
    assert read(local / "revisions.json") == [a, b]
    assert read(local / "history" / "2026-03-03.json") == {"v1": True}


def test_first_deployment_has_no_branch_store(tmp_path):
    local, remote = tmp_path / "local", tmp_path / "remote"
    store(local, "2026-12-21T06:00:00Z", {"gas": [["2026-02", 10]]})
    remote.mkdir()
    notes = overlay(remote, local, TODAY)
    assert "first version 2 deployment" in notes[0]
    assert read(local / "observations.json")["series"]["gas"]["observations"] == [["2026-02", 10]]


def test_package_publishes_only_the_allowlist_and_every_link_resolves(tmp_path):
    problems = package_site.package(tmp_path / "site")
    assert problems == []
    published = {p.relative_to(tmp_path / "site").parts[0] for p in (tmp_path / "site").rglob("*")}
    for private in ("scripts", "tests", "validation", "calibration", "config", ".github", "README.md"):
        assert private not in published
    assert {"hormuz.html", "data.html", "model.js", "data"} <= published
    (tmp_path / "site" / "data" / "foods.json").unlink()
    assert any("foods.json" in p for p in package_site.missing_references(tmp_path / "site"))


def test_rehearsal_over_a_version_1_branch(tmp_path):
    """The first deployment: the branch holds only version 1 files and no observation store."""
    branch = tmp_path / "branch"
    write_json(branch / "foods.json", {"last_updated": "2026-12-20", "foods": [], "sources": {}})
    write_json(branch / "red-sea.json", {"last_updated": "2026-12-20", "foods": []})
    write_json(branch / "history" / "index.json", ["2026-12-20"])
    write_json(branch / "history" / "2026-12-20.json", {"date": "2026-12-20"})
    write_json(branch / "history-summary.json", {"dates": ["2026-12-20"], "history": {}})
    write_json(branch / "red-sea-history-summary.json", {"dates": [], "history": {}})
    write_json(branch / "gaps.json", {})
    day = read(ROOT / "data" / "observations.json")["refreshed_at"][:10]
    problems = simulate_deploy.simulate(branch, today=day, keep=tmp_path / "work")
    assert problems == []
    site = tmp_path / "work" / "_site" / "data"
    assert read(site / "archive-v1" / "foods.json")["sources"] == {}
    assert "model_version" in read(site / "foods.json")


def test_rehearsal_refuses_a_folder_that_is_not_empty(tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "keep-me.txt").write_text("mine")
    problems = simulate_deploy.simulate(tmp_path, keep=tmp_path / "work")
    assert problems and "not empty" in problems[0]
    assert (tmp_path / "work" / "keep-me.txt").read_text() == "mine"


@pytest.mark.skipif(not os.environ.get("TARE_DATA_BRANCH"), reason="set TARE_DATA_BRANCH to a checkout of the data branch's data/")
def test_rehearsal_over_the_real_data_branch(tmp_path):
    assert simulate_deploy.simulate(Path(os.environ["TARE_DATA_BRANCH"]), keep=tmp_path / "work") == []
