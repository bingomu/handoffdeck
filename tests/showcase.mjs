import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { isAbsolute, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const modulePath = process.env.PLAYWRIGHT_MODULE || 'playwright';
const { chromium } = await import(isAbsolute(modulePath) ? pathToFileURL(modulePath).href : modulePath);

// Cover solid paper and numbered bubbles with the rendered
// colors. Canvas text has several distinct colors on the same surface.
async function checkContrast(page, selector='.cv-cell') {
  const cards = await page.locator(selector).all();
  assert.ok(cards.length,selector);
  async function check(card, state) {
    await card.evaluate(async (cell,state)=>{
      const key = cell.dataset.cvKey || cell.className;
      await Promise.all(cell.getAnimations({subtree:true}).map(a=>a.finished));
      if (!cell.matches(state)) throw Error(key+' missing '+state);
      const ctx = document.createElement('canvas').getContext('2d',{willReadFrequently:true});
      function luminance(color) {
        ctx.clearRect(0,0,1,1);
        ctx.fillStyle=color;
        ctx.fillRect(0,0,1,1);
        const pixel=ctx.getImageData(0,0,1,1).data;
        if (pixel[3]!==255) throw Error('Expected opaque colors on '+key);
        const [r,g,b]=Array.from(pixel,x=>x/255)
          .map(v=>v<=0.04045 ? v/12.92 : ((v+0.055)/1.055)**2.4);
        return 0.2126*r+0.7152*g+0.0722*b;
      }
      const style=getComputedStyle(cell);
      if (style.backgroundImage!=='none') throw Error('Contrast check needs a solid background');
      const bg = luminance(style.backgroundColor);
      const texts=cell.matches('.cv-cell') ? cell.querySelectorAll('.cv-head,.cv-copy,.cv-check,.cv-status') : [cell];
      for (const text of texts) {
        const fg = luminance(getComputedStyle(text).color);
        const ratio = (Math.max(bg,fg)+0.05)/(Math.min(bg,fg)+0.05);
        if (ratio<4.5) throw Error(key+' '+state+' '+text.className+' contrast '+ratio);
      }
    },state);
  }
  await page.mouse.move(0,0);
  for (const card of cards) await check(card,':not(:hover,:focus)');
  for (const card of cards) {
    await card.hover();
    await check(card,':hover');
  }
  await page.mouse.move(0,0);
  await cards[0].focus();
  await page.keyboard.press('Shift+Tab');
  for (const card of cards) {
    await page.keyboard.press('Tab');
    await check(card,':focus-visible');
  }
}

// Decode our writer's uncompressed text runs through each page's Unicode map.
// A PDF with only an image or an unused font must not pass the copy check.
function canvasPdfText(pdf) {
  const objects = new Map(Array.from(pdf.matchAll(/^(\d+) 0 obj\n([\s\S]*?)\nendobj$/gm),
    ([,id,body])=>[id,body]));
  function resolve(body,key) {
    const id = body.match(new RegExp('/'+key+' (\\d+) 0 R'))?.[1];
    assert.ok(objects.has(id),'Missing PDF reference /'+key);
    return objects.get(id);
  }
  return [...objects.values()].filter(body=>/^<< \/Type \/Page\b/.test(body)).map(page=>{
    const map = resolve(resolve(page,'Text'),'ToUnicode');
    const chars = new Map(Array.from(map.matchAll(/<([0-9a-f]{4})> <([0-9a-f]+)>/gi),
      ([,code,hex])=>[code,Buffer.from(hex,'hex').swap16().toString('utf16le')]));
    const runs = resolve(page,'Contents').matchAll(/<([0-9a-f]+)> Tj/gi);
    const text = Array.from(runs,([,run])=>run.replace(/.{4}/g,code=>chars.get(code)??'�')).join('\n');
    assert.match(text,/\p{Script=Han}{2,}/u);
    assert.doesNotMatch(text,/\uFFFD/);
    return text;
  });
}

async function checkCanvasDownload(page, button, format) {
  const [download] = await Promise.all([
    page.waitForEvent('download',{timeout:30000}),
    button.click(),
  ]);
  const name = download.suggestedFilename();
  const bytes = await readFile(await download.path());
  if (format==='png') {
    assert.match(name,/\.png$/);
    assert.equal(bytes.toString('hex',0,8),'89504e470d0a1a0a');
    assert.ok(bytes.readUInt32BE(16)>=3500);
  } else {
    assert.match(name,/\.pdf$/);
    assert.equal(bytes.toString('ascii',0,5),'%PDF-');
    assert.ok(bytes.subarray(-32).toString('ascii').trimEnd().endsWith('%%EOF'));
    const pages = canvasPdfText(bytes.toString('latin1'));
    assert.ok(pages.some(text=>text.includes('山行画册')));
    if (format==='report') {
      assert.match(name,/商业分析报告/);
      assert.ok(pages.length>=6);
      assert.ok(pages.some(text=>text.includes('精益画布') && text.includes('核心问题')));
    } else {
      assert.equal(pages.length,1);
      assert.match(pages[0],/价值主张/);
    }
  }
}

async function checkCanvasPresentation(page) {
  const screen = page.locator('.cv-screen');
  for (const [tool,width] of [['model',1366],['lean',1366],['swot',1366],['market',1366],['targets',1366],['model',390],['lean',390]]) {
    await page.setViewportSize({width,height:width===390 ? 844 : 768});
    await page.locator('[data-cv-tool='+tool+']').click();
    for (const selector of ['[data-cv-export=png]','[data-cv-export=pdf]','[data-cv-report]']) {
      await page.locator(selector+':visible').waitFor();
    }
    await page.locator('[data-cv-expand]:visible').click();
    await screen.waitFor();
    for (const format of ['png','pdf']) {
      const button = screen.locator('[data-cv-export='+format+']');
      await button.waitFor();
      if (tool==='model' && width===1366) await checkCanvasDownload(page,button,format);
    }
    if (tool==='market') {
      assert.equal(await screen.locator('[data-cv-factor]').count(),5);
      await screen.locator('[data-cv-factor=money]').click();
      await screen.locator('[data-cv-factor=money][aria-pressed=true]').waitFor();
    } else if (tool==='targets') {
      await screen.locator('[data-tg=price]').fill('79');
    } else {
      await page.waitForFunction(count=>{
        const panel = document.querySelector('.cv-screen');
        const cards = [...panel.querySelectorAll('.cv-cell')];
        return panel.scrollHeight<=panel.clientHeight+1 && panel.scrollWidth<=panel.clientWidth+1 &&
          cards.length===count && cards.every(card=>{
            const r = card.getBoundingClientRect();
            return r.width>0 && r.height>0 && r.left>=0 && r.top>=0 && r.right<=innerWidth+1 && r.bottom<=innerHeight+1;
          });
      },tool==='swot'?4:9);
    }
    await screen.locator('[data-cv-collapse]').click();
    await screen.waitFor({state:'hidden'});
    await page.locator('[data-cv-expand]:focus').waitFor();
    if (tool==='targets') {
      assert.equal(await page.locator('[data-tg=price]:visible').inputValue(),'79');
      await checkCanvasDownload(page,page.locator('[data-cv-report]:visible'),'report');
    }
  }
}

test('isolated tour compares fictional periods, plans, notes and source dependencies', async (t) => {
  const browser = await chromium.launch({ channel:'chrome', headless:true });
  t.after(()=>browser.close());
  const page = await browser.newPage({ viewport:{width:1366,height:900}, locale:'zh-CN' });
  page.setDefaultTimeout(4000);
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text());});
  await page.addInitScript(()=>{
    for (const action of ['getItem','setItem','removeItem','clear']) {
      Storage.prototype[action] = ()=>{console.error('Unexpected storage access: '+action);};
    }
  });
  await page.route('**/*',route=>{
    const url = new URL(route.request().url());
    if (url.origin==='http://localhost' && route.request().method()==='GET' && /^\/[a-z0-9.]+\.(js|css|html)$/.test(url.pathname)) {
      const path = url.pathname==='/showcase.diagram.html' ? '../scripts/architecture.html' : '../web'+url.pathname;
      return route.fulfill({path:fileURLToPath(new URL(path,import.meta.url))});
    }
    errors.push(url.href);
    return route.abort();
  });
  await page.goto('http://localhost/showcase.html?lang=zh');
  assert.deepEqual(errors,[]);
  const el = selector=>page.locator(selector);
  const visit = async key=>{
    await el(`[data-page="${key}"]`).click();
    await el(`[data-page="${key}"][aria-current]`).waitFor();
  };
  async function inspect(name) {
    const width = page.viewportSize().width;
    const overflow = await page.evaluate(()=>document.documentElement.scrollWidth - innerWidth);
    assert.ok(overflow<=1,`${name} at ${width}px: ${overflow}px overflow`);
    if (process.env.SHOWCASE_SCREENSHOTS) {
      await page.screenshot({path:join(process.env.SHOWCASE_SCREENSHOTS,`${width}-${name}.png`),fullPage:true});
    }
  }
  await el('[data-eco-amount=net]').waitFor();
  await inspect('analytics');
  assert.match(await el('[data-eco-amount=net]').textContent(),/4,566/);
  await el('[data-eco-period]').selectOption('2');
  assert.match(await el('[data-eco-amount=net]').textContent(),/−272/);
  await el('[data-eco-source]').selectOption('search_console');
  await el('[data-eco-day]').selectOption('2026-11-28');
  assert.match(await el('.eco-stages').innerText(),/4,950/);
  await el('[data-eco-field=price]').fill('29');
  assert.match(await el('[data-eco-result]').textContent(),/500/);
  await el('[data-eco-period]').selectOption('0');
  assert.equal(await el('[data-eco-field=price]').inputValue(),'29');
  for (const width of [1366,980,390]) {
    await page.setViewportSize({width,height:width===390?844:900});
    await page.reload();
    await el('[data-eco-period]').waitFor();
    await inspect('analytics');
    if (width<700) {
      const funnel = await el('.eco-funnel').boundingBox();
      const waterfall = await el('.eco-waterfall').boundingBox();
      assert.ok(waterfall.y>=funnel.y+funnel.height);
    }
    await visit('plan');
    await el('[data-roadmap]').click();
    await el('[data-simulate]').click();
    assert.equal(await el('.dm-branch:last-child .leaf-clear').count(),2);
    await inspect('plan');
    await el('[data-map-pick]').selectOption('step3');
    assert.equal(await el('[data-map-pick]').inputValue(),'step3');
    await visit('returns');
    assert.equal(await el('.roi-dot').count(),3);
    await el('.roi-dot').nth(1).click();
    assert.match(await el('.roi-wrap aside').textContent(),/11,280/);
    if (width===1366) {
      await page.emulateMedia({colorScheme:'dark'});
      await el('html[data-theme=dark]').waitFor();
      await el('#demoTheme').focus();
      await checkContrast(page,'.roi-dot');
      await page.emulateMedia({colorScheme:'light'});
    }
    await inspect('returns');
    await visit('scenario');
    const initial = await el('.plan-output').textContent();
    await el('[data-mode-plan=custom]').click();
    await el('[data-weight=sample-album]').fill('20');
    assert.notEqual(await el('.plan-output').textContent(),initial);
    await inspect('scenario');
    await visit('mind');
    await el('[data-branch=goals]').click();
    assert.match(await el('.mind-detail').textContent(),/6 \/ 8/);
    await inspect('mind');
    await visit('notes');
    assert.equal(await el('[data-paper]').count(),6);
    assert.equal(await el('.wall-lines').evaluate(node=>getComputedStyle(node).fill),'none');
    await inspect('notes');
    if (width===1366) await page.emulateMedia({colorScheme:'dark'});
    const paper=el('[data-paper=note0]');
    const edge=node=>getComputedStyle(node).borderTopColor;
    await el('[data-read-note=note0]:visible').click();
    assert.equal(await el('#reader').isVisible(),true);
    if (width===1366) {
      assert.equal(await el('#reader').evaluate(edge),await paper.evaluate(edge));
      const darkPaper=await paper.evaluate(el=>getComputedStyle(el).backgroundImage);
      await page.emulateMedia({colorScheme:'light'});
      await el('html[data-theme=light]').waitFor();
      assert.notEqual(await paper.evaluate(el=>getComputedStyle(el).backgroundImage),darkPaper);
    }
    await inspect('reader');
    await el('#close').click();
    await el('[data-wall=link]').first().click();
    await el('[data-read-note=note1]:visible').click();
    assert.equal(await el('.wall-lines path').count(),4);
    assert.ok(!await el('#reader').isVisible());
    await el('[data-wall=group]').first().click();
    await el('.wall-group input').fill('临时分组');
    await inspect('group');
    await el('.wall-group .primary').click();
    assert.equal((await el('[data-wall=group]').first().textContent()).trim(),'临时分组');
    await el('[data-wall=arrange]').click();
    await el('[data-wall=undo]').click();
    await visit('diagram');
    const frame = page.frameLocator('#sampleDiagram iframe');
    await frame.locator('[data-node-id=preview]').click();
    await frame.locator('[data-node-id=license][data-linked=out]').waitFor();
    if (width===1366) {
      const body = frame.locator('body');
      const paper = await body.evaluate(el=>getComputedStyle(el).backgroundColor);
      await el('#demoTheme').click();
      await el('#themeDialog label:has(input[value=dark])').click();
      await page.keyboard.press('Escape');
      await frame.locator('style#night[media="screen"]').waitFor({state:'attached'});
      assert.notEqual(await body.evaluate(el=>getComputedStyle(el).backgroundColor), paper);
      await frame.locator('[data-node-id=license][data-linked=out]').waitFor();
      await el('#demoTheme').click();
      await el('#themeDialog label:has(input[value=system])').click();
      await page.keyboard.press('Escape');
    }
    // The sandbox reports its content height via ResizeObserver after selection.
    await page.waitForFunction(async () => {
      const frame = document.querySelector('iframe');
      const before = frame.style.height;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return before && before === frame.style.height && frame.clientHeight > 300;
    });
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.waitForFunction(()=>scrollY===0);
    await inspect('diagram');
    const height = await page.evaluate(()=>document.documentElement.scrollHeight);
    await el('.return-top').click();
    assert.equal(await page.evaluate(()=>scrollY),0);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollHeight),height);
    await visit('notes');
    await Promise.all([page.waitForEvent('load'),el('#reset').click()]);
    assert.notEqual((await el('[data-wall=group]').first().textContent()).trim(),'临时分组');
    assert.equal(await el('.wall-lines path').count(),3);
    await visit('analytics');
  }
  await visit('canvas');
  assert.equal(await el('[data-cv-status]').count(),9);
  await checkContrast(page);
  await el('#demoTheme').click();
  await el('#themeDialog label:has(input[value=dark])').click();
  await page.keyboard.press('Escape');
  assert.equal(await el('html').getAttribute('data-theme'),'dark');
  await checkContrast(page);
  assert.equal(await page.evaluate(()=>document.cookie),'');
  await el('#demoTheme').click();
  await el('#themeDialog label:has(input[value=system])').click();
  await page.keyboard.press('Escape');
  await el('[data-cv-dismiss]').click();
  assert.equal(await el('.cv-ask').count(),0);
  await el('[data-cv-analyze]').click();
  assert.equal(await el('.cv-ask').count(),1);
  await el('[data-cv-tool=swot]').click();
  assert.equal(await el('[data-cv-status]').count(),4);
  await checkContrast(page);
  await el('[data-cv-key=weaknesses]').click();
  assert.match(await el('.cv-basis').innerText(),/3,000/);
  await el('.cv-x').click();
  await el('[data-cv-tool=model]').click();
  await el('[data-cv-key=value]').click();
  await el('.cv-dialog textarea[name=claim]').fill('模拟想法');
  await el('.cv-save').click();
  await el('[data-cv-key=value]').filter({hasText:'模拟想法'}).waitFor();
  const original = await el('.cv-model .cv-copy').allTextContents();
  assert.equal(original.length,9);
  await el('[data-cv-tool=lean]').click();
  assert.equal(await el('.cv-lean .cv-cell').count(),9);
  await checkContrast(page);
  const problem = el('[data-cv-key=leanProblem]');
  const claim = '徒步后难以按路线挑选照片';
  await problem.click();
  await el('.cv-dialog textarea[name=claim]').fill(claim);
  await el('.cv-save').click();
  await problem.filter({hasText:claim}).waitFor();
  await el('[data-cv-tool=model]').click();
  assert.deepEqual(await el('.cv-model .cv-copy').allTextContents(),original);
  await el('[data-cv-tool=lean]').click();
  assert.equal(await problem.locator('.cv-copy').textContent(),claim);
  await el('[data-cv-tool=market]').click();
  await el('[data-cv-factor=demand]').click();
  assert.match(await el('.cv-market').textContent(),/3,000/);
  await el('[data-cv-tool=targets]').click();
  assert.match(await el('.tg-route').textContent(),/1,667/);
  await el('[data-cv-tool=model]').click();
  await el('[data-cv-test]').click();
  await el('#reader[open]').waitFor();
  assert.equal(await el('#reader.note-preview').count(),0);
  await el('#close').click();
  await page.reload();
  await el('[data-cv-key=value]').waitFor();
  assert.doesNotMatch(await el('[data-cv-key=value]').textContent(),/模拟想法/);
  await el('[data-cv-tool=lean]').click();
  assert.notEqual(await problem.locator('.cv-copy').textContent(),claim);
  await checkCanvasPresentation(page);
  await page.goto('http://localhost/showcase.html?lang=en#plan');
  await el('.brief-viz').waitFor();
  assert.equal(await el('#badge').textContent(),'Demo project');
  await inspect('en-plan');
  assert.equal(await page.evaluate(()=>scrollY),0);
  await el('[data-visit=analytics]:visible').click();
  await el('[data-eco-period]').waitFor();
  await el('#next').click();
  await el('.brief-viz').waitFor();
  await el('[data-lens=scenario]:visible').click();
  await el('.plan-grid').waitFor();
  assert.deepEqual(errors,[]);
});
