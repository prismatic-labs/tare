# Changelog

## 2.1.0 (unreleased)

### Model

- Fertilizer is priced with the World Bank fertilizer price index, which combines nitrogen, phosphate, potash and phosphate rock prices, in place of Middle East urea. Urea rose much further than other fertilizers in spring 2026 (+82% against +44% for the index in April), so with urea fertilizer was the largest single contribution for 18 foods from March to May; with the index, oil is the largest for every food in March and April.
- Urea stays on the Hormuz page as a comparison. A menu switches every figure between the two, the chart draws both fertilizer prices (the one not in use dashed), each food's panel gives its figure with the other price, the reports add one sentence with the urea range, and the downloads add urea columns.
- The reference month depends only on the inputs of the default model, so a late comparison price cannot hold the page back.
- October 2026, against February 2026: the median weighted input change is +42.2% (with urea +39.8%) and the median full pass-through 2.9% (2.8%). Chicken: +51.2% (+49.9%).
- The scenarios set the fertilizer index to its April 2026 level (208.7, escalated) and its April 2022 record (293.7, full closure), the same months as their urea prices.

### Validation

- The measured shares are validated with the fertilizer index; the version 1 schemes keep urea, the price version 1 used, and a new robustness row gives the measured shares with urea. On 2026 US producer prices the measured-weight model's median cumulative error falls from 3.39 to 2.33 (random walk 3.75, Brent alone 2.22). No rank correlation becomes significant.

## 2.0.0 (23 December 2026)

### Model

- The Hormuz exposure share is now measured: the share of each food's US producer price spent, directly and through its supply chain, on oil products, gas, electricity, fertilizer and plastics resin, from the BEA 2017 input-output tables. The measured shares run from 4.7% to 16.9%. For the 49 foods with a good or partial industry match, the version 1 hand-set shares (12% to 65%) were 1.1 to 13.9 times the measured ones; they are kept in the config and downloads for comparison only.
- Electricity is its own input, priced with Eurostat's EU producer price index for electricity, gas and steam supply. Plastics are measured at the resin stage, the stage the price series covers. Gas is now only gas bought through networks.
- Every match between a food and a BEA industry is graded good, partial or poor by written rules (10, 39 and 10 foods).
- Input price changes are weighted by measured cost share instead of summed driver ranks, and the contributions add up to the total.
- The country multiplier is removed from the Hormuz page, because the inputs are priced on world markets and the shares are measured for the US only. The Red Sea page keeps its shares and multipliers, labelled as assumptions.
- New full pass-through arithmetic (share times input change), labelled as arithmetic and never as a price estimate.
- Swaps require a different BEA industry at the same stage of production and no poor match on the Hormuz page; equal shares are ordered by the better match.
- The calculation reads only the config and stored observations. Version 1 fed each published score back into the next refresh.
- One rounding rule for every printed figure, shared by Python and the browser, so cards, quiz, widget, downloads and reports agree.
- A food's figure needs every input complete for the month; there is no partial average.

### Data

- New observation store (`data/observations.json`) with per-series observation and retrieval dates, provisional flags, first-seen dates, route and status, and a revision log (`data/revisions.json`).
- Responses are rejected when malformed, implausible, truncated, for a month that has not ended, or revised by more than 15%; the stored values are kept.
- One failing source no longer stops the others: the site publishes with that input labelled as cached or late, and the Actions run shows a warning and a summary. Only a refresh with no usable series stops publication.
- Plastics and freight come from the BLS API first, which keeps the provisional flags, in ten-year windows; electricity comes from the Eurostat API with its provisional and estimated flags. When a route reports no flags, the latest months are marked provisional by rule.
- A daily month counts as observed only once it is settled: a later day has been published, or the publisher's usual delay has passed.
- Monthly history for both crises from 12 months before each baseline, with observed, provisional, partial and missing months marked and nothing carried forward.
- Machine-readable health report (`data/health.json`), with publication lags and `valid_through` dates, and a Brent cross-check against the World Bank.
- Builds are reproducible: with `--today`, the same store gives byte-identical files, and CI checks this.
- Version 1 snapshots are kept unchanged and separate from version 2 figures.

### Site

- Deterministic monthly report for each crisis, written from fixed templates. Tied foods are named together, and no comparison is made with a month that is incomplete.
- Food panels show the BEA industry, match quality, contributions, monthly history and full pass-through arithmetic.
- New data page with sources, dates, health, cross-checks, revisions, downloads with SHA-256 checksums and the version 1 archive.
- CSV downloads: foods, countries, monthly inputs, monthly food changes, observations and revisions.
- Rewritten copy on every page: exposure, observed prices, modelled changes, scenarios and retail inflation are kept apart, and nothing implies a forecast or a cause.

### Deployment

- Code deploys and daily refreshes merge the `data` branch period by period, keeping the later retrieval, so that neither can replace newer observations with older ones. An unexplained conflict stops the deploy.
- Both workflows run the tests before deploying, and each deploys only if its commit is still the latest `main`.
- The site is packaged from an allowlist, with a local link check, so internal files are not published.
- A deploy rehearsal (`scripts/simulate_deploy.py`) runs the real workflow steps over a copy of the `data` branch, including the first deploy over version 1 files.

### Documentation

- New: METHODOLOGY.md, DATA_SOURCES.md, CALIBRATION.md, RELEASE_CHECKLIST.md, this changelog. MODEL_EVALUATION.md rewritten.
- Calibration registry (`calibration/sources.json`) and evidence file (`calibration/evidence.csv`).
- Validation against EU and US food producer prices (`validation/`).

## 1.x

Daily snapshots from version 1 are archived in `data/history/` and `data/red-sea-history/`.
