# Tare model evaluation

Model 2.0.0 · data to October 2026 (reference month) · reviewed 23 December 2026
Marco Zaccaria Di Fraia, research director, Prismatic Labs; Claude Code as research lead.

## Summary

Tare reports two figures for each food: the share of its cost spent on a set of inputs whose prices a crisis can move, and how far those input prices have moved. This review tested both, the calculation that joins them, and the features built on them, for all 59 foods, every country and both crisis pages.

- **The calculation is correct and reproducible.** Python and the browser agree to 1e-12 on every food and scenario and print the same rounded figures, contributions add up to totals, missing inputs give no figure, and a replayed build is byte-identical.
- **The version 1 exposure shares did not hold up.** They were set by hand at 12% to 65%. Measured from the US input-output tables, the same quantity is 4.7% to 16.9% (median 6.9%). For the 49 foods with a good or partial industry match, the hand-set share was 1.1 to 13.9 times the measured one (median 5.8). The two orders of foods have a moderate negative association: Spearman −0.44 across all 59 foods and −0.39 across the 49. The hand-set values are consistent with counting the whole cost of feed or crops as exposed.
- **Version 2 replaces them on the Hormuz page with the measured shares**, split into five inputs (oil products, gas, electricity, fertilizer and plastics resin), weights each input's price change by its measured share, and drops the country multiplier there. The Red Sea shares remain assumptions, labelled as such, because no source measures them.
- **The evidence does not show that the shares predict food prices.** Against 22 EU and 29 US food producer price series, neither the 2021 to 2023 energy shock nor the months since February 2026 provide convincing evidence that the shares reliably rank later food producer price changes. Over the same months of 2026, a forecast of no change was closer than full pass-through in the EU and US producer price series. The tests have limited power, and the results depend on the specification: some measured-weight specifications show weak positive associations that do not reach significance at the level of price series.

Tare is therefore a transparent description of cost structure and observed input prices. It is not a model of food prices, and the site says so wherever the two figures appear.

## Reproducing this review

```
python3 scripts/build.py --today 2026-12-23  # page data, monthly history, reports, downloads, as of the last refresh
python3 scripts/evaluate.py                  # writes validation/evaluation.json (the diagnostics below)
python3 calibration/apply_io_shares.py --check
python3 -m pytest tests && node --test tests/model.test.js
python3 validation/validate.py               # producer price validation; needs numpy, pandas, scipy
python3 -I calibration/io/bea_io_shares.py   # rebuild the measured shares from BEA's files
```

`validation/evaluation.json`, `validation/results.json` and `calibration/io/*.csv` hold every number quoted here. Figures describe the build of the data retrieved on 21 December 2026 (23 December for electricity).

## 1. What the model computes

For food *i* and input category *k* (oil products, gas, electricity, fertilizer, plastics resin):

- **Cost share** `s_ik`: the share of the US producer price of the food's industry spent on input *k*, directly and through the supply chain, from the BEA 2017 detailed input-output tables. `S_i = Σ_k s_ik`, with each `s_ik` stored to four decimals and `S_i` their sum.
- **Input price change** `Δ_k`: the percentage change of the price series for *k* between the baseline month (February 2026) and the reference month (the latest month in which every input is complete), kept to four decimals.
- **Weighted input change** `C_i = Σ_k s_ik Δ_k / S_i`. Each term `s_ik Δ_k / S_i` is that category's contribution, in percentage points.
- **Full pass-through arithmetic** `P_i = S_i × C_i / 100 = Σ_k s_ik Δ_k / 100`: the first-order change in the producer price if every cost change were passed on in full and nothing else changed. Because `S_i` is exactly the sum of the stored parts, the two forms give the same number.

On the Red Sea page `S_i` is an assumed share for Italy, scaled for other countries by an assumed multiplier `m` with `100·S·m / (S·m + 100 − S)`, and `Δ` is one US freight index.

## 2. Mathematical correctness

Tests in `tests/` check, for every food and scenario:

