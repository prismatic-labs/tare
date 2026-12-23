// Checks on the browser model: every food, country, scenario and page.
const test = require('node:test');
const assert = require('node:assert');
const T = require('../model.js');

const CONFIG = { hormuz: require('../config/hormuz.json'), 'red-sea': require('../config/red-sea.json') };
const DATA = { hormuz: require('../data/foods.json'), 'red-sea': require('../data/red-sea.json') };
const roles = id => T.ROLES.filter(r => Object.values(r.kinds).some(k => k.includes(id))).map(r => r.key);
const close = (a, b) => Math.abs(a - b) < 1e-9;

test('hormuz: every food has a measured share that does not depend on the country', () => {
  const d = CONFIG.hormuz;
  for (const f of d.foods) {
    const cs = f.cost_share;
    assert.ok(cs && cs.total_pct > 0 && cs.total_pct < 100, f.id);
    assert.deepStrictEqual(Object.keys(cs.by_category_pct), ['fuel', 'gas', 'electricity', 'fertilizer', 'petrochemical'], f.id);
    const parts = Object.values(cs.by_category_pct).reduce((a, b) => a + b, 0);
    assert.strictEqual(Math.round(parts * 1e4) / 1e4, cs.total_pct, `${f.id}: categories add to ${parts}, total ${cs.total_pct}`);
    const seen = new Set(d.countries.map(c => JSON.stringify(T.exposure(f, c, d.share_uncertainty_pct))));
    assert.strictEqual(seen.size, 1, f.id);
    const e = T.exposure(f, d.countries[0], d.share_uncertainty_pct);
    assert.ok(e.measured && e.raw === cs.total_pct && e.low === e.high, f.id);
  }
});

test('red sea: assumed ranges contain the estimate, never collapse and stay below 100%', () => {
  const d = CONFIG['red-sea'];
  for (const f of d.foods) for (const c of d.countries) {
    const e = T.exposure(f, c, d.share_uncertainty_pct);
    const where = `${f.id} in ${c.code}: ${JSON.stringify(e)}`;
    assert.ok(!e.measured, where);
    assert.ok(e.low >= 0 && e.high < 100 && e.low <= e.raw && e.raw <= e.high && e.low < e.high, where);
  }
});

for (const [page, d] of Object.entries(CONFIG)) {
  test(`${page}: swaps keep the role and the diet, are clearly lower, and never pair indistinguishable foods`, () => {
    for (const f of d.foods) for (const c of d.countries) {
      const mine = T.exposure(f, c, d.share_uncertainty_pct);
      for (const s of T.swaps(f, d.foods, c, d.share_uncertainty_pct)) {
        const where = `${f.id} -> ${s.food.id} in ${c.code}`;
        assert.ok(roles(f.id).some(r => roles(s.food.id).includes(r)), where);
        assert.ok(f.dietary.every(t => s.food.dietary.includes(t)), where);
        assert.ok(s.exposure.raw <= 0.8 * mine.raw && mine.pct - s.exposure.pct >= 2, where);
        if (f.cost_share) {
          assert.notStrictEqual(s.food.cost_share.bea_code, f.cost_share.bea_code, where);
          assert.ok(s.food.cost_share.match !== 'poor' && f.cost_share.match !== 'poor', where);
          // a farm-gate industry is never compared with a food manufacturer
          assert.strictEqual(s.food.cost_share.bea_code[0], f.cost_share.bea_code[0], where);
        }
      }
    }
  });

  test(`${page}: every role lists foods that exist`, () => {
    const ids = new Set(d.foods.map(f => f.id));
    for (const r of T.ROLES) for (const id of Object.values(r.kinds).flat()) assert.ok(ids.has(id), id);
  });
}

test('foods without a fair substitute get no swap', () => {
  const d = CONFIG.hormuz;
  for (const id of ['baby_formula', 'peanut_butter', 'milk', 'coffee']) {
    assert.deepStrictEqual(T.swaps(d.foods.find(f => f.id === id), d.foods, d.countries[0], 15), []);
  }
});

test('equal shares are ordered by the better match, then by the order of the role', () => {
  const d = CONFIG.hormuz;
  const rice = d.foods.find(f => f.id === 'rice');
  const picks = T.swaps(rice, d.foods, d.countries[0], 15).map(s => s.food.id);
  // pasta, noodles and couscous share an industry figure; pasta comes first in its role
  assert.strictEqual(picks[0], 'pasta');
});

