#!/usr/bin/env python3
"""
simulate_deploy.py: rehearse a code deployment against a real copy of the data branch.

It copies the site and its scripts to a scratch folder, then runs what
pages.yml runs (overlay, build, package) without touching the network or
this working tree, and checks the result:

  - the build and the package succeed;
  - every version 1 archive file on the branch is published unchanged;
  - no series ends up with fewer periods, or an earlier latest period, than
    either main or the branch had;
  - when the branch still holds version 1 page data, it is kept in
    data/archive-v1/ and the pages are rebuilt in the version 2 format.

Run:
  git worktree add /tmp/tare-data origin/data      (or any checkout of the branch)
  python3 scripts/simulate_deploy.py /tmp/tare-data/data [--today YYYY-MM-DD]
Exit codes: 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V1_PATHS = ("history", "red-sea-history", "history-summary.json", "red-sea-history-summary.json", "gaps.json")
COPY = ["config", "data", "scripts"]


def files_under(base: Path, rel: str) -> list[str]:
    path = base / rel
    if path.is_file():
        return [rel]
    return sorted(str(p.relative_to(base)) for p in path.rglob("*") if p.is_file()) if path.is_dir() else []


def coverage(store_path: Path) -> dict[str, tuple[int, str]]:
    if not store_path.exists():
        return {}
    store = json.loads(store_path.read_text(encoding="utf-8"))
    return {k: (len(e.get("observations", [])), max((p for p, _ in e.get("observations", [])), default=""))
            for k, e in store["series"].items()}


def simulate(branch: Path, today: str | None = None, keep: Path | None = None) -> list[str]:
    problems: list[str] = []
    if keep and Path(keep).exists() and any(Path(keep).iterdir()):
        return [f"{keep} is not empty: give --keep a new or empty folder"]
    work = Path(keep) if keep else Path(tempfile.mkdtemp(prefix="tare-deploy-"))
    work.mkdir(parents=True, exist_ok=True)
    for name in COPY:
        shutil.copytree(ROOT / name, work / name, ignore=shutil.ignore_patterns("__pycache__", "*.tmp"))
    for path in ROOT.iterdir():
        if path.is_file() and path.suffix in (".html", ".js", ".css", ".png", ".txt", ".xml"):
            shutil.copy2(path, work / path.name)
    shutil.copytree(branch, work / ".data-branch" / "data")

    before_main = coverage(work / "data" / "observations.json")
    before_branch = coverage(branch / "observations.json")
    branch_pages_v1 = {name: "model_version" not in json.loads((branch / name).read_text(encoding="utf-8"))
                       for name in ("foods.json", "red-sea.json") if (branch / name).exists()}

    def run(*args: str) -> subprocess.CompletedProcess:
        result = subprocess.run([sys.executable, *args], cwd=work, capture_output=True, text=True)
        if result.returncode != 0:
            problems.append(f"{' '.join(args)} exited {result.returncode}: {(result.stdout + result.stderr)[-600:]}")
        return result

    run("scripts/overlay_data.py", *(["--today", today] if today else []))
    run("scripts/build.py", *(["--today", today] if today else []))
    run("scripts/package_site.py", "_site")
    site = work / "_site" / "data"

    for rel in V1_PATHS:
        for f in files_under(branch, rel):
            if not (site / f).exists():
                problems.append(f"version 1 archive file {f} is missing from the package")
            elif not filecmp.cmp(branch / f, site / f, shallow=False):
                problems.append(f"version 1 archive file {f} was changed")

    after = coverage(site / "observations.json")
    for key in set(before_main) | set(before_branch):
        need_n = max(before_main.get(key, (0, ""))[0], before_branch.get(key, (0, ""))[0])
        need_last = max(before_main.get(key, (0, ""))[1], before_branch.get(key, (0, ""))[1])
        got_n, got_last = after.get(key, (0, ""))
        if got_last < need_last or got_n < need_n:
            problems.append(f"{key}: published {got_n} periods to {got_last}, but a source had {need_n} to {need_last}")

    for name, was_v1 in branch_pages_v1.items():
        page = json.loads((site / name).read_text(encoding="utf-8")) if (site / name).exists() else {}
        if "model_version" not in page:
            problems.append(f"{name} was not rebuilt in the version 2 format")
        if was_v1:
            archived = site / "archive-v1" / name
            if not archived.exists() or not filecmp.cmp(branch / name, archived, shallow=False):
                problems.append(f"the version 1 {name} was not kept unchanged in data/archive-v1/")

    if not keep and not problems:
        shutil.rmtree(work)
    elif problems:
        problems.append(f"working copy kept at {work}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rehearse a code deployment against a copy of the data branch.")
    parser.add_argument("branch_data", type=Path, help="the data/ folder of a data-branch checkout")
    parser.add_argument("--today", help="build as of this date (YYYY-MM-DD)")
    parser.add_argument("--keep", type=Path, help="run in this new or empty folder and keep it")
    args = parser.parse_args(argv)
    problems = simulate(args.branch_data, args.today, args.keep)
    for p in problems:
        print(f"::error::{p}")
    print("Deployment rehearsal: " + ("failed" if problems else "every check passed"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
