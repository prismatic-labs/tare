# Calibration

Version 1 of Tare set each food's exposure share by hand. Version 2 replaces those values on the Hormuz page with cost shares measured from official input-output tables, and checks them against independent cost evidence. This page describes the files, the method, the results and what is still unmeasured.

## Files

| File | What it holds |
|---|---|
| `calibration/sources.json` | The source registry: every publication or dataset used, with publisher, year, URL, date accessed and notes |
| `calibration/evidence.csv` | 153 independent cost observations (farm cost shares, food dollar shares, farm-to-retail spreads, fishing costs, shipping elasticities), each with its source, table or page, derivation and limitations |
| `calibration/io/bea_io_shares.py` | Downloads the BEA tables, checks their hashes and computes the shares |
| `calibration/io/industry_shares.csv` | Every component and all three variants for 39 US food-related industries |
| `calibration/io/food_mapping.csv` | The BEA industry chosen for each of Tare's 59 foods, the match quality and the reason |
| `calibration/io/food_shares.csv` | The shares Tare uses, per food |
| `calibration/io/consumer_price_shares.csv` | The same shares after retail, wholesale and transport margins |
| `calibration/io/checks.txt` | Reconciliation checks written on every run |
| `calibration/apply_io_shares.py` | Writes the shares into `config/hormuz.json`; `--check` fails if the config is out of date |

Each evidence row has a status:

- **observed:** read directly from a survey or account for that year;
- **estimated:** produced by the publisher from a model or by indexing an earlier survey (for example ERS cost estimates between survey years), or derived by Tare from published figures with the derivation written out;
- **assumed:** not measured. There are no assumed rows in the evidence file; the Red Sea shares, which are assumptions, live in `config/red-sea.json` and are labelled as assumed on the site.

Of the 153 rows, 48 are observed and 105 estimated.

## Method

The full method, with every BEA code, is in [calibration/io/README.md](calibration/io/README.md). In short:

