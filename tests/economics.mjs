import assert from 'node:assert/strict';
import { isAbsolute } from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const modulePath = process.env.PLAYWRIGHT_MODULE || 'playwright';
const { chromium } = await import(isAbsolute(modulePath) ? pathToFileURL(modulePath).href : modulePath);

test('Analytics keeps periods, daily counts and provisional unit economics independent', async (t) => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  t.after(() => browser.close());
  const page = await browser.newPage({ locale: 'en-US' });
  page.setDefaultTimeout(4000);
  // Exercise the actual polling/render entry point with no project folder, backend or network.
  const requests = [];
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/')
      return route.fulfill({
        contentType: 'text/html',
        body: '<a id="language"></a><b id="brandCn"></b><button class="return-top"></button><main><div id="analyticsView"></div></main><footer></footer>',
      });
    if (/^\/[a-z0-9.]+\.js$/.test(url.pathname))
      return route.fulfill({ path: fileURLToPath(new URL('../web' + url.pathname, import.meta.url)) });
    requests.push(url.pathname);
    return route.abort();
  });
  await page.goto('http://localhost/?lang=en');
  await page.evaluate(async () => {
    const { createAnalytics } = await import('/analytics.js');
    const journey = { periods: [], version: 0 };
    const project = {
      profile: { business: { currency: 'USD', price: '9.99' } },
      pulse: { sources: [{ provider: 'usage', scope: 'game', state: 'synced' }], signals: [] },
    };
    const view = createAnalytics({
      get: () => journey,
      analyticsProject: () => project,
      localAI: () => false,
    });
    window.refresh = ({ day, changes, counts, scope }) => {
      if (day) {
        journey.periods.unshift({
          start: day,
          end: day,
          currency: 'USD',
          visitors: '100',
          activated: '30',
          buyers: '3',
          gross: '90.40',
          marketing: '10.00',
          costs: '80.41',
          refunds: '0',
          ...changes,
        });
        journey.version++;
      }
      if (scope) {
        project.pulse.sources[0].scope = scope;
        project.pulse.signals = [];
      }
      if (counts) project.pulse.signals.push({ provider: 'usage', date: counts[0], metrics: counts[1] });
      view.show('analytics');
    };
  });
  const refresh = (data) => page.evaluate((arg) => window.refresh(arg), data);
  const funnel = page.locator('.eco-funnel');
  const ratios = () => funnel.locator('small b').allTextContents();
  const amount = (key) => page.locator(`[data-eco-amount="${key}"] b`).textContent();
  await refresh({ day: '2026-11-01' });
  assert.deepEqual(await ratios(), ['30%', '10%']);
  assert.equal(await amount('net'), '−0.01');
  assert.equal(await amount('refunds'), '0.00');
  const field = (key) => page.locator(`[data-eco-field="${key}"]`);
  const model = () => page.locator('.eco-results strong').allTextContents();
  await page.locator('.eco-model summary').click();
  assert.equal(await field('price').inputValue(), '9.99');
  await field('quantity').fill('3');
  await field('cost').fill('2.99');
  await field('fixed').fill('21.01');
  assert.deepEqual(await model(), ['29.97', '7.00', '4', '−0.01']);
  await refresh({ day: '2026-11-02', changes: { costs: '', buyers: '50', activated: '0' } });
  assert.equal(await amount('net'), '—');
  assert.deepEqual(await ratios(), ['0%', '—']);
  assert.equal(await field('fixed').inputValue(), '21.01');
  assert.equal(await field('fixed').evaluate((el) => el === document.activeElement), true);
  await field('price').fill('2.99');
  assert.match((await model())[2], /No gain/);
  await page.selectOption('[data-eco-period]', '1');
  await refresh({ day: '2026-11-03', changes: { currency: 'EUR' } });
  assert.equal(await amount('net'), '−0.01');
  assert.equal(await page.locator('[data-eco-period]').inputValue(), '2');
  await page.selectOption('[data-eco-period]', '0');
  assert.equal(await field('price').inputValue(), '');
  assert.equal(await field('cost').inputValue(), '');
  await refresh({ counts: ['2026-12-01', { players: 10, completions: 3 }] });
  await page.selectOption('[data-eco-source]', 'game');
  assert.deepEqual(await ratios(), ['30%']);
  await refresh({ counts: ['2026-12-02', { players: 20 }] });
  assert.deepEqual(await ratios(), ['—']);
  await page.selectOption('[data-eco-day]', '2026-12-01');
  assert.deepEqual(await ratios(), ['30%']);
  await refresh({ scope: 'desktop', counts: ['2026-12-03', { downloads: 500, activations: 40, buyers: 2 }] });
  await page.selectOption('[data-eco-source]', 'desktop');
  assert.deepEqual(await ratios(), ['5%']);
  assert.doesNotMatch(await funnel.innerText(), /500/);
  assert.deepEqual(requests, []);
});