- Python and JavaScript give the same `C_i`, `P_i` and contributions, and print the same rounded figures: one rounding rule (clean to nine decimals, then round half away from zero) is shared by the cards, the quiz, the widget and the reports. A single-food basket prints the same share as its card at any spend.
- Contributions sum to `C_i` exactly, and in the downloads to within the four-decimal rounding of each column.
- A missing or incomplete input gives no figure rather than a partial average, on the pages, in the downloads and in the reports.
- Scenarios are never milder than the reference month for any food.
- The odds scaling keeps assumed shares between 0 and 100%; ranges contain the estimate and never collapse.
- The build is deterministic: replayed with `--today`, the same store gives byte-identical page data, health report, manifest, reports, monthly files and CSVs.

Version 1 had a feedback bug: each refresh started from the previous published score, so unchanged prices could give a different answer. Version 2 reads only the config and the stored observations.

## 3. Dimensional consistency and economic interpretation

The measured share is a fraction of the producer price, and the weighted input change is a percentage change in prices, so their product is a percentage change in the producer price under the standard Leontief cost-push assumptions: fixed technology, full pass-through, no change in any other cost. `P_i` is arithmetic about those assumptions, not a forecast.

The version 1 share had no consistent unit. The method page called it "the part of its cost that depends on the disrupted inputs", which readers take as a cost share, but the values are close to the share of cost in activities that use those inputs (for chicken, 60% is roughly the feed share of farm cost). Multiplying it by an input price change would have overstated the cost push several times over.

The version 1 country multiplier scaled the share by each country's dependence on the strait for oil, gas and fertilizer imports. Those inputs are priced on world markets, so a country that imports little through the strait still pays the world price. Route dependence describes the risk of shortages more than exposure to prices. Version 2 removes it from the Hormuz page. On the Red Sea page it stays as a labelled assumption, because longer routes do raise the freight a country pays, but its size is unmeasured.

The measured share counts the five inputs wherever they come from. It is not the part of a food's cost that passes through the strait, and the pages no longer describe it that way.

## 4. Calibration of the shares

Method, grading rules and sources are in `CALIBRATION.md`. With nothing held outside the chain, Tare's matrix reproduces BEA's published total requirements to within 1e-4 in the food industries' columns (5.8e-4 across all 402 commodities), and a second route through BEA's own inverse agrees to within 0.0001 of a share.

| Food | BEA industry | Match | Measured share | Version 1 share | Independent evidence (calibration/evidence.csv) |
|---|---|---|---:|---:|---|
| Chicken | 311615 Poultry processing | good | 6.0% | 60% | US food dollar: energy industries 3.4 to 4.9 cents, farm share 30 to 34 cents; Dutch broiler farms: heating and electricity 3% of farm cost |
| Beef | 31161A Animal (except poultry) slaughtering, rendering and processing | partial | 5.0% | 55% | US cow-calf farms: fuel, lube and electricity 2.5 to 3.5% of costs; US food dollar: energy industries 2.7 to 4.1 cents |
| Milk | 31151A Fluid milk and butter manufacturing | good | 9.2% | 35% | US dairy farms: fuel, lube and electricity 2.7 to 3.3% of costs; US food dollar: energy industries 4.3 to 5.8 cents |
| Eggs | 112300 Poultry and egg production | partial | 8.2% | 55% | Italian laying farms 2021: all other variable costs, electricity included, 5.3 to 5.9% of cost; US food dollar: energy industries 4.6 to 5.7 cents |
| Bread | 311810 Bread and bakery product manufacturing | good | 5.4% | 32% | US food dollar: energy industries 3.0 to 4.7 cents; farm share of the retail price 3.2 to 6.5% |
| Rice | 311210 Flour milling and malt manufacturing | partial | 10.2% | 28% | US rice farms: fertilizer 12 to 18%, fuel, lube and electricity 9 to 12% of costs |
| Pasta | 3118A0 Cookie, cracker, pasta and tortilla manufacturing | partial | 6.9% | 35% | US food dollar, cereals and bakery: energy industries 3.2 to 4.8 cents |
| Greenhouse tomatoes | 111200 Vegetable and melon farming | poor | 11.1% | 45% | Dutch glasshouse farms, all crops: energy 16% to 26% of costs in 2002 to 2020; glasshouse vegetable farms: 40% in 2022, before sales of heat and power |
| Potatoes | 111200 Vegetable and melon farming | partial | 11.1% | 28% | US food dollar, fresh vegetables: energy industries 3.5 to 4.7 cents; farm share of the retail price 14.5 to 23% |
| Cooking oil | 311225 Fats and oils refining and blending | good | 5.9% | 50% | US soybean farms: fertilizer 9 to 10% of costs; US food dollar: energy industries 3.2 to 4.4 cents |
| Canned tuna | 311700 Seafood product preparation and packaging | partial | 4.7% | 50% | FAO: fuel about 20% of purse-seine operating costs in the 1980s and 1990s, the fishing stage only |
| Frozen shrimp | 311700 Seafood product preparation and packaging | partial | 4.7% | 65% | US food dollar, fish and seafood: energy industries 2.6 to 3.9 cents |

