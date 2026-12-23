#!/usr/bin/env python3
"""
package_site.py: copy the files readers need into _site/, and nothing else.

Version 1 published the whole repository. Version 2 publishes an allowlist,
so scripts, tests, validation working files and calibration caches never
reach GitHub Pages. The package is then checked: every local link, script,
stylesheet and data file named in a page must exist inside it.

Run:  python3 scripts/package_site.py [output_dir]
Exit codes: 0 when the package is complete, 1 when a page names a missing file.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from tare_model import REPO_ROOT

TOP_LEVEL = ["*.html", "model.js", "tare.js", "widget.js", "tare.css", "*.png", "robots.txt", "sitemap.xml"]
FOLDERS = ["data"]
SKIP = shutil.ignore_patterns("*.tmp", ".DS_Store", "__pycache__")
# href="x", src="x", fetch('x'), and 'data/....json' literals in scripts.
REFERENCE = re.compile(r"""(?:href|src)=["']([^"'#?]+)|fetch\(\s*["'`]([^"'`$?]+)|["'`](data/[\w./-]+\.(?:json|csv))["'`]""")


def package(out: Path) -> list[str]:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for pattern in TOP_LEVEL:
        for path in REPO_ROOT.glob(pattern):
            shutil.copy2(path, out / path.name)
    for folder in FOLDERS:
        shutil.copytree(REPO_ROOT / folder, out / folder, ignore=SKIP)
    return missing_references(out)


def missing_references(site: Path) -> list[str]:
    problems = []
    for page in sorted([*site.glob("*.html"), *site.glob("*.js")]):
        for match in REFERENCE.finditer(page.read_text(encoding="utf-8")):
            ref = next(g for g in match.groups() if g)
            if re.match(r"^(?:[a-z]+:|//)", ref) or "${" in ref or not ref.strip():
                continue
            if not (site / ref.lstrip("./")).exists():
                problems.append(f"{page.name} names {ref}, which is not in the package")
    return sorted(set(problems))


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO_ROOT / "_site"
    problems = package(target)
    for p in problems:
        print(f"::error::{p}")
    files = sum(1 for p in target.rglob("*") if p.is_file())
    print(f"Packaged {files} files into {target}")
    sys.exit(1 if problems else 0)
