# Release checklist

For any release that changes the model, the pipeline or the workflows. Each step names the command or the place to look.

## Before merging

- [ ] Tests pass: `python3 -m pytest tests` and `node --test tests/model.test.js`.
- [ ] The deploy rehearsal passes over the real `data` branch:
  ```
  git fetch origin data
  mkdir -p /tmp/tare-data && git archive origin/data data | tar -x -C /tmp/tare-data
  TARE_DATA_BRANCH=/tmp/tare-data/data python3 -m pytest tests/test_deploy.py
  python3 scripts/simulate_deploy.py /tmp/tare-data/data
  ```
- [ ] The parameters match the calibration: `python3 calibration/apply_io_shares.py --check`.
- [ ] The committed build is reproducible: `python3 scripts/build.py --today <refreshed_at date from data/observations.json>`, then `python3 scripts/evaluate.py`, then `git diff --exit-code -- data/foods.json data/red-sea.json data/health.json data/monthly data/reports data/downloads validation/evaluation.json`. The grouped validation is unchanged: `python3 validation/evaluate_grouped.py`, then `git diff --exit-code -- validation/data/grouped_scores.csv`.
- [ ] `python3 scripts/package_site.py _site` reports no missing references, and `_site` holds only the allowlisted files.
- [ ] No secrets or internal files: `git grep -nE "api_key=|FRED_API_KEY=|ghp_|github_pat_|BEGIN .*PRIVATE KEY"` finds nothing but the workflow's `secrets.FRED_API_KEY` reference.
- [ ] If a series, a share or the validation changed, `python3 validation/validate.py` was rerun and `validation/results.json` committed.
- [ ] Every figure quoted in MODEL_EVALUATION.md, METHODOLOGY.md, CALIBRATION.md, validation/README.md and methodology.html matches `validation/evaluation.json`, `validation/results.json` or `calibration/io/`.
- [ ] The social preview images (`og-image-*.png`) show the current shares.
- [ ] Copy review on every changed page: no forecast or causal wording, sensitivity ranges never called confidence intervals, British English, no em-dashes.
- [ ] `MODEL_VERSION` in `scripts/tare_model.py` and CHANGELOG.md are updated.
- [ ] Pages checked in a real browser on a phone and a desktop width: both crisis pages, a food panel, a shared link with a food in the hash, the quiz, the data page, the method page and the widget.

## Merging and deploying

These steps are outward-facing and need the maintainer's go-ahead.

- [ ] Merge to `main` (the `protect-main` ruleset requires a linear history and blocks force-pushes).
- [ ] The `Deploy to GitHub Pages` workflow runs on the push. Check its step summary, that the tests and the overlay passed, that the "still the latest main" step said to deploy, and that it finished green.
- [ ] Open the live site: the build date on the data page, the reference month on each crisis page, and the version 1 archive links.
- [ ] Fetch `data/health.json` from the live site and check every series is `ok` or explained.

## After the next scheduled refresh (06:00 UTC)

- [ ] The `Update food crisis data` run is green, or shows warnings that name the late or cached series.
- [ ] The `data` branch has a new commit, or the run says there was nothing new.
- [ ] No series on the live site has fewer months, or an earlier latest month, than before the release.
- [ ] When Eurostat publishes November 2026, the Hormuz reference month moves to November and the monthly report for November appears.
- [ ] `data/archive-v1/` and the version 1 history files are unchanged.

## If something goes wrong

- A bad code deploy: revert the commit on `main`; the next deploy rebuilds from the same `data` branch, and the overlay keeps the newer observations.
- A bad refresh: the `data` branch keeps history; fix the cause, then run `Update food crisis data` by hand. Never force-push `data` or `main`.
