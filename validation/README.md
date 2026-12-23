# Validating Tare's model against producer prices

This folder checks whether the two quantities on the Hormuz page (the cost share `s_i` and the weighted input change `x_i(t)`) line up with how food producer prices moved. Their product, `s_i * x_i / 100`, is the full pass-through arithmetic that the food details show, labelled as arithmetic: the first-order cost push if every input cost change were passed on in full and nothing else changed. That product is what is tested here, for the measured shares that version 2 uses and for the hand-set shares of version 1.

This is not a test against retail inflation. Producer prices are also not ground truth for exposure: they move with crop prices, wages, margins, weather, demand and exchange rates as well as with energy, fertilizer and plastics. What can be measured here is whether the model's numbers line up with producer prices over the periods we have, and how large the shares look next to the price response we observe.

**Short answer.** Neither set of shares gives convincing evidence that it ranks which foods' producer prices rose most. Across 672 event-window rank correlations, 19 reached nominal p < 0.05 with a negative sign and 9 with a positive sign, and none survives a Bonferroni correction; counting each price series once and leaving out lags whose input window lies mostly before the episode, none of the remaining 238 reaches p < 0.05 (smallest 0.07). In 2026 a forecast of no change was closer than full pass-through with either set of shares in both producer price panels, although the measured shares (about 3 points of implied push) came far closer than the version 1 shares (about 27). In 2021 to 2023 EU and US producer prices rose 6 to 9 times more than the measured shares imply at lag 0, because crop prices, wages and margins rose too and the model holds those fixed. Some measured-weight specifications show weak positive associations, but they do not hold at the level of independent price series. The tests have limited power, and the sections below explain why a null result is not the same as proving the shares wrong.

## Files

| File | What it is |
| --- | --- |
| `fetch_validation_data.py` | Downloads every series, caches the raw responses outside the repo and writes the cleaned CSVs in `data/` |
| `validate.py` | Runs tests 1 to 3 and writes `results.json` (about 5 seconds) |
| `results.json` | All metrics, plus per-food and per-series tables stored as columns and rows, and a count of every rank comparison (`rank_comparisons`) |
| `evaluate_grouped.py`, `data/grouped_scores.csv` | A separate year-on-year check written by another analyst (one vote per outcome code). `validate.py` imports it and reports its summary under `grouped_yoy_check`. It is not duplicated here |
| `evaluation.json` | Model diagnostics written by `scripts/evaluate.py` (sensitivities, stability, scenarios), quoted in `MODEL_EVALUATION.md` |
| `data/food_mapping.csv` | Each Tare food matched to its closest outcome series, with a match quality |
| `data/series_catalogue.csv` | Source, series code, unit, frequency, coverage and retrieval date of every column |
| `data/inputs_monthly.csv` | Input prices, monthly, 2005-01 to 2026-12 |
| `data/outcomes_eu_ppi_monthly.csv` | Eurostat food and drink industry producer prices, monthly |
| `data/outcomes_eu_farm_quarterly.csv` | Eurostat agricultural output prices, quarterly |
| `data/outcomes_us_ppi_monthly.csv` | US BLS food industry and farm product producer prices, monthly |

Reproduce from the repository root:

```
python3 validation/fetch_validation_data.py --raw-dir /path/to/cache   # downloads; reuses the cache unless --refresh
python3 validation/validate.py                                         # needs numpy, pandas, scipy
```

## Data

All series were retrieved on 21 December 2026 and are current vintages.

| Role | Series | Source | Coverage used |
| --- | --- | --- | --- |
| Oil products (model) | Brent crude, daily, averaged by month (DCOILBRENTEU) | US EIA via FRED data table | 2005-01 to 2026-11 (December 2026 has 11 trading days and is excluded, as are all months with fewer than 15) |
| Gas (model) | Natural gas, Europe | World Bank Pink Sheet, monthly (updated 2 December 2026) | to 2026-11 |
| Electricity (model, measured weights only) | Producer prices, electricity, gas, steam and air conditioning supply (D35) | Eurostat sts_inppd_m, EU27_2020, domestic, NSA, 2021=100 | to 2026-10 |
| Fertilizer (model, measured weights) | Fertilizer price index (nitrogen, phosphate, potash and phosphate rock) | World Bank Pink Sheet, Monthly Indices sheet | to 2026-11 |
| Fertilizer (version 1 weights, and a robustness row for the measured weights) | Urea, Middle East | World Bank Pink Sheet | to 2026-11 |
| Plastics resin (model) | Plastics material and resin PPI (PCU325211325211) | US BLS API; matches the FRED copy exactly over 263 months | to 2026-11 |
| Currency | US dollars per euro (EXUSEU) | Federal Reserve via FRED | to 2026-11 |
| Alternative EU inputs | Refined petroleum C192, energy supply D35, fertilisers C2015, plastic packing goods C2222 | Eurostat sts_inppd_m, EU27_2020, domestic, NSA, 2021=100 | to 2026-10 (C2015 from 2010) |
| Outcomes, EU industry | 24 series: food and drink classes C1011 to C1107, C1091 farm animal feed and the C10 total | Eurostat sts_inppd_m | to 2026-10; five classes start in 2010 |
| Outcomes, EU farm gate | 30 products (eggs, raw milk, potatoes, tomatoes, live animals and others) | Eurostat apri_pi_outq, nominal, 2020=100 | 2020-Q1 to 2026-Q3 only |
| Outcomes, US | 34 food industry and farm product PPIs, including the food manufacturing total | US BLS API | to 2026-11; four start in December 2011 |

