/*
 * model.js: the calculation behind every Tare page, the basket quiz and the tests.
 * Pure functions, no DOM. Works as a browser script (window.Tare) and in Node.
 *
 * Cost share:   the part of a food's producer price spent on the disrupted inputs. Measured
 *               from the US input-output tables on the Hormuz page, set by hand on the Red Sea page.
 * Input change: how far the prices of those inputs have moved, weighted by cost share.
 * costPush() multiplies the two only to show what full pass-through would mean in arithmetic.
 * It is labelled as such wherever it appears and is never presented as a price forecast.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Tare = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  // One rounding rule for every figure Tare prints, here and in scripts/tare_model.py (fixed()):
  // clean the value to 9 decimals, which removes the floating-point noise that averaging leaves
  // (6.8500000000000005 is 6.85), then round half away from zero. A card, the quiz, the widget
  // and the reports therefore print the same figure for the same value.
  function fixed(value, digits = 1) {
    const units = Math.round(Math.abs(value) * 1e9);
    const step = 10 ** (9 - digits);
    const r = Math.floor((units + step / 2) / step);
    const text = (r / 10 ** digits).toFixed(digits);
    return value < 0 && r !== 0 ? '−' + text : text;
  }

  // The same, with a plus sign for a rise. A value that rounds to zero has no sign.
  function signedFixed(value, digits = 1) {
    const text = fixed(value, digits);
    return text.startsWith('−') || Number(text) === 0 ? text : '+' + text;
  }
  const signedInput = v => signedFixed(v, 1) + '%';
  const signed = v => signedFixed(v, 0) + '%';

  // Countries with weaker local data are shown in wider steps.
  const STEP = { high: 1, medium: 5, low: 10 };

  // The exposed part of the cost is scaled by the country multiplier, the rest is left
  // as it is, and the share is taken again. The result always stays between 0 and 100.
  function scaleShare(sharePct, multiplier) {
    const exposed = sharePct * multiplier;
    return (100 * exposed) / (exposed + (100 - sharePct));
  }

  // A measured cost share (Hormuz page) is the same for every country: it comes from the US
  // input-output tables, and Tare has no measured equivalent elsewhere. A hand-set share
  // (Red Sea page) is scaled by the country's assumed multiplier and shown with a range.
  function exposure(food, country, uncertaintyPct) {
    if (food.cost_share) {
      const v = food.cost_share.total_pct;
      return { raw: v, pct: Number(fixed(v, 1)), low: v, high: v, measured: true, match: food.cost_share.match };
    }
    const share = food.exposure_share_pct;
    const mult = country.impact_multiplier;
    const step = STEP[country.data_confidence] || 1;
    const spread = uncertaintyPct / 100;
    const raw = scaleShare(share, mult);
    const low = scaleShare(share * (1 - spread), mult);
    const high = scaleShare(Math.min(99, share * (1 + spread)), mult);
    return {
      raw,
      pct: clamp(Math.round(raw), 1, 99),
      low: clamp(Math.floor(low / step) * step, 0, 99),
      high: clamp(Math.ceil(high / step) * step, 1, 99),
      measured: false,
    };
  }

  // The weight of each input category: the measured cost share when there is one,
  // otherwise the version 1 ranks (3 main, 2 secondary, 1 minor) summed by category.
  function categoryWeights(food) {
    if (food.cost_share) return { ...food.cost_share.by_category_pct };
    const w = {};
    for (const d of food.drivers || []) w[d.category] = (w[d.category] || 0) + (d.weight ?? d.importance);
    return w;
  }

  // How much each input category adds to the weighted change, in percentage points. The parts add
  // up exactly to inputChange(). They describe the modelled input index, not the shelf price.
  function contributions(food, changes) {
    const weights = categoryWeights(food);
    const total = Object.values(weights).reduce((a, b) => a + b, 0);
    if (!total) return null;
    const out = {};
    for (const [category, w] of Object.entries(weights)) {
      if (changes[category] == null) return null;
      out[category] = w * changes[category] / total;
    }
    return out;
  }

  function inputChange(food, changes) {
    const parts = contributions(food, changes);
    return parts ? Object.values(parts).reduce((a, b) => a + b, 0) : null;
  }

  // Cost share times input change: what the inputs alone would add to the producer price if every
  // cost were passed on in full and nothing else changed. Arithmetic, not a forecast.
  function costPush(food, changes) {
    const change = inputChange(food, changes);
    return food.cost_share && change != null ? food.cost_share.total_pct * change / 100 : null;
  }

  // The price series behind each input category. Fertilizer is priced with the World Bank fertilizer
  // index by default; Middle East urea is the comparison a reader can switch to. As in scripts/tare_model.py.
  const FERTILIZER_SERIES = { index: 'fertilizer_index', urea: 'urea' };
  function categorySeries(fertilizer = 'index') {
    return { fuel: 'brent', gas: 'gas', electricity: 'electricity',
      fertilizer: FERTILIZER_SERIES[fertilizer] || FERTILIZER_SERIES.index, petrochemical: 'plastics' };
  }

  // row: percentage change per price series for one month.
  function monthlyInputChange(food, row, fertilizer = 'index') {
    const changes = {};
    for (const [category, key] of Object.entries(categorySeries(fertilizer))) changes[category] = row[key];
    return inputChange(food, changes);
  }

  // Foods that do the same job on the plate. A food that is missing here has no fair
  // substitute in our list, so the page says so and suggests nothing.
  const ROLES = [
    { key: 'protein', label: 'Protein for a meal', kinds: {
      meat: ['chicken', 'sausages', 'beef', 'lamb', 'pork', 'turkey'],
      fish: ['salmon', 'shrimp', 'canned_tuna', 'cod', 'canned_sardines'],
      plant: ['tofu', 'lentils', 'chickpeas', 'beans'],
      egg: ['eggs'] } },
    { key: 'starch', label: 'Starchy side', kinds: {
      grain: ['pasta', 'noodles', 'couscous', 'rice', 'quinoa'], root: ['potatoes'] } },
    { key: 'salad', label: 'Salad vegetables', kinds: {
      fruiting: ['tomatoes', 'peppers', 'cucumber'], leaf: ['lettuce'], root: ['carrots'] } },
    { key: 'side_veg', label: 'Cooked vegetables', kinds: { pod: ['frozen_peas'], root: ['carrots'] } },
    { key: 'fruit', label: 'Fruit', kinds: { any: ['bananas', 'apples', 'oranges'] } },
    { key: 'bread', label: 'Bread and crackers', kinds: { any: ['bread', 'crackers'] } },
    { key: 'breakfast', label: 'Breakfast cereal', kinds: { any: ['cornflakes', 'oats'] } },
    { key: 'fat', label: 'Cooking fat', kinds: { oil: ['cooking_oil', 'olive_oil'], butter: ['butter'] } },
    { key: 'drink', label: 'Cold drinks', kinds: { any: ['soft_drinks', 'orange_juice'] } },
    { key: 'sweet', label: 'Sweet snacks', kinds: { any: ['chocolate', 'biscuits'] } },
    { key: 'snack', label: 'Savoury snacks', kinds: { any: ['crisps', 'crackers'] } },
  ];

  const MATCH_RANK = { good: 0, partial: 1, poor: 2 };
  // A farm industry (BEA codes starting with 1) is priced at the farm gate; a food manufacturer
  // (codes starting with 3) also pays for processing and packaging. Their shares are not comparable.
  const stage = f => f.cost_share && f.cost_share.bea_code.startsWith('1') ? 'farm' : 'manufactured';
  const better = (a, b) => (a.exposure.raw - b.exposure.raw) ||
    ((MATCH_RANK[a.food.cost_share?.match] ?? 0) - (MATCH_RANK[b.food.cost_share?.match] ?? 0)) || (a.order - b.order);

  // Lower-exposure foods with the same role. At most one per kind, the closest kind first.
  // A swap never loses a diet label, and it has to be clearly lower, not lower by rounding.
  // Equal shares are ordered by the better industry match, then by the order in ROLES.
  function swaps(food, foods, country, uncertaintyPct, limit) {
    const mine = exposure(food, country, uncertaintyPct);
    const picks = new Map();
    for (const role of ROLES) {
      const homeKind = Object.keys(role.kinds).find(k => role.kinds[k].includes(food.id));
      if (!homeKind) continue;
      for (const [kind, ids] of Object.entries(role.kinds)) {
        let best = null;
        for (const id of ids) {
          const other = foods.find(f => f.id === id);
          if (!other || other.id === food.id) continue;
          if (!food.dietary.every(tag => other.dietary.includes(tag))) continue;
          // Two foods measured with the same industry, or with a poor match, cannot be told apart.
          if (food.cost_share && other.cost_share && (other.cost_share.bea_code === food.cost_share.bea_code ||
            other.cost_share.match === 'poor' || food.cost_share.match === 'poor' || stage(other) !== stage(food))) continue;
          const theirs = exposure(other, country, uncertaintyPct);
          if (theirs.raw > 0.8 * mine.raw || theirs.pct > 0.8 * mine.pct) continue;
          if (mine.pct - theirs.pct < 2) continue;
          const pick = { food: other, exposure: theirs, sameKind: kind === homeKind, order: ids.indexOf(id) };
          if (!best || better(pick, best) < 0) best = pick;
        }
        if (best && !picks.has(best.food.id)) picks.set(best.food.id, best);
      }
    }
    return [...picks.values()]
      .sort((a, b) => (b.sameKind - a.sameKind) || better(a, b))
      .slice(0, limit || 3);
  }

  const hasRole = id => ROLES.some(r => Object.values(r.kinds).some(ids => ids.includes(id)));

  // Basket exposure: an average weighted by how much the shopper spends on each food.
  // items: [{ food, weight }]. Equal weights give a plain average.
  function basket(items, country, uncertaintyPct) {
    const total = items.reduce((s, i) => s + i.weight, 0);
    if (!total) return null;
    const mean = key => items.reduce((s, i) => s + i.weight * exposure(i.food, country, uncertaintyPct)[key], 0) / total;
    if (items.every(i => i.food.cost_share)) {
      const v = mean('raw');
      return { raw: v, pct: Number(fixed(v, 1)), low: v, high: v, measured: true };
    }
    return { raw: mean('raw'), pct: clamp(Math.round(mean('raw')), 1, 99), low: Math.floor(mean('low')), high: Math.ceil(mean('high')), measured: false };
  }

  function viewParams(data, search) {
    const params = new URLSearchParams(search);
    const code = (params.get('country') || '').toUpperCase();
    const scenario = params.get('scenario');
    const fertilizer = params.get('fertilizer');
    return {
      country: data.countries.find(c => c.code === code),
      scenario: scenario && Object.hasOwn(data.scenarios, scenario) ? scenario : 'current',
      // A comparison is offered only when the page data carries its figures (changes_urea).
      fertilizer: fertilizer && fertilizer !== 'index' && Object.hasOwn(FERTILIZER_SERIES, fertilizer) &&
        data['changes_' + fertilizer] ? fertilizer : 'index',
    };
  }

  // country is null on a page whose figures are the same for every country.
  function viewUrl(base, country, scenario = 'current', food = '', fertilizer = 'index') {
    const url = new URL(base);
    if (country) url.searchParams.set('country', country.code);
    else url.searchParams.delete('country');
    if (scenario === 'current') url.searchParams.delete('scenario');
    else url.searchParams.set('scenario', scenario);
    if (fertilizer === 'index') url.searchParams.delete('fertilizer');
    else url.searchParams.set('fertilizer', fertilizer);
    url.hash = food;
    return url.href;
  }

  return { exposure, categoryWeights, inputChange, contributions, costPush, monthlyInputChange, categorySeries, swaps, hasRole, basket, fixed, signedFixed, signed, signedInput, viewParams, viewUrl, ROLES, FERTILIZER_SERIES };
});