The evidence column measures different things from Tare's share. Farm cost shares cover one stage of the chain, and the food dollar figures are the value added by energy industries per dollar of US retail spending, so none of them can replace the measured share. They agree with it in size: single digits, a long way below the version 1 values. The one exception is greenhouse vegetables.

Across all 59 foods the measured share runs from 4.7% to 16.9%. The highest values are the pulses and quinoa measured with grain farming (16.9%, mostly fertilizer and oil products), then the field vegetables (11.1%) and coffee (10.6%). An earlier draft held plastics products (BEA 3261xx) outside the chain instead of plastics resin (325211), which the price series measures; coffee then came out at 25.6% and mayonnaise at 17.8%, mostly packaging converters' value added priced as if it were resin. Greenhouse tomatoes are the one case where the version 1 share may be closer than the measured one: BEA's vegetable farming industry has no heated glass, and Dutch farm accounts put energy at 16% to 26% of the costs of the average glasshouse farm from 2002 to 2020, and at 40% for glasshouse vegetable farms in 2022 before income from selling heat and power. Tomatoes are graded poor for this reason, as are peppers and cucumbers.

**Is the percentage defensible?** As a measured cost share with a stated industry, year and country, yes. As the version 1 hand-set figure, no. The site shows it with one decimal, the industry and the match grade, and with no range, because the uncertainty lies in the match, not in a symmetric error around the value.

## 5. Baseline choice

February 2026 is the month the disruption began, on 28 February, and so contains almost no crisis days. Other defensible baselines change the October figures:

| Input | vs Feb 2026 | vs Jan 2026 | vs Nov 2025 to Jan 2026 mean | vs 2025 mean (12 months) |
|---|---:|---:|---:|---:|
| Brent | +74.8% | +86.1% | +92.7% | +79.3% |
| European gas | +153.6% | +142.3% | +170.1% | +138.3% |
| EU electricity | +26.4% | +22.2% | +23.7% | +24.5% |
| Urea | −11.0% | +1.1% | +3.5% | −0.6% |
| Plastics resin PPI | +8.5% | +10.3% | +9.9% | +6.3% |

Against the 2025 mean, the median weighted input change is +41.2% instead of +39.8%, and median full pass-through 2.8% either way (`against_the_2025_mean` in `validation/evaluation.json`, computed from all 12 months of 2025 in the store). Urea was unusually high in February 2026, so the February baseline makes fertilizer look cheaper now than any other baseline would. The page states its baseline and shows a year of history before it, so readers can see this. The Red Sea baseline, November 2023, is the month of the first attack on shipping (19 November) and already contains some of the shock.

## 6. Proxy suitability

Sensitivities are for October 2026, from `validation/evaluation.json`:

| Choice | Median weighted input change | Median full pass-through | Largest contribution |
|---|---:|---:|---|
| As published | +39.8% | 2.8% | oil for 59 foods |
| Electricity priced by TTF gas, as in the first draft | +83.2% | 6.1% | electricity for 55, oil for 4 |
| Electricity price unchanged | +30.1% | 2.3% | oil for 59 |
| Crude oil and gas extraction (211000) priced by TTF instead of Brent | +41.9% | 3.0% | oil for 54, gas for 5 |
| Plastics products instead of resin held outside the chain | +35.5% | 2.9% | oil for 57, plastics for 2 |