test('every figure is rounded the same way on cards, in the quiz and in the widget', () => {
  assert.deepStrictEqual([6.85, 6.65, 6.8500000000000005, 12.34995, 0.25, 0.04].map(v => T.fixed(v, 1)),
    ['6.9', '6.7', '6.9', '12.3', '0.3', '0.0']);
  assert.deepStrictEqual([-2.5, 2.5, -0.04, 0].map(v => T.signedInput(v)), ['−2.5%', '+2.5%', '0.0%', '0.0%']);
  assert.deepStrictEqual([2.5, -2.5, 0.4].map(v => T.signed(v)), ['+3%', '−3%', '0%']);
  const c = CONFIG.hormuz.countries[0];
  for (const food of CONFIG.hormuz.foods) {
    const card = T.fixed(T.exposure(food, c, 15).raw, 1);
    for (const spend of [1, 2.5, 3, 5, 7.3, 10, 17, 33.3]) {
      const quiz = T.fixed(T.basket([{ food, weight: spend }], c, 15).raw, 1);
      assert.strictEqual(quiz, card, `${food.id} at ${spend}`);
    }
  }
});

test('basket is weighted by spend, for measured and assumed shares', () => {
  const ref = { impact_multiplier: 1, data_confidence: 'high' };
  const a = { exposure_share_pct: 60 }, b = { exposure_share_pct: 20 };
  assert.strictEqual(T.basket([{ food: a, weight: 1 }, { food: b, weight: 1 }], ref, 15).pct, 40);
  assert.strictEqual(T.basket([{ food: a, weight: 3 }, { food: b, weight: 1 }], ref, 15).pct, 50);
  assert.strictEqual(T.basket([{ food: a, weight: 0 }], ref, 15), null);
  const m = s => ({ cost_share: { total_pct: s, by_category_pct: { fuel: s }, match: 'good' } });
  const basket = T.basket([{ food: m(10), weight: 3 }, { food: m(6), weight: 1 }], ref, 15);
  assert.ok(basket.measured && close(basket.raw, 9) && basket.pct === 9);
});

test('a single item basket agrees with its food card', () => {
  for (const page of Object.values(CONFIG)) for (const c of page.countries) for (const food of page.foods) {
    const e = T.exposure(food, c, page.share_uncertainty_pct);
    const b = T.basket([{ food, weight: 5 }], c, page.share_uncertainty_pct);
    assert.ok(b.pct === e.pct && close(b.low, e.low) && close(b.high, e.high), `${food.id} in ${c.code}`);
  }
});

test('a multiplier of 1 leaves an assumed share unchanged and higher ones raise it', () => {
  const f = { exposure_share_pct: 60 };
  assert.strictEqual(T.exposure(f, { impact_multiplier: 1 }, 15).pct, 60);
  assert.strictEqual(T.exposure(f, { impact_multiplier: 2.3 }, 15).pct, 78);
});

test('contributions add up to the input change, and full pass-through is share times change', () => {
  const d = DATA.hormuz;
  const all = [...Object.entries(d.changes), ...Object.entries(d.changes_urea).map(([k, v]) => [`${k} with urea`, v])];
  for (const [name, changes] of all) for (const f of d.foods) {
    const parts = T.contributions(f, changes);
    const total = T.inputChange(f, changes);
    assert.ok(close(Object.values(parts).reduce((a, b) => a + b, 0), total), `${name} ${f.id}`);
    assert.ok(close(T.costPush(f, changes), f.cost_share.total_pct * total / 100), `${name} ${f.id}`);
  }
});

test('a missing input price gives no figure rather than a partial one', () => {
  const food = CONFIG.hormuz.foods[0];
  assert.strictEqual(T.inputChange(food, { fuel: 10, gas: 10, fertilizer: 10 }), null);
  assert.strictEqual(T.costPush(food, { fuel: 10, gas: 10, fertilizer: 10 }), null);
  assert.strictEqual(T.monthlyInputChange(food, { brent: 20, gas: 0, electricity: 5, fertilizer_index: null, plastics: 1 }), null);
  assert.strictEqual(T.monthlyInputChange(food, { brent: 20, gas: 0, fertilizer_index: 3, plastics: 1 }), null);  // no electricity
  assert.ok(T.monthlyInputChange(food, { brent: 20, gas: 0, electricity: 5, fertilizer_index: 3, plastics: 1 }) > 0);
  // Urea is used only when it is chosen: a month with urea but no index has no default figure.
  const row = { brent: 20, gas: 0, electricity: 5, urea: 3, plastics: 1 };
  assert.strictEqual(T.monthlyInputChange(food, row), null);
  assert.ok(T.monthlyInputChange(food, row, 'urea') > 0);
  const ranked = { drivers: [{ category: 'fuel', importance: 3 }, { category: 'gas', importance: 1 }] };
  assert.strictEqual(T.monthlyInputChange(ranked, { brent: 20, gas: 0 }), 15);
});

