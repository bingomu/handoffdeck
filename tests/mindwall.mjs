import assert from 'node:assert/strict';

// The shared fixture sets up a temporary project, registry and browser profile.
export async function checkMindWall(t, workspace) {
  const { page, project, read } = await workspace(t, 'zh-CN');
  const url = project('Mind').url;
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(url + '?lang=zh&view=notes');
  const { session } = await read();
  for (const body of ['首次使用引导', '定价 <script> 测试', '推广渠道']) {
    const response = await page.request.post(url + 'api/notes', {
      headers: { 'X-HandoffDeck-Session': session },
      data: { body, kind: 'thought', tags: body.includes('首次') ? ['入门'] : [] },
    });
    assert.ok(response.ok());
  }
  // An independent update to the market report must invalidate the rendered branch.
  let audience = '独立开发者';
  await page.route('**/api/board', async route => {
    const response = await route.fetch();
    const data = await response.json();
    data.market = { status: 'ready', reviewed: '2026-01-01', report: {
      audience, sources: [
        { title: '网页', url: 'https://example.org/', fact: '引用' },
        { title: '无效', url: 'javascript:void(0)' },
      ],
    } };
    await route.fulfill({ response, json: data });
  });
  await page.goto(url + '?lang=zh&view=home&mind=market');
  const detail = page.locator('.mind-detail');
  await detail.getByText(audience).waitFor();
  assert.equal(await detail.locator('a').count(), 1);
  audience = '新的目标用户';
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await detail.getByText(audience).waitFor();
  await page.locator('[data-branch=notes]').click();
  assert.match(await detail.innerText(), /#入门/);
  assert.match(await detail.innerText(), /变现/);
  await detail.getByText('定价 <script> 测试', { exact: false }).click();
  await page.locator('#readerClose').click();
  await detail.locator('[data-view=notes]').click();
  await page.locator('#wallToggle').click();
  const paper = page.locator('#noteWall article');
  const body = paper.first().locator('.wall-body');
  await body.waitFor();
  assert.equal(await paper.count(), 3);
  await paper.first().locator('[data-wall=link]').click();
  await paper.nth(1).locator('.wall-body').click();
  const connections = page.locator('.wall-lines path');
  assert.equal(await connections.count(), 1);

  // A gesture must not also open the note. Preserve placement across reload.
  const before = await body.boundingBox();
  await page.mouse.move(before.x+10, before.y+10);
  await page.mouse.down();
  await page.mouse.move(before.x+28, before.y+24, { steps: 5 });
  await page.mouse.up();
  assert.equal(await page.locator('#noteReader').isVisible(), false);
  const after = await body.boundingBox();
  assert(Math.abs(after.x-before.x-18) < 1);
  const group = paper.first().locator('[data-wall=group]');
  await group.click();
  await page.locator('.wall-group input').fill('试用 <test>');
  await page.locator('.wall-group input').press('Enter');
  await page.reload();
  await body.waitFor();
  assert.equal(await connections.count(), 1);
  assert.equal(await group.innerText(), '试用 <test>');
  assert(Math.abs(after.x - (await body.boundingBox()).x) < 1);
  const { notes } = await read();
  assert.equal(notes.some(n => n.tags?.includes('试用 <test>')), false);
  await body.press('ArrowRight');
  assert((await body.boundingBox()).x > after.x);
  await page.locator('[data-wall=arrange]').click();
  await page.locator('[data-wall=undo]').click();
  await page.locator('[data-wall=in]').click();
  await page.locator('[data-wall=fit]').click();
  await page.setViewportSize({ width: 375, height: 800 });
  await page.locator('.wall-tools select').selectOption({ index: 1 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await paper.first().locator('[data-convert]').click();
  await page.locator('#newName').fill('开发轻量版专注模式');
  await page.locator('#newForm button[type=submit]').click();
  await page.locator('#detail').waitFor();
  assert((await read()).notes.some(n => n.task_id));
  assert.deepEqual(errors, []);
}