1. From the BEA 2017 benchmark use and make tables (detail level, 402 commodities, after redefinitions, producers' prices), build the commodity-by-commodity direct requirements matrix `A = B D`, with the industry technology assumption BEA uses.
2. Treat refined petroleum and crude oil and gas extraction (oil products), gas distribution (gas), electricity, fertilizer and plastics resin as exogenous inputs X, and everything else as N. Plastics are held outside the chain at the resin stage, the stage Tare's price series measures, so packaging makers' own labour and margins are not priced as if they moved with resin.
3. The total cost share of input *j* in product *i*, directly and through the whole supply chain, is entry (*j*, *i*) of `A_XN (I − A_NN)^-1`. If the price of *j* rises 10% and nothing else changes, the producer price of *i* rises by 10% times that share.
4. Map each of Tare's foods to the closest BEA industry and record the match as good, partial or poor.

The calculation stops at the first exogenous input, so diesel used to make fertilizer counts once, inside fertilizer. Tare's inverse reproduces BEA's published total requirements to 9.9e-5 in food columns, and a second route through BEA's own inverse agrees to 5.9e-5 or better for each variant.

Run it again with:

```
python3 -I calibration/io/bea_io_shares.py     # needs numpy, pandas, openpyxl; caches downloads in calibration/io/cache (gitignored)
python3 calibration/apply_io_shares.py          # writes cost_share into config/hormuz.json
python3 calibration/apply_io_shares.py --check  # CI runs this
```

## Results

Measured shares of the US producer price, all 59 foods:

| | Lowest | Median | Highest |
|---|---:|---:|---:|
| Oil products | 1.4% | 2.3% | 6.3% |
| Gas | 0.2% | 0.4% | 0.8% |
| Electricity | 1.5% | 2.3% | 3.2% |
| Fertilizer | 0.1% | 0.9% | 7.9% |
| Plastics resin | 0.2% | 0.5% | 5.9% (coffee) |
| Total | 4.7% (seafood) | 6.9% | 16.9% (pulses and quinoa) |

Each share is stored to four decimals and the total is the exact sum of the five stored parts, so the parts on the site always add up to the total.

The version 1 shares ran from 12% to 65% (median 38%). For the 49 foods with a good or partial match, the version 1 share was 1.1 to 13.9 times the measured one, with a median of 5.8. The two orders of foods have a moderate negative association: Spearman −0.44 across all 59 foods and −0.39 across the 49. The version 1 values are consistent with counting the share of cost in activities that use the inputs (feed, for example) rather than the share spent on the inputs themselves.

An earlier draft of version 2 held plastics products (BEA 3261xx) outside the chain. It gave coffee 25.6% and mayonnaise 17.8%, mostly packaging converters' value added. That definition is kept as variant p in `calibration/io/` for comparison; at October 2026 prices it would change the median weighted input change from +39.8% to +35.5% (`validation/evaluation.json`).

The 59 foods map to 24 industries, and 50 foods share an industry figure with at least one other food. Each match is graded by rules written at the top of `calibration/io/bea_io_shares.py` and checked by `tests/test_calibration.py`:

- **good:** the food is the main product of the BEA commodity, made in the US with the technology the commodity describes, and no input of uncertain relevance dominates its share;
- **partial:** the food is one of several pooled products, or it differs from the main product in technology, packaging or origin, or one input of uncertain relevance dominates the share;
- **poor:** the food is a minor or absent product of the commodity, or it is made with a technology the commodity lacks.

Matches are good for 10 foods, partial for 39 and poor for 10: tomatoes, peppers and cucumbers (US field vegetables, with no heated glass), lentils, chickpeas and beans (grain farming, dominated by maize and wheat, which use far more nitrogen than pulses), quinoa (barely grown in the US), bananas and olive oil (mostly imported into the US) and tofu (no soy food industry at BEA's detail level, so the residual "all other food manufacturing"). Foods measured with the same industry for the same reason get the same grade. The site does not suggest a swap to or from a poor match.

## Comparison with independent evidence

`MODEL_EVALUATION.md` section 4 compares the 12 calibration foods with the evidence rows. In summary:

- Direct energy shares on farms are low single digits: fuel, lube and electricity are 2.5% to 3.5% of US cow-calf costs and 2.7% to 3.3% of US dairy costs; heating and electricity are 3% of Dutch broiler farm costs.
- The USDA food dollar puts the value added by energy industries at 2.6 to 5.8 cents per dollar of US retail food spending, depending on the food group.
- Fertilizer is the largest input share for crops: 9% to 10% of US soybean costs and 12% to 18% of US rice costs.
- The exception is heated greenhouse vegetables: energy was 16% to 26% of the costs of the average Dutch glasshouse farm from 2002 to 2020, and 40% for glasshouse vegetable farms in 2022, before income from selling heat and power. BEA's vegetable farming industry has no heated glass, so the measured share for tomatoes (11.1%) is probably too low for greenhouse produce, and tomatoes are graded poor.

None of these sources measures the same thing as Tare's share, so they are checks on size rather than replacements.

## Is the exposure percentage defensible?

As a measured cost share with a stated industry, year and country, yes. As the version 1 hand-set figure, no. The site now shows the measured share to one decimal, with the BEA industry, the match quality and a note that foods made by the same industry share a figure. It shows no range, because the main uncertainty is whether the industry represents the food, which a symmetric range would misdescribe.

## What remains unmeasured

- **Countries other than the US.** The shares describe the US economy in 2017. EU input-output tables (FIGARO) or national supply-use tables would give European shares.
- **Price levels.** A share measured at 2017 prices understates the share after a large price rise: with quantities fixed, a share *s* whose input price rises by a factor *k* becomes `s·k / (1 + s·(k − 1))`.
- **The Red Sea shares.** No source measures the share of a food's cost that depends on the Suez route. Freight as a share of import value (OECD International Transport and Insurance Costs) would be the place to start.
- **Single foods within an industry.** Beef, pork and lamb share one figure, as do all seafood and all field vegetables.
- **Coffee and mayonnaise.** Their resin shares (5.9% and 4.4%) reach them almost entirely through the packaging they buy and should be checked against capsule and jar packaging before they are relied on.
- **Pesticides and other farm chemicals** (BEA 325320) stay inside the chain, so their own price is not followed.
- **Electricity outside Europe.** Electricity is priced with an EU producer price index. US industrial power prices rose far less over 2026 (about 2% from February to November, BLS WPU0543), so with US prices the electricity contribution would be much smaller.
