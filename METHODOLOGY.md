# Tare methodology (technical)

Model 2.1.0. This is the technical description of every figure Tare publishes. The [method page](https://prismatic-labs.github.io/tare/methodology.html) explains the same ideas for general readers, [DATA_SOURCES.md](DATA_SOURCES.md) covers the price series, [CALIBRATION.md](CALIBRATION.md) the cost shares, and [MODEL_EVALUATION.md](MODEL_EVALUATION.md) the tests of both.

## What Tare measures, and what it does not

Tare publishes four kinds of figure, and labels each one:

| Kind | Example | Source |
|---|---|---|
| Observed input prices | Brent averaged $123.93 a barrel in October 2026 | Publishers, via `data/observations.json` |
| Measured cost shares | 6.0% of the US producer price of chicken is spent on the five Hormuz inputs | BEA 2017 input-output tables |
| Modelled index | Chicken's inputs, weighted by cost share, cost 51.2% more in October 2026 than in February 2026 | Arithmetic on the two above |
| Scenarios | The same index with oil at $145 | Assumed prices |

It does not publish food prices, forecasts of food prices, or estimates of how much of any price change a disruption caused. Food producer and consumer prices are used only to test the model (`validation/`), never as an input.

## Notation

For food *i*, input category *k* ∈ {fuel, gas, electricity, fertilizer, petrochemical} (oil products, gas, electricity, fertilizer, plastics resin) and month *t*:

- `s_ik`: measured cost share, in percent of the producer price, stored to four decimals (`cost_share.by_category_pct` in `config/hormuz.json`); `S_i = Σ_k s_ik` (`cost_share.total_pct`), the exact sum of the stored parts.
- `p_k(t)`: the monthly value of the series for *k* (`brent`, `gas`, `electricity`, `fertilizer_index`, `plastics`; `urea` in place of `fertilizer_index` for the comparison described below).
- `Δ_k(t) = 100 × (p_k(t) / p_k(b) − 1)`: the change since the baseline month *b*, kept to four decimals.

## Hormuz page

**Weighted input change.**

```
C_i(t) = Σ_k s_ik Δ_k(t) / S_i
```

The contribution of category *k* is `s_ik Δ_k(t) / S_i`, in percentage points, and the contributions add up to `C_i(t)` exactly (in the CSV downloads, to within the four-decimal rounding of each column). If any `Δ_k(t)` is missing or its month is incomplete, `C_i(t)` is missing: Tare never averages over the inputs that happen to be present.

**Full pass-through arithmetic.**

```
P_i(t) = S_i × C_i(t) / 100 = Σ_k s_ik Δ_k(t) / 100
```

This is the first-order change in the producer price if every input cost change were passed on in full and nothing else changed (the Leontief cost-push model with fixed technology). It is shown as arithmetic about those assumptions, never as an estimate of price changes.

**Fertilizer price.** Fertilizer is priced with the World Bank fertilizer price index, which combines world export prices of nitrogen (41.3%), phosphate (21.7%), potash (20.1%) and phosphate rock (16.9%) fertilizers, weighted by developing countries' export values in 2002 to 2004 (the "Index Weights" sheet of the World Bank workbook). Version 2.0 used Middle East urea, the nitrogen fertilizer shipped through the strait, and the page keeps it as a comparison that readers can switch to: `changes_urea` in `data/foods.json` repeats every figure with urea as the fertilizer price, and the monthly CSV has the same total, full pass-through and fertilizer contribution in columns ending `_urea`. Only the fertilizer category differs between the two. Urea rose much further than the index in spring 2026 (+82% against +44% in April) and is lower than in February since June, so with urea fertilizer was the largest single contribution for 18 foods from March to May (and, as a fall, for 16 in July); with the index oil is the largest for every food in March and April and for 50 of 59 in May. The reference month depends only on the default inputs, so a late urea price never holds the page back: the comparison is then left empty.

**No country scaling.** The measured shares describe the US. Tare has no measured equivalent for other countries, so the Hormuz page shows one figure per food and no country selector. The country table in `config/hormuz.json` is kept for the record and the downloads.

**Worked example (chicken, October 2026).** Shares: oil products 2.3714, gas 0.4483, electricity 2.0728, fertilizer 0.5903, plastics resin 0.5055; `S` = 5.9883. Changes since February 2026: Brent +74.8%, gas +153.6%, electricity +26.4%, fertilizer index +2.2%, plastics resin +8.5%. Contributions: 29.63 + 11.50 + 9.14 + 0.22 + 0.72 = 51.21 points. Full pass-through: 5.9883 × 51.21 / 100 = 3.1%. With urea (−11.0%) the fertilizer contribution is −1.09 points, the total 49.90 and full pass-through 3.0%.

**Rounding.** Every figure is printed with one rule, in Python and in the browser: the value is first cleaned to nine decimals, then rounded half away from zero (`fixed` in `model.js` and `scripts/tare_model.py`). The cards, quiz, widget, downloads and reports therefore print the same number for the same quantity.

## Red Sea page

The Red Sea shares are assumptions: no source measures the share of a food's cost that depends on the Suez route. Each food has an assumed share `a_i` for Italy, and each country an assumed multiplier `m_c`. The share shown for country *c* is

```
e_ic = 100 × a_i m_c / (a_i m_c + 100 − a_i)
```

which scales the odds of exposure and stays between 0 and 100. The range shown is `e_ic` recomputed with `a_i` 15% lower and 15% higher, rounded outwards to steps of 1, 5 or 10 points for countries with high, medium or low data confidence. It is a sensitivity check, not a confidence interval. The input change is the change in one series, the US deep sea freight producer price index, since November 2023. Because one multiplier applies to every food in a country, the order of foods is the same in every country.

## Months

**Baseline.** February 2026 for Hormuz (the last month before 28 February) and November 2023 for the Red Sea (the month of the first attack, so it already contains some of the shock). History starts 12 months before each baseline.

**Monthly values.** Daily series: the mean of the trading days published. The month is `observed` when it has ended, has at least `min_days_per_month` days, and is settled: the publisher has released a day after it, or the series' usual publication lag plus a grace period has passed since the month ended, so a late release cannot leave the last days out of an observed average. Otherwise it is `partial`. Monthly series: the publisher's value, `observed` or `provisional` (as flagged by the publisher, or for the latest `provisional_months` when the route does not report flags; BLS marks the latest four months). No observation: `missing`. Nothing is interpolated or carried forward.

**Reference month.** The latest month in which every input of the default model is complete (observed or provisional). On the Hormuz page that excludes urea, which is a comparison. The headline figures, the food cards and the monthly report describe the reference month. Later months appear in the history, marked as partial or missing. Because Eurostat publishes electricity about six weeks after the month ends, the Hormuz reference month is usually two months back: on 23 December 2026 it was October.

## Scenarios

A scenario replaces the reference month's oil, gas and fertilizer prices (the index and urea) with assumed values (`scenarios` in `config/hormuz.json`). Where an assumed price is below the reference month's, the reference price is kept, so a scenario is never milder than the present. Electricity and plastics resin stay at their reference-month prices, so the scenarios understate how far electricity would move if gas rose that far. Shares do not change between scenarios. Escalated: oil $145, gas $49, fertilizer index 208.7, urea $857 (both fertilizer prices are their April 2026 levels). Full closure: oil $190, gas $70, fertilizer index 293.7, urea $925 (both their records, from April 2022). The basis of each value is written in the config and on the page.

## Basket

The basket figure is the spend-weighted mean of the foods' shares, `Σ w_i S_i / Σ w_i`, with the weights the reader enters (equal by default). For a single food it equals that food's card. On the Red Sea page it averages the country-scaled shares and their bounds.

## Swaps

A swap is suggested only when the other food:

- does the same job on the plate (a role and kind in `ROLES` in `model.js`);
- keeps every diet label of the original (vegetarian, vegan);
- has a share at least a fifth lower, both before and after rounding, and at least 2 points lower as displayed;
- on the Hormuz page, is measured with a different BEA industry at the same stage of production (farm or food manufacturer), and neither food has a poor match.

At most three are shown, same kind first; equal shares are ordered by the better match, then by the order of the role. On 23 December 2026 two foods had a suggestion: rice (pasta) and butter (cooking oil). A lower share is not a cheaper or healthier choice, and the page says so. Foods with no fair substitute in Tare's list (baby formula, for example) get no suggestion.

## Monthly reports

`scripts/report.py` writes one report per crisis and month to `data/reports/<crisis>/<YYYY-MM>.json`, from fixed templates and the monthly files alone. A report states the input changes since the baseline, the change on the previous month (only when that month is complete too), the range of weighted input changes across foods and the foods at each end (tied foods are named together, "canned sardines and 4 other foods"), the same range and median with urea as the fertilizer price, how many foods rose or fell since the previous month, which input made the largest contribution, the full pass-through arithmetic with its caveat, and which inputs were provisional, partial or missing. Its closing sentence is fixed: "These are prices of inputs and a modelled index built from them. They are not food prices, and they do not show how much of any change was caused by the disruption." Tests check that reports are deterministic, reconcile with the monthly files and contain no causal wording.

## Published files

| File | Contents |
|---|---|
| `data/foods.json`, `data/red-sea.json` | What each page loads: foods, shares, changes, scenarios, countries, sources and dates |
| `data/monthly/hormuz.json`, `data/monthly/red-sea.json` | Monthly values, status flags, changes and per-food weighted changes and contributions |
| `data/reports/` | Monthly reports and their index |
| `data/downloads/*.csv`, `manifest.json` | CSV downloads with row counts, columns and SHA-256 |
| `data/observations.json`, `data/revisions.json` | The observation store and revision log |
| `data/health.json` | Per-series status, lag, `valid_through` and cross-checks |
| `data/history/`, `data/red-sea-history/`, `*-history-summary.json`, `data/archive-v1/` | Version 1 snapshots, kept unchanged and never written by version 2 |

The version 1 archive used different shares and a different calculation, and for a time stale cached prices. It is kept for the record and never mixed with version 2 figures.

## Reproducibility

The build reads only `config/` and `data/observations.json` (and `data/revisions.json`, for the reports). The same store and the same `--today` date give byte-identical page data, health report, monthly files, reports, CSVs and manifest; `built_at` is then the `--today` date. CI rebuilds them and fails if anything differs. Every number in `MODEL_EVALUATION.md` comes from `validation/evaluation.json` or `validation/results.json`, which `scripts/evaluate.py` and `validation/validate.py` regenerate. `MODEL_VERSION` in `scripts/tare_model.py` is published with every page.

## Limits

- The shares are US averages for 2017, by industry. Foods made by the same industry share a figure, and other countries' cost structures differ.
- A share measured at 2017 prices understates the share after a large price rise.
- The proxies are imperfect: Brent understates diesel, TTF and the electricity index are European prices applied to US cost structures, the electricity index includes distribution costs that do not follow fuel prices, the fertilizer index weights export prices by what developing countries exported in 2002 to 2004 rather than by what US farms buy, and the freight index is a US producer price on all routes.
- Pesticides and other farm chemicals stay inside the chain, so their own price is not followed.
- Pass-through is partial, delayed and uneven. Against EU and US food producer prices, neither the 2021 to 2023 episode nor 2026 provides convincing evidence that the shares reliably rank later price changes, and in 2026 a forecast of no change was closer than full pass-through. The tests have limited power (`validation/README.md`).