- **Brent for oil products.** FRED's daily Brent agrees with the World Bank's monthly Brent to within 2.6% over the last 12 months (cross-check in `data/health.json`). But diesel rose further than crude: EU diesel before tax (EC Weekly Oil Bulletin) and EIA ultra-low-sulphur diesel rose 62% to 68% from February to November, against 35% for Brent over the same months. The fuel contribution is therefore probably understated.
- **European gas (TTF) for gas.** The gas category is now only gas bought through distribution networks (BEA 221200), a small share for every food (0.2 to 0.8 points). TTF is a European price: from February to November, LNG Japan rose 47% and US Henry Hub fell 19%, against 152% for TTF. Crude oil and natural gas bought directly (211000) sit with oil products and are priced by Brent; pricing them by TTF raises the median by 2.0 points and sugar by 7.1.
- **EU electricity for electricity.** The first draft put electricity (BEA 221100) inside the gas category, where it made up 65% to 92% of that category's share, and priced it with TTF. That treated every food industry's whole power bill as moving with spot gas, and it made gas the largest contributor for every food. Electricity is now its own category, priced by Eurostat's index of EU producer prices for electricity, gas and steam supply (D35, domestic market), which rose 26.4% from February to October. Two of its limits are stated on the method page: it covers distribution and generation costs that do not follow fuel prices at all, and it is a European price applied to a US cost structure. US industrial power prices rose about 2% from February to November (BLS WPU0543, 311.307 to 317.785, November provisional). Eurostat publishes about six weeks after the month, so the reference month is October, not November, until the November figure appears.
- **Urea for all fertilizer.** DAP, potash and the World Bank fertilizer index moved differently. Urea is the nitrogen benchmark.
- **US plastics resin PPI for plastics resin.** The input held outside the chain is now resin (325211), the product the index measures; plastics packaging is made inside the chain, so converters' labour and margins are no longer priced as resin. The index is provisional for four months. Eurostat C2016 and C2222 are EU alternatives.
- **US deep sea freight PPI for Red Sea freight.** It covers what US carriers earn on many routes. It is not an Asia to Europe container rate. Drewry and Freightos publish those, but their terms do not allow automated republication.

## 7. Weight sensitivity

`validation/evaluation.json`, October 2026:

| Comparison | Mean absolute difference in the input change | Largest | Rank correlation with measured weights |
|---|---:|---|---:|
| Version 1 ranks (3, 2, 1) instead of measured shares | 25.7 points | beer, 81.7 | 0.14 |
| Equal weights across the five categories | 12.1 points | coffee, 26.3 | undefined: every food gets the same value |

The brief's figure for version 1 reproduces exactly: with Brent at its 15 December daily price and equal weights over each food's listed drivers, the Hormuz input change moves by 12.59 points on average and by 39.92 for tomatoes. The weighting is not a detail: it moves a food's figure by more than most of the differences between foods.

Oil makes the largest contribution for all 59 foods in October 2026, because Brent averaged $123.93, 74.8% above February. By measured share alone, electricity is the largest category for 22 foods, fertilizer for 16, oil products for 16 and plastics resin for 5.

## 8. Country multipliers

On the Hormuz page there are none in version 2. In version 1, raising every multiplier by 20% moved the share by 3.98 points on average. On the Red Sea page, raising every multiplier by 20% moves the assumed share by 0.59 points on average (largest 2.85). Because one multiplier applies to every food in a country, it never changes the order of foods: all 10 countries have the same ordering. The displayed range is rounded outwards to 5 or 10 points for countries with limited or rough data, which dominates small shares: an assumed 1% becomes a range of 0 to 10%.

## 9. Correlation and double counting

The input-output calculation stops at the first purchase of an input held outside the chain, so the gas burnt to make fertilizer counts once, inside fertilizer's price. Version 1 listed some categories twice for one food (rice and canned tuna had two fuel drivers, tomato sauce and beer two gas drivers), and the ranks were added, which raised that category's weight; measured weights remove this. The proxies are themselves correlated (EU electricity follows gas in part), so contributions describe the arithmetic of the index, not separate causes. The transport variant (b) in `calibration/io/` holds freight outside the chain as well; its columns must not be added to the published shares, which already count the diesel lorries burn.

## 10. Ranking stability

- **Over time.** The ranking of foods by input change in June to September 2026 correlates 0.80 to 1.00 with October. In March to May it correlates −0.26 to −0.31. In those months urea was 54% to 82% above February and Brent 46% to 66%, so foods with large fertilizer shares ranked highest (fertilizer made the largest contribution for 18 foods); by October urea was 11% below February and oil was the largest contribution for every food. A food's rank depends on which input happens to be moving.
- **Largest contribution by month.** March and April: oil for 41 foods, fertilizer for 18. May: oil 40, fertilizer 18, plastics resin 1. June: oil 56, plastics resin 3. July: oil 38, fertilizer 16, plastics resin 3, gas 2. August: oil 58, plastics resin 1. September and October: oil for all 59.
- **Across parameter sets.** Measured and version 1 shares rank foods at −0.44. Measured and version 1 weights rank input changes at 0.14.
- **Ties.** 50 of the 59 foods share an industry figure with at least one other food (24 industries in all), so the share cannot separate, for example, beef from lamb or cod from shrimp. The monthly reports name tied foods together ("canned sardines and 4 other foods").

