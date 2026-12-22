// Run with node --test tests/handoff.mjs, Playwright and Google Chrome.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { copyFileSync, cpSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, isAbsolute, join } from 'node:path';
import { createInterface } from 'node:readline';
import { after, before, test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const modulePath = process.env.PLAYWRIGHT_MODULE || 'playwright';
const { chromium } = await import(isAbsolute(modulePath) ? pathToFileURL(modulePath).href : modulePath);
const python = process.env.PYTHON || 'python3';
const script = fileURLToPath(new URL('../board.py', import.meta.url));
let browser;
before(async () => {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
});
after(async () => browser?.close());

async function startBoard(t, layout) {
  const root = mkdtempSync(join(tmpdir(), 'handoff-'));
  const location = layout === 'demo' ? root : join(root, layout === 'project-claude' ? '.claude' : '.agents', 'skills', 'handoffdeck');
  if (layout) {
    mkdirSync(location, { recursive: true });
    copyFileSync(script, join(location, 'board.py'));
    for (const part of ['web', 'scripts']) {
      cpSync(join(dirname(script), part), join(location, part), { recursive: true });
    }
  }
  const project = layout === 'demo' ? join(root, 'demo') : root;
  const args = ['-B', layout ? join(location, 'board.py') : script, '--project', project];
  const cli = (...command) => JSON.parse(execFileSync(python, [...args, ...command], { encoding: 'utf8' }));
  let server;
  t.after(async () => {
    if (server?.pid && server.exitCode === null && server.signalCode === null) {
      const exit = once(server, 'exit');
      server.kill();
      await exit;
    }
    rmSync(root, { recursive: true, force: true });
  });
  const info = cli('init', '--name', 'Handoff test', ...(layout === 'demo' ? ['--demo'] : []));
  server = spawn(python, [...args, 'serve', '--port', '0'], {
    stdio: ['ignore', 'pipe', 'inherit'],
    env: { ...process.env, HANDOFFDECK_HOME: join(root, 'registry'), HANDOFFDECK_UPDATE_CHECK_DISABLED: '1', HANDOFFDECK_ARCHIFY: '' },
  });
  const lines = createInterface({ input: server.stdout });
  const [line] = await once(lines, 'line', { signal: AbortSignal.timeout(8000) });
  lines.close();
  return { cli, root, info, url: JSON.parse(line).url };
}

for (const layout of ['project-skill', 'project-claude', 'demo']) {
  test('Copied command reads only the intended task — ' + layout, async (t) => {
    const { cli, url, info, root } = await startBoard(t, layout);
    const task = cli('add', '私有任务标题', '--owner', 'ai', '--note', '不应复制的备注');
    const page = await browser.newPage({ locale: 'zh-CN', permissions: ['clipboard-read', 'clipboard-write'] });
    t.after(() => page.close());
    page.setDefaultTimeout(5000);
    await page.goto(url + '#' + task.id);
    await page.locator('#handoff').click();
    await page.getByText('已复制交接语').waitFor();
    const prompt = await page.evaluate(() => navigator.clipboard.readText());
    const health = await (await page.request.get(url + 'health')).json();
    for (const secret of [root, task.title, task.note, health.session, info.project]) {
      assert.ok(!prompt.includes(secret));
    }
    const commands = prompt.split('\n').filter(line => line.startsWith('python3 '));
    const path = layout === 'demo' ? 'board.py --project demo'
      : layout === 'project-claude' ? '.claude/skills/handoffdeck/board.py --project .'
      : '.agents/skills/handoffdeck/board.py --project .';
    const base = 'python3 ' + path + ' --expect-instance ' + info.instance;
    assert.equal(commands[0], base + ' show ' + task.id);
    assert.ok(commands[1].startsWith(base + ' update ' + task.id + ' --version '));
    assert.ok(commands[1].includes('--append-note'));
    const saved = execFileSync(python, commands[0].split(' ').slice(1), { cwd: root, encoding: 'utf8' });
    assert.deepEqual(JSON.parse(saved), task);
  });
}

test('Status dots belong to list rows, never to the task editor', async (t) => {
  const { cli, url } = await startBoard(t);
  const task = cli('add', '检查状态切换');
  const page = await browser.newPage({ locale: 'zh-CN', colorScheme: 'dark' });
  t.after(() => page.close());
  await page.goto(url + '?lang=zh&view=list');
  const hasDot = select => select.evaluate(el =>
    getComputedStyle(el.parentElement, '::before').content !== 'none');
  assert.equal(await hasDot(page.locator(`[data-status="${task.id}"]`)), true);
  await page.locator(`#items [data-open="${task.id}"]`).click();
  const status = page.locator('#detailStatus');
  assert.equal(await hasDot(status), false);
  await status.selectOption('active');
  assert.equal(await hasDot(status), false);
});

for (const scenario of ['close', 'escape', 'filter', 'merge']) {
  test(`CLI completes a task during a browser edit — ${scenario}`, async (t) => {
    const { cli, url } = await startBoard(t);
    const task = cli('add', '校对导出时间', '--owner', 'ai', '--note', '初稿');
    const page = await browser.newPage({ locale: 'zh-CN', viewport: { width: 1360, height: 860 } });
    t.after(() => page.close());
    page.setDefaultTimeout(5000);
    const filtered = scenario === 'filter';
    await page.goto(url + (filtered ? '?view=list&status=todo' : '?view=board'));
    const opener = page.locator(`${filtered ? '#items' : '#lanes'} [data-open="${task.id}"]`);
    await opener.click();
    const note = page.locator('#note');
    const submit = page.locator('#editForm button[type=submit]');
    const draft = '保留时区';
    await note.fill(draft);
    const latest = cli('update', task.id, '--version', String(task.version), '--status', 'done',
      '--note', '导出已核对');
    const [response] = await Promise.all([
      page.waitForResponse(r => r.request().method() === 'PATCH'),
      submit.click(),
    ]);
    assert.equal(response.status(), 409);
    await page.locator('#editError').getByText(latest.note, { exact: false }).waitFor();
    assert.equal(await note.inputValue(), draft);
    assert.equal(await page.locator('#detailStatus').inputValue(), 'done');
    assert.deepEqual(cli('show', task.id), latest);

    const expected = { ...latest };
    if (scenario === 'merge') {
      expected.note = latest.note + '\n' + draft;
      expected.version++;
      await note.fill(expected.note);
      await submit.click();
    } else {
      page.once('dialog', dialog => dialog.accept());
      if (scenario === 'escape') await page.keyboard.press('Escape');
      else await page.locator('[data-action="close-detail"]').click();
    }
    await page.locator('#detail').waitFor({ state: 'hidden' });
    // Check immediately, before a later poll or a tab switch can hide a stale action.
    if (filtered) {
      assert.equal(await opener.count(), 0);
      assert.equal(await page.locator('[data-state="todo"]').getAttribute('aria-pressed'), 'true');
      assert.equal(await page.locator('[data-state="done"] .count').innerText(), '1');
    } else {
      const action = page.locator(`[data-move="${task.id}"]`);
      assert.equal(await action.evaluate(el => el.closest('[data-column]').dataset.column), 'done');
      assert.equal(await action.getAttribute('data-to'), 'todo');
      assert.equal(await action.innerText(), '重新打开');
    }
    assert.deepEqual(cli('show', task.id), expected);
  });
}

test('Changing the UI language preserves the board, task text and handoff identity', async (t) => {
  const { cli, url, info } = await startBoard(t, 'project-skill');
  const task = cli('add', '接力板 · ship it', '--owner', 'ai', '--note', '全局看板');
  const page = await browser.newPage({ locale: 'en-US', permissions: ['clipboard-read', 'clipboard-write'] });
  t.after(() => page.close());
  page.setDefaultTimeout(5000);
  await page.goto(url + '?view=list');
  await page.locator('#items [data-open="' + task.id + '"]').click();
  assert.equal(await page.locator('#detailTitle').innerText(), 'Task details');
  assert.equal(await page.locator('#editTitle').inputValue(), task.title);
  assert.equal(await page.locator('#note').inputValue(), task.note);
  await page.locator('#handoff').click();
  await page.getByText('Handoff copied').waitFor();
  const prompt = await page.evaluate(() => navigator.clipboard.readText());
  assert.ok(prompt.includes('--expect-instance ' + info.instance + ' show ' + task.id));
  assert.ok(!/[\u4e00-\u9fff]/.test(prompt));
  await page.keyboard.press('Escape');
  await page.locator('#language').click();
  await page.locator('#items [data-open="' + task.id + '"]').click();
  assert.equal(await page.locator('#detailTitle').innerText(), '待办详情');
  assert.equal(await page.locator('#note').inputValue(), task.note);
  assert.deepEqual(cli('show', task.id), task);
});
