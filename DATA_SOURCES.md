# Data sources

Tare reads seven published price series. `config/series.json` defines each one (publisher, identifier, unit, routes, publication lag and validation limits), and `scripts/refresh.py` retrieves them every day at 06:00 UTC. This page describes what each series is, how it is fetched and checked, and what it does not measure. The cost shares are documented in [CALIBRATION.md](CALIBRATION.md).

## The series

| Key | Used for | Series | Publisher | Unit | Frequency | Typical lag |
|---|---|---|---|---|---|---|
| `brent` | Oil products (Hormuz) | Brent crude, spot, Europe (DCOILBRENTEU) | US Energy Information Administration, via FRED | US dollars per barrel | daily | 1 to 8 days (EIA publishes weekly, on Wednesdays) |
| `gas` | Gas (Hormuz) | Natural gas, Europe (TTF) | World Bank, Commodity Price Data (Pink Sheet) | US dollars per million Btu | monthly | about 2 days (second business day of the month) |
| `fertilizer_index` | Fertilizer (Hormuz) | Fertilizer price index: world export prices of nitrogen, phosphate, potash and phosphate rock fertilizers, weighted 41.3, 21.7, 20.1 and 16.9% by developing countries' export values in 2002 to 2004 | World Bank, Pink Sheet (Monthly Indices sheet) | index, 2010 = 100 | monthly | about 2 days |
| `urea` | Fertilizer comparison (Hormuz) | Urea, prilled, spot, f.o.b. Middle East | World Bank, Pink Sheet | US dollars per tonne | monthly | about 2 days |
| `electricity` | Electricity (Hormuz) | Producer prices in industry, domestic market: electricity, gas, steam and air conditioning supply (sts_inppd_m, NACE D35, EU27, not seasonally adjusted) | Eurostat | index, 2021 = 100 | monthly | about 38 days |
| `plastics` | Plastics resin (Hormuz) | PPI by industry: plastics material and resin manufacturing (PCU325211325211) | US Bureau of Labor Statistics | index, December 1980 = 100 | monthly | about 15 days, then four months of revisions |
| `ocean_freight` | Freight (Red Sea) | PPI by industry: deep sea freight transportation (PCU483111483111) | US Bureau of Labor Statistics | index, June 1988 = 100 | monthly | about 15 days, then four months of revisions |