The latest month with every input is October 2026, so both 2026 event windows end there. The workbook also contains LNG Japan, US gas and DAP. They are in the panel but no test uses them. The farm-gate index on a 2020 base starts in 2020, the 2015 base ends in 2023, and there is no 2010 base for the EU27 aggregate, so the farm-gate series are used only in the event-window test.

## Mapping

| Outcome set | Foods mapped | Distinct series | Good | Fair | Weak | None |
| --- | --- | --- | --- | --- | --- | --- |
| EU industry PPI (monthly) | 58 of 59 | 22 | 20 | 20 | 18 | 1 (eggs) |
| EU farm gate (quarterly) | 31 of 59 | 28 | 10 | 7 | 14 | 28 |
| US PPI (monthly) | 57 of 59 | 29 | 25 | 16 | 16 | 2 (tofu, quinoa) |

"Good" means the class is essentially that product (C1012 poultry meat for chicken, C1105 for beer). "Fair" means the class contains the product alongside others with a similar cost structure (C1051 dairies for butter, C1011 meat for beef, pork and lamb). "Weak" means the class is broad or the product is mostly imported (fresh produce mapped to C1039 processed fruit and vegetables, quinoa to grain milling). Many foods share a series: five dairy foods share C1051, and fourteen foods share C1039. Each table below therefore gives one vote per outcome series, using the mean prediction of the foods mapped to it. The food-level figures, where every mapped food counts separately, are in `results.json`; they overstate the evidence, because foods that share a series are not independent.

## Method

**Test 1, event windows.** There are two episodes: the energy and fertilizer shock from 2021-01 to 2023-06, and the Hormuz period from 2026-02 to 2026-10. For the farm-gate quarterly series the windows run from 2021-Q1 to 2023-Q2 and from 2025-Q4 to 2026-Q3. 2025-Q4 is used because it is the last full quarter before the 28 February start. The realised change is the percentage change of the outcome over the window. The implied push for lag L uses the input change over the same window moved back by L months: `s_i * sum_k w_ik * change_k / sum_k w_ik / 100`, in percentage points. Each lag records its input window (`input_window` in `results.json`), and lags whose input window lies mostly before the episode are flagged (`mostly_before_episode`); in 2026 those are lags 6 and 12, and lags 3 to 12 at the farm gate, so they do not test the Hormuz shock. These schemes are compared:

