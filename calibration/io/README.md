# Measured input cost shares from the US input-output tables

This folder replaces hand-set guesses with measured cost structure where the official tables allow it. For each US food industry it reports how much of the industry's output value is, directly and through its whole supply chain, spent on oil products, gas, electricity, fertilizer, plastics resin and freight transport. Run `python -I calibration/io/bea_io_shares.py` (needs numpy, pandas and openpyxl); it downloads the source files into `cache/` (gitignored), checks their SHA-256 hashes and rewrites every output here.

## Sources (retrieved 21 December 2026)

US Bureau of Economic Analysis (BEA), 2017 benchmark input-output accounts, detail level (402 industries and commodities), as distributed in the release of 30 September 2026. The 2017 detail files inside that release are byte-identical to those BEA first published in September 2024.

| File used | Downloaded from |
|---|---|
| `IOUse_After_Redefinitions_PRO_Detail.xlsx` (use table, producers' prices) | `https://apps.bea.gov/industry/release/zip/MAKE-USE-IMPORTS (AFTER REDEFINITIONS).zip` |
| `IOMake_After_Redefinitions_PRO_Detail.xlsx` (make table) | same zip |
| `CxC_TR_Detail.xlsx` (BEA's published commodity-by-commodity total requirements, used only as a check) | `https://apps.bea.gov/industry/release/zip/TOTAL AND DOMESTIC REQUIREMENTS.zip` |
| `PCEBridge_Detail.xlsx` (producers' value, transport costs and trade margins of consumer purchases) | `https://apps.bea.gov/industry/release/xlsx/PCEBridge_Detail.xlsx` |

The method follows BEA's note "Mathematical Derivation of the Total Requirements Tables for Input-Output Analysis" (`https://apps.bea.gov/industry/pdf/TotalRequirementsDerivation.pdf`). Sizes and hashes are in `FILES` at the top of the script; if BEA revises a file the script stops and says so (`--accept-new-files` overrides).

## Method

Tables after redefinitions are used because BEA derives its own requirements tables from them, which makes an exact reconciliation possible.

1. `B = U ĝ⁻¹` (commodity-by-industry input coefficients: use table divided by industry output) and `D = V q̂⁻¹` (market shares: make table divided by commodity output).
2. `A = B D`, the commodity-by-commodity direct requirements matrix (industry technology assumption, as BEA uses). Commodity-by-commodity is used because the shocks are to commodity prices (diesel is diesel whoever refines it) and Tare's foods are products; it is also the form BEA publishes, so it can be checked.
3. Split commodities into an exogenous set X (the input groups below) and the rest N. With unit costs `p_N' = p_X' A_XN + p_N' A_NN + (value added)`, the total (direct plus indirect) cost share of input j in product i is `T = A_XN (I − A_NN)⁻¹`, entry (j, i). Reading: if the price of j rises 10% and every other primary cost stays fixed, the producer price of i rises by 10% × T(j, i). The direct share is `A(j, i)`; `direct_share_industry` in `industry_shares.csv` is the same thing from the industry's own column of B.

Input groups (BEA detail codes): refined petroleum 324110; crude oil and gas extraction 211000; natural gas distribution 221200; electricity 221100; fertilizer 325310; plastics resin 325211; truck 484000; rail 482000; water 483000; air 481000. Plastics are held outside the chain at the resin stage because Tare prices them with the producer price index for plastics material and resin; plastics products (packaging and film 326110, bottles 326160, other plastics 326120, 326130, 326140, 326150, 326190) stay inside the chain, so the energy and resin their makers use reach the other groups. Paper and paperboard packaging (322210, 322220) is reported but kept out of X for the main shares, so that the gas and electricity burnt in paper mills still reaches the food shares; its own share comes from a separate run with paper added to X.

Three variants:

- **(a)** energy, fertilizer and plastics resin exogenous, transport endogenous. Diesel burnt by lorries that carry feed and food counts as fuel. These are the shares Tare uses.
- **(b)** transport exogenous as well. The lorry's diesel is now inside the price of trucking, so it moves from the fuel share to the freight share. For chicken, fuel falls from 2.37% in (a) to 1.67% in (b) and freight is 10.40%. Adding freight to (b)'s fuel would not double count; adding it to (a)'s fuel would, so the freight columns must never be added to the published shares.
- **(p)** plastics products held outside the chain instead of resin, the definition used before 23 December 2026. It is kept only to show what that definition gave (`petrochemical_products` and `total_hormuz_products`): coffee and tea 21.9% plastics and 25.5% in total, seasonings and dressings 13.8% and 17.8%. Those figures price packaging converters' labour and margins as if they moved with resin, which is why the definition was dropped.

`food_shares.csv` has the columns `food_id, bea_code, match_quality, fuel, gas, electricity, fertilizer, petrochemical, total_hormuz, freight_b, water_freight_b`, in percent of the producer price (output value), to 4 decimals. fuel = 324110 + 211000; gas = 221200; electricity = 221100; fertilizer = 325310; petrochemical = 325211 (plastics resin); total_hormuz is the exact sum of the five rounded columns, all from **variant (a)**. freight_b = truck + rail + water + air and water_freight_b = 483000 come from **variant (b)**, and the `_b` suffix is there to stop anyone adding them to the others. `industry_shares.csv` has every component and all three variants for the 39 food-related commodities (farming, fishing, food manufacturing and beverages); `food_mapping.csv` gives the BEA industry, match quality and reason for each of Tare's 59 foods.

**Crude oil and gas extraction (211000).** BEA does not split crude oil from natural gas. Because refineries, gas utilities and power stations are themselves exogenous, crude bought by refineries never enters these shares: the formula stops at the first exogenous input, so there is no double counting inside the model. What remains is 211000 bought directly by other industries in the chain, mostly natural gas and gas liquids such as propane rather than crude. It is 0.09% to 0.67% of output for the mapped food industries (highest for sugar and confectionery). It is counted in fuel and priced with Brent; moving it to gas would shift at most 0.67 points between the two columns and leave total_hormuz unchanged. Pricing it with TTF instead raises the median weighted input change in October 2026 by 2.0 points and sugar's by 7.1 (`validation/evaluation.json`).

## Consumer prices (food at home)

`consumer_price_shares.csv` uses the PCE bridge (NIPA lines 77 to 98, food and non-alcoholic drinks bought for home use, plus beer and other alcohol by commodity). Producers' value is 56% of what households paid in 2017; the rest is transport (1.8%), wholesale (10.4%) and retail (31.4%) margins. Margins are not free of energy: retail margins are costed as food and beverage stores (445000), wholesale as grocery wholesalers (424400) and transport as trucking (484000), each with its own total shares. For the whole basket, total_hormuz is 7.03% of the producer price and 6.29% of the consumer price, so the retail chain dilutes the shares by about a tenth, not by half: shops and wholesalers buy a lot of electricity themselves (2.30% of the producer price, 2.97% of the consumer price). Water freight at the consumer price leaves out the margin part because the bridge does not split transport by mode.

The USDA ERS Food Dollar (2017, food at home: energy 4.4 cents and transportation and storage 6.3 cents per domestic food dollar, from `food-dollar-nominal-data-in-machine-readable-format.zip` at `https://www.ers.usda.gov/data-products/food-dollar-series`) is of the same order as the basket's fuel, gas and electricity (4.9%) and freight (6.1%) at consumer prices, but it measures value added by industry group, not input costs, so it is a rough plausibility check only and is not part of the script.

## Checks (written to `checks.txt` on every run)

- Make and use tables agree on industry output to within $1m.
- Column sums of A are below 1 for every food commodity (largest 0.914). The single exception in the economy is S00102 (other federal government enterprises, 1.354), which has negative value added.
- `(I − BD)⁻¹` reproduces BEA's published total requirements to 5.8e-4 at worst and 9.9e-5 in food columns. The published make and use tables are rounded to whole millions of dollars, which accounts for the gap; BEA's older scrap adjustment of the market shares was tested and fits worse, so it is not applied.
- The partitioned shares were computed a second way from BEA's own published inverse L, using the identity `A_XN (I − A_NN)⁻¹ = L_XX⁻¹ L_XN`; the two agree to 5.9e-5 (0.006 percentage points) in food columns for each variant.
- The total share is at least the direct share in all 1,560 rows of `industry_shares.csv`.
- All 59 Tare foods are mapped, and no unknown ids.

## Limitations

- **US, 2017.** Cost structure and prices are those of the US economy in 2017. A share measured at 2017 prices understates the share at much higher input prices: if an input's price multiplies by k with quantities fixed, its share becomes s·k / (1 + s·(k − 1)).
- **Producer prices.** Shares are of output value at the factory or farm gate. The consumer-price file shows the dilution by trade margins.
- **Industry averages, not foods.** Many foods share one industry (beef, pork and lamb; all seafood; all field vegetables). `food_mapping.csv` grades 10 foods good, 39 partial and 10 poor, with the rules written at the top of `bea_io_shares.py`. The poor matches are tomatoes, peppers and cucumbers (US field vegetables, which carry no heated-greenhouse gas), lentils, chickpeas, beans and quinoa (grain farming is dominated by maize and wheat, so the fertilizer share is too high for them), bananas and olive oil (mostly imported into the US) and tofu (no soy food industry at this level of detail).
- **Imports.** Use tables include imported inputs, which is right for cost shares, but the inverse assumes imported goods were made with the US cost structure. Ocean freight on imports is part of the imported goods' value, not a purchase of water transport, so `water_freight` covers only freight bought by US industries and is not a measure of exposure to the Red Sea route.
- **Linear and fixed.** No substitution, no change in margins and no pass-through lags; a share is a first-order sensitivity.
- **Transport groups.** Air (481000) and rail include passenger travel bought by businesses, so they overstate freight slightly. Pipelines, couriers and warehousing are not in freight.
- **Plastics resin.** Coffee and tea have the largest resin share (5.9% of output). Almost all of it reaches them through the plastics products they buy, perhaps single-serve capsules (resin bought directly is 0.01%), so the share is the resin content of that packaging as BEA's tables record it, and it is worth checking against capsule and jar packaging.
