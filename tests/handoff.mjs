// Run with node --test tests/handoff.mjs, Playwright and Google Chrome.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { isAbsolute, join } from 'node:path';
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

async function startBoard(t) {
  const root = mkdtempSync(join(tmpdir(), 'handoff-'));
  const args = ['-B', script, '--project', root];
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
  cli('init', '--name', 'Handoff test');
  server = spawn(python, [...args, 'serve', '--port', '0'], { stdio: ['ignore', 'pipe', 'inherit'] });
  const lines = createInterface({ input: server.stdout });
  const [line] = await once(lines, 'line', { signal: AbortSignal.timeout(8000) });
  lines.close();
  return { cli, url: JSON.parse(line).url };
}

for (const scenario of ['close', 'escape', 'filter', 'merge']) {
  test(`CLI completes a task during a browser edit — ${scenario}`, async (t) => {
    const { cli, url } = await startBoard(t);
    const task = cli('add', '校对导出时间', '--owner', 'ai', '--note', '初稿');
    const page = await browser.newPage({ viewport: { width: 1360, height: 860 } });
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