* (a) version 1 hand-set shares with ordinal weights 3, 2, 1 (the version 1 site's calculation, with urea as the fertilizer price as in version 1; so are b, c and f)
* (b) version 1 shares with equal weights, one per listed driver (the version 1 equal-weights check)
* (c) a flat share of 37.8% for every food (the mean hand-set share), with ordinal weights
* (d) zero change
* (e) the measured shares and weights from `calibration/io/food_shares.csv` that version 2 uses: `s_i` is the total share, `w_ik` the share of category k, over five categories, with electricity priced by the Eurostat D35 index in both the EU and the US panels and fertilizer by the World Bank fertilizer index, as on the site
* (f) version 1 shares with Brent as the only input

Robustness rows give (a) with the dollar inputs converted to euros (the plastics PPI is left as a US index, as in `evaluate_grouped.py`), (a) with Eurostat input producer price indices in place of the proxies, and (e) with urea as the fertilizer price, which is how version 2.0 calculated it and the comparison the site offers. "Rescaled" multiplies the 2026 implied push by the realised-to-implied slope estimated in 2021 to 2023 at the same lag, which is an out-of-sample test of a single pass-through factor. The cross-food mean of realised changes is a reference line only: it uses the outcomes, so it is not a forecast. The metrics are mean absolute error (MAE) in percentage points, the Spearman rank correlation between implied and realised changes, and the least-squares slope through the origin of realised on implied (the realised-to-implied ratio). Values are rounded to 10 decimals before ranking, so numerical noise cannot break true ties, and schemes that give every food the same prediction (zero change, the cross-food mean) get no rank correlation.

**Test 2, time series.** For each food, monthly log changes of its outcome are regressed on lags 0 to L of the monthly log change of its weighted input index. The index is the weighted mean of the log changes of the inputs: four for the version 1 weights (with urea), five for the measured weights (with the fertilizer index, and with urea as a robustness column). L is chosen by BIC from {0, 1, 2, 3, 6, 9, 12} on a common sample, and the regression is estimated on 2010-01 to 2020-12 only. Coefficients are then frozen and the model is scored on 2021-01 to 2024-12 and on 2026-01 to the latest month, given the inputs that actually occurred. Every model is scored on the same months: those with an outcome and a prediction from every model, which in 2026 ends in October because EU electricity is published last. The benchmarks are a random walk in levels (zero change), a drift (the training mean), an AR(1) on the outcome's own previous change, and the same distributed lag using Brent alone or equal weights. Both monthly MAE and the absolute error of the cumulative change over the window are reported, in log points times 100. Each series' error is the mean of the errors of the foods mapped to it, and the tables give the median over series. 2025 is used for nothing.

The two tests aggregate differently. Test 1 averages the predictions of the foods that share a series and then computes one error; test 2 computes each food's error and then averages them. They answer slightly different questions, so their rankings of the same scheme need not agree.

**Test 3, cross section.** The long-run sensitivity of each food's outcome to its weighted index is the sum of 13 lag coefficients, estimated on the training window with Newey-West standard errors (12 lags). Each sensitivity is estimated with the weights of the share it is compared with: version 1 weights against `s_i / 100` from version 1, measured weights against the measured `s_i / 100`. A cost share with full pass-through would predict a sensitivity equal to the share. For each outcome series, category elasticities are also estimated by regressing monthly changes on the 12-month average monthly log change of each of the five inputs, with the fertilizer index for fertilizer. They are compared with the category shares of version 1 (its four categories) and of the measured shares (five).

**Leakage.** Lags and coefficients are chosen on 2010 to 2020 data only. The test 1 schemes involve no fitting, apart from the rescaled row, which uses only the earlier episode. Several caveats apply. Lag 0 uses the input change over the same window as the outcome, so it explains history and is not a forecast made with the information available at the time. The version 1 shares were written in 2026 by people who knew about the 2022 crisis, and the measured method's proxies were chosen in December 2026, after both episodes, so neither episode is strictly blind. And all data are current vintages, while monthly series are published one to two months late and are revised.

## Results

### Test 1: event windows (one vote per outcome series)

**EU industry PPI, 2021-01 to 2023-06** (22 series; mean realised change +34.2%)

| Scheme | MAE, pp: lag 0 / 3 / 6 / 12 | Spearman: lag 0 / 3 / 6 / 12 | Realised ÷ implied (slope): lag 0 / 3 / 6 / 12 |
| --- | --- | --- | --- |
| (a) version 1 shares, ordinal weights | 23.0 / 16.2 / 266.4 / 124.1 | −0.39 / −0.35 / −0.31 / −0.33 | 2.80 / 0.80 / 0.10 / 0.19 |
| (b) version 1 shares, equal weights | 23.1 / 14.5 / 225.2 / 103.9 | −0.17 / −0.20 / −0.21 / −0.25 | 2.86 / 0.87 / 0.12 / 0.23 |
| (c) flat share 37.8%, ordinal weights | 23.9 / 13.7 / 241.9 / 110.5 | −0.23 / −0.14 / −0.02 / 0.04 | 3.25 / 0.92 / 0.11 / 0.23 |
| (f) version 1 shares, Brent only | 18.9 / 16.4 / 14.7 / 15.9 | −0.19 / −0.19 / −0.19 / −0.19 | 2.06 / 0.79 / 0.86 / 0.81 |
| (e) measured shares and weights | 30.4 / 26.8 / 18.4 / 23.3 | −0.01 / 0.07 / 0.06 / 0.17 | 8.67 / 4.54 / 2.15 / 3.00 |
| (e) with urea as the fertilizer price | 30.9 / 27.6 / 18.6 / 23.6 | −0.15 / 0.00 / 0.06 / 0.14 | 10.24 / 5.11 / 2.18 / 3.11 |
| (a) with dollar inputs in euros | 17.7 / 20.5 / 294.8 / 133.7 | −0.32 / −0.34 / −0.31 / −0.33 | 1.86 / 0.67 / 0.09 / 0.18 |
| (a) with Eurostat input PPIs | 13.7 / 18.0 / 29.2 / 17.7 | −0.28 / −0.24 / −0.24 / −0.11 | 1.20 / 0.74 / 0.54 / 0.75 |
| (d) zero change | 34.2 / 34.2 / 34.2 / 34.2 | None | None |
| Reference: cross-food mean of realised | 11.0 / 11.0 / 11.0 / 11.0 | None | None |

Input changes at lag 0 (dollars): fuel +36.6%, gas +42.4%, electricity +86.2%, fertilizer index +60.4%, plastics resin +16.3% (urea +8.5%).
Implied push at lag 0, mean over series: measured 3.8 pp; version 1 11.1 pp.

**EU industry PPI, 2026-02 to 2026-10** (22 series; mean realised change +0.2%)

| Scheme | MAE, pp: lag 0 / 3 / 6 / 12 | Spearman: lag 0 / 3 / 6 / 12 | Realised ÷ implied (slope): lag 0 / 3 / 6 / 12 |
| --- | --- | --- | --- |
| (a) version 1 shares, ordinal weights | 27.0 / 13.1 / 21.1 / 7.0 | 0.05 / 0.13 / −0.04 / −0.08 | 0.01 / 0.01 / 0.00 / −0.02 |
| (b) version 1 shares, equal weights | 25.3 / 12.3 / 19.6 / 6.5 | 0.10 / 0.09 / 0.08 / −0.10 | 0.01 / 0.01 / 0.01 / −0.03 |
| (c) flat share 37.8%, ordinal weights | 25.1 / 12.1 / 19.3 / 6.5 | −0.07 / −0.06 / −0.04 / 0.02 | 0.01 / 0.01 / 0.01 / −0.03 |
| (f) version 1 shares, Brent only | 31.0 / 12.9 / 30.2 / 6.2 | 0.06 / 0.06 / 0.06 / −0.06 | 0.00 / 0.01 / 0.00 / −0.02 |
| (e) measured shares and weights | 2.9 / 1.5 / 2.2 / 1.4 | 0.20 / 0.14 / 0.15 / −0.09 | 0.07 / 0.13 / 0.10 / −0.21 |
| (e) with urea as the fertilizer price | 2.7 / 1.4 / 2.5 / 1.5 | 0.26 / 0.25 / 0.10 / −0.05 | 0.07 / 0.14 / 0.09 / −0.19 |
| (a) with dollar inputs in euros | 30.5 / 13.7 / 20.9 / 10.2 | 0.07 / 0.13 / −0.04 / −0.07 | 0.01 / 0.01 / 0.01 / −0.01 |
| (a) with Eurostat input PPIs | 11.1 / 5.7 / 6.4 / 3.1 | −0.13 / −0.17 / −0.20 / −0.01 | 0.01 / 0.01 / 0.01 / −0.05 |
| (d) zero change | 1.2 / 1.2 / 1.2 / 1.2 | None | None |
| Reference: cross-food mean of realised | 1.2 / 1.2 / 1.2 / 1.2 | None | None |
| (a) rescaled by the 2021-23 slope | 76.0 / 10.4 / 2.0 / 1.9 | None | None |

Input changes at lag 0 (dollars): fuel +74.8%, gas +153.6%, electricity +26.4%, fertilizer index +2.2%, plastics resin +8.6% (urea −11.0%).
Input windows mostly before the episode: lags 6, 12.
Implied push at lag 0, mean over series: measured 3.0 pp; version 1 27.2 pp.

**US PPI, 2021-01 to 2023-06** (29 series; mean realised change +26.4%)

| Scheme | MAE, pp: lag 0 / 3 / 6 / 12 | Spearman: lag 0 / 3 / 6 / 12 | Realised ÷ implied (slope): lag 0 / 3 / 6 / 12 |
| --- | --- | --- | --- |
| (a) version 1 shares, ordinal weights | 17.3 / 16.8 / 267.5 / 129.9 | −0.16 / −0.18 / −0.18 / −0.17 | 2.21 / 0.62 / 0.08 / 0.15 |
| (b) version 1 shares, equal weights | 16.9 / 15.2 / 232.3 / 111.5 | −0.06 / −0.04 / −0.13 / −0.09 | 2.24 / 0.67 / 0.09 / 0.18 |
| (c) flat share 37.8%, ordinal weights | 17.7 / 14.0 / 237.8 / 114.7 | −0.14 / −0.15 / −0.20 / −0.15 | 2.54 / 0.71 / 0.09 / 0.17 |
| (f) version 1 shares, Brent only | 14.5 / 17.7 / 15.6 / 17.0 | −0.10 / −0.10 / −0.10 / −0.10 | 1.62 / 0.62 / 0.68 / 0.64 |
| (e) measured shares and weights | 22.5 / 19.1 / 12.5 / 15.6 | 0.19 / 0.20 / 0.19 / 0.20 | 6.34 / 3.29 / 1.54 / 2.11 |
| (e) with urea as the fertilizer price | 23.1 / 19.9 / 12.7 / 16.0 | 0.15 / 0.20 / 0.19 / 0.21 | 7.71 / 3.77 / 1.56 / 2.20 |
| (d) zero change | 26.4 / 26.4 / 26.4 / 26.4 | None | None |
| Reference: cross-food mean of realised | 9.9 / 9.9 / 9.9 / 9.9 | None | None |

Input changes at lag 0 (dollars): fuel +36.6%, gas +42.4%, electricity +86.2%, fertilizer index +60.4%, plastics resin +16.3% (urea +8.5%).
Implied push at lag 0, mean over series: measured 4.0 pp; version 1 10.9 pp.

**US PPI, 2026-02 to 2026-10** (29 series; mean realised change −0.1%)

| Scheme | MAE, pp: lag 0 / 3 / 6 / 12 | Spearman: lag 0 / 3 / 6 / 12 | Realised ÷ implied (slope): lag 0 / 3 / 6 / 12 |
| --- | --- | --- | --- |
| (a) version 1 shares, ordinal weights | 26.3 / 13.3 / 21.5 / 10.2 | −0.09 / −0.07 / −0.22 / 0.13 | −0.01 / −0.03 / −0.06 / 0.13 |
| (b) version 1 shares, equal weights | 25.6 / 13.1 / 20.2 / 9.7 | −0.21 / −0.20 / −0.30 / 0.29 | −0.05 / −0.09 / −0.08 / 0.20 |
| (c) flat share 37.8%, ordinal weights | 24.1 / 12.1 / 19.9 / 10.0 | 0.14 / 0.14 / −0.18 / −0.04 | 0.01 / 0.02 / −0.02 / 0.02 |
| (f) version 1 shares, Brent only | 31.1 / 13.6 / 30.3 / 9.6 | −0.20 / −0.20 / −0.20 / 0.20 | −0.03 / −0.07 / −0.03 / 0.14 |
| (e) measured shares and weights | 6.3 / 5.9 / 6.0 / 6.4 | 0.13 / 0.12 / 0.12 / 0.03 | −0.23 / −0.48 / −0.14 / 0.97 |
| (e) with urea as the fertilizer price | 6.3 / 5.9 / 6.0 / 6.5 | 0.11 / 0.12 / 0.11 / −0.14 | −0.28 / −0.67 / −0.03 / 0.31 |
| (d) zero change | 6.1 / 6.1 / 6.1 / 6.1 | None | None |
| Reference: cross-food mean of realised | 6.5 / 6.5 / 6.5 / 6.5 | None | None |
| (a) rescaled by the 2021-23 slope | 58.0 / 9.1 / 6.0 / 6.5 | None | None |

Input changes at lag 0 (dollars): fuel +74.8%, gas +153.6%, electricity +26.4%, fertilizer index +2.2%, plastics resin +8.6% (urea −11.0%).
Input windows mostly before the episode: lags 6, 12.
Implied push at lag 0, mean over series: measured 3.2 pp; version 1 26.2 pp.

**EU farm gate, 2021Q1 to 2023Q2** (28 series; mean realised change +41.5%)

| Scheme | MAE, pp: lag 0 / 3 / 6 / 12 | Spearman: lag 0 / 3 / 6 / 12 | Realised ÷ implied (slope): lag 0 / 3 / 6 / 12 |
| --- | --- | --- | --- |
| (a) version 1 shares, ordinal weights | 40.3 / 38.1 / 130.3 / 114.8 | −0.14 / −0.08 / −0.12 / −0.08 | 2.55 / 0.78 / 0.16 / 0.20 |
| (b) version 1 shares, equal weights | 38.8 / 36.2 / 111.1 / 98.1 | −0.00 / 0.03 / 0.02 / 0.02 | 3.17 / 0.93 / 0.23 / 0.26 |
| (c) flat share 37.8%, ordinal weights | 39.7 / 35.7 / 125.3 / 111.4 | −0.14 / −0.17 / −0.15 / −0.17 | 2.78 / 0.86 / 0.18 / 0.22 |
| (f) version 1 shares, Brent only | 38.9 / 33.7 / 34.9 / 36.8 | 0.02 / 0.02 / 0.02 / 0.02 | 3.55 / 1.23 / 0.96 / 0.82 |
| (e) measured shares and weights | 42.6 / 39.6 / 37.2 / 38.2 | −0.06 / −0.08 / 0.03 / −0.05 | 8.99 / 4.24 / 2.53 / 2.23 |
| (e) with urea as the fertilizer price | 43.6 / 40.3 / 37.1 / 38.1 | 0.14 / −0.01 / 0.03 / −0.07 | 13.45 / 5.20 / 2.63 / 2.33 |
| (a) with dollar inputs in euros | 38.1 / 40.4 / 153.8 / 119.7 | −0.14 / −0.09 / −0.13 / −0.08 | 1.94 / 0.66 / 0.14 / 0.19 |
| (d) zero change | 46.0 / 46.0 / 46.0 / 46.0 | None | None |
| Reference: cross-food mean of realised | 33.1 / 33.1 / 33.1 / 33.1 | None | None |

Input changes at lag 0 (dollars): fuel +28.8%, gas +73.7%, electricity +91.0%, fertilizer index +47.5%, plastics resin +11.5% (urea −2.4%).
Implied push at lag 0, mean over series: measured 4.3 pp; version 1 10.5 pp.

**EU farm gate, 2025Q4 to 2026Q3** (28 series; mean realised change +1.1%)

| Scheme | MAE, pp: lag 0 / 3 / 6 / 12 | Spearman: lag 0 / 3 / 6 / 12 | Realised ÷ implied (slope): lag 0 / 3 / 6 / 12 |
| --- | --- | --- | --- |
| (a) version 1 shares, ordinal weights | 20.1 / 17.8 / 12.9 / 11.1 | −0.09 / −0.37 / −0.43 / −0.31 | −0.03 / −0.05 / −0.12 / −0.46 |
| (b) version 1 shares, equal weights | 19.8 / 17.6 / 12.4 / 10.4 | −0.21 / −0.37 / −0.38 / −0.55 | −0.02 / −0.06 / −0.14 / −2.02 |
| (c) flat share 37.8%, ordinal weights | 19.8 / 17.5 / 12.6 / 11.0 | 0.14 / −0.14 / −0.22 / −0.29 | 0.07 / 0.07 / 0.08 / −0.29 |
| (f) version 1 shares, Brent only | 20.6 / 20.1 / 11.9 / 10.5 | −0.33 / −0.33 / −0.33 / 0.33 | −0.04 / −0.04 / −0.11 / 0.26 |
| (e) measured shares and weights | 9.9 / 9.8 / 9.9 / 10.0 | 0.17 / 0.27 / 0.22 / 0.27 | 0.63 / 0.85 / 2.04 / 6.95 |
| (e) with urea as the fertilizer price | 9.9 / 9.9 / 9.7 / 9.9 | 0.12 / 0.21 / 0.22 / 0.28 | 0.60 / 0.78 / 1.52 / 4.53 |
| (a) with dollar inputs in euros | 20.5 / 17.9 / 12.1 / 10.9 | −0.09 / −0.37 / −0.41 / −0.16 | −0.03 / −0.05 / −0.14 / −0.30 |
| (d) zero change | 10.1 / 10.1 / 10.1 / 10.1 | None | None |
| Reference: cross-food mean of realised | 10.0 / 10.0 / 10.0 / 10.0 | None | None |
| (a) rescaled by the 2021-23 slope | 43.4 / 15.4 / 10.2 / 10.3 | None | None |

Input changes at lag 0 (dollars): fuel +51.4%, gas +109.8%, electricity +11.4%, fertilizer index +7.2%, plastics resin +8.7% (urea +0.1%).
Input windows mostly before the episode: lags 3, 6, 12.
Implied push at lag 0, mean over series: measured 2.3 pp; version 1 16.7 pp.

Across all 672 rank correlations (the share-based schemes a, b, c, e, f and the three robustness variants, the three outcome sets, both episodes, four lags, food or series level, and all or good-and-fair matches), 19 reached nominal p < 0.05 with a negative sign and 9 with a positive sign. The smallest p is 0.001, against a Bonferroni threshold of 0.00007, so none survives. With 672 tests about 17 would reach nominal significance in each direction by chance alone, and the tests are strongly dependent (foods share series, lags overlap), so neither count is evidence that the shares point one way or the other. Counting each price series once and leaving out the lags whose input window lies mostly before the episode, none of the remaining 238 comparisons reached p < 0.05; the smallest p is 0.07. With 22 or 29 independent series, a Spearman coefficient needs to exceed about 0.42 or 0.37 to reach significance, so weaker associations would go undetected.

### Test 2: time series (median over outcome series; log points times 100)

| Set, test window, metric | Months | Random walk | Drift | AR(1) | Brent only | Equal weights | Version 1 ordinal weights | Measured weights | Measured, urea for fertilizer | Measured beats random walk | Measured beats Brent only |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EU 2021-24, monthly MAE | 48 | 0.77 | 0.73 | 0.66 | 0.73 | 0.73 | 0.73 | 0.73 | 0.73 | 19 of 22 | 12 of 22 |
| EU 2021-24, cumulative error | 48 | 29.43 | 24.33 | None | 24.30 | 23.60 | 23.71 | 23.81 | 23.95 | 20 of 22 | 16 of 22 |
| EU 2026, monthly MAE | 10 | 0.33 | 0.37 | 0.32 | 0.39 | 0.39 | 0.35 | 0.39 | 0.38 | 7 of 22 | 6 of 22 |
| EU 2026, cumulative error | 10 | 1.31 | 1.11 | None | 1.08 | 1.33 | 1.41 | 1.35 | 1.32 | 8 of 22 | 3 of 22 |
| US 2021-24, monthly MAE | 48 | 1.16 | 1.13 | 1.02 | 1.04 | 1.10 | 1.09 | 1.00 | 1.00 | 20 of 29 | 15 of 29 |
| US 2021-24, cumulative error | 48 | 26.72 | 22.45 | None | 21.93 | 21.33 | 21.37 | 21.67 | 21.45 | 27 of 29 | 21 of 29 |
| US 2026, monthly MAE | 10 | 0.93 | 0.89 | 0.89 | 0.89 | 0.78 | 0.82 | 0.90 | 0.90 | 13 of 29 | 11 of 29 |
| US 2026, cumulative error | 10 | 3.75 | 2.97 | None | 2.22 | 2.57 | 3.20 | 2.33 | 3.39 | 15 of 29 | 17 of 29 |

BIC chose lag 0 for 56 of 58 EU foods and 53 of 57 US foods with the version 1 weights: in 2010 to 2020 the inputs show almost no lagged relation with food producer prices. In 2021 to 2024 the input models beat a random walk mainly because prices rose: a constant drift fitted on 2010 to 2020 does nearly as well, and in the EU an AR(1) on the outcome's own past does better than every input model. In the US the measured-weight model has the lowest median monthly error of all models (1.00, against 1.16 for a random walk and 1.02 for the AR(1)). In 2026 the measured-weight model beats a random walk on monthly error in 7 of 22 EU series and 13 of 29 US series; on cumulative error it is slightly worse than a random walk in the EU (1.35 against 1.31) and better in the US (2.33 against 3.75), and Brent alone does better than either in both panels. With urea as the fertilizer price the 2026 cumulative errors are 1.32 and 3.39, so the fertilizer index mainly helps in the US panel.

### Test 3: cross section (training window 2010 to 2020)

| Shares and weights | Set | Level | n | Spearman (long-run sensitivity, share) | p | Median long-run sensitivity | Share as a fraction |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Version 1 | EU PPI | food | 58 | −0.07 | 0.62 | 0.028 | mean 0.375 |
| Version 1 | EU PPI | series | 22 | 0.06 | 0.78 | 0.029 | mean 0.416 |
| Measured | EU PPI | food | 58 | 0.10 | 0.45 | 0.044 | median 0.069 |
| Measured | EU PPI | series | 22 | 0.19 | 0.40 | 0.055 | median 0.069 |
| Version 1 | US PPI | food | 57 | 0.09 | 0.52 | 0.047 | mean 0.382 |
| Version 1 | US PPI | series | 29 | 0.15 | 0.42 | 0.059 | mean 0.415 |
| Measured | US PPI | food | 57 | 0.37 | 0.004 | 0.118 | median 0.069 |
| Measured | US PPI | series | 29 | 0.28 | 0.15 | 0.119 | median 0.073 |

The version 1 shares are about ten times the long-run sensitivities estimated with their weights. With measured weights the sensitivities are of the same order as the measured shares (median 0.055 against 0.069 in the EU, 0.119 against 0.073 in the US). The rank correlations are weak at series level in both panels. The food-level US figure for the measured shares (+0.37, p = 0.004) counts foods that share a series as independent, which overstates the evidence, and part of any such correlation can come from the weights changing the variance of the regressor rather than from pass-through.

Category elasticities against version 1 category shares give a pooled Spearman of −0.07 (p = 0.53, 88 pairs) in the EU and −0.18 (p = 0.055, 116 pairs) in the US; the input with the largest version 1 weight is also the input with the largest estimated elasticity in 1 of 22 EU series and 2 of 29 US series. Against measured category shares the pooled Spearman is +0.25 (p = 0.008, 110 pairs) in the EU and +0.18 (p = 0.032, 145 pairs) in the US. These pooled figures mostly reflect differences between categories (electricity has the largest mean elasticity in the EU, 0.21, and is one of the larger measured shares), the pairs from one series are not independent, and the five input series are correlated, so the elasticities of individual categories are poorly identified.

### The grouped year-on-year check (evaluate_grouped.py)

This check fits a scale and intercept of 12-month outcome changes on the 12-month weighted input change with the version 1 weights, with training before 2020 (2024 for farm gate) and testing afterwards. In the EU PPI set the weighted index has a mean MAE of 6.40 against a baseline of 6.48, beating it in 14 of 22 series, and equal weights score 6.36. In the US set the weighted index scores 10.68 against a baseline of 10.37. In the farm-gate set it scores 18.87 against 21.19 for all series, but 29.36 against 25.11 for the 10 good matches.

## What the numbers say

1. **Ranking.** Neither set of shares orders foods by how much their producer prices rose, in either episode, in the EU, the US or at the farm gate, once each price series is counted once. A flat share (scheme c) or Brent alone (scheme f) does no worse than the version 1 shares. The measured shares give mostly small positive rank correlations at series level, none of them significant.
2. **Level.** In 2021 to 2023 every scheme beats zero change at lags 0 and 3, but only because all food prices rose sharply; the cross-food mean is closer still, so the food-specific variation the model adds makes the errors larger. In 2026 EU food producer prices rose by 0.2% on average and US prices fell by 0.1%, while full pass-through implies 3.0 and 3.2 points with the measured shares and 27 and 26 points with the version 1 shares. Zero change is closer in both producer price panels at lag 0; at lag 3 the measured shares are slightly closer in the US (5.9 against 6.1) and not in the EU (1.5 against 1.2). For EU farm-gate prices the measured shares come slightly closer than zero change (9.9 against 10.1 at lag 0), with only three quarters of data.
3. **Size of the shares.** With the version 1 shares, the realised-to-implied ratio is about 0.01 in 2026 and swings from 2.8 to 0.1 across lags in 2021 to 2023, and the training-window sensitivities are about a tenth of the shares. With the measured shares the sensitivities are of the same order as the shares, which is what a cost share with substantial pass-through would give, but the event windows still disagree: EU and US producer prices rose 6 to 9 times more than the measured shares imply in 2021 to 2023, and moved far less than they imply in 2026. Three explanations cannot be told apart with this data: pass-through is partial, slow or absorbed in margins; other costs moved at the same time; or the proxies (spot prices, a European electricity index) are poor stand-ins for the costs producers actually pay under contracts and hedges.
4. **What is not shown.** This does not prove the shares wrong. Producer price indices for broad industry classes are not cost shares, and 22 to 29 distinct series in two episodes give little power. The measured shares are a better-grounded description of cost structure; the evidence here does not make them a validated predictor of which foods' prices rise most, or by how much.

## Limitations

* Current vintages only. Eurostat and BLS revise data, and monthly series appear one to two months late. A real-time test would need archived vintages and release dates.
* Producer prices also reflect crop prices, feed, wages, margins, weather, animal disease, demand and currency. None of these is controlled for, so the test asks whether the model's quantities line up with producer prices, not whether exposure caused the changes.
* The Hormuz window is 8 months long (three quarters at the farm gate, starting in 2025-Q4). Lags of 6 and 12 months reach back mostly before the crisis, and for producers on annual energy contracts the effect may not have arrived yet.
* The 2021 to 2023 lag-6 window starts in July 2020, when European gas was at a pandemic low (+1,902% to December 2022), so percentage changes from that base are extreme. Test 2 uses log changes and is not affected.
* The measured shares are US cost structures for 2017, the version 1 shares were framed around Italy, and the outcomes are EU27 and US aggregates. Electricity is priced with the EU index in the US panel too, where US industrial power prices rose much less. The fertilizer index weights world export prices by developing countries' exports in 2002 to 2004.
* Mapping quality varies: 18 EU foods have only weak matches, and several foods share one series. Results by match quality are in `results.json` (`food_good_fair` and `series_good_fair`) and do not change the conclusions.
* The farm-gate series start in 2020, so they are used only in test 1.
* The euro conversion leaves the plastics PPI in dollars. The euro and Eurostat-input variants are robustness checks, not the model.
* Many dependent comparisons are reported, and the significance levels quoted are nominal.

## What a real validation of exposure shares would need

An exposure share is a cost share, so validating one needs measured costs rather than prices:

1. **Cost structure by product.** Intermediate purchases of energy, fertilizer, packaging and transport as a share of output value for each food industry, from supply and use or input-output tables (Eurostat FIGARO, national supply-use tables at CPA 10 and 11 detail, OECD ICIO), and from structural business statistics on energy purchases. The indirect channels (fertilizer to feed to meat, gas to glass to beer) have to be included, which requires the Leontief inverse rather than direct coefficients alone. Version 2 does this for the US (`calibration/io/`); a European equivalent is still missing.
2. **Farm costs.** Per-enterprise costs of fertilizer, energy and feed from the EU Farm Sustainability Data Network (formerly FADN), with the reference year, production system and denominator recorded, especially for greenhouse vegetables, poultry, eggs, dairy and beef.
3. **Prices actually paid.** Contract energy prices for non-household users (Eurostat nrg_pc_203 and nrg_pc_205), agricultural input price indices (apri_pi_inq for fertilizers, energy and feed), freight and packaging contract prices, all in local currency, in place of dollar spot benchmarks.
4. **Product-level outcomes.** Prodcom unit values or transaction prices at product level, so that each food has its own outcome series rather than sharing a broad class.
5. **Real-time data.** Archived vintages and release dates, so that a forward test uses only what was known at the time, plus a pre-registered holdout of later months and of whole countries.
6. **Controls.** Crop and feed prices, wages and exchange rates entered alongside the energy inputs, so that the energy pass-through can be separated from the other drivers.

With those data, the test becomes a direct comparison of each share and weight with a measured cost share (error in percentage points, rank agreement, coverage of the stated range), with producer prices kept as a secondary check on pass-through.