test('scenarios are never milder than the reference month for any food, with either fertilizer price', () => {
  const d = DATA.hormuz;
  for (const changes of [d.changes, d.changes_urea]) for (const f of d.foods) {
    const now = T.inputChange(f, changes.current);
    assert.ok(T.inputChange(f, changes.escalated) >= now - 1e-9, f.id);
    assert.ok(T.inputChange(f, changes.full_closure) >= T.inputChange(f, changes.escalated) - 1e-9, f.id);
  }
});

test('the two fertilizer prices differ only in the fertilizer category', () => {
  const d = DATA.hormuz;
  assert.deepStrictEqual(Object.keys(d.changes_urea), Object.keys(d.changes));
  for (const s of Object.keys(d.changes)) for (const k of Object.keys(d.changes[s])) {
    if (k !== 'fertilizer') assert.strictEqual(d.changes_urea[s][k], d.changes[s][k], `${s} ${k}`);
  }
  const h = require('../data/monthly/hormuz.json');
  const i = h.months.indexOf(d.reference_month);
  assert.strictEqual(d.changes.current.fertilizer, h.inputs.fertilizer_index.change_pct[i]);
  assert.strictEqual(d.changes_urea.current.fertilizer, h.inputs.urea.change_pct[i]);
  assert.deepStrictEqual(T.categorySeries('urea'), { ...T.categorySeries(), fertilizer: 'urea' });
  assert.deepStrictEqual(T.categorySeries('anything else'), T.categorySeries());
});

test('shared country, scenario and food survive a round trip', () => {
  for (const d of Object.values(DATA)) {
    const options = d.changes_urea ? ['index', 'urea'] : ['index'];
    for (const country of d.countries) for (const scenario of Object.keys(d.changes)) for (const fertilizer of options) {
      const url = new URL(T.viewUrl('https://example.org/tare/', country, scenario, 'chicken', fertilizer));
      assert.deepEqual(T.viewParams(d, url.search), { country, scenario, fertilizer });
      assert.equal(url.hash, '#chicken');
      assert.equal(url.searchParams.has('fertilizer'), fertilizer !== 'index');
    }
    assert.deepEqual(T.viewParams(d, '?country=ZZ&scenario=constructor&fertilizer=constructor'),
      { country: undefined, scenario: 'current', fertilizer: 'index' });
  }
  // the Red Sea page has no fertilizer comparison, so a shared urea link falls back to the default
  assert.equal(T.viewParams(DATA['red-sea'], '?fertilizer=urea').fertilizer, 'index');
  // the Hormuz page is the same everywhere, so its links carry no country
  const url = new URL(T.viewUrl('https://example.org/tare/hormuz.html?country=IT&fertilizer=urea', null, 'escalated', 'rice'));
  assert.equal(url.searchParams.has('country'), false);
  assert.equal(url.searchParams.has('fertilizer'), false);
  assert.equal(url.searchParams.get('scenario'), 'escalated');
});

test('the page data and the monthly history agree on the reference month', () => {
  for (const [name, d] of Object.entries(DATA)) {
    const h = require(`../data/monthly/${name}.json`);
    const i = h.months.indexOf(d.reference_month);
    assert.ok(i > 0, name);
    for (const input of d.inputs) assert.strictEqual(h.inputs[input.key].change_pct[i], input.change_pct, `${name} ${input.key}`);
    for (const input of Object.values(h.inputs)) {
      assert.strictEqual(input.change_pct[h.months.indexOf(h.baseline_month)], 0, name);
      input.status.forEach((s, j) => assert.strictEqual(s === 'missing', input.value[j] === null, `${name} ${h.months[j]}`));
    }
  }
});