Links: [DCOILBRENTEU](https://fred.stlouisfed.org/series/DCOILBRENTEU), [World Bank commodity markets](https://www.worldbank.org/en/research/commodity-markets), [sts_inppd_m](https://ec.europa.eu/eurostat/databrowser/view/sts_inppd_m/default/table), [PCU325211325211](https://fred.stlouisfed.org/series/PCU325211325211), [PCU483111483111](https://fred.stlouisfed.org/series/PCU483111483111).

The lags above come from each publisher's release calendar or release stamps, checked on 21 December 2026: EIA's spot price release of 16 December ran to 15 December; BLS released November 2026 producer prices on 15 December and schedules December for 14 January 2027; the World Bank workbook dated 2 December 2026 carried November. Eurostat's index carried October 2026 on 23 December 2026; November follows in January. `config/series.json` adds a grace period to each lag before a series counts as late.

Terms of use differ by publisher and should be rechecked before any change in how Tare republishes the data. BLS and EIA data are US government works. FRED republishes them under its own terms of use. The World Bank publishes the Pink Sheet in its open data catalogue. Eurostat allows reuse of its data with acknowledgement of the source, under the European Commission's reuse policy (Decision 2011/833/EU). Tare republishes monthly values and short daily histories with attribution and a link to each source.

## How each series is fetched

Routes are tried in order until one passes validation. A response that fails validation falls through to the next route. If every valid response is late, the one with the newest period is kept (on a tie, the earlier route), and the series is marked late.

| Key | Routes, in order |
|---|---|
| `brent` | FRED API (only when `FRED_API_KEY` is set), FRED CSV download, FRED HTML data table |
| `gas`, `urea` | World Bank monthly workbook (`CMO-Historical-Data-Monthly.xlsx`, found from the commodity markets page), Monthly Prices sheet, column found by its name and checked against its unit |
| `fertilizer_index` | The same workbook, downloaded once per run, Monthly Indices sheet: the one column headed "Fertilizers" (the route fails if there is none or more than one) |
| `electricity` | Eurostat dissemination API (JSON-stat, one series per request; keeps Eurostat's provisional and estimated flags) |
| `plastics`, `ocean_freight` | BLS public API v2 (keeps the provisional flags), then the three FRED routes |

Without a key the BLS API serves at most ten years per request, so a longer series is requested in ten-year windows from the newest year back and the windows are joined. A FRED table that lists one date twice with different values is rejected.

Requests carry the User-Agent `tare-data-refresh/2 (+https://github.com/prismatic-labs/tare)` and no personal details. The FRED key is never written to logs or files.

The FRED HTML table is the most fragile route: most daily Brent rows sit in an embedded block of the page, so a change to FRED's page format would break it. It is the last resort. EIA's own spreadsheet (`RBRTEd.xls`) agreed with FRED on all 1,001 observations since January 2023 and would be a sturdier fallback.

## Validation

`scripts/observations.py` checks every response before it can replace the stored series. A response is **rejected**, and the stored observations kept, when it has:

- a malformed row or period, a repeated period, a non-numeric value, a period in the future, or a monthly value for a month that has not ended;
- a value outside the plausible range in `config/series.json` (for example 10 to 500 dollars for Brent), which usually means the unit changed;
- lost any observation already stored since the series start (a truncated response);
- revised a stored value by more than 15% of its old value.

It produces a **warning**, published but flagged, when consecutive observations move by more than the series' `max_step_pct`, or when a past month has fewer daily Brent prices than `min_days_per_month` (15).

A series is **late** when its latest observation is older than the publication lag plus the grace period allows. Each series' `valid_through` date in `data/health.json` says when the next observation becomes late.

## What is stored

`data/observations.json` keeps, for every series: every observation, the periods the publisher marks as provisional, when each period was first seen, the last retrieval attempt and the last successful one, the last time a new period arrived, the route used, a status (`new`, `revised`, `unchanged`, `failed` or `rejected`) and the messages behind it. A retrieval that brings nothing new is recorded as a retrieval, not as a new observation. Every revision to a stored value is appended to `data/revisions.json` with the date it was detected.

**Provisional values.** BLS and Eurostat mark the values they may still revise, and Tare stores those flags. FRED does not report them, so when a FRED route is used for a BLS series, the latest `provisional_months` periods (four) are marked provisional instead. Provisional months are shown and used, and labelled as provisional.

`data/health.json` is the machine-readable health report: for each series the latest period, status, lag, `publication_lag_days`, `grace_days` and `valid_through`, and the Brent cross-check.

## Refresh outcomes

| Situation | What happens |
|---|---|
| Every series retrieved and valid | Build, commit to the `data` branch, deploy if the code is still the latest `main` |
| Some series failed, were rejected or are late | The stored values are used and labelled as cached or late on the site; the Actions run shows a `::warning` for each and a step summary that starts "Published with cached or late data for …" |
| No series retrieved at all | `refresh.py` exits with code 2; nothing is committed or deployed, and the last published site stays up with its own dates |

## Monthly values

Daily Brent prices become a monthly mean of the trading days published. A month that has ended, has at least 15 trading days and is settled (EIA has published a later day, or the usual lag plus grace has passed) is **observed**; otherwise it is **partial**. Monthly series are **observed**, or **provisional** while the publisher may still revise them. A month with no observation is **missing**. Nothing is interpolated or carried forward.

## Cross-check

The monthly mean of the daily EIA Brent prices is compared with the World Bank's monthly Brent (which uses a different underlying source). On 21 December 2026 the largest gap over 12 months was 2.6%, in April 2026, against a tolerance of 5%. The two series should not be mixed.

## What the proxies miss

- **Brent is crude oil, and farms, lorries and boats burn diesel.** From February to November 2026, New York Harbor ultra-low-sulphur diesel rose 67% and EU diesel before tax (EC Weekly Oil Bulletin) 62%, against 35% for the Brent monthly mean. The oil contribution is understated.
- **TTF is a European gas price.** Over the same months LNG Japan rose 47% and US Henry Hub fell 19%, against 152% for TTF.
- **The electricity index is a European producer price.** It covers electricity, gas and steam supply on the domestic market, including network and other costs that do not follow fuel prices, and it is applied to a US cost structure. US industrial power prices rose about 2% from February to November 2026 (BLS WPU0543, 311.307 to 317.785, November provisional), against 26.4% for the EU index from February to October. Eurostat publishes about six weeks after the month, which is why the Hormuz reference month is usually two months back.
- **The fertilizer index is a world export price with old weights.** Its weights reflect what developing countries exported in 2002 to 2004, not what US farms buy. From February to November 2026 it fell 3.5%, while urea fell 12%, DAP rose 24% (626.5 to 779.8 dollars a tonne) and potassium chloride fell 5% (372.5 to 354.3). The US producer price index for nitrogenous fertilizer (PCU325311325311) rose 7%. Urea, the nitrogen fertilizer most directly exposed to the strait, is kept on the page as a comparison.
- **The plastics index is a US producer price.** Eurostat's EU indices for plastics in primary forms (C2016) and plastic packaging (C2222) are about 50 days later and partly imputed.
- **The freight index is not an Asia to Europe container rate.** It covers what US deep sea freight carriers charge on all routes, and it moves less than spot indices. Drewry's World Container Index and Freightos FBX publish Asia to Europe rates, but neither licenses automated republication, and their history is not openly available. Since November 2023 the US index has risen 48.3%.

## Candidates checked and not used yet

| Candidate | Why it would help | Status |
|---|---|---|
| EC Weekly Oil Bulletin, EU diesel without taxes | European diesel, official, weekly, one stable spreadsheet | Recommended for a future fuel series |
| EIA ultra-low-sulphur diesel spot (New York Harbor, US Gulf Coast) | US diesel, keyless spreadsheets | Alternative |
| World Bank LNG Japan | Asian gas importers | The latest two months are World Bank estimates |
| World Bank DAP, potassium chloride | Single fertilizers | Alternative (the fertilizer index is used, and urea is shown for comparison) |
| BLS PPI nitrogenous fertilizer, plastic packaging film, bottles | Closer to the inputs bought | Alternative |
| BLS PPI industrial electric power (WPU0543) | US electricity prices | Alternative, for a US electricity series alongside the EU one |
| Eurostat services producer prices, water transport (sts_sepp_q, H50) | A European freight measure | Quarterly, 3 to 6 months late, includes passengers |
| Kiel Trade Indicator ship counts, IMF PortWatch | Red Sea traffic as context | No licence statement found (Kiel); shared rate limit (PortWatch) |
| Drewry WCI, Freightos FBX, Shanghai SCFI | Asia to Europe container rates | Proprietary: cite dated figures in text only |

The checks behind this table were run on 21 and 22 December 2026 from downloaded files and API responses.

## Deploying code over newer data

The `data` branch holds what the scheduled refresh stored, and the copy of `data/` on `main` is only as recent as its last commit. Before every build, `scripts/overlay_data.py` brings the branch into the build. `observations.json` is merged series by series and period by period: every period either side holds is kept, and where both hold one, the value retrieved later wins (the branch on a tie). If the two values differ by more than the revision limit and the revision log does not explain the change, the overlay stops with an error and nothing is deployed. `revisions.json` is the union of both logs. A code deploy therefore cannot replace newer data with older data. Both workflows share one concurrency group, and each deploys only if its commit is still the latest `main`. `scripts/simulate_deploy.py` rehearses the whole sequence on a copy of the live `data` branch, including the first deploy of version 2 over the version 1 files.
