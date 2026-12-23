# tare

How much of the cost of everyday food is spent on oil products, gas, electricity, fertilizer and plastics, and how far the prices of those inputs have moved since a shipping disruption began.

**[Open the site](https://prismatic-labs.github.io/tare/)**

Tare covers 59 foods and two disruptions: the [Strait of Hormuz](https://prismatic-labs.github.io/tare/hormuz.html) since February 2026 and the [Red Sea](https://prismatic-labs.github.io/tare/red-sea.html) since November 2023. For each food it shows two figures, kept apart on every page:

- **Cost share:** the part of the food's producer price spent on the disrupted inputs. On the Hormuz page it is measured from the US input-output tables (oil products, gas, electricity, fertilizer and plastics resin), counting those inputs wherever they come from. On the Red Sea page it is an assumption, labelled as one, because no source measures it.
- **Input price change:** how far those inputs' prices have moved since the month before the disruption, from published price series, weighted by cost share.

Tare does not forecast food prices, and it does not estimate how much of any price change a disruption caused. Tested against EU and US food producer prices, neither the measured nor the version 1 shares gave convincing evidence that they rank which foods rose most.

## Documentation

| Document | What it covers |
|---|---|
| [Method page](https://prismatic-labs.github.io/tare/methodology.html) | The method for general readers |
| [METHODOLOGY.md](METHODOLOGY.md) | Every formula, flag and published file |
| [DATA_SOURCES.md](DATA_SOURCES.md) | The price series, routes, validation, lags and proxies |
| [CALIBRATION.md](CALIBRATION.md) | How the cost shares were measured and checked |
| [MODEL_EVALUATION.md](MODEL_EVALUATION.md) | Tests of the model: correctness, sensitivity, validation, limits |
| [validation/README.md](validation/README.md) | The producer price validation in full |
| [CHANGELOG.md](CHANGELOG.md), [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) | Changes and how to release |

## Data sources

| Input | Series | Source |
|-------|--------|--------|
| Oil products | Brent crude oil, daily | [US EIA, via FRED](https://fred.stlouisfed.org/series/DCOILBRENTEU) |
| Gas | Natural gas, Europe (TTF), monthly | [World Bank Pink Sheet](https://www.worldbank.org/en/research/commodity-markets) |
| Electricity | EU producer price index, electricity, gas and steam supply (D35), monthly | [Eurostat](https://ec.europa.eu/eurostat/databrowser/view/sts_inppd_m/default/table) |
| Fertilizer | Fertilizer price index (nitrogen, phosphate and potash), monthly; Middle East urea as a comparison readers can switch to | [World Bank Pink Sheet](https://www.worldbank.org/en/research/commodity-markets) |
| Plastics resin | US producer price index, plastics material and resins, monthly | [US BLS](https://fred.stlouisfed.org/series/PCU325211325211) |
| Ocean freight | US producer price index, deep sea freight, monthly | [US BLS](https://fred.stlouisfed.org/series/PCU483111483111) |
| Cost shares | 2017 benchmark input-output accounts, detail level | [US BEA](https://www.bea.gov/industry/input-output-accounts-data) |

## How the code is organised

| Path | What it does |
|------|--------------|
| `config/series.json` | The price series: publisher, identifier, unit, routes, lags and validation limits |
| `config/hormuz.json`, `config/red-sea.json` | Foods, measured and assumed shares, countries, baselines and scenarios |
| `scripts/sources.py`, `scripts/refresh.py` | Retrieve every series and validate it into `data/observations.json` |
| `scripts/observations.py` | The observation store: checks, revisions, lags and the health report |
| `scripts/build.py`, `scripts/report.py`, `scripts/tare_model.py` | Build page data, monthly history, reports and downloads from the store |
| `scripts/overlay_data.py` | Merge the `data` branch into a checkout without replacing newer data with older |
| `scripts/package_site.py` | Copy the published files into `_site` and check every local link |
| `scripts/simulate_deploy.py` | Rehearse a deploy over a copy of the `data` branch |
| `scripts/evaluate.py` | Model diagnostics, written to `validation/evaluation.json` |
| `calibration/` | Source registry, cost evidence and the input-output calculation |
| `validation/` | Validation against EU and US food producer prices |
| `model.js` | The calculation in the browser, shared by the pages, the quiz, the widget and the tests |
| `tare.js`, `tare.css` | Rendering and styles for both crisis pages |

The site is static. A GitHub Actions job retrieves the data every day at 06:00 UTC, commits it to the `data` branch and deploys to GitHub Pages. A push to `main` deploys too, merging in the data already on the `data` branch, so a code change never fetches prices and never replaces newer data with older. Either job deploys only if its commit is still the latest `main`.

## Run it locally

Python 3.12 or later and Node 22 or later.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install --no-deps -r scripts/requirements.txt
python3 scripts/refresh.py        # retrieve and validate every series (optional: uses the network)
python3 scripts/build.py          # build every published file from data/observations.json (add --today YYYY-MM-DD to replay a build)
python3 scripts/package_site.py _site
python3 -m http.server 8000 --directory _site
```

Then open http://localhost:8000/hormuz.html. `FRED_API_KEY` is optional; without it, FRED series come from FRED's public downloads. `refresh.py` exits with code 2 only when no series could be retrieved. Any other source problem is a warning, and the stored value is used and labelled.

## Tests and diagnostics

```bash
pip install pytest
python3 -m pytest tests
node --test tests/model.test.js
python3 calibration/apply_io_shares.py --check
python3 scripts/evaluate.py
python3 validation/evaluate_grouped.py
```

The validation itself (`python3 validation/validate.py`) also needs scipy; it reads the outcome series saved in `validation/data/`, which `validation/fetch_validation_data.py` downloads again. Rebuilding the cost shares (`python3 -I calibration/io/bea_io_shares.py`) downloads the BEA tables.

## Embed a food

```html
<div data-tare-food="chicken"></div>
<script src="https://prismatic-labs.github.io/tare/widget.js" async></script>
```

The widget shows the food's measured cost share, the industry match and the input price change since February 2026. `data-tare-country` is accepted for older embeds and ignored.

## The name

In weighing, the tare is the weight of the container, which you subtract to find the weight of what is inside. Tare is also a plant in the genus *Vicia*, like [vetch](https://github.com/prismatic-labs/vetch), another Prismatic Labs project.

Built by [Prismatic Labs](https://prismaticlabs.ai): Marco Zaccaria Di Fraia, research director; Claude Code as research lead. Apache 2.0.