## 11. Missing data and historical comparability

Monthly values are the publisher's monthly figure or the mean of the trading days published. A daily month counts as complete only once a later day has been published or the publisher's usual delay has passed. A month with no observation stays empty and is labelled missing; nothing is carried forward. Of the 23 Hormuz months from February 2025 to December 2026, 21 have every input; November 2026 waits for electricity and December 2026 has only oil so far. Every month is reconstructed with the current parameters from the current vintage of each series. Version 1's daily snapshots used different shares, a different calculation and, for a time, stale cached prices, so they are kept unchanged in the archive and never mixed with version 2 figures.

Publishers revise recent months (BLS for four months). After Tare's first retrieval of a series, every change to a stored value is logged with the date it was detected and the old and new value, so changed values can be traced. The log does not record changes to provisional flags or values before the first retrieval (all `first_seen` dates are empty for the initial load), so it cannot rebuild every earlier vintage.

## 12. Uncertainty

Tare shows no confidence intervals and implies none.

- **Measured shares.** The main uncertainty is the industry match, reported as good, partial or poor, and the age of the tables. Shares rise when inputs become dearer relative to everything else: at constant quantities the share becomes `s(1+g)/(1+s·g)`. As a hypothetical illustration, if chicken's inputs rose 50% relative to all its other costs, its 6.0% share would become about 8.7%.
- **Red Sea shares.** The displayed range is the result if the assumed share is 15% higher or lower, rounded outwards for countries with weaker data. It is a sensitivity check and is labelled as one.

## 13. Scenarios

The escalated and full-closure scenarios replace the reference month's oil, gas and urea prices with assumed ones; where an assumed price is below the reference month's, the reference price is kept. Electricity and plastics resin stay at their reference-month prices, so the scenarios understate how far electricity would move if gas rose that far. Medians across foods: input change +79.4% and +108.4%, full pass-through arithmetic 5.0% and 7.0%. These are assumptions about prices, not forecasts, and the shares do not change between scenarios.

## 14. Basket and swaps

The basket is the average of the measured producer cost shares of the foods chosen, weighted by the shopper's spending. Spending is at shop prices, which include transport and retail margins that differ between foods (for the whole food-at-home basket, the producer-price share is 7.03% and the consumer-price share 6.29%, `calibration/io/consumer_price_shares.csv`), so the result is not the share of the shopper's bill spent on these inputs, and the quiz says so. A single item prints the same share as its card.

Swaps are suggested only within a role, keeping diet labels, at least a fifth and two points lower, between different industries at the same stage of production (farm or food manufacturer), and never with a poor match; equal shares are ordered by the better match, then by the order of the role. Under these rules 2 Hormuz foods get a suggestion: rice to pasta, and butter to cooking oil. A lower share is not a cheaper or healthier choice, and the page says so. Baby formula never gets one.

## 15. Validation against producer prices

Full method and tables: `validation/README.md`. Series-level results, one vote per outcome series, lag 0. The 2026 window ends in October for both panels, the latest month with every input (electricity) and outcome.

| Episode | Outcomes | Realised mean | Full pass-through, measured shares | Full pass-through, version 1 | Error, measured | Error, no change |
|---|---|---:|---:|---:|---:|---:|
| 2021-01 to 2023-06 | EU PPI, 22 series | +34.2% | 3.3 points | 11.1 points | 30.9 | 34.2 |
| 2021-01 to 2023-06 | US PPI, 29 series | +26.4% | 3.4 points | 10.9 points | 23.1 | 26.4 |
| 2026-02 to 2026-10 | EU PPI, 22 series | +0.2% | 2.8 points | 27.2 points | 2.7 | 1.2 |
| 2026-02 to 2026-10 | US PPI, 29 series | −0.1% | 3.0 points | 26.2 points | 6.3 | 6.1 |

