/*
 * tare.js: renders hormuz.html and red-sea.html. Each page sets window.TARE_PAGE.
 * All numbers come from model.js and data/*.json, which scripts/build.py writes.
 */
(function () {
  'use strict';

  const T = window.Tare;
  const PAGE = window.TARE_PAGE;
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const track = path => window.goatcounter && window.goatcounter.count && window.goatcounter.count({ path, title: path, event: true });
  const PHONE = window.matchMedia('(max-width: 640px)');
  const FIRST_ON_PHONE = 12;

  const CATEGORIES = { meat: 'Meat', seafood: 'Fish and seafood', dairy: 'Dairy and eggs', grains: 'Grains and bread', produce: 'Fruit and vegetables', packaged: 'Packaged food and drinks', staples: 'Pulses and staples' };
  const SERIES_LABEL = { brent: 'Oil', gas: 'Gas', electricity: 'Electricity', fertilizer_index: 'Fertilizer', urea: 'Urea', plastics: 'Plastics resin', ocean_freight: 'Ocean freight' };
  // Both fertilizer prices share a colour; the one not in use is drawn dashed.
  const SERIES_COLOR = { brent: 'var(--brent)', gas: 'var(--gas)', electricity: 'var(--electricity)', fertilizer_index: 'var(--fertilizer)', urea: 'var(--fertilizer)', plastics: 'var(--plastics)', ocean_freight: 'var(--brent)' };
  const CATEGORY_LABEL = { fuel: 'Oil products', gas: 'Gas', electricity: 'Electricity', fertilizer: 'Fertilizer', petrochemical: 'Plastics resin' };
  const FERTILIZER_NAME = { index: 'World Bank fertilizer index', urea: 'Middle East urea' };
  const FERTILIZER_PHRASE = { index: 'the World Bank fertilizer index', urea: 'Middle East urea' };
  const INPUT_LIST = 'oil products, gas, electricity, fertilizer and plastics resin';
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const COMPLETE = new Set(['observed', 'provisional']);

  const state = { data: null, history: null, reports: [], country: null, query: '', category: 'all', diet: 'all', scenario: 'current', fertilizer: 'index', tab: 'foods', showAll: false, open: null };
  let MEASURED = false;

  const countryByCode = code => state.data.countries.find(c => c.code === code);
  const exposureOf = (food, country) => T.exposure(food, country || state.country, state.data.share_uncertainty_pct);
  // Changes per input category for a scenario, with fertilizer priced by the chosen option.
  const changesFor = (scenario = state.scenario, fertilizer = state.fertilizer) =>
    (fertilizer !== 'index' && state.data['changes_' + fertilizer] || state.data.changes)[scenario];
  const changeOf = (food, scenario) => PAGE.hasInputs ? T.inputChange(food, changesFor(scenario || state.scenario)) : null;

  function formatPeriod(p) {
    const [y, m, d] = p.split('-').map(Number);
    return (d ? d + ' ' : '') + MONTHS[m - 1] + ' ' + y;
  }
  const shortMonth = iso => MONTHS[Number(iso.slice(5, 7)) - 1].slice(0, 3);
  const monthLabel = iso => `${shortMonth(iso)} ${iso.slice(0, 4)}`;
  const one = v => T.fixed(v, 1);

  /* Without a shared country, use the saved preference or browser language. */
  function detectCountry() {
    let saved = null;
    try { saved = localStorage.getItem('tare-country'); } catch (e) { /* storage blocked */ }
    if (saved && countryByCode(saved)) return countryByCode(saved);
    const byLanguage = { it: 'IT', de: 'DE', fr: 'FR', ja: 'JP', ko: 'KR', fil: 'PH', tl: 'PH', hi: 'IN', bn: 'IN', si: 'LK', ta: 'LK', th: 'TH' };
    for (const lang of navigator.languages || [navigator.language || 'en']) {
      const [base, region] = lang.split('-');
      const hit = countryByCode((region || '').toUpperCase()) || countryByCode(byLanguage[base]);
      if (hit) return hit;
    }
    return state.data.countries[0];
  }

  /* Shared pieces */
  const AXIS = '<span class="axis" aria-hidden="true">' + [0, 25, 50, 75, 100].map(t => `<span style="left:${t}%">${t}${t === 100 ? '%' : ''}</span>`).join('') + '</span>';

  const shareLabel = e => e.measured ? one(e.raw) + '%' : e.raw < 1 ? '<1%' : e.pct + '%';
  const rangeText = e => e.measured ? '' : `, range ${e.low} to ${e.high}%`;
  const bar = e => `<span class="bar" aria-hidden="true"><span class="fill" style="width:${e.raw ?? e.pct}%"></span>${e.measured ? '' : `<span class="range" style="left:${e.low}%;width:${e.high - e.low}%"></span>`}</span>`;

  /* Monthly history: the modelled change for one food, only in months where every input it uses is complete. */
  function foodMonths(food, fertilizer = state.fertilizer) {
    const h = state.history;
    if (!h || !PAGE.hasInputs) return null;
    const keys = Object.values(T.categorySeries(fertilizer));
    return h.months.map((m, i) => {
      if (!keys.every(k => h.inputs[k] && COMPLETE.has(h.inputs[k].status[i]))) return null;
      const row = Object.fromEntries(keys.map(k => [k, h.inputs[k].change_pct[i]]));
      return T.monthlyInputChange(food, row, fertilizer);
    });
  }

  const fertilizerOptions = () => PAGE.hasInputs && state.data.changes_urea ? Object.keys(T.FERTILIZER_SERIES) : ['index'];
  const otherFertilizer = () => fertilizerOptions().find(o => o !== state.fertilizer) || null;

  /* Sparklines run from the baseline month to the reference month. */
  function sparkMonths(food, fertilizer) {
    const all = foodMonths(food, fertilizer);
    if (!all) return null;
    const m = state.history.months;
    return all.slice(m.indexOf(state.data.baseline_month), m.indexOf(state.data.reference_month) + 1);
  }

  /* One vertical scale for every food and both fertilizer prices, so a taller line is a larger change. */
  let sparkScale = null;
  function sparkRange() {
    if (sparkScale && sparkScale.history === state.history) return sparkScale;
    const known = state.data.foods.flatMap(f => fertilizerOptions().flatMap(o => sparkMonths(f, o) || [])).filter(v => v != null);
    sparkScale = { history: state.history, lo: Math.min(0, ...known), hi: Math.max(0, ...known) };
    return sparkScale;
  }

  function sparkline(food) {
    if (state.scenario !== 'current') return '';
    const values = sparkMonths(food, state.fertilizer);
    if (!values || values.filter(v => v != null).length < 2) return '';
    const other = otherFertilizer();
    const alt = other ? sparkMonths(food, other) : null;
    const { lo, hi } = sparkRange(), span = hi - lo || 1;
    const W = 126, H = 40, pad = 2;
    const x = i => pad + (i / (values.length - 1)) * (W - 2 * pad);
    const y = v => pad + (1 - (v - lo) / span) * (H - 2 * pad);
    const points = vs => vs.map((v, i) => v == null ? null : x(i).toFixed(1) + ',' + y(v).toFixed(1)).filter(Boolean).join(' ');
    return `<svg class="spark" width="${W}" height="${H}" aria-hidden="true"><line class="spark-zero" x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}"/>` +
      (alt ? `<polyline class="spark-alt" points="${points(alt)}"/>` : '') +
      `<polyline class="spark-line" points="${points(values)}"/></svg>`;
  }

  function mainInputs(food) {
    if (!PAGE.hasInputs) return food.route;
    const w = T.categoryWeights(food);
    return Object.entries(w).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k]) => CATEGORY_LABEL[k]).join(', ');
  }

  function foodRow(food) {
    const e = exposureOf(food);
    const change = changeOf(food);
    const since = state.scenario === 'current' ? ` since ${shortMonth(state.data.baseline_month)}` : ' in this scenario';
    return `<li><a class="row" href="#${food.id}">
      <span class="row-name"><span class="emoji" aria-hidden="true">${food.emoji}</span>${esc(food.name)}</span>
      ${bar(e)}<span class="row-pct">${esc(shareLabel(e))}<span class="sr-only"> ${esc(PAGE.shareSr)}${rangeText(e)}</span></span>
      <span class="row-inputs">${esc(mainInputs(food))}</span>
      ${change == null ? '' : `<span class="row-change"><span>${PHONE.matches ? 'Input prices ' : ''}${T.signed(change)}${PHONE.matches ? since : ''}</span>${sparkline(food)}</span>`}
    </a></li>`;
  }

  const rowHead = () => `<div class="row-head" aria-hidden="true">
      <span>Food</span><span>${esc(PAGE.shareHead)}${AXIS}</span><span></span>
      <span class="head-inputs">${PAGE.hasInputs ? 'Largest inputs' : 'What uses the route'}</span>
      ${PAGE.hasInputs ? `<span>${state.scenario === 'current' ? `Price of those inputs, ${shortMonth(state.data.baseline_month)} to ${monthLabel(state.data.reference_month)}${otherFertilizer() ? `. Dashed: with ${FERTILIZER_PHRASE[otherFertilizer()]}` : ''}` : 'Price of those inputs in this scenario'}</span>` : ''}
    </div>`;

  /* Tab: foods */
  function filtered() {
    const q = state.query.trim().toLowerCase();
    return state.data.foods.filter(f =>
      (state.category === 'all' || f.category === state.category) &&
      (state.diet === 'all' || (state.diet === 'pescatarian' ? f.category !== 'meat' : f.dietary.includes(state.diet))) &&
      (!q || f.name.toLowerCase().includes(q) || (f.route || mainInputs(f)).toLowerCase().includes(q))
    ).sort((a, b) => exposureOf(b).raw - exposureOf(a).raw || a.name.localeCompare(b.name));
  }

  function renderFoods() {
    const foods = filtered();
    if (!foods.length) return '<p class="empty">No food matches that search. Clear the search box or change a filter.</p>';
    const cut = PHONE.matches && !state.showAll && foods.length > FIRST_ON_PHONE;
    return rowHead() + `<ul class="rows">${(cut ? foods.slice(0, FIRST_ON_PHONE) : foods).map(foodRow).join('')}</ul>` +
      (cut ? `<p class="more"><button class="more-button" id="show-all">Show all ${foods.length} foods</button></p>` : '');
  }

  /* Tab: compare foods with the same use */
  function renderCompare() {
    const allowed = new Set(filtered().map(f => f.id));
    const groups = T.ROLES.map(role => {
      const ids = [...new Set(Object.values(role.kinds).flat())].filter(id => allowed.has(id));
      const foods = ids.map(id => state.data.foods.find(f => f.id === id)).sort((a, b) => exposureOf(a).raw - exposureOf(b).raw);
      return foods.length < 2 ? '' : `<section class="group"><h2>${role.label}</h2><ul class="rows">${foods.map(foodRow).join('')}</ul></section>`;
    }).join('');
    return groups || '<p class="empty">No group has two foods left with these filters.</p>';
  }

  /* Tab: countries (hand-set shares only) */
  function renderCountries() {
    const foods = state.data.foods;
    const rows = state.data.countries.map(c => {
      const es = foods.map(f => exposureOf(f, c));
      const mean = k => es.reduce((s, e) => s + e[k], 0) / es.length;
      return { c, raw: mean('raw'), pct: Math.round(mean('raw')), low: Math.floor(mean('low')), high: Math.ceil(mean('high')) };
    }).sort((a, b) => b.pct - a.pct || a.c.name.localeCompare(b.c.name));
    const cols = PAGE.countryColumns;
    return `<div class="country-rows cols-${cols.length}"><div class="row-head" aria-hidden="true"><span>Country</span><span>Average assumed share, all ${foods.length} foods${AXIS}</span><span></span>${cols.map(x => `<span class="num">${x.label}</span>`).join('')}</div>
      <ul class="rows">${rows.map(r => `<li><button class="row" data-country="${r.c.code}" aria-pressed="${r.c.code === state.country.code}">
        <span class="row-name">${esc(r.c.name)}</span>${bar(r)}<span class="row-pct">${esc(shareLabel(r))}</span>
        ${cols.map(x => `<span class="num">${r.c[x.key]}%</span>`).join('')}</button></li>`).join('')}</ul></div>`;
  }

  const LEDES = () => ({
    foods: `<p class="lede">${PAGE.lede}</p>`,
    compare: `<p class="lede">${MEASURED ? 'Foods that do the same job in a meal, lowest measured share first. Foods measured with the same US industry share one figure, so they cannot be told apart.' : 'Foods that do the same job in a meal, lowest assumed share first.'}</p>`,
    countries: `<p class="lede">${PAGE.countryLede}</p>`,
  });

  function notices() {
    const d = state.data;
    const out = [];
    const age = Math.floor((Date.now() - new Date(d.last_updated)) / 864e5);
    const today = new Date().toISOString().slice(0, 10);
    const late = d.inputs.filter(i => i.valid_through && today > i.valid_through);
    if (age > 5) out.push(`Sources were last retrieved ${age} days ago, on ${formatPeriod(d.last_updated)}.`);
    if (d.stale_sources.length) out.push(`The last retrieval could not update ${d.stale_sources.map(k => SERIES_LABEL[k].toLowerCase()).join(' and ')}, so the stored values are shown.`);
    if (late.length) out.push(`Older than its publisher's usual schedule: ${late.map(i => `${esc(i.label)} (latest ${formatPeriod(i.observed_through)})`).join(', ')}.`);
    return out.map(t => `<p class="notice">${t}</p>`).join('');
  }

  function render() {
    const d = state.data;
    document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === state.tab)));
    $('filters').hidden = state.tab === 'countries';
    const sc = d.scenarios[state.scenario];
    const note = !sc || state.tab === 'countries' ? '' :
      `<p class="scenario-note"><strong>${esc(sc.label)}.</strong> ${esc(sc.basis)} The cost shares stay the same in every scenario. Only the assumed input prices change, and no price is set below its ${formatPeriod(d.reference_month)} level.</p>`;
    const body = { foods: renderFoods, compare: renderCompare, countries: renderCountries }[state.tab]();
    $('view').classList.toggle('no-change', !PAGE.hasInputs);
    $('view').innerHTML = LEDES()[state.tab] + note + notices() + body;
    if (!MEASURED) {
      $('country-note').textContent = {
        high: '', medium: `Local data for ${state.country.name} is limited, so ranges are rounded to 5 points.`,
        low: `Figures for ${state.country.name} are rough, so ranges are rounded to 10 points.` }[state.country.data_confidence];
    }
  }

  const pct = v => v == null ? 'None' : T.signedInput(v);

  function monthlyTable(food) {
    const h = state.history;
    if (!h) return '';
    const keys = Object.keys(h.inputs);
    const values = food ? foodMonths(food) : null;
    const flag = s => s === 'provisional' ? ' <abbr title="Provisional: the publisher may revise it">p</abbr>' : s === 'partial' ? ' <abbr title="Incomplete month">i</abbr>' : '';
    const rows = h.months.map((m, i) => {
      const cells = food ? [`<td>${pct(values[i])}</td>`]
        : keys.map(k => `<td>${pct(h.inputs[k].change_pct[i])}${flag(h.inputs[k].status[i])}</td>`);
      return `<tr${m === state.data.baseline_month ? ' class="baseline"' : ''}><th scope="row">${monthLabel(m)}</th>${cells.join('')}</tr>`;
    }).reverse();
    const headings = food ? ['Weighted change'] : keys.map(k => h.inputs[k].label);
    return `<p>Change against ${formatPeriod(h.baseline_month)}. Daily oil prices are averaged over the trading days published. Months with a missing price show None: nothing is carried forward or filled in.
      ${food ? 'A food has a value only in months where every input is complete.' : 'p marks a provisional figure, i an incomplete month.'}</p>
      <div class="table-scroll" tabindex="0" role="region" aria-label="Monthly price changes"><table>
      <thead><tr><th scope="col">Month</th>${headings.map(x => `<th scope="col">${esc(x)}</th>`).join('')}</tr></thead>
      <tbody>${rows.join('')}</tbody></table></div>`;
  }

  /* Food detail */
  function contributionTable(food, changes, sc) {
    const parts = T.contributions(food, changes);
    const w = T.categoryWeights(food);
    const total = Object.values(w).reduce((a, b) => a + b, 0);
    return `<div class="table-scroll" style="margin-top:14px"><table class="drivers">
      <thead><tr><th>Input</th><th>Share of producer price</th><th>${sc ? 'Assumed price change' : 'Price change'}</th><th>Adds to the input change</th></tr></thead>
      <tbody>${Object.keys(w).map(k => `<tr><td>${CATEGORY_LABEL[k]}<small>${k === 'fertilizer' ? FERTILIZER_NAME[state.fertilizer] : esc(state.data.inputs.find(i => i.key === T.categorySeries()[k])?.label || '') + ' price'}</small></td>
        <td>${MEASURED ? one(w[k]) + '%' : Math.round(100 * w[k] / total) + '% of weight'}</td><td>${pct(changes[k])}</td><td>${parts ? T.signedFixed(parts[k]) + ' points' : 'None'}</td></tr>`).join('')}
      <tr class="total"><td>All inputs</td><td>${MEASURED ? one(total) + '%' : ''}</td><td></td><td>${parts ? T.signedInput(Object.values(parts).reduce((a, b) => a + b, 0)) : 'None'}</td></tr></tbody>
    </table></div>`;
  }

  function measuredSteps(food, changes, change) {
    const cs = food.cost_share;
    const w = cs.by_category_pct;
    const push = T.costPush(food, changes);
    return `<li>The US input-output tables for 2017 show that ${one(cs.total_pct)}% of the producer price of ${esc(cs.bea_industry.toLowerCase())} (BEA industry ${esc(cs.bea_code)}) is spent on these inputs, directly and through the supply chain: ${Object.keys(w).map(k => `${CATEGORY_LABEL[k].toLowerCase()} ${one(w[k])}`).join(', ')}.</li>
      <li>Tare uses that industry for ${esc(food.name.toLowerCase())}. The match is ${esc(cs.match)}. ${esc(cs.note || '')}</li>
      <li>Each input's price change is weighted by its share: (${Object.keys(w).map(k => `${one(w[k])} × ${pct(changes[k])}`).join(' + ')}) ÷ ${one(cs.total_pct)} ≈ ${T.signedInput(change)}.</li>
      <li>${one(cs.total_pct)}% × ${T.signedInput(change)} ≈ ${T.signedInput(push)}. That is what these input prices alone would add to the producer price if every cost were passed on in full and nothing else changed. It is arithmetic, not a forecast: food producer prices moved much less in 2026, as the <a href="methodology.html#validation">method page</a> shows.</li>
      <li>The share is measured for the United States. Tare has no measured equivalent for other countries, so it is the same everywhere.</li>`;
  }

  function assumedSteps(food, e, c) {
    return `<li>We assume that ${food.exposure_share_pct}% of the cost of ${esc(food.name.toLowerCase())} in Italy, our reference country, depends on Red Sea shipping. No published source measures this.</li>
      <li>${c.impact_multiplier === 1 ? `${esc(c.name)} is treated like the reference, so the share stays at ${esc(shareLabel(e))}.`
        : `We assume ${esc(c.name)}'s dependence is ${c.impact_multiplier} times the reference. The exposed part becomes ${food.exposure_share_pct} × ${c.impact_multiplier} = ${Number((food.exposure_share_pct * c.impact_multiplier).toFixed(3))}, the rest stays at ${100 - food.exposure_share_pct}, and the new share is ${Number((food.exposure_share_pct * c.impact_multiplier).toFixed(3))} ÷ ${Number((food.exposure_share_pct * c.impact_multiplier + 100 - food.exposure_share_pct).toFixed(3))} ≈ ${esc(shareLabel(e))}.`}</li>
      <li>The range shows the result if the assumption in step 1 is ${state.data.share_uncertainty_pct}% too high or too low${{ high: '', medium: ', rounded outwards to 5 points', low: ', rounded outwards to 10 points' }[c.data_confidence]}. It is a sensitivity check, not a confidence interval.</li>`;
  }

  // The same figure with the other fertilizer price, so the two can be compared without switching.
  function fertilizerNote(food, change) {
    const other = state.fertilizer === 'index' ? 'urea' : 'index';
    const alt = state.data['changes_urea'] && changesFor(state.scenario, other);
    const value = alt ? T.inputChange(food, alt) : null;
    if (value == null || change == null) return '';
    const name = o => FERTILIZER_PHRASE[o];
    return `<p class="fertilizer-note">With ${name(other)} in place of ${name(state.fertilizer)}, the input change would be <b>${T.signed(value)}</b>${T.signed(value) === T.signed(change) ? ', the same when rounded' : ''}. The fertilizer menu, with the filters above the list, switches every figure on the page.</p>`;
  }

  function openFood(id) {
    const food = state.data.foods.find(f => f.id === id);
    if (!food) return;
    state.open = id;
    const d = state.data;
    const c = state.country;
    const e = exposureOf(food);
    const change = changeOf(food);
    const changes = PAGE.hasInputs ? changesFor() : d.changes[state.scenario];
    const sc = d.scenarios[state.scenario];
    const name = esc(food.name);
    const swaps = T.swaps(food, d.foods, c, d.share_uncertainty_pct);
    const noMatch = !swaps.length && T.hasRole(id);
    const period = sc ? `in the ${esc(sc.label.toLowerCase())} scenario, against ${formatPeriod(d.baseline_month)}` : `between ${formatPeriod(d.baseline_month)} and ${formatPeriod(d.reference_month)}`;

    $('sheet').innerHTML = `
      <h2 id="sheet-title"><span aria-hidden="true">${food.emoji}</span> ${name}</h2>
      <div class="facts">
        <div class="fact share"><b>${esc(shareLabel(e))}</b><span>${MEASURED
          ? `of the US producer price is spent on ${INPUT_LIST} (measured, 2017, ${esc(e.match)} match).`
          : `of its cost in ${esc(c.name)} is assumed to depend on Red Sea shipping. Range ${e.low} to ${e.high}%.`}</span></div>
        ${PAGE.hasInputs ? `<div class="fact"><b>${T.signed(change)}</b><span>is how far the prices of those inputs moved ${period}, weighted by their shares.</span></div>`
          : `<div class="fact"><b>${T.signed(changes.freight)}</b><span>is how far a US deep sea freight price index moved between ${formatPeriod(d.baseline_month)} and ${formatPeriod(d.reference_month)}, for all cargo and all causes.</span></div>`}
      </div>
      ${bar(e)}${AXIS}
      <p style="margin-top:14px">${MEASURED
        ? '<strong>Measured share, observed prices.</strong> Neither figure is a food price, and the two together do not forecast one. Producers and shops absorb or delay part of any cost change.'
        : '<strong>Assumed share · no measured source.</strong> The freight index is observed. Neither figure is a food price, and the two together do not forecast one.'} <a href="methodology.html">How Tare works and what it cannot tell you</a>.</p>

      ${PAGE.hasInputs ? `<h3>Where the figure comes from</h3>${contributionTable(food, changes, sc)}
        <p class="small">Each input's contribution is its share of the total, times its price change. The contributions add up to the weighted change. They describe input prices, not how much of a food's price change each input caused.</p>
        ${fertilizerNote(food, change)}`
        : `<h3>What uses the route to Europe</h3><p>${esc(food.route)}</p>`}

      ${PAGE.hasInputs && !sc && state.history ? `<details class="maths monthly"><summary>Month by month for ${name}</summary>${monthlyTable(food)}</details>` : ''}
      <h3>${MEASURED ? 'Foods in the same role with a lower measured share' : 'Similar foods with a lower assumed share'}</h3>
      ${MEASURED && swaps.length ? '<p>A lower share of the producer price spent on these inputs, measured for a different US industry. It is not a cheaper or healthier choice.</p>' : ''}
      ${!MEASURED && swaps.some(s => s.exposure.high >= e.low) ? '<p>Some ranges overlap. The order could change if the assumed shares change.</p>' : ''}
      ${swaps.length ? `<ul class="swaps">${swaps.map(s => `<li><a href="#${s.food.id}"><span class="row-name"><span class="emoji" aria-hidden="true">${s.food.emoji}</span>${esc(s.food.name)}</span>${bar(s.exposure)}<span class="row-pct">${esc(shareLabel(s.exposure))}</span></a></li>`).join('')}</ul>`
        : `<p>${id === 'baby_formula' ? 'We don\'t suggest a swap for baby formula. Ask a doctor or health visitor before changing what a baby is fed.'
          : noMatch ? `No food on our list in the same role keeps the same diet labels and has a clearly lower share${MEASURED ? ' measured for a different industry' : ''}.` : `Nothing on our list does the same job as ${name.toLowerCase()}, so we don't suggest a swap.`}</p>`}

      <details class="maths"><summary>How these numbers are calculated</summary><ol>
        ${MEASURED ? measuredSteps(food, changes, change) : assumedSteps(food, e, c)}
      </ol><p style="padding-bottom:16px"><a href="methodology.html">Read the full method and its limits</a></p></details>`;

    const url = T.viewUrl(`https://prismatic-labs.github.io/tare/${PAGE.file}`, MEASURED ? null : c, state.scenario, id, state.fertilizer);
    const text = MEASURED
      ? `${shareLabel(e)} of the US producer price of ${food.name.toLowerCase()} goes on ${INPUT_LIST}, and those input prices are ${T.signed(change)} ${sc ? `in Tare's ${sc.label.toLowerCase()} scenario` : `since ${formatPeriod(d.baseline_month)}`}. Not a price forecast.`
      : `Tare assumes ${shareLabel(e)} of the cost of ${food.name.toLowerCase()} in ${c.name} depends on Red Sea shipping. Ocean freight prices are ${T.signed(changes.freight)} since ${formatPeriod(d.baseline_month)}.`;
    setShare(text, url);
    const dlg = $('food-dialog');
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
  }

  function setShare(text, url) {
    const u = encodeURIComponent(url), t = encodeURIComponent(text);
    $('share').open = false;
    $('share-x').href = `https://twitter.com/intent/tweet?text=${t}&url=${u}`;
    $('share-linkedin').href = `https://www.linkedin.com/sharing/share-offsite/?url=${u}`;
    $('share-whatsapp').href = `https://wa.me/?text=${encodeURIComponent(text + ' ' + url)}`;
    $('share-copy').dataset.url = url;
    $('share-copy').textContent = 'Copy link';
  }

  function fromHash() {
    let id;
    try { id = decodeURIComponent(location.hash.slice(1)); } catch { id = ''; }
    if (id && state.data.foods.some(f => f.id === id)) openFood(id);
    else if ($('food-dialog').open) $('food-dialog').close();
  }

  /* Monthly chart: one point per month, gaps where a month is missing, hollow points for
     provisional or incomplete months, lines named at their ends, crosshair on pointer and keys. */
  function drawChart() {
    const h = state.history;
    const box = $('chart');
    if (!h) { box.hidden = true; $('pulse-share').hidden = true; return; }
    const keys = Object.keys(h.inputs);
    const n = h.months.length;
    const W = Math.max(280, box.clientWidth), small = W < 480;
    const H = small ? 210 : 260, m = { t: 12, r: keys.includes('ocean_freight') ? 138 : small ? 112 : 124, b: 24, l: 44 };
    const all = keys.flatMap(k => h.inputs[k].change_pct.filter(v => v != null));
    const step = [10, 20, 25, 50, 100, 200].find(s => (Math.max(0, ...all) - Math.min(0, ...all)) / s <= 5) || 500;
    const lo = Math.floor(Math.min(0, ...all) / step) * step, hi = Math.ceil(Math.max(0, ...all) / step) * step || step;
    const x = i => m.l + (i / (n - 1)) * (W - m.l - m.r);
    const y = v => m.t + (1 - (v - lo) / (hi - lo)) * (H - m.t - m.b);

    let svg = '';
    for (let v = lo; v <= hi; v += step) svg += `<line class="${v === 0 ? 'zero' : 'grid'}" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v === 0 ? '0' : T.signed(v)}</text>`;
    // Up to 30 months: a label every third month, with the year on January. Longer: years only.
    const yearly = n > 30;
    let lastX = -99;
    h.months.forEach((mo, i) => {
      const month = Number(mo.slice(5, 7));
      const tick = yearly ? month === 1 : (month - 1) % 3 === 0 || i === 0;
      if (!tick || x(i) - lastX < (small ? 40 : 46) || x(i) > W - m.r - 8) return;
      const label = yearly || month === 1 ? mo.slice(0, 4) : shortMonth(mo);
      svg += `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? 'start' : 'middle'}">${label}</text>`;
      lastX = x(i);
    });
    const ev = h.months.indexOf(PAGE.chartEvent.month);
    if (ev >= 0) svg += `<line class="event" x1="${x(ev)}" x2="${x(ev)}" y1="${m.t}" y2="${H - m.b}"/><text x="${x(ev) + 6}" y="${m.t + 10}">${esc(PAGE.chartEvent.label)}</text>`;
    // The fertilizer price not in use is drawn dashed in the same colour as the one in use.
    const unused = PAGE.hasInputs && state.data.changes_urea ? T.FERTILIZER_SERIES[state.fertilizer === 'index' ? 'urea' : 'index'] : null;
    for (const k of keys) {
      const s = h.inputs[k];
      let seg = [];
      const flush = () => { if (seg.length > 1) svg += `<polyline class="line${k === unused ? ' alt' : ''}" style="stroke:${SERIES_COLOR[k]}" points="${seg.join(' ')}"/>`; seg = []; };
      s.change_pct.forEach((v, i) => { if (v == null) flush(); else seg.push(x(i).toFixed(1) + ',' + y(v).toFixed(1)); });
      flush();
      s.change_pct.forEach((v, i) => {
        if (v != null && s.status[i] !== 'observed') svg += `<circle class="hollow" cx="${x(i)}" cy="${y(v)}" r="3.5" style="stroke:${SERIES_COLOR[k]}"/>`;
      });
    }
    // End labels give the reference month, the figure the rest of the page uses.
    const refIdx = h.months.indexOf(h.reference_month);
    const ends = keys.filter(k => h.inputs[k].change_pct[refIdx] != null).map(k => ({ k, v: h.inputs[k].change_pct[refIdx], ly: y(h.inputs[k].change_pct[refIdx]) })).sort((a, b) => a.ly - b.ly);
    for (let i = 1; i < ends.length; i++) ends[i].ly = Math.max(ends[i].ly, ends[i - 1].ly + 17);
    for (const o of ends) svg += `<text class="end-label" x="${x(n - 1) + 10}" y="${o.ly + 4}">${SERIES_LABEL[o.k]} ${T.signed(o.v)}</text>`;
    svg += `<line class="cross" id="cross" y1="${m.t}" y2="${H - m.b}" visibility="hidden"/>`;
    const ref = h.months.indexOf(h.reference_month);
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" tabindex="0" role="img" aria-label="${esc(`Monthly change against ${formatPeriod(h.baseline_month)}, ${formatPeriod(h.reference_month)}: ` + keys.map(k => `${SERIES_LABEL[k]} ${T.signed(h.inputs[k].change_pct[ref])}`).join(', '))}. Use the arrow keys to read each month.">${svg}</svg><div class="tip" hidden></div>`;

    const el = box.querySelector('svg'), tip = box.querySelector('.tip'), cross = $('cross');
    let at = n - 1;
    const STATUS = { provisional: ' (provisional)', partial: ' (incomplete month)', missing: '' };
    const show = i => {
      at = Math.min(n - 1, Math.max(0, i));
      cross.setAttribute('x1', x(at)); cross.setAttribute('x2', x(at)); cross.setAttribute('visibility', 'visible');
      const rows = keys.map(k => [k, h.inputs[k].change_pct[at], h.inputs[k].status[at], h.inputs[k].days[at]]).sort((a, b) => (b[1] ?? -1e9) - (a[1] ?? -1e9));
      tip.hidden = false;
      tip.innerHTML = `<div class="tip-date">${formatPeriod(h.months[at])}</div>` + rows.map(([k, v, s, days]) => `<div class="tip-row"><i style="background:${k === unused ? `repeating-linear-gradient(90deg, ${SERIES_COLOR[k]} 0 5px, transparent 5px 8px)` : SERIES_COLOR[k]}"></i><b>${v == null ? 'None' : T.signed(v)}</b><span>${SERIES_LABEL[k]}${STATUS[s] || ''}${s === 'partial' && days ? `, ${days} days` : ''}</span></div>`).join('');
      const px = x(at) / W * box.clientWidth;
      tip.style.left = (px > box.clientWidth / 2 ? px - tip.offsetWidth - 12 : px + 12) + 'px';
    };
    const hide = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); };
    el.addEventListener('pointermove', ev2 => { const r = el.getBoundingClientRect(); show(Math.round(((ev2.clientX - r.left) / r.width * W - m.l) / (W - m.l - m.r) * (n - 1))); });
    el.addEventListener('pointerleave', hide);
    el.addEventListener('blur', hide);
    el.addEventListener('keydown', ev2 => {
      const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: n - 1 }[ev2.key];
      if (to == null) return;
      ev2.preventDefault(); show(to);
    });
  }

  const money = (v, unit) => (unit.startsWith('$') ? '$' : '') + T.fixed(v, unit.startsWith('$') ? 2 : 1);
  // A month after the reference month: either a month still in progress, or a complete month
  // that Tare cannot use yet because another input has not been published for it.
  const later = i => {
    const p = i.partial;
    const what = p.status === 'partial' ? `${esc(i.label)} so far in ${formatPeriod(p.month)}` : `${esc(i.label)} in ${formatPeriod(p.month)}${p.status === 'provisional' ? ' (provisional)' : ''}`;
    return `${what}: ${money(p.value, i.unit)}, ${T.signedInput(p.change_pct)} on ${formatPeriod(state.data.baseline_month)}${p.status === 'partial' && p.days ? `, over ${p.days} trading days` : ''}. `;
  };

  function renderPriceTable() {
    const d = state.data;
    const flags = i => [i.provisional ? 'provisional' : '', i.stale ? 'not updated at the last retrieval' : '', i.overdue ? 'later than usual' : ''].filter(Boolean);
    $('prices').innerHTML = `<table class="prices"><thead><tr><th>Input</th><th>${formatPeriod(d.baseline_month)}</th><th>${formatPeriod(d.reference_month)}</th><th>Change</th><th>Source</th></tr></thead><tbody>${d.inputs.map(i =>
      `<tr><td>${esc(i.label)} <small>(${esc(i.detail)})</small></td><td>${money(i.baseline, i.unit)}</td><td>${i.latest == null ? 'None' : `${money(i.latest, i.unit)} ${esc(i.unit.replace('$ ', ''))}`}${flags(i).length ? `<br><small>${flags(i).join(', ')}</small>` : ''}</td><td>${pct(i.change_pct)}</td><td><a href="${i.url}" target="_blank" rel="noopener">${esc(i.source)}</a><br><small>${esc(i.frequency)}, latest ${formatPeriod(i.observed_through)}, retrieved ${formatPeriod(i.retrieved_at.slice(0, 10))}</small></td></tr>`).join('')}</tbody></table>
      <p class="small">${d.inputs.filter(i => i.partial).map(later).join('')}Tare uses ${formatPeriod(d.reference_month)}, the latest month in which every input is complete.${d.changes_urea ? ' Fertilizer is priced with the World Bank index unless the fertilizer menu is set to Middle East urea.' : ''} <a href="data.html">All data, sources and downloads</a>.</p>`;
  }

  /* Monthly reports, written by scripts/report.py from the data alone. */
  async function renderReports() {
    const box = $('report');
    if (!box) return;
    const index = await load('data/reports/index.json').catch(() => null);
    const list = index?.[PAGE.crisis] || [];
    if (!list.length) { box.hidden = true; return; }
    $('report-month').innerHTML = list.map(r => `<option value="${r.file}">${formatPeriod(r.month)}</option>`).join('');
    const show = async file => {
      const r = await load(file).catch(() => null);
      $('report-text').innerHTML = r ? r.lines.map(l => `<p>${esc(l)}</p>`).join('') : '<p>This report did not load.</p>';
    };
    $('report-month').addEventListener('change', e => show(e.target.value));
    box.hidden = false;
    show(list[0].file);
  }

  async function sharePulse() {
    const d = state.data;
    const text = `${PAGE.pulseShare} ${d.inputs.filter(i => i.change_pct != null).map(i => `${i.label.toLowerCase()} ${T.signedInput(i.change_pct)}`).join(', ')} (${formatPeriod(d.reference_month)} against ${formatPeriod(d.baseline_month)}).`;
    const url = T.viewUrl(`https://prismatic-labs.github.io/tare/${PAGE.file}`, MEASURED ? null : state.country);
    try {
      if (navigator.share) { await navigator.share({ text, url }); return; }
      await navigator.clipboard.writeText(`${text} ${url}`);
      $('pulse-share').textContent = 'Copied';
    } catch (e) { if (e.name !== 'AbortError') $('pulse-share').textContent = 'Could not copy'; }
    setTimeout(() => { $('pulse-share').textContent = 'Share this chart'; }, 2000);
  }

  function updateViewUrl() {
    history.replaceState(null, '', T.viewUrl(location.href, MEASURED ? null : state.country, state.scenario, state.open || '', state.fertilizer));
  }

  function updateFilterCount() {
    const count = ['category', 'diet'].filter(k => state[k] !== 'all').length + (state.scenario !== 'current' ? 1 : 0) + (state.fertilizer !== 'index' ? 1 : 0);
    $('filter-toggle').textContent = count ? `Filters (${count})` : 'Filters';
  }

  function setCountry(code) {
    state.country = countryByCode(code);
    $('country').value = code;
    updateViewUrl();
    try { localStorage.setItem('tare-country', code); } catch (e) { /* storage blocked */ }
    render();
  }

  function wire() {
    if (MEASURED) {
      $('country-pick').hidden = true;
      const tab = document.querySelector('.tabs [data-tab="countries"]');
      if (tab) tab.remove();
    } else {
      $('country').innerHTML = state.data.countries.map(c => `<option value="${c.code}">${esc(c.name)}</option>`).join('');
      $('country').value = state.country.code;
      $('country').addEventListener('change', e => setCountry(e.target.value));
    }
    $('category').innerHTML = '<option value="all">All foods</option>' + Object.entries(CATEGORIES).map(([k, v]) => `<option value="${k}">${v}</option>`).join('');
    $('diet').innerHTML = [['all', 'Any diet'], ['pescatarian', 'Pescatarian'], ['vegetarian', 'Vegetarian'], ['vegan', 'Vegan']].map(([k, v]) => `<option value="${k}">${v}</option>`).join('');
    const scenarios = Object.entries(state.data.scenarios);
    $('scenario').innerHTML = `<option value="current">${formatPeriod(state.data.reference_month)} prices</option>` + scenarios.map(([k, s]) => `<option value="${k}">Scenario: ${esc(s.label.toLowerCase())}</option>`).join('');
    $('scenario').hidden = !scenarios.length;
    $('scenario').value = state.scenario;
    const fertilizer = $('fertilizer');
    if (fertilizer) {
      fertilizer.innerHTML = [['index', 'Fertilizer: World Bank index'], ['urea', 'Fertilizer: Middle East urea']].map(([k, v]) => `<option value="${k}">${v}</option>`).join('');
      fertilizer.hidden = !state.data.changes_urea;
      fertilizer.value = state.fertilizer;
    }
    updateFilterCount();
    for (const key of ['category', 'diet', 'scenario', 'fertilizer']) $(key)?.addEventListener('change', e => {
      state[key] = e.target.value; state.showAll = false;
      if (key === 'scenario' || key === 'fertilizer') {
        updateViewUrl();
        track(`${key}/${state[key]}`);
      }
      if (key === 'fertilizer') drawChart();
      updateFilterCount();
      render();
    });
    let timer;
    $('search').addEventListener('input', e => { clearTimeout(timer); timer = setTimeout(() => { state.query = e.target.value; render(); }, 120); });
    $('filter-toggle').addEventListener('click', () => {
      const open = $('filter-selects').classList.toggle('open');
      $('filter-toggle').setAttribute('aria-expanded', String(open));
    });
    const tabs = [...document.querySelectorAll('.tabs button')];
    tabs.forEach((b, i) => {
      b.addEventListener('click', () => { state.tab = b.dataset.tab; track(`tab/${state.tab}`); render(); });
      b.addEventListener('keydown', e => {
        const to = { ArrowRight: i + 1, ArrowLeft: i - 1 }[e.key];
        if (to != null) { const t = tabs[(to + tabs.length) % tabs.length]; t.focus(); t.click(); }
      });
    });
    $('view').addEventListener('click', e => {
      if (e.target.id === 'show-all') { state.showAll = true; render(); }
      const c = e.target.closest('[data-country]');
      if (c) { const code = c.dataset.country; setCountry(code); $('view').querySelector(`[data-country="${code}"]`).focus({ preventScroll: true }); }
    });
    const dlg = $('food-dialog');
    $('close').addEventListener('click', () => dlg.close());
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener('close', () => { state.open = null; if (location.hash) history.replaceState(null, '', location.pathname + location.search); });
    $('share-copy').addEventListener('click', async e => {
      try { await navigator.clipboard.writeText(e.target.dataset.url); e.target.textContent = 'Copied'; } catch (err) { e.target.textContent = e.target.dataset.url; }
    });
    $('pulse-share').addEventListener('click', sharePulse);
    window.addEventListener('hashchange', fromHash);
    PHONE.addEventListener('change', render);
    let resize;
    window.addEventListener('resize', () => { clearTimeout(resize); resize = setTimeout(drawChart, 120); });
  }

  async function load(url) {
    const r = await fetch(url, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r.json();
  }

  /* A monthly file from another build would disagree with the page data. Drop it if so. */
  function consistent(h, d) {
    if (!h || !Array.isArray(h.months) || h.reference_month !== d.reference_month) return false;
    const i = h.months.indexOf(d.reference_month);
    return i >= 0 && d.inputs.every(inp => h.inputs?.[inp.key]?.change_pct?.[i] === inp.change_pct);
  }

  async function init() {
    try { state.data = await load(PAGE.data); } catch (e) {
      $('view').innerHTML = '<p class="empty">The data did not load. Check your connection and refresh the page.</p>';
      return;
    }
    MEASURED = state.data.foods.every(f => f.cost_share);
    const h = await load(PAGE.history).catch(() => null);
    state.history = consistent(h, state.data) ? h : null;
    const shared = T.viewParams(state.data, location.search);
    state.country = shared.country || detectCountry();
    state.scenario = shared.scenario;
    state.fertilizer = shared.fertilizer;
    $('updated').textContent = `Sources last retrieved on ${formatPeriod(state.data.last_updated)}. Model ${state.data.model_version}.`;
    wire();
    render();
    renderPriceTable();
    if (state.history) {
      $('monthly-table').innerHTML = monthlyTable();
      $('monthly').hidden = false;
    }
    drawChart();
    renderReports();
    fromHash();
  }
  init();
})();
