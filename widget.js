/**
 * Tare embeddable widget. https://prismatic-labs.github.io/tare/
 *
 *   <div data-tare-food="chicken"></div>
 *   <script src="https://prismatic-labs.github.io/tare/widget.js" async></script>
 *
 * data-tare-food     food id, for example "chicken", "bread" or "salmon"
 * data-tare-country  accepted for older embeds and ignored: the shares are measured for the US
 * data-tare-theme    "light" (default) or "dark"
 *
 * The calculation is loaded from model.js, the same file the site uses.
 */
(function () {
  'use strict';

  const BASE = new URL('.', document.currentScript ? document.currentScript.src : 'https://prismatic-labs.github.io/tare/').href;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const CSS = `
    .tare-widget { display: inline-block; vertical-align: top; box-sizing: border-box; width: 100%; max-width: 280px; padding: 14px 16px; border: 1px solid #d8d0c0; border-radius: 4px; background: #f5f0e8; color: #1d211d; font: 14px/1.4 -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif; text-align: left; }
    .tare-widget p { margin: 0; }
    .tare-widget .tare-name { font-weight: 600; }
    .tare-widget .tare-pct { font-size: 30px; line-height: 1.2; font-weight: 600; color: #b5541c; }
    .tare-widget .tare-track { position: relative; height: 10px; margin: 8px 0; background: #e7dcc9; }
    .tare-widget .tare-track i { position: absolute; left: 0; top: 0; bottom: 0; background: #b5541c; }
    .tare-widget .tare-track b { position: absolute; top: 4px; height: 2px; background: currentColor; }
    .tare-widget .tare-small { font-size: 12px; margin-top: 8px; }
    .tare-widget a { color: inherit; }
    .tare-widget[data-tare-theme="dark"] { background: #2c3e2d; color: #f5f0e8; border-color: #4b5f4c; }
    .tare-widget[data-tare-theme="dark"] .tare-pct { color: #f0a06a; }
    .tare-widget[data-tare-theme="dark"] .tare-track { background: #1d291e; }
    .tare-widget[data-tare-theme="dark"] .tare-track i { background: #d9763a; }`;

  const loadModel = () => window.Tare && window.Tare.fixed ? Promise.resolve() : new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = BASE + 'model.js';
    s.onload = resolve;
    s.onerror = reject;
    document.head.appendChild(s);
  });

  const loadData = () => fetch(BASE + 'data/foods.json').then(r => {
    if (!r.ok) throw new Error('Tare widget: the data did not load');
    return r.json();
  });

  function render(el, data) {
    const id = el.getAttribute('data-tare-food');
    const food = data.foods.find(f => f.id === id);
    const country = data.countries[0];
    if (!food) {
      el.innerHTML = `<p>Tare has no food called "${esc(id)}". <a href="${BASE}hormuz.html">See the list</a></p>`;
      return;
    }
    const e = window.Tare.exposure(food, country, data.share_uncertainty_pct);
    const change = window.Tare.signed(window.Tare.inputChange(food, data.changes.current));
    const month = m => new Date(m + '-01T00:00:00Z').toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' });
    const url = new URL(BASE + 'hormuz.html');
    url.hash = id;
    el.innerHTML = `
      <p class="tare-name">${esc(food.name)}</p>
      <p class="tare-pct">${window.Tare.fixed(e.raw, 1)}%</p>
      <p>of the US producer price is spent on oil products, gas, electricity, fertilizer and plastics resin</p>
      <div class="tare-track" aria-hidden="true"><i style="width:${e.raw}%"></i></div>
      <p class="tare-small">Measured from the 2017 US input-output tables (${esc(e.match)} match). The prices of those inputs moved ${change} between ${month(data.baseline_month)} and ${month(data.reference_month)}. Not a price forecast.</p>
      <p class="tare-small"><a href="${esc(url.href)}">Details on Tare</a></p>`;
  }

  function run() {
    const els = document.querySelectorAll('[data-tare-food]');
    if (!els.length) return;
    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);
    els.forEach(el => el.classList.add('tare-widget'));
    Promise.all([loadData(), loadModel()])
      .then(([data]) => els.forEach(el => render(el, data)))
      .catch(err => {
        console.warn(err);
        els.forEach(el => { el.textContent = 'The Tare data did not load.'; });
      });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
  else run();
})();