**Rank comparisons.** Across all 576 event-window rank correlations (three outcome sets, two episodes, four lags, food and series level, all and good-match foods, every non-constant scheme), 19 reached nominal p < 0.05 with a negative sign and 6 with a positive sign; the smallest p is 0.002 and none survives a Bonferroni correction (threshold 0.00009). These comparisons are heavily dependent: foods share outcome series, lags overlap, and in 2026 the input windows for lags of 6 and 12 months lie mostly before the crisis began. Counting each price series once and leaving those lags out, none of the 204 remaining comparisons reached p < 0.05 (smallest 0.07). With 22 or 29 independent series, a correlation needs to exceed about 0.42 or 0.37 to reach significance, so weaker associations would go undetected. Numerical ties are restored before ranking, and benchmarks that give every food the same prediction (no change, the cross-food mean) are excluded.

**Measured weights over time.** A distributed-lag regression of each series on its food's input index, fitted on 2010 to 2020, was scored on 2021 to 2024 and 2026. This explains history conditionally: it uses the same month's input change and revised prices, so it is not a forecast made with the information available at the time. Every model is scored on the same months, January to October 2026 (the last month with EU electricity). With measured weights, the median monthly error over series in 2026 was 0.381 in the EU against 0.325 for no change, and 0.900 in the US against 0.927 (better for 13 of 29 series). The cumulative error over 2026 was 1.317 against 1.311 (EU) and 3.391 against 3.750 (US, better for 14 of 29 series), and Brent alone did better than either in both (1.079 and 2.224). In 2021 to 2024 the measured-weight model had the lowest median monthly error of all the US models (0.998, against 1.162 for no change and 1.021 for an autoregression); in the EU the autoregression did best (0.661, against 0.731). The event-window test averages each series' predictions before computing the error; the time-series test averages the errors of each food's model, so the two answer slightly different questions.

**Measured weights in the cross-section.** Long-run sensitivities estimated with the measured weights have medians of 0.047 (EU) and 0.111 (US), against median measured shares of 0.069 and 0.073. At series level they rank like the measured shares at Spearman +0.17 (p = 0.45, 22 series, EU) and +0.28 (p = 0.14, 29 series, US). At food level the US figure is +0.46 (p < 0.001, 57 foods), but foods that share an outcome series are not independent, so this overstates the evidence. Part of any such correlation can come from the weights changing the variance of the regressor rather than from pass-through. Sensitivities estimated with the version 1 weights rank like the version 1 shares at +0.06 (EU, p = 0.78) and +0.15 (US, p = 0.43), with medians of 0.029 and 0.059, an order of magnitude below those shares.

**Farm-gate prices.** For EU farm-gate prices, full pass-through with the measured shares came slightly closer than no change at every lag in 2026 (errors 9.7 to 9.9 against 10.1), with only three quarters of data.

These tests have limited power, the outcomes move with crops, wages, margins and currency as well as energy, lag 0 uses prices from the period being explained, and the 2021 to 2023 episode was known when both the version 1 shares and the measured method's proxies were chosen. Neither episode provides convincing evidence that the shares reliably rank later food producer price changes, and the results depend on the specification. The validation gives no robust basis for reading full pass-through arithmetic as a food price forecast.

## 16. Statistical and causal limits

- Tare describes cost structure and observed prices. It does not estimate how much of any price change a disruption caused, and the monthly reports are written from fixed templates that make no causal claims.
- Producer and retail prices are not ground truth for exposure: they respond to many costs at once, with lags, contracts and margins.
- The measured shares are US averages for 2017. Other countries' cost structures differ, and Tare has no measured equivalent.
- The validation used current data vintages, not the data available at each date, and many comparisons; the significance levels quoted are nominal.

## 17. What would improve the model

1. EU input-output tables (FIGARO) or national supply-use tables, to measure European shares.
2. A diesel series (EC Weekly Oil Bulletin) for the oil products category, and a US industrial power price index alongside the EU one.
3. A measured greenhouse share from the Dutch farm accountancy data, for tomatoes, peppers and cucumbers.
4. Pesticides and other farm chemicals (BEA 325320) as a sixth input, with a suitable price series.
5. Freight as a share of import value (OECD ITIC), which would let the Red Sea page measure its shares.
6. Archived data vintages, so validation can respect what was known at each date.
