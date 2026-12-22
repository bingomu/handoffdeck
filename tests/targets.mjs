import assert from 'node:assert/strict';
import test from 'node:test';
import { isAbsolute, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const browserModule = process.env.PLAYWRIGHT_MODULE || 'playwright';
const { chromium } = await import(isAbsolute(browserModule) ? pathToFileURL(browserModule).href : browserModule);

test('goal scenarios isolate estimates, apply comparable records and update responsive views', async t => {
  const browser = await chromium.launch({ channel:'chrome', headless:true });
  t.after(()=>browser.close());
  const page = await browser.newPage({locale:'zh-CN'});
  const errors = [];
  page.setDefaultTimeout(3000);
  page.on('pageerror', e => errors.push(e.message));
  await page.addInitScript(()=>{
    for (const key of ['getItem','setItem','removeItem','clear']) {
      Storage.prototype[key] = () => { throw Error(key); };
    }
  });
  await page.route('**/*', async route=>{
    const url = new URL(route.request().url());
    if (url.origin==='http://localhost' && url.pathname==='/') {
      return route.fulfill({contentType:'text/html', body:`<!doctype html>
        <meta charset="UTF-8"><link rel="stylesheet" href="showcase.css"><link rel="stylesheet" href="targets.css">
        <a id="language"></a><div id="brandCn"></div><main></main><footer></footer>
        <script type="module">
        import {sample} from './showcase.data.js';
        import {createTargets} from './targets.js';
        window.render=createTargets(document.querySelector('main'));
        window.original=JSON.stringify(sample);
        window.sample=sample;
        render(sample);
        </script>`});
    }
    if (url.origin==='http://localhost' && /^\/[a-z0-9.]+\.(js|css)$/.test(url.pathname)) {
      return route.fulfill({path:fileURLToPath(new URL('../web'+url.pathname,import.meta.url))});
    }
    errors.push(url.href);
    return route.abort();
  });
  const field = key=>page.locator(`[data-tg="${key}"]`);
  const metrics = ()=>page.locator('.tg-route strong').allTextContents();
  const payout = ()=>page.locator('.tg-breakdown b').allTextContents();
  const reset = ()=>page.locator('[data-tg-reset]').click();
  async function inspect(lang, width) {
    await page.setViewportSize({width,height:900});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
    if (process.env.TARGETS_SHOTS) await page.locator('main').screenshot({
      path:join(process.env.TARGETS_SHOTS,`${lang}-${width}.png`),
    });
  }
  await page.goto('http://localhost/?lang=zh');
  assert.deepEqual(errors,[]);
  assert.deepEqual(await metrics(), ['¥1,180','25','1,667']);
  assert.deepEqual(await payout(), ['¥1,225','¥183.75','¥1,041.25']);
  for (const w of [1366,750,390]) await inspect('zh',w);
  await field('fee').fill('30');
  assert.deepEqual(await metrics(), ['¥1,180','25','1,667']);
  assert.deepEqual(await payout(), ['¥1,225','¥367.50','¥857.50']);
  await field('price').fill('59');
  await field('conversion').fill('2');
  assert.deepEqual(await metrics(), ['¥1,180','20','1,000']);
  await page.evaluate(()=>render({...sample,profile:{business:{...sample.profile.business,current:'10003'}}}));
  assert.deepEqual(await metrics(), ['¥0','0','0']);
  assert.equal(await field('price').inputValue(),'59');
  await page.evaluate(()=>render({...sample,instance:'other'}));
  assert.equal(await field('price').inputValue(),'49');
  await page.evaluate(()=>render(sample));
  assert.equal(await field('price').inputValue(),'59');
  await reset();
  assert.deepEqual(await metrics(), ['¥1,180','25','1,667']);
  assert.equal(await page.evaluate(()=>JSON.stringify(sample)===original),true);
  await page.evaluate(()=>render({instance:'local',profile:{business:{period:'2026-11',currency:'CNY',target:'0.30',price:'0.10'}},
    journey:{periods:[
      {start:'2026-12-01',end:'2026-12-31',buyers:'7',visitors:'12',currency:'USD',gross:'99'},
      {start:'2026-11-01',end:'2026-11-30',buyers:'1',visitors:'3',currency:'CNY',gross:'0.00'},
    ]}}));
  assert.deepEqual(await metrics(),['¥0.30','3','9']);
  await field('conversion').fill('0');
  assert.deepEqual(await metrics(),['¥0.30','3','—']);
  await field('price').fill('1e6');
  await field('fee').fill('100.1');
  assert.equal(await page.locator('[aria-invalid=true]').count(),2);
  assert.deepEqual(await metrics(),['¥0.30','—','—']);
  await page.evaluate(()=>render({...sample,profile:{business:{...sample.profile.business,current:'',period:'<img>很长的未指定周期'.repeat(8)}}}));
  assert.equal(await field('current').inputValue(),'');
  assert.deepEqual(await metrics(),['¥10,000','205','13,667']);
  await inspect('long',320);
  await field('current').fill('-1');
  assert.deepEqual(await metrics(),['—','—','—']);
  await inspect('invalid',390);

  const compare = overrides=>page.evaluate(options=>{
    const currency='USD';
    const business={currency,period:'2026-12',target:'250',price:'8',...options.business};
    const scenarios={currency,prices:['8','12.50','12.5','0','invalid'],note:'<img src=x> draft',...options.scenarios};
    render({instance:'proposed',profile:{business},journey:options.journey,canvasReview:{scenarios,stale:options.stale}});
  },overrides);
  const prices = page.locator('[data-tg-quote]');
  const rates = page.locator('[data-tg-rate]');
  const traffic = ()=>rates.locator('b').allTextContents();
  await compare({});
  assert.equal(await prices.count(),2);
  assert.equal(await page.locator('.tg-comparisons img').count(),0);
  assert.equal(await field('conversion').inputValue(),'');
  assert.deepEqual(await metrics(),['$250','32','—']);
  assert.deepEqual(await prices.locator('b').allTextContents(),['32','$256','20','$250']);
  assert.deepEqual(await traffic(),['3,200','1,600','640']);
  for (const w of [1366,940,750,390,320]) await inspect('compare',w);
  await prices.last().locator('strong').click();
  assert.equal(await field('price').inputValue(),'12.50');
  assert.equal(await prices.last().getAttribute('aria-pressed'),'true');
  assert.deepEqual(await traffic(),['2,000','1,000','400']);
  await rates.nth(1).click();
  assert.equal(await field('conversion').inputValue(),'2');
  assert.deepEqual(await metrics(),['$250','20','1,000']);
  await field('current').fill('100');
  await field('fee').fill('22');
  assert.deepEqual(await prices.locator('b').allTextContents(),['19','$152','12','$150']);
  assert.deepEqual(await traffic(),['1,200','600','240']);
  await field('current').fill('250');
  assert.deepEqual(await prices.locator('b').allTextContents(),['0','$0','0','$0']);
  assert.equal(await rates.count(),0);
  await reset();
  assert.equal(await field('conversion').inputValue(),'');
  assert.equal(await field('price').inputValue(),'8');
  await compare({stale:true});
  assert.equal(await prices.count(),0);
  assert.doesNotMatch(await page.locator('main').innerText(),/img src/);
  await compare({scenarios:{currency:'CNY'}});
  assert.equal(await prices.count(),0);
  await compare({journey:{periods:[{currency:'USD',start:'2026-12-01',end:'2026-12-31',buyers:0,visitors:190,gross:0}]}});
  assert.equal(await rates.count(),0);
  assert.equal(await field('conversion').inputValue(),'0');
  await inspect('observed',390);
  await page.goto('http://localhost/?lang=en');
  for (const w of [920,390]) await inspect('en',w);
  await compare({});
  for (const w of [1366,390,320]) await inspect('compare-en',w);
  await compare({business:{target:'999999999999.99',price:'0.01'},scenarios:{
    prices:['0.01','123456789012.34'],note:'Unconfirmed estimate '.repeat(6),
  }});
  await inspect('compare-long',320);
  assert.deepEqual(errors,[]);
});
