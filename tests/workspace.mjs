// Browser tests use private project directories and a private hub registry.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { isAbsolute, join } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { checkMindWall } from './mindwall.mjs';

const modulePath = process.env.PLAYWRIGHT_MODULE || 'playwright';
const { chromium } = await import(isAbsolute(modulePath) ? pathToFileURL(modulePath).href : modulePath);
const launcher = fileURLToPath(new URL('../scripts/launch.py', import.meta.url));
const board = fileURLToPath(new URL('../board.py', import.meta.url));
let browser;
before(async () => {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
});
after(async () => browser?.close());

async function workspace(t, locale) {
  const page = await browser.newPage({ locale });
  page.setDefaultTimeout(8000);
  const root = realpathSync(mkdtempSync(join(tmpdir(), 'handoff-workspace-')));
  const env = {
    ...process.env,
    CODEX_HOME: join(root, 'codex'),
    HANDOFFDECK_HOME: join(root, 'registry'),
    HANDOFFDECK_SEARCH_ROOTS: root,
    HANDOFFDECK_QWEN: '',
    HANDOFFDECK_UPDATE_CHECK_DISABLED: '1',
    HANDOFFDECK_ARCHIFY: '',
  };
  const execute = (input, script, ...args) =>
    JSON.parse(
      execFileSync(process.env.PYTHON || 'python3', ['-B', script, ...args], {
        input,
        cwd: root,
        env,
        encoding: 'utf8',
        timeout: 15000,
      }),
    );
  const run = (...args) => execute(undefined, ...args);
  const launch = (...args) => run(launcher, ...args);
  const workers = [];
  t.after(async () => {
    await page.close();
    // Let the launcher verify each service. Never terminate a process by a stored PID.
    try {
      await Promise.all(workers.reverse().map(async (args) => launch(...args, '--stop')));
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
  function project(folder) {
    const path = join(root, folder, '访谈记录');
    mkdirSync(path, { recursive: true });
    const info = launch('--project', path, '--init');
    workers.push(['--project', path, '--expect-instance', info.instance]);
    return info;
  }
  function hub() {
    const info = launch('--hub');
    workers.push(['--hub', '--expect-instance', info.instance]);
    return info;
  }
  async function read(path = '/api/board') {
    const response = await page.request.get(new URL(path, page.url()).href);
    assert.equal(response.status(), 200);
    return response.json();
  }
  function candidate(folder, name) {
    const path = join(root, folder, name);
    mkdirSync(path, { recursive: true });
    writeFileSync(join(path, 'README.md'), '# ' + name);
    return path;
  }
  return { page, project, hub, read, candidate, run, execute };
}

test('Daily versions only surface ambiguous links and retain the selected file identity', async t => {
  const {page,project,candidate,hub}=await workspace(t,'zh-CN');
  const dir=candidate('releases','访谈记录');
  writeFileSync(join(dir,'CHANGELOG.md'),'## v1.2.0\n- 新增地图\n## v1.1.0\n- 修复窗口错位\n');
  const out=join(dir,'dist','v1.1.0');
  mkdirSync(out,{recursive:true});
  writeFileSync(join(out,'game-1.2.0.zip'),'candidate');
  const app=project('releases');
  const overview=hub().url+'?tab=overview&lang=zh';
  await page.goto(app.url+'?view=library&lang=zh');
  await page.click('[data-auto-sync]');
  await page.waitForSelector('.lib-notes');
  assert.match(await page.locator('.lib-version').innerText(),/新增地图/);
  await page.goto(overview);
  await page.click('#planMode');
  await page.click('#versionUpdates [data-visit=library]');
  await page.waitForSelector('[data-auto-review=accept]');
  await page.click('[data-auto-review=accept]');
  await page.waitForSelector('[data-auto-pending]',{state:'detached'});
  await page.reload();
  assert.match(await page.locator('.lib-linked').innerText(),/game-1.2.0.zip/);
  await page.goto(overview);
  await page.click('#planMode');
  await page.waitForSelector('[data-tab=analytics]');
  assert.equal(await page.locator('#versionUpdates').isVisible(),false);
});

test('Versions stay local, link selected outputs and flag changed files after a reload', async t => {
  const {page,project,candidate} = await workspace(t,'zh-CN');
  const path = candidate('library','访谈记录');
  writeFileSync(join(path,'README.md'),'# v0.7.5\n');
  const output = join(path,'release.zip');
  writeFileSync(output,'first');
  const board = project('library');
  await page.goto(board.url+'?lang=zh&view=home');
  await page.click('[data-open-library]');
  await page.click('[data-from="0"]');
  const dialog = page.locator('.lib-dialog');
  assert.equal(await dialog.locator('[name=release]').inputValue(), 'v0.7.5');
  await dialog.locator('[name=stage]').selectOption('candidate');
  await dialog.locator('label.lib-file').filter({hasText:'release.zip'}).click();
  await dialog.locator('.lib-submit .primary').click();
  await dialog.waitFor({state:'detached'});
  await page.click('[data-links]');
  assert.equal(await page.locator('.lib-catalog .lib-file').count(),1);
  assert.match(await page.locator('.lib-catalog').innerText(), /release\.zip/);
  writeFileSync(output,'updated contents');
  await page.reload();
  await page.click('[data-links]');
  assert.match(await page.locator('.lib-catalog').innerText(), /已更改/);
  assert.equal(await page.locator('.lib-catalog .lib-file [data-reveal]').count(),0);
});

test('The home page saves the project brief, zero-valued North Star and OKRs', async (t) => {
  const { page, project, read } = await workspace(t, 'en-US');
  await page.goto(project('A').url);
  await page.locator('#editProfile').click();
  const form = page.locator('#profileForm');
  const fields = {
    summary: '面向访谈者的 <速记> 工具',
    mission: '让研究员专注倾听',
    vision: '每次交流都能留下有用的发现',
    metricName: '每周完成访谈',
    metricCurrent: '0',
    metricTarget: '15',
    metricUnit: '次',
  };
  for (const [id, text] of Object.entries(fields)) await form.locator('#' + id).fill(text);
  const objective = '缩短整理时间';
  const result = '一周内完成两次访谈回顾';
  await form.locator('[data-add-objective]').click();
  await form.locator('[name=objective]').fill(objective);
  if (!(await form.locator('[name=result]').count())) await form.locator('[data-add-result]').click();
  await form.locator('[name=result]').fill(result);
  await form.locator('button[type=submit]').click();
  await form.waitFor({ state: 'hidden' });
  await page.reload();
  const home = page.locator('#homeView');
  await home.getByText(fields.summary).waitFor();
  const text = await home.innerText();
  for (const value of [fields.mission, fields.vision, fields.metricName, objective, result])
    assert.ok(text.includes(value), value);
  const { profile } = await read();
  assert.deepEqual(profile.metric, { name: fields.metricName, current: '0', target: '15', unit: '次' });
  assert.equal(profile.okrs[0].objective, objective);
  assert.equal(profile.okrs[0].results[0].title, result);
});

test('Cancelling a local template preview leaves the profile untouched', async (t) => {
  const { page, project, read } = await workspace(t, 'zh-CN');
  await page.goto(project('A').url);
  const original = (await read()).profile;
  await page.locator('#homeView [data-draft]').click();
  await page.locator('#draftForm [name=context]').fill('让访谈者在离线时记录谈话要点');
  await page.locator('#draftForm [type=submit]').click();
  const form = page.locator('#profileForm');
  await form.locator('.preview-status').waitFor();
  assert.ok(await form.locator('#mission').inputValue());
  assert.equal(await form.locator('#confirmedPlan').isChecked(), false);
  await form.locator('[data-section=business]').click();
  assert.ok(await form.locator('#channels').inputValue());
  assert.equal(await form.locator('#current').inputValue(), '');
  assert.deepEqual((await read()).profile, original);
  const discard = page.waitForEvent('dialog').then((dialog) => dialog.accept());
  await form.locator('.actions [data-close]').click();
  await discard;
  await form.waitFor({ state: 'hidden' });
  await page.reload();
  assert.deepEqual((await read()).profile, original);
});

test('Business goals distinguish missing actuals from zero and find aliases across namesakes', async (t) => {
  const { page, project, hub, read } = await workspace(t, 'en-US');
  const a = project('A');
  project('B');
  await page.goto(a.url);
  const save = async () => {
    await page.locator('#profileForm [type=submit]').click();
    await page.locator('#profileForm').waitFor({ state: 'hidden' });
  };
  await page.locator('#editProfile').click();
  await page.locator('#aliases').fill('Field Notes');
  await page.locator('[data-section=business]').click();
  await page.locator('#channels').fill('TestFlight');
  await page.locator('#currency').fill('USD');
  await page.locator('#target').fill('2500');
  await page.locator('#confirmedPlan').uncheck();
  await save();
  const url = hub().url + '?tab=portfolio&mode=business';
  await page.goto(url);
  const row = page.locator('.business-row[data-project="' + a.instance + '"]');
  await row.locator('.draft-label').waitFor();
  await page.locator('#find').fill('field notes');
  assert.equal(await page.locator('.business-row').count(), 1);
  assert.equal(await row.locator('.business-revenue .not-set').count(), 1);
  assert.equal(await row.locator('progress').count(), 0);
  await row.locator('[data-visit=home]').click();
  await page.locator('[data-profile=target]').click();
  assert.equal((await read()).instance, a.instance);
  await page.locator('#current').fill('0');
  await page.locator('#confirmedPlan').check();
  await save();
  await page.goto(url);
  await row.locator('progress').waitFor();
  await page.locator('#find').fill('testflight');
  assert.equal(await page.locator('.business-row').count(), 1);
  assert.equal(await row.locator('progress').getAttribute('value'), '0');
  assert.equal(await row.locator('.draft-label, .business-revenue .not-set').count(), 0);
  const saved = (await read('/api/projects')).projects.find((p) => p.instance === a.instance);
  assert.equal(saved.profile.business.current, '0');
  assert.equal(saved.profile.draft, false);
  assert.equal(saved.revenue, 'unknown');
});

test('Hub keeps same-named projects separate and preserves notes converted into tasks', async (t) => {
  const { page, project, hub, read } = await workspace(t, 'zh-CN');
  const a = project('A'),
    b = project('B');
  assert.equal(a.project, b.project);
  assert.notEqual(a.instance, b.instance);
  await page.goto(hub().url);
  await page.click('#planMode');
  async function visit(info) {
    await page.locator('#projects [data-project="' + info.instance + '"] [data-visit=home]').click();
    await page.locator('#homeView').waitFor();
    assert.equal((await read()).instance, info.instance);
  }
  await visit(a);
  await page.locator('#channelNav [data-view=notes]').click();
  const body = '支持自定义导出\n保留 <时间戳> 与原文。';
  const title = '为文本导出添加时间戳';
  await page.locator('#addNote').click();
  await page.locator('#noteKind').selectOption('improvement');
  await page.locator('#noteBody').fill(body);
  await page.locator('#noteForm button[type=submit]').click();
  const notes = page.locator('#notesView');
  await notes.locator('[data-convert]').waitFor();
  const saved = await read();
  assert.equal(saved.notes[0].kind, 'improvement');
  assert.equal(saved.notes[0].body, body);
  assert.deepEqual(saved.items, []);
  await notes.locator('[data-convert]').click();
  await page.locator('#newName').fill(title);
  await page.locator('#newOwner').selectOption('human');
  await page.locator('#newForm button[type=submit]').click();
  await page.locator('#detail').waitFor();
  assert.equal(await page.locator('#note').inputValue(), body);
  await page.keyboard.press('Escape');
  await page.locator('#detail').waitFor({ state: 'hidden' });
  await page.reload();
  await notes.locator('[data-open]').click();
  assert.equal(await page.locator('#editTitle').inputValue(), title);
  const { items, notes: linked } = await read();
  assert.equal(items.length, 1);
  assert.equal(linked[0].id, saved.notes[0].id);
  assert.equal(linked[0].body, body);
  assert.equal(linked[0].task_id, items[0].id);
  await page.keyboard.press('Escape');
  await page.locator('#openHub').click();
  await page.click('#planMode');
  await page.locator('#projects').waitFor();
  const { projects } = await read('/api/projects');
  assert.equal(projects.length, 2);
  assert.equal(projects.find((p) => p.instance === a.instance).mine[0].id, items[0].id);
  await visit(b);
  const other = await read();
  assert.deepEqual(other.items, []);
  assert.deepEqual(other.notes, []);
});

test('Reading a note keeps its contents separate from an editable, copyable Codex draft', async (t) => {
  const { page, project, read } = await workspace(t, 'zh-CN');
  const sent = [];
  // No desktop client launches or real clipboard changes in this suite.
  await page.route('**/api/notes/chat', route => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({ json: { opened: true } });
  });
  await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async text => { window.copied = text; } },
  }));
  await page.goto(project('Reader').url + '?lang=zh&view=notes');
  const body = '筛选时间时保留输入 <b>原文</b> & 🐣\n\n' + '保留本地记录。\n'.repeat(45) + '结束';
  await page.locator('#addNote').click();
  await page.locator('#noteBody').fill(body);
  await page.locator('#noteForm button[type=submit]').click();
  await page.locator('.note-body').click();
  const reader = page.locator('#noteReader');
  const prompt = reader.locator('textarea');
  const initial = await read();
  const { id, version } = initial.notes[0];
  assert(await reader.isVisible());
  assert.equal(await reader.locator('.reader-body').textContent(), body);
  assert.equal(await reader.locator('.reader-body b').count(), 0);
  assert(!await page.locator('#noteDialog').isVisible());
  assert(!await prompt.isVisible());
  await reader.locator('#readerCopy').click();
  assert.equal(await page.evaluate(() => window.copied), body);
  assert.equal(sent.length, 0);
  await reader.locator('#readerChat').click();
  await reader.locator('#chatNew').click();
  await reader.locator('#readerChat:enabled').waitFor();
  assert.deepEqual(sent, [{ id, version, text: body }]);
  await reader.locator('#readerPolish').click();
  await prompt.waitFor();
  assert.match(await reader.locator('h2').innerText(), /本地模板/);
  assert((await prompt.inputValue()).includes(body));
  const text = '针对筛选体验给出两种方案 & 保留原文\n先讨论。';
  await prompt.fill('');
  assert(await reader.locator('#readerChat').isDisabled());
  await prompt.fill(text);
  await reader.locator('#readerPolish').click();
  assert.equal(await reader.locator('.reader-body').textContent(), body);
  await reader.locator('#readerPolish').click();
  assert.equal(await prompt.inputValue(), text);
  await reader.locator('#readerCopy').click();
  assert.equal(await page.evaluate(() => window.copied), text);
  await reader.locator('#readerChat').click();
  await reader.locator('#chatNew').click();
  await reader.locator('#readerChat:enabled').waitFor();
  assert.deepEqual(sent[1], { id, version, text });
  await page.keyboard.press('Escape');
  await page.locator('#channelNav [data-view=home]').click();
  await page.locator('.recent [data-read-note]').click();
  assert.equal(await reader.locator('.reader-body').textContent(), body);
  assert(!await prompt.isVisible());
  await reader.locator('#readerPolish').click();
  assert.equal(await prompt.inputValue(), text);
  await reader.locator('#readerClose').click();
  const latest = await read();
  assert.deepEqual(latest.notes, initial.notes);
  assert.deepEqual(latest.items, []);
});

test('Pick a project thread without losing a draft, silently starting a chat or retrying a stale selection', async t => {
  const { page, project, read } = await workspace(t, 'zh-CN');
  const sent = [];
  const threads = Array.from({ length: 8 }, (_, i) => ({
    id: '12340000-0000-0000-0000-00000000000' + i, title: '主线 <b>标题</b> ' + i,
    updated_at: '2026-05-01T10:00:00Z', side: i === 7,
  }));
  let available = true;
  await page.route('**/api/notes/threads', route => {
    assert.deepEqual(route.request().postDataJSON(), {});
    return route.fulfill({ json: { available, project: '示例项目', threads: available ? threads : [] } });
  });
  await page.route('**/api/notes/chat', route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 2)
      return route.fulfill({ status: 409, json: { error: '不可用', code: 'thread_unavailable' } });
    return route.fulfill({ json: { opened: true, mode: sent.length === 1 ? 'copied' : 'filled' } });
  });
  await page.goto(project('Chats').url + '?lang=zh&view=notes');
  await page.locator('#addNote').click();
  await page.locator('#noteBody').fill('帮我梳理一下上次讨论的功能');
  await page.locator('#noteForm button[type=submit]').click();
  await page.locator('.note-body').click();
  const { notes } = await read();
  const [{ id, version, body }] = notes;
  const choose = page.locator('#readerChat');
  const rows = page.locator('.chat-thread');
  const hint = page.locator('#readerStatus');
  await choose.click();
  await rows.first().waitFor();
  assert.equal(await rows.count(), 8);
  assert.match(await rows.first().innerText(), /最近/);
  assert.match(await rows.last().innerText(), /支线/);
  assert.equal(await rows.locator('b').count(), 0);
  await page.keyboard.press('Escape');
  assert.deepEqual(sent, []);
  await choose.click();
  await rows.first().click();
  await hint.waitFor();
  assert.match(await hint.innerText(), /已复制.*主线.*粘贴/);
  assert.deepEqual(sent, [{ id, version, text: body, thread: threads[0].id }]);
  await page.locator('#readerPolish').click();
  const prompt = page.locator('#readerPrompt');
  const text = '保留原上下文，先讨论。';
  await prompt.fill(text);
  await choose.click();
  await page.locator('#chatBack').click();
  assert.equal(await prompt.inputValue(), text);
  await choose.click();
  await page.locator('.chat-history input').fill('7');
  assert.equal(await rows.count(), 1);
  await rows.first().click();
  await hint.waitFor();
  assert.match(await hint.innerText(), /不可用/);
  assert.equal(await prompt.inputValue(), text);
  assert.deepEqual(sent[1], { id, version, text, thread: threads[7].id });
  await choose.click();
  await rows.last().click();
  await hint.waitFor();
  assert.match(await hint.innerText(), /已填入/);
  available = false;
  await choose.click();
  await page.getByText(/暂时无法读取本机对话/).waitFor();
  assert.equal(await rows.count(), 0);
  assert(await page.locator('#chatNew').isEnabled());
  await page.locator('#chatClose').click();
  assert.equal(sent.length, 3);
  assert.deepEqual((await read()).notes, notes);
});


test('A late rewrite cannot replace another note and denied clipboard access selects the full text', async (t) => {
  const { page, project } = await workspace(t, 'en-US');
  await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async () => { throw new Error('denied'); } },
  }));
  await page.goto(project('Reading').url + '?lang=en&view=notes');
  for (const body of ['One', 'Two']) {
    await page.locator('#addNote').click();
    await page.locator('#noteBody').fill(body);
    await page.locator('#noteForm [type=submit]').click();
    await page.locator('#noteDialog').waitFor({ state: 'hidden' });
  }
  let release;
  const reply = new Promise(resolve => { release = resolve; });
  await page.route('**/api/notes/polish', async route => {
    await reply;
    await route.fulfill({ json: { prompt: 'Rewrite of Two', source: 'model' } });
  });
  await page.locator('.note-body').filter({ hasText: 'Two' }).click();
  const request = page.waitForRequest('**/api/notes/polish');
  await page.locator('#readerPolish').click();
  await request;
  assert(await page.locator('#readerChat').isDisabled());
  await page.locator('#readerClose').click();
  await page.locator('.note-card').filter({ hasText: 'One' }).locator('time').click();
  const complete = page.waitForResponse('**/api/notes/polish');
  release();
  await (await complete).finished();
  await page.locator('#readerCopy').click();
  assert.equal(await page.evaluate(() => window.getSelection().toString()), 'One');
  assert.match(await page.locator('#readerStatus').innerText(), /selected/);
  assert(!await page.locator('#readerPrompt').isVisible());
  await page.route('**/api/notes/chat', route => route.fulfill({
    status: 503, json: { code: 'chat_unavailable', error: '无法打开' },
  }));
  await page.locator('#readerChat').click();
  await page.locator('#chatNew').click();
  await page.locator('#readerChat:enabled').waitFor();
  assert.match(await page.locator('#readerStatus').innerText(), /copy and paste/);
  assert.equal(await page.locator('.reader-body').textContent(), 'One');
});

test('Notes retain paper colors, optional tags and explicitly accepted AI suggestions', async (t) => {
  const { page, project, read } = await workspace(t, 'zh-CN');
  await page.goto(project('A').url + '?lang=zh&view=notes');
  const save = async () => {
    await page.locator('#noteForm [type=submit]').click();
    await page.locator('#noteDialog').waitFor({ state: 'hidden' });
  };
  const color = page.locator('#noteColor');
  const tags = page.locator('#noteTags');
  await page.locator('#addNote').click();
  const initial = await color.inputValue();
  assert.equal(await page.locator('[data-swatch][aria-pressed=true]').getAttribute('data-swatch'), initial);
  await page.locator('#noteBody').fill('一个想法');
  await save();
  const first = (await read()).notes[0];
  assert.equal(first.color, initial);
  assert.deepEqual(first.tags, []);
  await page.locator('#addNote').click();
  await page.locator('#noteBody').fill('允许用户先预览，再确认批量改名。');
  await page.locator('[data-swatch="#ffa66b"]').click();
  await tags.fill('试用，#Beta,beta');
  await tags.press('Enter');
  assert.equal(await page.locator('[data-remove-tag]').count(), 2);
  await page.locator('[data-remove-tag="1"]').click();
  await page.route('**/api/notes/suggest-tags', route => route.fulfill({
    json: { tags: ['试用', '预览', '批量操作'], source: 'model' },
  }));
  await page.locator('#suggestTags').click();
  await page.locator('[data-suggest-tag="预览"]').waitFor();
  assert.equal(await page.locator('[data-remove-tag]').count(), 1);
  assert.equal(await page.locator('[data-suggest-tag]').count(), 2);
  await page.locator('[data-add-all]').click();
  await tags.fill('小范围发布');
  await save();
  await page.reload();
  await page.locator('[data-tag="试用"]').click();
  assert.equal(await page.locator('.note-card').count(), 1);
  await page.locator('.note-body').click();
  await page.locator('#readerEdit').click();
  assert.equal(await color.inputValue(), '#ffa66b');
  assert.equal(await page.locator('[data-remove-tag]').count(), 4);
  await color.fill('#733919');
  await page.locator('[data-remove-tag="1"]').click();
  await save();
  await page.locator('#noteTagFilter').selectOption('');
  assert.equal(await page.locator('.note-card').count(), 2);
  await page.locator('#noteSearch').fill('#小范围发布');
  assert.equal(await page.locator('.note-card').count(), 1);
  const updated = (await read()).notes.find(n => n.id !== first.id);
  assert.equal(updated.color, '#733919');
  assert.deepEqual(updated.tags, ['试用', '批量操作', '小范围发布']);
});

test('A color-only edit preserves the original text and survives a legacy save error', async (t) => {
  const { page, project, read } = await workspace(t, 'zh-CN');
  const url = project('A').url;
  await page.goto(url + '?lang=zh&view=notes');
  const { session } = await read();
  const body = '原样保留\r\n' + '三百次长文本。'.repeat(300);
  for (const text of [body, '另一条笔记']) {
    const response = await page.request.post(url + 'api/notes', {
      headers: { 'X-HandoffDeck-Session': session },
      data: { body: text, pinned: text === body, kind: 'idea', tags: ['保留'], color: '#ffcf5c' },
    });
    assert.ok(response.ok());
  }
  // Simulate older project workers returning notes without metadata.
  await page.route('**/api/board', async route => {
    const response = await route.fetch();
    const data = await response.json();
    data.notes = data.notes.map(({ color, tags, ...note }) => note);
    await route.fulfill({ response, json: data });
  });
  await page.setViewportSize({ width: 390, height: 780 });
  await page.reload();
  const cards = page.locator('.note-card');
  await cards.first().waitFor();
  const swatches = await cards.evaluateAll(rows => rows.map(el => el.style.getPropertyValue('--note-color')));
  assert.equal(new Set(swatches).size, 2);
  await cards.first().locator('.note-actions [data-note]').click();
  await page.locator('[data-swatch="#c6a1e4"]').click();
  const save = page.locator('#noteForm [type=submit]');
  await page.route('**/api/notes/*', route => route.fulfill({
    status: 400, json: { error: '请提供有效的笔记变更字段。' },
  }), { times: 1 });
  await save.click();
  await page.getByRole('button', { name: '复制正文' }).waitFor();
  assert.match(await page.locator('#noteForm .formerror').innerText(), /项目总览/);
  assert.equal(await page.locator('#noteBody').inputValue(), body.replace('\r\n', '\n'));
  assert.equal(await page.locator('#noteColor').inputValue(), '#c6a1e4');
  assert.ok(await save.isEnabled());
  await page.unroute('**/api/board');
  const request = page.waitForRequest(r => r.method() === 'PATCH');
  await save.click();
  assert.deepEqual((await request).postDataJSON().changes, { color: '#c6a1e4' });
  await page.locator('#noteDialog').waitFor({ state: 'hidden' });
  await page.reload();
  await cards.first().waitFor();
  assert.equal(await cards.first().evaluate(el => el.style.getPropertyValue('--note-color')), '#c6a1e4');
  const [note] = (await read()).notes;
  assert.equal(note.body, body);
  assert.equal(note.kind, 'idea');
  assert.deepEqual(note.tags, ['保留']);
});

test('Quick capture, stale notes, archive and restore preserve the original task view', async (t) => {
  const { page, project, read } = await workspace(t, 'zh-CN');
  const a = project('A');
  await page.goto(a.url + '?view=gantt');
  await page.locator('#addNote').click();
  await page.locator('#noteBody').fill('旅行地图');
  await page.locator('#noteForm button[type=submit]').click();
  await page.locator('#noteDialog').waitFor({ state: 'hidden' });
  assert.ok(await page.locator('#ganttView').isVisible());
  await page.locator('#channelNav [data-view=notes]').click();
  await page.locator('[data-archive]').click();
  await page.locator('#noteCards .empty').waitFor();
  await page.locator('[data-tab=archive]').click();
  await page.locator('[data-archive]').click();
  await page.locator('#noteCards .empty').waitFor();
  await page.locator('[data-tab=all]').click();
  await page.locator('.note-actions [data-note]').click();
  const { notes, session } = await read();
  assert.equal(notes[0].archived, false);
  await page.locator('#noteBody').fill('本地草稿');
  const res = await page.request.patch(a.url + 'api/notes/' + notes[0].id, {
    headers: { 'X-HandoffDeck-Session': session },
    data: { version: notes[0].version, changes: { body: '另一窗口的修改' } },
  });
  assert.equal(res.status(), 200);
  await page.locator('#saveToTask').click();
  await page.locator('#noteForm .formerror details').waitFor();
  assert.equal(await page.locator('#noteBody').inputValue(), '本地草稿');
  assert.equal((await read()).notes[0].body, '另一窗口的修改');
  assert.deepEqual((await read()).items, []);
  page.once('dialog', d => d.accept());
  await page.locator('#noteForm .formerror button').click();
  await page.locator('#saveToTask').click();
  await page.locator('#newForm button[type=submit]').click();
  await page.locator('#detail').waitFor();
  assert.equal(await page.locator('#note').inputValue(), '另一窗口的修改');
  await page.locator('[data-source-note]').click();
  assert.equal(await page.locator('#noteReader .reader-body').innerText(), '另一窗口的修改');
  assert.equal(await page.locator('#noteDialog').isVisible(), false);
});

async function lookup(page, query) {
  await page.locator('#connect').click();
  await page.locator('#query').fill(query);
  await page.locator('#lookup button[type=submit]').click();
  await page.locator('#connectBatch').waitFor();
}

test('Batch connection previews changes, reuses a board and skips unchecked projects', async (t) => {
  const { page, project, hub, read, candidate, run } = await workspace(t, 'zh-CN');
  const connected = project('A');
  const old = candidate('B', '手记');
  const info = run(board, '--project', old, 'init');
  run(board, '--project', old, '--expect-instance', info.instance, 'add-note', '保留这条笔记');
  const fresh = candidate('C', '相册');
  const skipped = candidate('D', '速记');
  await page.goto(hub().url);
  await lookup(page, '帮我接入 访谈记录、手记、相册、速记、找不到的项目');
  const suggestions = page.locator('#suggestions');
  assert.match(await page.locator('#matchReport').innerText(), /未找到.*找不到的项目/);
  assert.match(await suggestions.locator('label').filter({ hasText: '访谈记录' }).innerText(), /已接入/);
  assert.match(await suggestions.locator('label').filter({ hasText: '手记' }).innerText(), /沿用已有库/);
  assert.equal((await read('/api/projects')).projects.length, 1);
  assert.equal(existsSync(join(fresh, '.handoffdeck')), false);
  await suggestions.locator('label').filter({ hasText: '速记' }).locator('input').uncheck();
  assert.equal(await suggestions.locator('input:checked').count(), 2);
  await page.locator('#apply').click();
  await page.locator('#popup').waitFor({ state: 'hidden' });
  const { projects } = await read('/api/projects');
  assert.equal(projects.length, 3);
  assert.ok(projects.some((p) => p.instance === connected.instance));
  assert.equal(projects.find((p) => p.instance === info.instance).notes, 1);
  assert.ok(projects.some((p) => p.path === fresh && p.available));
  assert.equal(existsSync(join(skipped, '.handoffdeck')), false);
});

test('Same-name lookup requires an explicit choice and only initializes the chosen location', async (t) => {
  const { page, hub, read, candidate } = await workspace(t, 'en-US');
  const locations = [candidate('alpha', 'Studio'), candidate('beta', 'Studio')];
  await page.goto(hub().url);
  await lookup(page, 'Connect Studio');
  const matches = page.locator('#suggestions label');
  assert.equal(await matches.count(), 2);
  assert.ok(await page.locator('#apply').isDisabled());
  await matches.first().locator('input').check();
  await page.locator('#suggestions details summary').click();
  await matches.last().locator('input').check();
  assert.equal(await matches.first().locator('input').isChecked(), false);
  const selected = await matches.last().locator('small').textContent();
  assert.ok(locations.includes(selected));
  await page.locator('#apply').click();
  await page.locator('#popup').waitFor({ state: 'hidden' });
  const { projects } = await read('/api/projects');
  assert.deepEqual(projects.map((p) => p.path), [selected]);
  for (const path of locations) assert.equal(existsSync(join(path, '.handoffdeck')), path === selected);
});

test('Portfolio preserves a stale draft until review and filters persisted stages by instance', async (t) => {
  const { page, project, hub, read } = await workspace(t, 'zh-CN');
  const a = project('A'), b = project('B');
  const { url } = hub();
  await page.goto(url);
  await page.locator('[data-tab=portfolio]').click();
  const row = (info) => page.locator('#projects [data-project="' + info.instance + '"]');
  await row(a).locator('.edit-row').click();
  const form = page.locator('#stageForm');
  const submit = form.locator('button[type=submit]');
  await form.locator('#stage').selectOption('released');
  await form.locator('#revenue').selectOption('earning');
  await form.locator('#memo').fill('已核对首笔收入');
  const { session } = await read('/api/projects');
  const other = await page.request.post(url + 'api/projects/' + a.instance + '/stage', {
    headers: { 'X-HandoffDeck-Session': session },
    data: { stage: 'ready', revenue: 'unknown', stage_note: '正在验收', stage_version: 0 },
  });
  assert.equal(other.status(), 200);
  await submit.click();
  await form.locator('#merge').waitFor();
  assert.match(await form.locator('.formerror').innerText(), /正在验收/);
  assert.ok(await submit.isDisabled());
  assert.equal(await form.locator('#memo').inputValue(), '已核对首笔收入');
  await form.locator('#merge').click();
  await submit.click();
  await row(a).getByText('已核对首笔收入').waitFor();
  await page.reload();
  await row(a).getByText('已核对首笔收入').waitFor();
  await page.locator('[data-stage=released]').click();
  assert.equal(await row(a).count(), 1);
  assert.equal(await row(b).count(), 0);
  await page.locator('[data-revenue=unknown]').click();
  await page.locator('[data-reset]').click();
  assert.equal(await row(b).count(), 1);
  await page.locator('[data-revenue=earning]').click();
  assert.equal(await row(a).count(), 1);
  assert.equal(await row(b).count(), 0);
});


test('Browsing suggestions leaves unrelated projects unchecked', async (t) => {
  const { page, hub, candidate, read } = await workspace(t, 'zh-CN');
  const a = candidate('one', 'Studio');
  const b = candidate('two', 'Atlas');
  for (const dir of [a, b]) writeFileSync(join(dir, 'package.json'), '{}');
  await page.goto(hub().url + '?lang=zh&connect=1');
  await page.locator('#more').click();
  const inputs = page.locator('#suggestions input');
  await inputs.first().waitFor();
  assert.equal(await inputs.count(), 2);
  assert.equal(await page.locator('#suggestions input:checked').count(), 0);
  assert.ok(await page.locator('#apply').isDisabled());
  await page.locator('#suggestions label').filter({hasText:'Studio'}).locator('input').check();
  await page.locator('#apply').click();
  await page.locator('.portfolio-row').waitFor();
  assert.deepEqual((await read('/api/projects')).projects.map(p => p.path), [a]);
  assert.equal(existsSync(join(b, '.handoffdeck')), false);
  assert.equal((await read('/api/projects')).projects[0].revenue, 'unknown');
});

test('Agent updates are available across the hub and project without leaking tasks or downgrading', async (t) => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  const a = project('A');
  const manager = hub();
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.route('**/api/versions', async (route) => {
    const stale = route.request().postDataJSON().refresh;
    await route.fulfill({
      json: {
        handoffdeck: { installed: '0.4.0', latest: '0.1.0', status: 'ahead' },
        archify: { installed: '3.3.5', latest: '3.10.0', status: stale ? 'unknown' : 'update', stale },
      },
    });
  });
  for (const url of [manager.url, a.url]) {
    await page.goto(url);
    const notice = page.locator('.version-notice');
    await notice.waitFor();
    assert.equal(await notice.count(), 1);
    assert.match(await notice.innerText(), /Archify.*有新版本/);
    await notice.getByRole('button', { name: '复制给 Agent' }).click();
    const prompt = await page.evaluate(() => navigator.clipboard.readText());
    assert.match(prompt, /Archify v3\.3\.5 → v3\.10\.0/);
    assert.match(prompt, /github\.com\/tt-a1i\/archify/);
    assert.doesNotMatch(prompt, /访谈记录|127\.0\.0\.1/);
    await page.getByRole('button', { name: '检查更新' }).click();
    await notice.waitFor({ state: 'hidden' });
    await page
      .locator('#versionDetails')
      .getByText(/未能确认最新版本/)
      .waitFor();
    await page.evaluate(() => Object.defineProperty(navigator, 'clipboard', { value: undefined }));
    await page.locator('[data-copy-version=handoffdeck]').click();
    assert.match(await page.locator('.copy-result textarea').inputValue(), /不降级/);
  }
});

test('Architecture uses local source even with no tasks or Archify, and rescans without a board change', async (t) => {
  const { page, project, candidate } = await workspace(t, 'en-US');
  const folder = candidate('A', '访谈记录');
  const a = project('A');
  await page.goto(a.url + '?view=architecture&lang=en');
  const frame = page.frameLocator('#diagramFrame');
  await frame.getByText('No source structure detected').waitFor();
  writeFileSync(join(folder, 'index.html'), '<script src="app.js"></script>');
  writeFileSync(join(folder, 'app.js'), "localStorage.getItem('demo')");
  await page.locator('[data-rescan]').click();
  await frame.locator('#node-app').click();
  await frame.locator('#info').getByText('Browser storage').click();
  await frame.locator('#node-browser[aria-pressed=true]').waitFor();
  await page.locator('[data-rescan]').click();
  await page.getByText(/No changes/).waitFor();
  await frame.locator('#node-browser[aria-pressed=true]').waitFor();
  await page.setViewportSize({ width: 390, height: 820 });
  await frame.locator('#node-web').click();
  assert.equal(await frame.locator('body').evaluate((el) => el.scrollWidth <= el.clientWidth), true);
  assert.match(await page.locator('.diagram-tools a').getAttribute('download'), /^architecture-en/);
});

test('Diagrams follow version and task revisions, retaining editable lists without the engine', async (t) => {
  const { page, project, read } = await workspace(t, 'en-US');
  const a = project('A');
  await page.goto(a.url);
  const { session } = await read();
  const post = (method, path, data) =>
    page.request.fetch(new URL(path, a.url).href, {
      method,
      data,
      headers: { 'X-HandoffDeck-Session': session },
    });
  const item = await (
    await post('POST', '/api/items', {
      title: 'Prepare the review',
      module: 'ui',
      stage: 'build',
      owner: 'ai',
    })
  ).json();
  await page.goto(a.url + '?view=workflow&lang=en');
  await page
    .locator('.sync-message')
    .getByText(/Archify is missing/)
    .waitFor();
  await page.locator('#diagramTasks summary').click();
  await page.locator('#diagramTasks [data-open]').click();
  await page.locator('#detail[open]').waitFor();
  await page.keyboard.press('Escape');
  let engine = '3.3.5';
  await page.route('**/api/board', async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    await route.fulfill({ response, json: { ...json, archify: engine } });
  });
  await page.route('**/api/diagram', async (route) => {
    const { kind } = route.request().postDataJSON();
    const current = await read();
    await route.fulfill({
      contentType: 'text/html',
      body: `<html><head></head><body>${kind} ${engine} ${current.items[0].version}</body></html>`,
    });
  });
  const sync = () => page.evaluate(() => window.dispatchEvent(new Event('focus')));
  const frame = page.frameLocator('#diagramFrame');
  await sync();
  await frame.getByText('workflow 3.3.5 0').waitFor();
  const updated = await post('PATCH', '/api/items/' + item.id, { version: 0, changes: { status: 'done' } });
  assert.equal(updated.status(), 200);
  await sync();
  await frame.getByText('workflow 3.3.5 1').waitFor();
  engine = '3.4.0';
  await sync();
  await frame.getByText('workflow 3.4.0 1').waitFor();
  await page.locator('#channelNav [data-view=architecture]').click();
  await frame.getByText('architecture 3.4.0 1').waitFor();
  assert.doesNotMatch(await page.locator('#diagramFrame').getAttribute('sandbox'), /allow-same-origin/);
});

test('A blocked demand step keeps one linked task and its evidence appears in the hub', async (t) => {
  const { page, project, hub, read } = await workspace(t, 'zh-CN');
  const a = project('A');
  project('B');
  const evidence = '两次访谈都提到，切换设备后找不到 <草稿>。';
  const action = '在第二台设备上试一次找回草稿';
  const due = '2027-01-05';
  await page.goto(a.url + '?view=journey&step=validate');
  const journey = page.locator('#journeyView');
  await journey.locator('[data-station=validate][aria-pressed=true]').waitFor();
  await journey.locator('.station-brief [data-step-edit]').click();
  const form = page.locator('#journeyForm');
  await form.locator('[name=state]').selectOption('blocked');
  await form.locator('[name=evidence]').fill(evidence);
  await form.locator('[name=action]').fill(action);
  await form.locator('[name=owner]').selectOption('human');
  await form.locator('[name=due]').fill(due);
  await form.locator('[type=submit]').click();
  await form.waitFor({ state: 'hidden' });
  await journey.locator('.step-label.is-blocked').waitFor();
  assert.equal((await read()).items.length, 0);
  await journey.locator('[data-make-task]').click();
  await journey.locator('[data-step-task]').waitFor();
  await page.reload();
  await journey.locator('[data-step-task]').click();
  await page.locator('#detail[open]').waitFor();
  assert.equal(await page.locator('#editTitle').inputValue(), action);
  const saved = await read();
  assert.equal(saved.items.length, 1);
  const [item] = saved.items;
  assert.equal(item.owner, 'human');
  assert.ok(item.note.includes(evidence) && item.note.includes(due));
  assert.deepEqual(saved.journey.steps.validate, {
    state: 'blocked', evidence, action, owner: 'human', due, task_id: item.id,
  });
  await page.keyboard.press('Escape');
  await page.goto(hub().url + '?tab=overview');
  await page.click('#planMode');
  const instance = '[data-project="' + a.instance + '"]';
  await page.click('.bar-list [data-matrix-filter="issue-validate"]');
  assert.equal(await page.locator('.matrix-row').count(), 1);
  assert.equal(await page.locator('.matrix-row').getAttribute('data-project'), a.instance);
  await page.locator('.matrix-filters .remove-filter').click();
  assert.equal(await page.locator('.matrix-row').count(), 2);
  assert.equal(await page.locator('.income-chart>button strong').innerText(), '2');
  assert.equal(await page.locator('.income-chart>button').getAttribute('data-matrix-filter'), 'income-unknown');
  await page.locator(instance + ' .matrix-signals [data-hop=validate]').click();
  await page.locator('.hop-info' + instance).getByText(evidence, { exact: true }).waitFor();
});

test('Operating periods preserve missing amounts, confirmed zeros and net results after reload', async (t) => {
  const { page, project, read } = await workspace(t, 'en-US');
  await page.goto(project('A').url + '?view=journey&step=profit');
  const ledger = page.locator('#ledger');
  const form = page.locator('#periodForm');
  const net = ledger.locator('.ledger-total strong');
  async function save(fields) {
    for (const [name, value] of Object.entries(fields)) await form.locator('[name=' + name + ']').fill(value);
    await form.locator('[type=submit]').click();
    await form.waitFor({ state: 'hidden' });
  }
  await ledger.locator('[data-add-period]').click();
  await save({
    start: '2026-01-01', end: '2026-01-07', currency: 'usd', visitors: '20', buyers: '2',
    gross: '43.15', refunds: '1.26', marketing: '3.13', source: 'Store statement',
  });
  assert.equal(await net.innerText(), '—');
  await ledger.locator('[data-edit-period]').click();
  await save({ costs: '0' });
  assert.equal(await net.innerText(), '38.76');
  await ledger.locator('[data-add-period]').click();
  await save({
    start: '2026-01-08', end: '2026-01-14', currency: 'USD', visitors: '10', buyers: '0',
    gross: '0', refunds: '0', marketing: '0', costs: '0',
  });
  await page.reload();
  assert.equal(await net.innerText(), '0.00');
  const spend = ledger.locator('.ledger-cash div').filter({ hasText: 'Spend per paying user' });
  assert.equal(await spend.locator('dd').innerText(), '—');
  await ledger.locator('[data-show-period="1"]').click();
  assert.equal(await net.innerText(), '38.76');
  await ledger.getByText(/Store statement/).waitFor();
  const { journey, profile } = await read();
  assert.deepEqual(journey.periods.map((p) => [p.start, p.currency, p.buyers, p.costs, p.returning]), [
    ['2026-01-08', 'USD', '0', '0', ''],
    ['2026-01-01', 'USD', '2', '0', ''],
  ]);
  assert.equal(profile.business.current, '');
});

test('A new idea needs no folder and survives a refresh, even while the hub is filtered', async (t) => {
  const { page, hub, read } = await workspace(t, 'zh-CN');
  await page.goto(hub().url);
  await page.fill('#find', 'No matching titles');
  await page.click('#newIdea');
  const form = page.locator('#ideaForm');
  await form.locator('[name=name]').fill('行记 <原型>');
  await form.locator('[name=idea]').fill('   ');
  await form.locator('button[type=submit]').click();
  assert.equal((await read('/api/projects')).projects.length, 0);
  await form.locator('[name=idea]').fill('山里没网时，给旅行照片标记路线。');
  await form.locator('button[type=submit]').click();
  const title = page.locator('.matrix-name').filter({ hasText: '行记 <原型>' });
  await title.waitFor();
  await page.reload();
  await title.waitFor();
  const { projects } = await read('/api/projects');
  assert.equal(projects.length, 1);
  const [entry] = projects;
  assert.equal(entry.stage, 'planning');
  assert.equal(entry.revenue, 'unknown');
  assert.equal(entry.journey.steps.idea.evidence, '山里没网时，给旅行照片标记路线。');
  assert.equal(entry.journey.draft, true);
  assert.equal(entry.journey.periods.length, 0);
});

test('Daily focus switches the live timer, checks today only, and opens the right project', async (t) => {
  const { page, project, hub, run, read } = await workspace(t, 'zh-CN');
  project('A');
  project('B');
  await page.goto(hub().url + '?tab=overview');
  const { projects } = await read('/api/projects');
  assert.equal(projects.length, 2);
  for (const [i, p] of projects.entries())
    run(board, '--project', p.path, '--expect-instance', p.instance, 'add', i ? '核对测试数据' : '选择定价',
      '--owner', i ? 'ai' : 'human', '--priority', 'P0');
  await page.reload();
  await page.click('#planMode');
  const root = page.locator('#todayFocus');
  const cards = root.locator('.focus-card');
  const first = cards.first(), second = cards.nth(1);
  await second.waitFor();
  assert.equal(await cards.count(), 2);
  assert.equal(await root.locator('.focus-percent b').innerText(), '0%');
  await first.locator('[data-time=start]').click();
  await first.locator('[data-time=pause]').waitFor();
  await second.locator('[data-time=start]').click();
  await second.locator('[data-time=pause]').waitFor();
  assert.equal(await root.locator('[data-time=pause]').count(), 1);
  await second.locator('[data-time=done]').click();
  await second.locator('[data-time=undo]').waitFor();
  await page.reload();
  await second.locator('[data-time=undo]').waitFor();
  assert.equal(await root.locator('.focus-percent b').innerText(), '50%');
  assert.equal(await root.locator('[data-time=pause]').count(), 0);
  assert.deepEqual((await read('/api/projects')).projects.map((p) => p.counts.done), [0, 0]);
  await first.locator('[data-time=done]').click();
  await root.getByText('今天已处理完').waitFor();
  await first.locator('[data-time=undo]').click();
  await first.locator('[data-time=done]').waitFor();
  await page.fill('#find', '核对');
  assert.equal(await root.isVisible(), false);
  await page.fill('#find', '');
  await page.locator('[data-tab=portfolio]').click();
  assert.equal(await root.isVisible(), false);
  await page.locator('[data-tab=overview]').click();
  const target = await second.getAttribute('data-project');
  await second.locator('.focus-action').click();
  await page.locator('dialog[open] [data-visit=launch]').click();
  await page.waitForURL((url) => url.searchParams.get('instance') === target);
  assert.equal((await read()).items[0].status, 'todo');
});

test('Daily focus groups by instance and preserves dispatch history and the correct subtask during tracking', async (t) => {
  const { page, project, hub, run, read, execute } = await workspace(t, 'zh-CN');
  project('A');
  project('B');
  await page.goto(hub().url + '?tab=overview');
  const { projects: [a, b] } = await read('/api/projects');
  for (const [p, title, owner] of [
    [a, '核对版本', 'ai'], [a, '选择主渠道', 'human'], [b, '整理反馈', 'ai'],
  ]) run(board, '--project', p.path, '--expect-instance', p.instance, 'add', title, '--owner', owner, '--priority', 'P0');

  // Run the manager against this test's private registry. No external agent is called.
  run(hubScript, 'dispatch-mode', 'on');
  const batch = run(hubScript, 'dispatch').jobs.find(job => job.instance === b.instance);
  const { items: [job] } = run(hubScript, 'dispatch-claim', '--instance', b.instance, '--fingerprint', batch.fingerprint);
  await page.reload();
  await page.click('#planMode');
  const root = page.locator('#todayFocus');
  const group = root.locator(`.focus-card[data-project="${a.instance}"]`);
  const other = root.locator(`.focus-card[data-project="${b.instance}"]`);
  await other.locator('.focus-owner').waitFor();
  assert.match(await other.innerText(), /AI 核对中/);
  const report = { state: 'decision', note: '请确认首发渠道 <Steam>', receipt: 'isolated-review' };
  execute(JSON.stringify(report), hubScript, 'dispatch-report', '--instance', b.instance, '--job', job.job);
  await page.reload();
  await group.locator('.focus-more').waitFor();
  assert.equal(await root.locator('.focus-card').count(), 2);
  assert.match(await group.innerText(), /选择主渠道/);
  assert.match(await group.innerText(), /0\/2.*你 1.*AI 1/);
  assert.match(await other.innerText(), /等你拍板/);
  assert.equal(await other.locator('[data-copy-focus]').count(), 0);
  await root.locator('.focus-history summary').click();
  await group.locator('.focus-more').click();
  const child = group.locator('.focus-list .focus-entry');
  assert.equal(await child.locator('.focus-action strong').innerText(), '核对版本');
  assert.equal(await child.locator('[data-copy-focus]').count(), 0);
  assert.equal(await child.locator('[data-visit=launch]').count(), 1);
  await child.locator('[data-time=start]').click();
  await child.locator('[data-time=pause]').waitFor();
  await child.locator('[data-time=done]').click();
  await child.locator('[data-time=undo]').waitFor();
  assert.match(await group.locator('.focus-more').innerText(), /1\/2/);
  assert.equal(await root.locator('.focus-history p').innerText(), report.note);
  assert.ok(await root.locator('.focus-history p').isVisible());
  assert.equal(await root.locator('[data-time=pause]').count(), 0);
  assert.equal(await group.locator('.focus-check').first().getAttribute('aria-pressed'), 'false');
  await group.locator('.focus-more').click();
  assert.ok(await child.isHidden());
  await other.locator('.focus-action').click();
  assert.equal(await page.locator('dialog[open] .focus-evidence').first().innerText(), report.note);
});

test('Continuous dispatch shows pending decisions and can pause without stopping a timer', async (t) => {
  const { page, project, hub, read, run } = await workspace(t, 'zh-CN');
  project('A');
  project('B');
  await page.goto(hub().url + '?tab=overview');
  await page.click('#planMode');
  const { projects: [a, b] } = await read('/api/projects');
  const root = page.locator('#todayFocus');
  await root.locator('.relay-status').waitFor();
  assert.equal(await root.locator('[data-relay-pause]').count(), 0);

  const task = (p, title) => run(board, '--project', p.path, '--expect-instance', p.instance,
    'add', title, '--owner', 'ai', '--priority', 'P0');
  const reviewing = task(a, '核对测试清单');
  const decision = task(b, '检查素材');
  const calls = [];
  const dispatch = {
    enabled: true, continuous: true, online: true, paused: false, running: 1, issue: '',
    decisions: [{
      id: 'job-1', instance: b.instance, ref: `${b.instance}:task:${decision.id}`,
      project: b.project, title: decision.title, note: '确认 <新版> 是否可用',
    }],
    history: [{
      project: a.project, title: reviewing.title, state: 'reviewing', updated: new Date().toISOString(),
    }],
  };
  await page.route('**/api/today**', async route => {
    const response = await route.fetch();
    const plan = await response.json();
    plan.items.find(item => item.key === reviewing.id).dispatch = dispatch.history[0];
    await route.fulfill({ response, json: { ...plan, dispatch } });
  });
  await page.route('**/api/relay/pause', async route => {
    const body = route.request().postDataJSON();
    calls.push(body);
    dispatch.paused = body.paused;
    await route.fulfill({ json: dispatch });
  });
  await page.reload();
  const panel = root.locator('.relay-panel');
  await panel.getByText('新任务随到随派').waitFor();
  assert.match(await panel.innerText(), /在办 1 项/);
  assert.equal(await panel.locator('li:visible').count(), 0);
  const work = root.locator(`.focus-card[data-project="${a.instance}"]`);
  assert.match(await work.innerText(), /经理验收中/);
  await work.locator('[data-time=start]').click();
  await work.locator('[data-time=pause]').waitFor();
  await panel.locator('.focus-history summary').click();
  await panel.getByText('经理验收中').waitFor();
  await panel.locator('.focus-decisions summary').click();
  const choice = panel.locator('.focus-decisions li');
  assert.equal(await choice.locator('p').innerText(), dispatch.decisions[0].note);
  await panel.getByRole('button', { name: '暂停派工' }).click();
  await panel.getByText('已暂停派工').waitFor();
  assert.ok(await choice.isVisible());
  assert.ok(await work.locator('[data-time=pause]').isVisible());
  await panel.getByRole('button', { name: '继续派工' }).click();
  await panel.getByText('新任务随到随派').waitFor();
  assert.deepEqual(calls, [{ paused: true }, { paused: false }]);
  await work.locator('[data-time=pause]').click();
  await work.locator('[data-time=start]').waitFor();
  dispatch.online = false;
  dispatch.issue = '重新打开项目经理后再试。';
  await page.reload();
  await panel.getByText('派工服务离线').waitFor();
  assert.match(await panel.innerText(), /重新打开项目经理/);
  await panel.locator('.focus-decisions summary').click();
  await choice.locator('button').click();
  await page.waitForURL(url => url.searchParams.get('instance') === b.instance && url.hash === '#' + decision.id);
});

test('Analytics previews before import, respects period identity and turns a finding into a task', async (t) => {
  const { page, project, hub, read } = await workspace(t, 'zh-CN');
  const a = project('A'),
    b = project('B');
  const home = hub().url + '?tab=analytics';
  await page.goto(home);
  await page.locator('[data-datafilter=reporting]').click();
  await page.locator('[data-collect=file]').click();
  await page.locator('.source-picker [data-project="' + a.instance + '"] [data-entry=file]').click();
  const rows = [
    'start,end,currency,visitors,activated,buyers,returning,gross,refunds,costs,marketing,source',
    '2026-10-01,2026-10-07,USD,50,40,4,10,85,0,5,10,Direct',
    '2026-10-08,2026-10-14,USD,100,55,3,12,70,0,5,80,"Site, <checkout>"',
  ].join('\r\n');
  const box = page.locator('#ingestForm');
  await box
    .locator('#ingestFile')
    .setInputFiles({ name: 'table.csv', mimeType: 'text/csv', buffer: Buffer.from(rows) });
  await page.waitForFunction(() => document.querySelector('#ingestText')?.value.includes('checkout'));
  await box.locator('[data-ingest-preview]').click();
  await box.locator('[data-ingest-confirm]').waitFor();
  assert.deepEqual((await read()).journey.periods, []);
  const saving = page.waitForRequest((r) => r.url().endsWith('/api/periods'));
  await box.locator('[data-ingest-confirm]').click();
  const submission = (await saving).postDataJSON();
  assert.deepEqual(Object.keys(submission).sort(), ['commit', 'instance', 'periods', 'version']);
  assert.equal(submission.instance, a.instance);
  assert.equal(submission.commit, true);
  await box.waitFor({ state: 'hidden' });
  await page.locator('[data-insight-metric=net]').click();
  const chart = page.locator('[data-insight-chart=net]');
  assert.match(await chart.innerText(), /-15.00/);
  await chart.locator('[data-show-period="1"]').click();
  assert.match(await page.locator('#ledger').innerText(), /2026-10-01/);
  await page.locator('#ledger [data-show-period="0"]').click();
  await page.locator('[data-insight-task]').click();
  assert.match(await page.locator('#insightEvidence').inputValue(), /Site, <checkout>/);
  await page.selectOption('#newOwner', 'ai');
  await page.locator('#newForm button[type=submit]').click();
  await page.locator('#editForm').waitFor();
  const actual = await read();
  assert.equal(actual.instance, a.instance);
  assert.equal(actual.journey.periods.length, 2);
  assert.equal(actual.items.length, 1);
  assert.equal(actual.items[0].module, 'data');
  assert.match(actual.items[0].note, /2026-10-08/);
  await page.goto(a.url + '?view=journey');
  await page.locator('#ledger [data-edit-period]').waitFor();
  await page.locator('[data-view=analytics]').click();
  assert.equal(await page.locator('#ledger').count(), 1);
  await page.locator('[data-collect=ai]').click();
  await page.fill('#ingestText', rows);
  await page.locator('[data-ingest-preview]').click();
  assert.match(await box.innerText(), /重叠/);
  await page.goto(home);
  await page.locator('.analytics-recent [data-project="' + a.instance + '"]').waitFor();
  assert.match(await page.locator('.analytics-recent').innerText(), /-15.00/);
  await page.goto(b.url + '?view=analytics');
  assert.equal((await read()).journey.periods.length, 0);
});

test('The logo returns project and hub views to the same global home in the selected language', async (t) => {
  const { page, project, hub } = await workspace(t, 'en-US');
  const notes = project('A').url + '?lang=zh&view=notes';
  const origin = new URL(hub().url).origin;
  const checkHome = async () => {
    await page.locator('[data-tab=overview][aria-pressed=true]').waitFor();
    const url = new URL(page.url());
    assert.equal(url.origin, origin);
    assert.deepEqual(Object.fromEntries(url.searchParams), { lang: 'zh', tab: 'overview' });
  };
  await page.goto(notes);
  await page.locator('#notesView').waitFor();
  await page.locator('.mast .brand .brandmark').click();
  await checkHome();
  await page.locator('[data-tab=portfolio]').click();
  await page.locator('[data-tab=portfolio][aria-pressed=true]').waitFor();
  await page.locator('#find').fill('筛选条件');
  await page.locator('.mast .brand').press('Enter');
  await checkHome();
  assert.equal(await page.locator('#find').inputValue(), '');
});

test('Hover highlights links, project and task titles without underlining text', async t => {
  const {page, project, hub, read, run} = await workspace(t, 'zh-CN');
  const a = project('A');
  const home = hub().url;
  await page.goto(home + '?tab=analytics');
  const [p] = (await read('/api/projects')).projects;
  run(board, '--project', p.path, '--expect-instance', a.instance, 'add', '核对新的付款记录');
  const underlined = [];
  async function check(selector) {
    const control = page.locator(selector).first();
    await control.hover();
    const line = await control.evaluate(el => [el, ...el.querySelectorAll('*')].some(
      node => getComputedStyle(node).textDecorationLine.includes('underline')));
    if (line) underlined.push(selector);
  }
  await check('.hist-demo');
  await check('footer .return-top');
  await page.goto(home + '?tab=portfolio&mode=business');
  await check('.project-link');
  await page.emulateMedia({colorScheme:'dark'});
  await page.goto(home + '?tab=overview');
  await check('#planMode');
  assert.equal(await page.locator('#planMode').evaluate(el => getComputedStyle(el).borderBottomColor),
    'rgba(0, 0, 0, 0)');
  await page.goto(a.url + '?view=list');
  await check('.itemtitle');
  await page.goto(home + 'showcase.html?lang=zh');
  await check('#home');
  assert.deepEqual(underlined, []);
});

test('Actions, labels and selected controls signal hover in both palettes', async t => {
  const {page, project, hub, read, run} = await workspace(t, 'zh-CN');
  const boardInfo = project('A');
  const home = hub().url;
  await page.goto(home);
  const [p] = (await read('/api/projects')).projects;
  run(board, '--project', p.path, '--expect-instance', boardInfo.instance, 'add', '检查操作提示');
  const failures = [];
  // Compare the target's own colors. A change to the cursor or brightness alone is too subtle.
  const sample = el => {
    const s = getComputedStyle(el);
    return {
      cursor: s.cursor,
      paint: [s.color, s.backgroundColor, s.borderColor, s.boxShadow, s.outlineColor, s.outlineWidth],
    };
  };
  async function check(selector) {
    const control = page.locator(selector).first();
    await page.mouse.move(1, 1);
    const before = await control.evaluate(sample);
    await control.hover();
    const after = await control.evaluate(sample);
    if (after.cursor !== 'pointer' || after.paint.every((value, i) => value === before.paint[i]))
      failures.push(selector);
  }
  for (const colorScheme of ['light', 'dark']) {
    await page.emulateMedia({colorScheme, reducedMotion:'reduce'});
    await page.goto(home + '?tab=analytics');
    await check('.hist-demo');
    await check('.analytics-filters button[aria-pressed=true]');
    await check('#sidebarToggle');
    await page.locator('#openSettings').click();
    await check('.theme-choices label:has(:checked)');
    await page.goto(boardInfo.url + '?view=list');
    await page.locator('#filters').click();
    await check('#filterBox label');
    await check('#core');
    await check('#states button[aria-pressed=true]');
    await page.locator('#addNote').click();
    const unavailable = page.locator('#suggestTags:disabled');
    assert.notEqual((await unavailable.evaluate(sample)).cursor, 'pointer');
    assert.equal((await page.locator('#noteBody').evaluate(sample)).cursor, 'text');
    await page.keyboard.press('Escape');
    await page.locator('.itemtitle').click();
    await check('#starts');
    await check('dialog[open] select');
    await page.goto(home + 'showcase.html?lang=zh#notes');
    await check('.wall-body');
    await page.goto(home + 'showcase.html?lang=zh#mind');
    await check('.mind-limb button[aria-expanded=true]');
    assert.deepEqual(failures, [], colorScheme + ': hover should show a hand and a color change');
  }
});

test('Dark navigation keeps current and hovered items legible on both boards', async t => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  await page.emulateMedia({colorScheme:'dark'});
  // These destinations use solid fills when selected or hovered.
  async function check(button) {
    const {ink, fill} = await button.evaluate(async el => {
      await Promise.all(el.getAnimations().map(a => a.finished));
      const style = getComputedStyle(el);
      return {ink:style.color, fill:style.backgroundColor};
    });
    const luminance = color => {
      assert.match(color, /^rgb\(/, 'Expected an opaque navigation color');
      const [r,g,b] = color.match(/\d+/g).map(x => x/255)
        .map(v => v <= .04045 ? v/12.92 : ((v+.055)/1.055)**2.4);
      return .2126*r + .7152*g + .0722*b;
    };
    const a = luminance(ink), b = luminance(fill);
    assert.ok((Math.max(a,b)+.05)/(Math.min(a,b)+.05) >= 4.5, ink+' on '+fill);
    return fill;
  }
  const board = project('A');
  for (const url of [hub().url, board.url]) {
    await page.goto(url);
    const nav = page.locator('#sidebar :is(#tabs, .viewbar)');
    const current = nav.locator('button[aria-pressed=true]').first();
    const next = nav.locator('button[aria-pressed=false]').first();
    await current.hover();
    await check(current);
    await next.hover();
    assert.notEqual(await check(current), await check(next));
  }
});

test('Appearance follows system changes unless pinned, including across board ports', async t => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  const board = project('A');
  const overview = hub();
  assert.notEqual(new URL(overview.url).port, new URL(board.url).port);
  const root = page.locator('html');
  const settings = page.locator('#openSettings');
  const chosen = page.locator('#shellSettings .theme-choices input:checked');
  const theme = value => page.waitForFunction(want => document.documentElement.dataset.theme === want, value);
  await page.emulateMedia({colorScheme:'dark'});
  await page.goto(overview.url);
  await theme('dark');
  await settings.click();
  assert.equal(await chosen.inputValue(), 'system');
  await page.emulateMedia({colorScheme:'light'});
  await theme('light');
  await page.locator('#shellSettings label:has(input[value=light])').click();
  await page.emulateMedia({colorScheme:'dark'});
  await page.reload();
  assert.equal(await root.getAttribute('data-theme'), 'light');
  await page.goto(board.url);
  await settings.click();
  assert.equal(await chosen.inputValue(), 'light');
  assert.equal(await root.getAttribute('data-theme'), 'light');
  await chosen.focus();
  await page.keyboard.press('ArrowRight');
  await theme('dark');
  await page.emulateMedia({colorScheme:'light'});
  assert.equal(await chosen.inputValue(), 'dark');
  await page.goto(overview.url);
  assert.equal(await root.getAttribute('data-theme'), 'dark');
  await page.setViewportSize({width:390, height:780});
  await settings.click();
  await page.locator('#shellSettings label:has(input[value=system])').click();
  await theme('light');
  await page.keyboard.press('Escape');
  await page.emulateMedia({colorScheme:'dark'});
  await theme('dark');
  assert.equal(await root.getAttribute('data-appearance'), 'system');
});

test('Desktop navigation keeps usable icons, labels and settings when collapsed across reloads', async (t) => {
  const { page, project, hub } = await workspace(t, 'en-US');
  const a = project('A');
  for (const url of [a.url + '?view=analytics', hub().url + '?tab=analytics']) {
    await page.goto(url);
    const divider = page.locator('#sidebarToggle');
    const rail = page.locator('#sidebar');
    const icons = rail.locator('nav button:is([data-view], [data-tab]) svg');
    const analytics = rail.getByRole('button', { name: 'Analytics', exact: true });
    await analytics.waitFor();
    const count = await icons.count();
    const edge = await rail.boundingBox();
    const handle = await divider.boundingBox();
    assert.ok(Math.abs(handle.x + handle.width / 2 - edge.x - edge.width) < 2);
    await divider.click();
    await page.reload();
    await analytics.waitFor();
    const compact = await rail.boundingBox();
    assert.ok(compact.width < edge.width && compact.width >= 44);
    const collapsedHandle = await divider.boundingBox();
    assert.ok(Math.abs(collapsedHandle.x + collapsedHandle.width / 2 - compact.width) < 2);
    assert.equal(await divider.getAttribute('aria-expanded'), 'false');
    assert.equal(await rail.locator('nav button:is([data-view], [data-tab]) svg:visible').count(), count);
    assert.equal(await analytics.getAttribute('aria-pressed'), 'true');
    const first = rail.locator('nav button').first();
    const last = rail.locator('nav button').last();
    await page.setViewportSize({width: 980, height: 505});
    await last.hover();
    const icon = await last.boundingBox();
    const hint = await last.locator('.nav-label').boundingBox();
    assert.ok(hint.x > compact.width && Math.abs(hint.y + hint.height / 2 - icon.y - icon.height / 2) < 2);
    assert.equal(await last.locator('.nav-label').evaluate(el => getComputedStyle(el).opacity), '1');
    await page.keyboard.press('Escape');
    assert.equal(await last.locator('.nav-label').evaluate(el => getComputedStyle(el).opacity), '0');
    await first.hover();
    await first.click();
    assert.equal(await first.getAttribute('aria-pressed'), 'true');
    assert.equal((await rail.boundingBox()).width, compact.width);
    await page.keyboard.press('Tab');
    // Rendering a tab under a stationary mouse can queue boundary events after Tab.
    const focusedLabel = rail.locator('button:focus-visible .nav-label');
    await first.dispatchEvent('pointerout', { pointerType: 'mouse' });
    await first.dispatchEvent('pointerover', { pointerType: 'mouse' });
    assert.equal(await focusedLabel.evaluate(el => getComputedStyle(el).opacity), '1');
    assert.equal(await rail.locator('button.show-label').count(), 1);
    await page.mouse.move(icon.x + icon.width / 2, icon.y + icon.height / 2);
    await last.hover();
    assert.equal(await last.locator('.nav-label').evaluate(el => getComputedStyle(el).opacity), '1');
    assert.equal(await rail.locator('button.show-label').count(), 1);
    await analytics.focus();
    await page.keyboard.press('Enter');
    assert.equal(await analytics.getAttribute('aria-pressed'), 'true');
    assert.equal(await rail.locator('#openSettings').count(), 1);
    await page.setViewportSize({width: 1280, height: 720});
    await page.locator('#openSettings').click();
    await page.locator('#settingsLayout').check();
    await page.keyboard.press('Escape');
    assert.equal((await rail.boundingBox()).width, edge.width);
    assert.equal(await page.locator('#sidebar #openSettings').count(), 1);
    await page.locator('#sidebar button').filter({ hasText: 'Analytics' }).waitFor();
  }
});

test('Check analytics sources from a project and the hub without treating a tag as traffic', async (t) => {
  const { page, project, hub, read, candidate } = await workspace(t, 'en-US');
  const a = project('A');
  const site = candidate('A', '访谈记录');
  writeFileSync(join(site, 'index.html'), '<script src="https://a7s.ai/js/a7s.js"></script>');
  for (const url of [a.url + '?view=analytics', hub().url + '?tab=analytics']) {
    await page.goto(url);
    await page.locator('[data-pulse-run]').click();
    await page.locator('.pulse-review[open] [data-pulse-state=candidate]').waitFor();
    assert.match(await page.locator('.pulse-source').innerText(), /A7s/);
    assert.equal(await page.locator('.pulse-source a, .pulse-chart').count(), 0);
  }
  const { projects } = await read('/api/projects');
  assert.equal(projects[0].instance, a.instance);
  assert.deepEqual(projects[0].pulse.signals, []);
});

test('Analytics keeps snapshots separate, distinguishes missing usage from zero and requests access only when needed', async (t) => {
  const { page, project, hub, candidate, run, execute } = await workspace(t, 'en-US');
  const { instance } = project('App');
  const home = hub().url + '?tab=analytics';
  const provider = 'waitlist', scope = 'app.one.example';
  const report = (action, data) => execute(JSON.stringify(data), hubScript, action, '--instance', instance);
  report('bind-report', { provider, scope, account: 'b'.repeat(32), database: 'a1234567-89ab-cdef-0123-456789abcdef' });
  const { day, browser_jobs: [{target}] } = run(hubScript, 'sync');
  const yesterday = new Date(Date.parse(day) - 86400000).toISOString().slice(0, 10);
  const path = candidate('App', '访谈记录');
  writeFileSync(join(path, '.handoffdeck', 'metrics.json'), JSON.stringify({
    version: 1, instance, kind: 'desktop', origin: 'external', verified: true,
    rows: [{ date: yesterday, metrics: { downloads: 6, activations: 0, buyers: 0 } }],
  }));
  run(hubScript, 'sync');
  const source = {provider, scope, target};
  report('record-report', {...source, state: 'auth', rows: []});
  await page.goto(home);
  await page.click('.pulse-review summary');
  assert.equal(await page.locator('.pulse-source a').getAttribute('href'), 'https://dash.cloudflare.com/');
  await page.locator('[data-pulse-state=auth]').waitFor();
  const snapshot = (waiting) => report('record-report', {
    ...source, state: 'synced', rows: [{ date: day, metrics: {waiting} }],
  });
  snapshot(5);
  snapshot(3);
  await page.reload();
  const chart = page.locator('.pulse-chart');
  await chart.waitFor();
  assert.equal(await page.locator('.pulse-source a').count(), 0);
  assert.equal(await chart.locator('[data-pulse-metric=waiting] b').innerText(), '3');
  assert.match(await chart.innerText(), /snapshot/i);
  await chart.locator('select').selectOption('usage');
  assert.equal(await chart.locator('[data-pulse-metric=activations] b').innerText(), '0');
  assert.equal(await chart.locator('[data-pulse-metric=returning]').count(), 0);
  await page.click('.pulse-coverage summary');
  assert.match(await page.locator('.pulse-coverage article').innerText(), /Missing/);
  await page.click('#tabs [data-tab=value]');
  await page.click('[data-value-details] .proof');
  assert.match(await page.locator('dialog .proof-summary').innerText(), /Desktop app/);
  assert.match(await page.locator('dialog [data-part=return][data-state=zero]').innerText(), /Measured 0/);
  assert.match(await page.locator('dialog [data-part=economics][data-state=missing]').innerText(), /Missing/);
});

test('Release snapshots reset by version and script totals exclude unverified samples', async (t) => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  project('Open');
  await page.route('**/api/projects', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.projects[0].pulse = {
      checked: '2026-12-15T18:00:00Z',
      sources: [{ provider: 'github_release', state: 'synced' }, { provider: 'editorial', state: 'synced' }],
      signals: [
        { provider: 'github_release', date: '2026-12-14', version: 'v2', metrics: { package_downloads: 4 } },
        { provider: 'github_release', date: '2026-12-15', version: 'v2', metrics: { package_downloads: 5 } },
        { provider: 'github_release', date: '2026-12-13', version: 'v1', metrics: { package_downloads: 80 } },
        { provider: 'editorial', date: '2026-11-14', metrics: { submitted: 2, approved: 1 } },
        { provider: 'editorial', date: '2026-11-16', metrics: { sample_submitted: 7, sample_approved: 5 } },
        { provider: 'editorial', date: '2026-12-12', metrics: { submitted: 4, approved: 0 } },
      ],
    };
    await route.fulfill({ response, json: data });
  });
  await page.goto(hub().url + '?tab=analytics');
  const release = page.locator('[data-pulse-source=github_release]');
  assert.match(await release.innerText(), /v2/);
  assert.equal(await release.locator('[data-pulse-metric=package_downloads] b').innerText(), '5');
  assert.equal(await release.locator('[data-pulse-day]').count(), 2);
  await page.locator('[data-pulse-provider]').selectOption('editorial');
  const metric = (key) => page.locator('[data-pulse-metric="' + key + '"] b').innerText();
  assert.equal(await metric('submitted'), '6');
  assert.equal(await metric('approved'), '1');
  assert.equal(await metric('sample_submitted'), '7');
  assert.equal(await page.locator('[data-pulse-metric=delivered]').count(), 0);
  await page.click('[data-pulse-metric=approved]');
  assert.match(await page.locator('[data-pulse-source=editorial] output:visible').innerText(), /2026-12-12.*0$/);
});

test('Business value ranks separate instances, preserves sort, and opens evidence on the correct board', async (t) => {
  const { page, project, hub, read } = await workspace(t, 'zh-CN');
  const low = project('A'), high = project('B'), empty = project('C');
  const {url} = hub();
  await page.goto(url + '?tab=portfolio');
  const {session} = await read('/api/projects');
  for (const [id, revenue] of [[low.instance, 'unknown'], [high.instance, 'earning']]) {
    const result = await page.request.post(url + 'api/projects/' + id + '/stage', {
      headers: { 'X-HandoffDeck-Session': session },
      data: { stage: 'released', revenue, stage_note: '', stage_version: 0 },
    });
    assert.equal(result.status(), 200);
  }
  await page.goto(url + '?tab=value');
  const rows = page.locator('[data-value-score]');
  const order = async () => {
    await page.locator('[data-value-details]').first().waitFor();
    return rows.evaluateAll((list) => list.map((row) => row.dataset.project));
  };
  assert.deepEqual(await order(), [high.instance,low.instance,empty.instance]);
  assert.deepEqual(await rows.evaluateAll((list) => list.map((row) => row.dataset.valueScore)), ['30','20','']);
  await page.locator('[data-value-sort=asc]').click();
  await page.reload();
  assert.deepEqual(await order(), [low.instance,high.instance,empty.instance]);
  await rows.first().locator('[data-value-details]').click();
  assert.equal(await page.locator('dialog .value-part').count(),6);
  await page.locator('dialog [data-visit=analytics]').click();
  await page.locator('#analyticsView [data-pulse-run]').waitFor();
  assert.equal((await read()).instance, low.instance);
});

const hubScript = fileURLToPath(new URL('../scripts/hub.py', import.meta.url));

function study(rating) {
  return {
    audience: '创作者',
    thesis: '先验证 <演示>。',
    test: '试用',
    stop: '没有用户',
    factors: Object.fromEntries(
      ['size', 'demand', 'edge', 'money', 'cost'].map((k, i) => [
        k,
        { rating, why: '示例', refs: [1 + (i % 3)] },
      ]),
    ),
    sources: [1, 2, 3].map((i) => ({
      title: '来源 ' + i,
      fact: '数据 <b>仅测试</b>',
      url: 'https://example.org/' + i,
    })),
  };
}

function record(execute, action, job, report) {
  execute(JSON.stringify(report), hubScript, action, '--instance', job.instance, '--fingerprint', job.fingerprint);
}

test('An idea queues itself and can outrank a released project without inheriting validation', async (t) => {
  const { page, project, hub, read, run, execute } = await workspace(t, 'zh-CN');
  const released = project('Released');
  const { url } = hub();
  run(hubScript, 'stage', released.instance, '--version', '0', '--stage', 'released');
  await page.goto(url + '?tab=value');
  await page.click('#newIdea');
  await page.fill('#ideaForm [name=name]', '离线图册');
  await page.fill('#ideaForm [name=idea]', '断网整理 <路线> 照片');
  await page.click('#ideaForm [type=submit]');
  await page.locator('.value-row').filter({ hasText: '待调研' }).waitFor();
  const [job] = run(hubScript, 'research').jobs;
  assert.equal(job.brief, '断网整理 <路线> 照片');
  record(execute, 'record-research', job, study(7));
  await page.reload();
  const rows = page.locator('[data-value-score]');
  await page.locator('[data-value-score="70"]').waitFor();
  await page.locator('[data-value-axis=market]').click();
  assert.equal(await rows.first().getAttribute('data-project'), job.instance);
  assert.equal(await rows.first().locator('.proof strong').innerText(), '待验证');
  assert.equal(await page.locator('[data-zone-project="' + job.instance + '"]').count(), 0);
  await page.click('[data-await-proof="' + job.instance + '"]');
  assert.match(await page.locator('dialog .proof-summary').innerText(), /数据完整度 0%/);
  assert.equal(await page.locator('dialog .value-part[data-state=missing]').count(), 6);
  await page.keyboard.press('Escape');
  await rows.first().locator('.market').click();
  assert.equal(await page.locator('.op-factor').count(), 5);
  await page.click('.op-sources summary');
  assert.equal(await page.locator('.op-sources p').first().textContent(), '数据 <b>仅测试</b>');
  assert.equal(await page.locator('.op-sources a').first().getAttribute('href'), 'https://example.org/1');
  await page.click('[data-research-request]');
  await page.locator('.op-handoff [role=status]').filter({ hasText: '已加入' }).waitFor();
  assert.equal(run(hubScript, 'research').jobs[0].status, 'queued');
  await page.keyboard.press('Escape');
  await page.click('[data-value-axis=proof]');
  assert.equal(await rows.first().getAttribute('data-project'), released.instance);
  assert.equal(await rows.last().getAttribute('data-rank'), '');
  const { projects } = await read('/api/projects');
  assert.equal(projects.length, 2);
  const idea = projects.find((p) => p.instance === job.instance);
  assert.equal(idea.verification, null);
  assert.equal(idea.coverage, 0);
  const { day } = run(hubScript, 'value');
  const yesterday = new Date(Date.parse(day) - 86400000).toISOString().slice(0, 10);
  writeFileSync(join(idea.path, '.handoffdeck', 'metrics.json'), JSON.stringify({
    version: 1, instance: idea.instance, kind: 'desktop', origin: 'external', verified: true,
    rows: [{ date: yesterday, metrics: {buyers: 0} }],
  }));
  run(hubScript, 'sync', '--instance', idea.instance);
  await page.reload();
  const bubble = page.locator('.quad-point[data-x="0"] [data-zone-project="' + idea.instance + '"]');
  await bubble.waitFor();
  assert.match(await bubble.getAttribute('aria-label'), /数据完整度 17%/);
  assert.equal(await rows.last().locator('.proof strong').innerText(), '0');
  assert.equal(await rows.last().getAttribute('data-rank'), '2');
});

async function rankedIdeas(t) {
  const { page, hub, run, execute } = await workspace(t, 'zh-CN');
  await page.goto(hub().url);
  for (const name of ['云协作', '批量整理', '速记表']) {
    await page.click('#newIdea');
    await page.fill('#ideaForm [name=name]', name);
    await page.fill('#ideaForm [name=idea]', name + '工具');
    await page.click('#ideaForm [type=submit]');
    await page.locator('.matrix-name').filter({ hasText: name }).waitFor();
  }
  for (const job of run(hubScript, 'research').jobs) {
    const released = job.brief === '云协作工具';
    run(hubScript, 'stage', job.instance, '--version', '1', '--stage', 'released', '--revenue', released ? 'earning' : 'unknown');
    record(execute, 'record-research', job, study(released ? 8 : 5));
  }
  const ids = {};
  for (const job of run(hubScript, 'investments').jobs) {
    ids[job.project] = job.instance;
    const fit = job.project === '批量整理' ? 9 : 2;
    record(execute, 'record-investment', job, {
      fit, payoff: fit, ease: fit,
      resources: '旧文件', goal: '节省整理时间', move: job.project === '速记表' ? '核对两份笔记' : '计时 <试用>',
      risk: '耗时更长就停止',
      limits: '尚无成交数据',
      coverage: { size: 3, demand: 3, edge: 4, money: 2, cost: 1 },
    });
  }
  await page.reload();
  const { items } = run(hubScript, 'value');
  const review = Object.fromEntries(items.map((r) => [r.project, r]));
  return { page, run, ids, review };
}

test('Investment bubbles separate coincident logos without shifting measured coordinates', async (t) => {
  const { page, ids, review } = await rankedIdeas(t);
  await page.click('.matrix [data-tab=value]');
  const plot = page.locator('.quad-plot');
  const bubble = (name) => page.locator('[data-zone-project="' + ids[name] + '"]');
  const high = bubble('批量整理');
  const low = bubble('速记表');
  const tip = page.locator('#investmentTip');
  await high.scrollIntoViewIfNeeded();
  const bounds = await plot.boundingBox();
  assert.equal(review['批量整理'].verification, review['速记表'].verification);
  assert.deepEqual(['批量整理','云协作'].map((name) => [review[name].verification,review[name].coverage]), [[20,17],[30,33]]);
  for (const [name, market] of [['批量整理', 50], ['速记表', 50], ['云协作', 80]]) {
    const { verification: proof, coverage } = review[name];
    assert.ok(Number.isFinite(proof) && proof > 0);
    assert.ok(coverage > 0 && coverage < 100);
    const ring = bubble(name).locator('.proof-ring');
    assert.equal(await ring.evaluate((el) => el.style.getPropertyValue('--filled')), coverage + '%');
    assert.ok((await bubble(name).getAttribute('aria-label')).includes('数据完整度 ' + coverage + '%'));
    const point = page.locator('.quad-anchor[data-point-for="' + ids[name] + '"]');
    const center = await point.evaluate((node) => {
      const rect = node.getBoundingClientRect();
      return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
    });
    assert.ok(Math.abs(center.x - bounds.x - (bounds.width * proof) / 100) < 1.1, name + ' validation');
    assert.ok(Math.abs(center.y - bounds.y - bounds.height * (1 - market / 100)) < 1.1, name + ' potential');
  }
  const [a, b] = await Promise.all([high.boundingBox(), low.boundingBox()]);
  assert.ok(a.width > b.width, 'higher priority should yield a larger bubble');
  const dx = a.x + a.width / 2 - b.x - b.width / 2;
  const dy = a.y + a.height / 2 - b.y - b.height / 2;
  assert.ok(Math.hypot(dx, dy) >= (a.width + b.width) / 2 - 1, 'both circles should be reachable');

  await high.hover();
  await tip.waitFor();
  const preview = await tip.innerText();
  assert.match(preview, /批量整理/);
  assert.match(preview, /计时 <试用>/);
  const scores = preview.match(/\d+/g) ?? [];
  for (const score of ['80', '50', '65', String(review['批量整理'].verification)]) assert.ok(scores.includes(score), preview);
  assert.ok(preview.includes('数据完整度 ' + review['批量整理'].coverage + '%'), preview);
  await page.mouse.move(0, 0);
  await tip.waitFor({ state: 'hidden' });
  await low.focus();
  await tip.waitFor();
  assert.match(await tip.innerText(), /核对两份笔记/);
  await page.keyboard.press('Escape');
  await tip.waitFor({ state: 'hidden' });
  await low.click();
  assert.equal(await page.locator('dialog .op-details').getAttribute('data-project'), ids['速记表']);
  await page.keyboard.press('Escape');
  const toggle = page.locator('[data-quad-toggle]');
  await toggle.click();
  await plot.waitFor({ state: 'hidden' });
  await tip.waitFor({ state: 'hidden' });
  await toggle.click();
  await high.waitFor();
  const zoom = page.locator('[data-quad-zoom]');
  await zoom.click();
  assert.equal(await zoom.getAttribute('aria-pressed'), 'true');
  const ticks = await plot.locator('.quad-tick.horizontal').allTextContents();
  const ceiling = Number(ticks.at(-1));
  const floor = Number(ticks[0]);
  const score = review['云协作'].verification;
  assert.ok(floor <= score && score <= ceiling && ceiling - floor < 100);
  const anchor = await page.locator('.quad-anchor[data-point-for="' + ids['云协作'] + '"]').boundingBox();
  const area = await plot.boundingBox();
  assert.ok(Math.abs(anchor.x + anchor.width / 2 - area.x - area.width * (score - floor) / (ceiling - floor)) < 1.1);
  await zoom.click();
  assert.equal(await plot.locator('.quad-tick.horizontal').last().innerText(), '100');
});

test('Personal priorities sort the overview independently of the market and requeue only the edited idea', async (t) => {
  const { page, run, review } = await rankedIdeas(t);
  const proof = String(review['批量整理'].verification);
  const lead = page.locator('.matrix-row').first();
  assert.match(await lead.innerText(), /批量整理/);
  const instance = await lead.getAttribute('data-project');
  await page.click('.matrix [data-tab=value]');
  await page.locator('.value-board[data-axis=priority] [data-value-score="80"]').waitFor();
  const rows = page.locator('.value-row');
  const scores = rows.first().locator('.dual-score strong');
  assert.equal(await rows.first().getAttribute('data-project'), instance);
  assert.deepEqual(await scores.allTextContents(), ['80', '50', '65', proof]);
  assert.equal(await page.locator('.quad-area').count(), 4);
  assert.match(await page.locator('.quad-area.test [data-zone-project]').getAttribute('aria-label'), /云协作/);
  await page.click('[data-value-axis=market]');
  assert.notEqual(await rows.first().getAttribute('data-project'), instance);
  await page.click('[data-value-axis=priority]');
  await page.click('.quad-area.watch [data-zone-project="' + instance + '"]');
  assert.match(await page.locator('dialog .allocation-review').innerText(), /计时 <试用>/);
  await page.click('dialog [data-metric=trust]');
  assert.equal(await page.locator('.trust-links a').first().getAttribute('href'), 'https://example.org/1');
  await page.click('dialog [data-metric=priority]');
  await page.click('dialog .allocation-editor summary');
  const note = '每周仅有两小时';
  await page.fill('[data-allocation-form] textarea', note);
  await page.click('[data-allocation-form] [type=submit]');
  await page.locator('dialog[open]').waitFor({ state: 'hidden' });
  const edited = page.locator('.value-row[data-project="' + instance + '"][data-value-score=""]');
  await edited.waitFor();
  assert.deepEqual(await edited.locator('.dual-score strong').allTextContents(), ['—', '50', '65', proof]);
  assert.equal(await rows.first().getAttribute('data-value-score'), '35');
  const jobs = run(hubScript, 'investments').jobs;
  assert.deepEqual(jobs.map((j) => [j.instance, j.context.owner_note]), [[instance, note]]);
  assert.deepEqual(run(hubScript, 'research').jobs, []);
});

test('Codex development only sends the explicitly checked and confirmed scope, in list order', async (t) => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  const tasks = [
    { id: 'a', version: 2, priority: 'P0', title: '修复 <新版> 搜索框' },
    { id: 'b', version: 3, priority: 'P1', title: '保留此项' },
    { id: 'c', version: 8, priority: 'P1', title: '仅测试筛选' },
  ];
  const projects = [
    { instance: project('A').instance, project: '同名项目', tasks, token: 'first' },
    { instance: project('B').instance, project: '同名项目', tasks: [], token: 'second',
      excluded: [{ title: '设备测试', reason: 'device' }] },
  ];
  const dispatch = {
    continuous: true, enabled: true, online: true, paused: false,
    development: { jobs: [], quota: { state: 'quota', reset: Math.floor(Date.now() / 1000) + 3600 } },
  };
  const requests = [];
  await page.route('**/api/today**', async route => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), dispatch } });
  });
  // Intercept every operation, including list, so no project or model receives work.
  await page.route('**/api/development', async route => {
    const body = route.request().postDataJSON();
    if (body.action !== 'list') requests.push(body);
    if (body.action === 'start') {
      const selected = projects.find(p => p.instance === body.instance);
      dispatch.development.jobs = body.items.map((item, index) => ({
        instance: selected.instance, project: selected.project, job: 'job-' + index, criteria: item.criteria,
        title: item.title || selected.tasks.find(task => task.id === item.id).title, state: 'quota',
        note: '恢复后继续', tests: '4 passed', feedback: '需要回归 <验证>', updated: new Date().toISOString(),
      }));
    }
    if (body.action === 'cancel') {
      dispatch.development.jobs.find(job => job.job === body.job).state = 'cancelled';
    }
    await route.fulfill({ json: { projects, paused: dispatch.paused, online: dispatch.online, ...dispatch.development } });
  });
  const modal = page.locator('dialog[open]');
  const choose = index => modal.locator('#devProject').selectOption(projects[index].instance);
  const review = modal.locator('[data-dev-review]');
  const confirm = modal.locator('[data-dev-confirm]');
  await page.goto(hub().url + '?tab=portfolio');
  await page.locator('[data-dev-link]').click();
  assert.equal(await modal.locator('#devProject').inputValue(), '');
  await choose(0);
  assert.equal(await modal.locator('[data-dev-task]:checked').count(), 0);
  assert.ok(await review.isDisabled());
  await modal.locator('[data-dev-task="2"]').check();
  await modal.locator('[data-dev-task="0"]').check();
  await modal.locator('.dev-choice [name=criteria]').first().fill('通过搜索测试');
  await modal.locator('.dev-choice [name=criteria]').last().fill('通过筛选测试');
  await choose(1);
  assert.ok(await review.isDisabled());
  await choose(0);
  await review.click();
  assert.deepEqual(await modal.locator('.dev-scope strong').allTextContents(), [tasks[0].title, tasks[2].title]);
  assert.match(await modal.innerText(), /10%/);
  await modal.locator('[data-dev-back]').click();
  await review.click();
  assert.deepEqual(requests, []);
  await confirm.click();
  await page.locator('.dev-jobs > summary').click();
  assert.deepEqual(requests, [{ action: 'start', instance: projects[0].instance, token: 'first', items: [
    { id: 'a', version: 2, criteria: '通过搜索测试' }, { id: 'c', version: 8, criteria: '通过筛选测试' },
  ] }]);
  const row = page.locator('[data-dev-job="job-0"]');
  await row.locator('.dev-proof summary').click();
  assert.match(await row.innerText(), /需要回归 <验证>/);
  await row.locator('[data-dev-cancel]').click();
  assert.equal(requests.length, 1);
  await modal.locator('[data-dev-stop]').click();
  await row.getByText('已取消').waitFor();
  assert.deepEqual(requests[1], { action: 'cancel', job: 'job-0' });
  await page.locator('[data-dev-open]').click();
  await choose(1);
  await modal.locator('.dev-excluded summary').click();
  assert.match(await modal.locator('.dev-excluded li').innerText(), /需要指定设备/);
  assert.equal(await modal.locator('.dev-excluded input').count(), 0);
  await modal.locator('[name=title]').fill('仅测试导入功能');
  await modal.locator('[name=criteria]').fill('通过\n导入测试');
  assert.ok(await review.isDisabled());
  await modal.locator('[data-dev-custom]').check();
  await review.click();
  assert.match(await modal.innerText(), /仅运行测试/);
  await page.keyboard.press('Escape');
  assert.equal(requests.length, 2);
  await page.locator('[data-dev-open]').click();
  await choose(1);
  assert.ok(!await modal.locator('[data-dev-custom]').isChecked());
  await modal.locator('[name=title]').fill('仅测试导入功能');
  await modal.locator('[name=criteria]').fill('通过\n导入测试');
  await modal.locator('[data-dev-custom]').check();
  await review.click();
  await confirm.click();
  await modal.waitFor({state: 'hidden'});
  assert.deepEqual(requests[2], { action: 'start', instance: projects[1].instance, token: 'second',
    items: [{ title: '仅测试导入功能', criteria: '通过 导入测试' }] });
  dispatch.paused = true;
  await page.locator('[data-dev-open]').click();
  await modal.getByText(/开发派工已暂停/).waitFor();
  assert.equal(await review.count(), 0);
  assert.equal(requests.length, 3);
  await page.keyboard.press('Escape');
  dispatch.paused = false;
  dispatch.online = false;
  await page.locator('[data-dev-open]').click();
  await modal.getByText(/派工服务离线/).waitFor();
  assert.equal(await review.count(), 0);
  await page.keyboard.press('Escape');
  dispatch.online = true;
  tasks.push(...Array.from({ length: 9 }, (_, i) => ({ id: 'more' + i, version: 1, title: '改进体验 ' + i })));
  await page.locator('[data-dev-open]').click();
  await choose(0);
  await modal.locator('[data-dev-all]').check();
  await modal.locator('[data-dev-task="1"]').uncheck();
  assert.equal(await modal.locator('[data-dev-all]').evaluate(box => box.indeterminate), true);
  await review.click();
  assert.equal(await modal.locator('.dev-scope li').count(), 11);
  assert.equal(requests.length, 3);
  await modal.locator('[data-dev-back]').click();
  await modal.locator('[data-dev-all]').check();
  await modal.locator('[data-dev-all]').uncheck();
  assert.equal(await modal.locator('[data-dev-task]:checked').count(), 0);
  await modal.locator('[data-dev-task="0"]').check();
  await modal.locator('[data-dev-mode="custom"]').click();
  assert.ok(await review.isDisabled());
  await modal.locator('[name=title]').fill('修复导出');
  await modal.locator('[name=title]').press('Enter');
  assert.ok(await review.isDisabled());
  await modal.locator('[data-dev-custom]').check();
  await review.click();
  assert.deepEqual(await modal.locator('.dev-scope strong').allTextContents(), ['修复导出']);
  await page.route('**/api/development', async route => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({status: 409, json: {error: '项目或待办已变化，请核对后重新确认。'}});
  });
  await confirm.click();
  await modal.getByText(/待办已变化/).waitFor();
  assert.equal(requests.length, 4);
});

test('Save only creates an unchecked to-do with its criteria and no execution job', async (t) => {
  const { page, project, hub, run } = await workspace(t, 'zh-CN');
  const id = project('临时验证').instance;
  run(hubScript, 'relay-enable', '--instance', id);
  const requests = [];
  await page.route('**/api/development', async route => {
    const action = route.request().postDataJSON().action;
    requests.push(action);
    if (!['list', 'save'].includes(action)) return route.abort();
    await route.continue();
  });
  await page.goto(hub().url + '?tab=overview');
  await page.click('#planMode');
  const open = page.locator('[data-dev-open]');
  await open.click();
  await page.locator('#devProject').selectOption(id);
  await page.locator('.dev-custom [name=title]').fill('修复标签换行');
  await page.locator('.dev-custom [name=criteria]').fill('长标签可以换行');
  await page.locator('[data-dev-save]').click();
  await page.locator('dialog[open]').waitFor({ state: 'hidden' });
  await open.click();
  await page.locator('#devProject').selectOption(id);
  const row = page.locator('[data-dev-task]');
  assert.equal(await row.count(), 1);
  assert.equal(await row.isChecked(), false);
  assert.equal(await page.locator('.dev-jobs').count(), 0);
  await row.check();
  assert.equal(await page.locator('.dev-choice [name=criteria]').inputValue(), '长标签可以换行');
  assert.deepEqual(requests, ['list', 'save', 'list']);
});

test('Backlog preserves explicit choices across projects and refreshes, then confirms in priority order', async (t) => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  const a = project('A').instance, b = project('B').instance;
  const items = [
    { id: 'first', instance: a, project: '示例', title: '修复 <预览> 错误', kind: 'fix', source: 'manager', outdated: true,
      outcome: 'launch', gaps: { launch: '还缺 <预览>', revenue: '缺少购买入口' }, decision: '确认试用期' },
    { id: 'second', instance: a, project: '示例', title: '优化搜索', kind: 'improve', source: 'task' },
    { id: 'third', instance: b, project: '示例', title: '开发导入功能', kind: 'feature', source: 'rule' },
  ].map((item, i) => ({
    ...item, score: 90 - 12 * i, priority: 'P' + i,
    reason: '改善使用体验', criteria: '验收 <项目> ' + i, evidence: ['资料 ' + i], factors: ['影响 32/35'],
  }));
  const listing = {
    items, held: [{ instance: 'held', project: '待定项目', reason: '暂无新增可派工任务', decision: '核准售价' }],
    online: true, paused: false, token: 'initial', quota: { state: 'ready' }, jobs: [],
  };
  const requests = [];
  await page.route('**/api/today**', async route => {
    const response = await route.fetch();
    const dispatch = { continuous: true, online: true, enabled: true, development: listing };
    await route.fulfill({ response, json: { ...await response.json(), dispatch } });
  });
  // No real dispatch, quota check or project write.
  await page.route('**/api/development', async route => {
    const body = route.request().postDataJSON();
    if (body.action === 'list') {
      return route.fulfill({ json: { projects: [{ instance: b, project: '示例', token: 'list', tasks: [] }], online: true } });
    }
    if (body.action !== 'backlog') {
      requests.push(body);
      if (body.token === 'stale') return route.fulfill({ status: 409, json: { error: '清单已更新' } });
      listing.jobs = body.ids.map(id => ({
        ...items.find(item => item.id === id), job: id, state: 'queued', updated: new Date().toISOString(),
      }));
      listing.items = items.filter(item => !body.ids.includes(item.id));
    }
    await route.fulfill({ json: listing });
  });
  const review = page.locator('[data-backlog-review]');
  const confirm = page.locator('dialog[open] [data-backlog-confirm]');
  const task = id => page.locator(`[data-backlog-task="${id}"]`);
  const checked = page.locator('[data-backlog-task]:checked');
  const refresh = async () => {
    const response = page.waitForResponse(r => r.url().endsWith('/api/development'));
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await (await response).finished();
  };

  await page.goto(hub().url + '?tab=portfolio');
  await page.locator('#projects [data-backlog-link]').click();
  await task('first').waitFor();
  assert.equal(await checked.count(), 0);
  assert.ok(await review.isDisabled());
  assert.match(await page.locator('.backlog-type').first().innerText(), /推进上线/);
  await page.locator('.backlog-held summary').click();
  assert.equal(await page.locator('.backlog-held .decision dd').innerText(), '核准售价');
  assert.equal(await page.locator('.backlog-held input').count(), 0);
  await page.locator('.backlog-row summary').first().click();
  assert.deepEqual(await page.locator('details[open] .backlog-proof .backlog-gaps dd').allInnerTexts(), ['还缺 <预览>', '缺少购买入口', '确认试用期']);
  assert.match(await page.locator('.backlog-proof').first().innerText(), /影响 32\/35.*资料 0.*验收 <项目> 0/s);
  await page.locator('[data-tab=overview]').click();
  await page.click('#planMode');
  await page.locator('[data-dev-open]').click();
  await page.locator('#devProject').selectOption(b);
  await page.locator('dialog[open] [data-dev-suggestions]').click();
  assert.equal(await page.locator('#backlogProject').inputValue(), b);
  assert.equal(await page.locator('[data-backlog-task]').count(), 1);
  await task('third').check();
  await page.locator('#backlogProject').selectOption(a);
  assert.equal(await page.locator('.backlog-board .backlog-gaps').count(), 1);
  assert.equal(await page.locator('.backlog-board > .backlog-gaps .decision dd').innerText(), '确认试用期');
  assert.equal(await page.locator('.backlog-gaps input').count(), 0);
  await page.locator('[data-backlog-kind=fix]').click();
  assert.equal(await page.locator('[data-backlog-task]').count(), 1);
  await task('first').check();
  assert.match(await page.locator('[data-backlog-count]').textContent(), /筛选外 1 项/);
  listing.paused = true;
  await refresh();
  await page.locator('.backlog-service').filter({ hasText: '暂停' }).waitFor();
  assert.ok(await review.isDisabled());
  assert.ok(await task('first').isChecked());
  listing.paused = false;
  listing.token = 'stale';
  await refresh();
  await review.click();
  const scope = page.locator('dialog[open] .dev-scope li');
  assert.equal(await scope.count(), 2);
  assert.doesNotMatch(await scope.first().innerText(), /确认试用期/);
  assert.ok((await scope.first().innerText()).includes(a.slice(0, 8)));
  assert.match(await scope.first().innerText(), /待复评/);
  assert.ok((await scope.last().innerText()).includes(b.slice(0, 8)));
  await page.keyboard.press('Escape');
  assert.deepEqual(requests, []);

  await review.click();
  await confirm.click();
  await page.locator('dialog[open] .formerror:not(:empty)').waitFor();
  assert.ok(await confirm.isHidden());
  listing.token = 'latest';
  await page.locator('dialog[open] .actions [data-close]').click();
  await page.locator('[data-backlog-kind=all]').click();
  await page.locator('#backlogProject').selectOption('');
  assert.equal(await checked.count(), 0);
  await task('third').check();
  await task('first').check();
  await review.click();
  await confirm.click();
  await page.locator('.dev-jobs[open] [data-dev-job=first]').waitFor();
  assert.deepEqual(requests, ['stale', 'latest'].map(token => ({ action: 'approve', token, ids: ['first', 'third'] })));
  await page.locator('#todayFocus [data-backlog-link]').click();
  await task('second').waitFor();
  assert.equal(await checked.count(), 0);
  assert.equal(await page.locator('[data-backlog-task]').count(), 1);
  await task('second').check();
  listing.items[0].title = '范围已变化';
  await refresh();
  await page.locator('.backlog-task').filter({ hasText: '范围已变化' }).waitFor();
  assert.equal(await checked.count(), 0);
  assert.ok(await review.isDisabled());
});

test('Backlog selects future steps in bulk and links decisions without authorizing prerequisites', async t => {
  const { page, project, hub } = await workspace(t, 'zh-CN');
  const instance = project('Route').instance;
  const step = (id, title, state, deps = []) => ({
    id, instance, project: '样例产品', title, state, phase: 'product', priority: 'P1', score: 78,
    owner: state === 'manual' ? 'human' : 'ai', kind: 'feature', outcome: 'launch', source: 'manager',
    dispatchable: state === 'ready', selectable: ['ready', 'waiting'].includes(state),
    requires: deps.map(({ id, title, state }) => ({ id, title, state })),
    reason: '让试用结束的用户可以顺利升级', criteria: '使用本地模拟订单核对套餐权益和试用期',
  });
  const ready = Array.from({ length: 12 }, (_, i) => step('a' + i, '改善购买体验 ' + i, 'ready'));
  const other = { ...step('other', '完成第二个产品的试用引导', 'ready'), instance: 'other', project: '独立项目' };
  const gate = { ...step('gate', '拍板 <试用期> 与单价', 'manual'), can_check: true };
  const first = step('first', '展示套餐与到期时间', 'waiting', [ready[0], gate]);
  const last = step('last', '显示套餐到期提示与续订入口', 'waiting', [first]);
  const items = [...ready, gate, first, last, step('pending', '已确认的工作', 'scheduled', [gate]),
    step('deferred', '暂缓的工作', 'later'), step('busy', '进行中的工作', 'active'), other]
    .map((item, i) => ({ ...item, order: i + 1 }));
  const decisions = [{ id: 'call', title: gate.title, instance, project: gate.project, ref: `${instance}:roadmap:gate` }];
  const listing = { items, held: [], token: 'snapshot', online: true, paused: false, jobs: [] };
  const writes = [];
  await page.route('**/api/today**', async route => {
    const dispatch = { continuous: true, online: true, enabled: true, decisions, development: listing };
    await route.fulfill({ json: { day: '2026-12-17', items: [], running: '', project_times: {}, dispatch } });
  });
  await page.route('**/api/development', async route => {
    const body = route.request().postDataJSON();
    if (body.action !== 'backlog') writes.push(body);
    if (body.action === 'approve') {
      listing.jobs = body.ids.map(id => {
        const item = items.find(row => row.id === id);
        return { ...item, job: id, state: item.dispatchable ? 'queued' : 'waiting' };
      });
    }
    if (body.action === 'cancel') listing.jobs.find(row => row.job === body.job).state = 'cancelled';
    await route.fulfill({ json: listing });
  });

  await page.goto(hub().url + '?tab=overview');
  await page.click('#planMode');
  await page.locator('.focus-decisions summary').click();
  await page.locator('[data-decision=call]').click();
  await page.locator('[data-step-id=gate]:focus').waitFor();
  const select = page.locator('#backlogProject');
  const state = page.locator('#backlogState');
  const all = page.locator('[data-backlog-all]');
  const boxes = page.locator('[data-backlog-task]');
  const review = page.locator('[data-backlog-review]');
  const modal = page.locator('dialog[open]');
  assert.equal(await select.inputValue(), instance);
  assert.equal(await boxes.count(), 14);
  assert.equal(await page.locator('[data-state=scheduled] input').count(), 0);
  await state.selectOption('waiting');
  await page.locator('[data-step-id=last] .backlog-task label').click();
  await review.click();
  assert.equal(await modal.locator('.dev-scope li').count(), 1);
  assert.match(await modal.innerText(), /未勾选的前置任务.*2.*需要你参与的前置事项.*1/s);
  await modal.locator('.backlog-blockers summary').last().click();
  assert.ok((await modal.innerText()).includes(gate.title));
  await page.keyboard.press('Escape');
  await all.check();
  await state.selectOption('ready');
  await all.check();
  await all.uncheck();
  assert.match(await page.locator('[data-backlog-count]').innerText(), /筛选外 2 项/);
  await state.selectOption('selectable');
  await all.check();
  await page.locator('[data-backlog-task=a0]').uncheck();
  assert.equal(await all.evaluate(box => box.indeterminate), true);
  assert.match(await page.locator('[data-backlog-plan]').innerText(), /可先排队 11 · 等待前置 2/);
  await review.click();
  assert.equal(await modal.locator('.dev-scope li').count(), 13);
  await modal.locator('.dev-scope-list summary').click();
  assert.ok(await modal.locator('.dev-scope').isHidden());
  assert.deepEqual(writes, []);
  await modal.locator('[data-backlog-confirm]').click();
  const pending = page.locator('[data-dev-job=last]');
  await pending.waitFor();
  assert.deepEqual(writes, [{ action: 'approve', token: 'snapshot', ids: [...ready.slice(1).map(r => r.id), 'first', 'last'] }]);
  assert.match(await pending.innerText(), /已确认等前置/);
  await pending.locator('[data-dev-cancel]').click();
  await modal.locator('[data-dev-stop]').click();
  await pending.getByText('已取消').waitFor();
  assert.deepEqual(writes[1], { action: 'cancel', job: 'last' });
});

test('Backlog shows a full dependency path and records a manual step without approving new work', async t => {
  const { page, project, hub, read, run } = await workspace(t, 'zh-CN');
  const instance = project('Route').instance;
  const step = (id, title, state, owner, phase, order, deps = []) => ({
    id, title, instance, state, owner, phase, order,
    dispatchable: state === 'ready', project: '示例产品', reason: '首批用户在试用期间需要看到可交付的完整版结果。',
    criteria: '核对实际结果并记录通过的版本号。', kind: 'feature', priority: 'P1',
    score: 80, source: 'manager', outcome: 'launch',
    requires: deps.map(({ id, title, state }) => ({ id, title, state })),
  });
  const first = step('one', '预览完整试用流程', 'ready', 'ai', 'product', 1);
  const second = { impact: {unlocks:1,total:2}, ...step('two', '核对试用期与单价', 'manual', 'human', 'sales', 2), can_check: true };
  const third = step('three', '展示 <套餐> 与到期时间', 'waiting', 'ai', 'sales', 3, [second]);
  const fourth = step('four', '核对正式渠道的候选包和商店截图', 'waiting', 'joint', 'release', 4, [first, third]);
  const fifth = { ...step('five', '检查设备', 'manual', 'joint', 'product', 5), task_id: 'board' };
  const items = [first, second, third, fourth, fifth,
    step('six', '本地试用', 'active', 'ai', 'delivery', 6),
    step('seven', '交付回访', 'later', 'human', 'operate', 7),
    step('eight', '兼容性验证', 'done', 'ai', 'release', 8)];
  const writes = [];
  await page.route('**/api/development', async route => {
    const body = route.request().postDataJSON();
    if (body.action === 'backlog') {
      return route.fulfill({ json: { items, held: [], token: 'snapshot', online: true, paused: false } });
    }
    writes.push(body);
    if (body.action !== 'milestone') return route.abort();
    Object.assign(second, { can_check: false, state: 'done' });
    Object.assign(third, { state: 'ready', dispatchable: true });
    third.requires[0].state = 'done';
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto(hub().url + '?tab=backlog');
  const rows = page.locator('.backlog-row');
  const boxes = page.locator('[data-backlog-task]');
  const state = page.locator('#backlogState');
  const row = key => page.locator(`[data-step-id="${key}"]`);
  await row('one').waitFor();
  await page.locator('.dm summary').click();
  await page.locator('[data-map-pick]').selectOption('two');
  await page.locator('[data-simulate]').click();
  assert.match(await page.locator('.dm [role=status]').innerText(), /AI 可推进 1 项/);
  await page.locator('.dm [data-map-id=three]').click();
  assert.equal(await page.locator('[data-map-pick]').inputValue(), 'three');
  assert.equal(await page.locator('[data-simulate]').getAttribute('aria-pressed'), 'false');
  assert.equal(await page.locator('[data-backlog-task]:checked').count(), 0);
  assert.deepEqual(writes, []);
  await page.locator('.dm summary').click();
  assert.equal(await rows.count(), items.length);
  assert.equal(await boxes.count(), 1);
  assert.match(await page.locator('.backlog-overview').innerText(), /1 项可勾选 · 2 项待我处理/);
  assert.equal(await page.locator('[data-milestone]').count(), 1);
  assert.match(await row('five').innerText(), /项目接力板/);
  await page.locator('#backlogProject').selectOption(instance);
  await state.selectOption('waiting');
  assert.deepEqual(await rows.evaluateAll(rows => rows.map(row => row.dataset.stepId)), ['three', 'four']);
  assert.equal(await boxes.count(), 0);
  await row('three').locator('summary').click();
  assert.match(await row('three').innerText(), /前置任务.*核对试用期与单价.*后续任务.*候选包/s);
  assert.deepEqual(await row('four').locator('.backlog-prereqs button').allInnerTexts(), ['#1', '#3']);
  await row('three').locator('.backlog-related [data-related=two]').click();
  assert.equal(await rows.count(), items.length);
  assert.equal(await row('two').evaluate(node => node.matches(':focus')), true);
  await row('two').locator('[data-milestone]').click();
  const evidence = page.locator('dialog[open] [name=evidence]');
  const save = page.locator('dialog[open] [data-save-milestone]');
  await evidence.fill('   ');
  assert.ok(await save.isDisabled());
  await page.keyboard.press('Escape');
  assert.deepEqual(writes, []);
  await row('two').locator('[data-milestone]').click();
  await evidence.fill('试用期确定为七天');
  await save.click();
  await row('three').locator('input').waitFor();
  assert.deepEqual(writes, [{ action: 'milestone', id: 'two', token: 'snapshot', evidence: '试用期确定为七天' }]);
  assert.equal(await boxes.count(), 2);
  assert.equal(await page.locator('[data-backlog-task]:checked').count(), 0);
  assert.ok(await page.locator('[data-backlog-review]').isDisabled());
  await state.selectOption('ready');
  assert.equal(await rows.count(), 2);
  await state.selectOption('done');
  assert.equal(await rows.count(), 2);
  assert.equal(await boxes.count(), 0);

  // Link directly to a task on this fixture's own board, without dispatching it.
  const { projects: [p] } = await read('/api/projects');
  const linked = run(board, '--project', p.path, '--expect-instance', instance, 'add', fifth.title, '--owner', 'human');
  fifth.task_id = linked.id;
  await page.reload();
  await row('five').locator('[data-visit=launch]').click();
  await page.locator('#editTitle').waitFor();
  assert.equal(await page.locator('#editTitle').inputValue(), fifth.title);
  assert.equal(writes.length, 1);
});

test('Strategy and idea views use live notes and preserve project layouts', t => checkMindWall(t, workspace));

test('Portfolio scenarios conserve budgets, never write to a board and separate zero from missing sales', async t => {
  const {page, project, hub} = await workspace(t, 'zh-CN');
  const instance = project('A').instance;
  const writes = [];
  await page.route('**/api/projects', async route => {
    const res = await route.fetch(), data = await res.json(), base = data.projects[0];
    data.effort = {[instance]:3600};
    base.journey.periods = [{currency:'CNY',start:'2026-12-01',end:'2026-12-14',gross:'0',refunds:'0',costs:'',marketing:'0'}];
    data.projects.push({...base,instance:'second',project:'B',journey:{...base.journey,periods:[]}});
    return route.fulfill({json:data});
  });
  page.on('request', req => {
    if (req.method() !== 'GET' && !/\/api\/(value|versions)$/.test(req.url())) writes.push(req.url());
  });
  await page.goto(hub().url + '?lang=zh&tab=value&lens=returns');
  await page.locator('.roi-dot.unknown').waitFor();
  assert.equal(await page.locator('.roi-dot').count(),1);
  await page.locator('[data-setting=code]').selectOption('USD');
  assert.equal(await page.locator('.roi-dot').count(),0);
  await page.locator('[data-actual=second]').click();
  await page.locator('[name=hours]').fill('3');
  await page.locator('[name=saved]').fill('100');
  await page.locator('.roi-form .primary').click();
  await page.locator('[data-setting=metric]').selectOption('saved');
  await page.locator('[data-point=second].roi-dot').waitFor();
  await page.locator('[data-lens=scenario]').click();
  await page.locator('[data-mode-plan=equal]').click();
  await page.locator('[data-plan=quota]').fill('21');
  await page.locator('[data-plan=hours]').fill('2');
  await page.locator('[data-plan=funds]').fill('13.01');
  await page.locator('[data-plan=target]').fill('250');
  const rows = await page.locator('.plan-stats').allTextContents();
  assert.match(rows[0], /Codex 11%.*6\.51/s);
  assert.match(rows[1], /Codex 10%.*6\.5/s);
  for (const rate of await page.locator('[data-rate]').all()) await rate.fill('100');
  assert.match(await page.locator('.plan-output').innerText(),/还差 50/);
  await page.locator('[data-mode-plan=custom]').click();
  for (const range of await page.locator('[data-weight]').all()) await range.fill('0');
  assert.match(await page.locator('.plan-output').innerText(),/至少一个/);
  assert.deepEqual(writes, []);
});

test('Canvas protects manual evidence, retains conflicting input and only drafts tasks on request', async t=>{
  const {page,project,read}=await workspace(t,'zh-CN');
  const app=project('Canvas');
  await page.goto(app.url+'?view=canvas&lang=zh');
  const el=s=>page.locator(s), cell=el('[data-cv-key=value]'), dialog=el('.cv-dialog');
  await cell.click();
  const claim=dialog.locator('[name=claim]'), proof=dialog.locator('[name=proof]');
  await claim.fill('只有我输入的文字 <em>不解析</em>');
  await dialog.locator('[name=verified]').check();
  await dialog.locator('.cv-save').click();
  assert.equal(await proof.evaluate(node=>node.validity.valueMissing),true);
  await proof.fill('一次小样试用');
  const before=await read();
  const concurrent={text:'另一处的修改',evidence:'',status:'hypothesis'};
  const res=await page.request.patch(new URL('/api/canvas',app.url).href,{
    headers:{'X-HandoffDeck-Session':before.session},
    data:{version:0,entries:{value:concurrent,customers:concurrent}},
  });
  assert.equal(res.status(),200);
  await dialog.locator('.cv-save').click();
  await dialog.locator('[role=alert]').filter({hasText:concurrent.text}).waitFor();
  assert.match(await claim.inputValue(),/只有我/);
  await dialog.locator('.cv-save').click();
  await dialog.waitFor({state:'hidden'});
  await page.reload();
  await cell.filter({hasText:'已验证'}).waitFor();
  assert.equal(await cell.locator('em').count(),0);
  assert.equal((await read()).canvas.entries.customers.text,concurrent.text);
  await cell.click();
  await dialog.locator('.cv-task').click();
  assert.match(await el('#insightEvidence').inputValue(),/一次小样试用/);
  assert.equal(await el('#newOwner').inputValue(),'unassigned');
  assert.equal(await el('#newModule').inputValue(),'product');
  await page.keyboard.press('Escape');
  assert.deepEqual((await read()).items,before.items);
  await cell.click();
  await dialog.locator('.cv-auto').click();
  await dialog.locator('.cv-save').click();
  await dialog.waitFor({state:'hidden'});
  assert.deepEqual((await read()).canvas.entries,{customers:concurrent});
  await el('[data-cv-tool=market]').click();
  await el('.cv-empty').waitFor();
  await el('[data-cv-tool=swot]').click();
  await el('[data-cv-key=threats]').click();
  await claim.fill('试验风险');
  await dialog.locator('.cv-task').click();
  await el('#newItem[open]').waitFor();
  await page.keyboard.press('Escape');
  await el('#newItem').waitFor({state:'hidden'});
  assert.equal(await claim.inputValue(),'试验风险');
  await dialog.locator('.cv-save').click();
  await dialog.waitFor({state:'hidden'});
  await page.reload();
  await el('[data-cv-key=threats]').filter({hasText:'试验风险'}).waitFor();
  await el('#channelNav [data-view=home]').click();
  assert.equal(new URL(page.url()).searchParams.has('tool'),false);
});

test('Project evidence review is explicit and dismissing a reminder never approves a task', async t=>{
  const {page,project,read}=await workspace(t,'zh-CN');
  const app=project('OnDemand');
  const el=s=>page.locator(s);
  let calls=0;
  page.on('request',req=>{if (req.url().endsWith('/api/canvas/review')) calls++;});
  await page.goto(app.url+'?view=canvas&lang=zh');
  await el('[data-cv-analyze]').waitFor();
  assert.equal(calls,0);
  const before=await read();
  assert.equal(before.canvasReview,null);
  await el('[data-cv-analyze]').click();
  await el('.cv-feedback').filter({hasText:'已复核'}).waitFor();
  const after=await read();
  assert.equal(after.canvasReview.engine,'local');
  assert.equal(after.canvasReview.total,13);
  assert.equal(calls,1);
  await page.reload();
  await el('[data-cv-analyze]').waitFor();
  assert.equal(calls,1);
  await el('[data-cv-analyze]').click();
  await el('.cv-feedback').filter({hasText:'沿用'}).waitFor();
  assert.equal((await read()).canvasReview.revision,after.canvasReview.revision);
  await el('[data-cv-key=revenue]').click();
  assert.match(await el('.cv-basis').innerText(),/缺少/);
  await el('.cv-x').click();
  await el('[data-cv-key=activities]').click();
  await el('.cv-dialog [name=claim]').fill('要确认的操作');
  await el('.cv-task').click();
  await el('#newName').fill('请拍板是否保留导入功能');
  await el('#newOwner').selectOption('human');
  await el('#newForm button[type=submit]').click();
  await el('#detail[open] [data-action=close-detail]').click();
  await page.reload();
  await el('.cv-stamp b').waitFor();
  assert.equal(calls,2);
  await el('[data-cv-analyze]').click();
  await el('[data-cv-dismiss]').waitFor();
  const latest=await read();
  assert.match(latest.canvasReview.confirm,/请拍板/);
  await el('[data-cv-dismiss]').click();
  await el('.cv-ask').waitFor({state:'hidden'});
  assert.equal((await read()).canvasReview.confirm,'');
  assert.deepEqual((await read()).items,latest.items);
  assert.equal(calls,4);
});

test('Creation log requires a statement, retains corrections and exports no raw note body', async t=>{
  const {page,project,read}=await workspace(t,'zh-CN');
  const root=project('creation').url;
  await page.goto(root+'?view=creation');
  const el=s=>page.locator(s).first();
  await el('[data-arc=organize]').waitFor();
  const {session}=await read();
  const reply=await page.request.post(root+'api/notes',{headers:{'X-HandoffDeck-Session':session},data:{body:'unshared note'}});
  assert.equal(reply.status(),201);
  await page.reload();
  await el('.arc-manual > summary').click();
  await el('[data-attach]').click();
  const form=page.locator('.arc-edit form');
  assert.equal(await form.locator('select').inputValue(),(await read()).notes[0].id);
  for (const key of ['title','human','ai','review','artifact'])await form.locator('[name='+key+']').fill('test <script> '+key);
  await form.locator('[type=submit]').click();
  assert.equal(await form.evaluate(f=>f.checkValidity()),false);
  await form.locator('[type=checkbox]').check();
  await form.locator('[type=submit]').click();
  await el('[data-filter=confirmed]').filter({hasText:'1'}).click();
  await el('[data-correct]').click();
  await form.locator('[name=review]').fill('revised');
  await form.locator('[type=checkbox]').check();
  await form.locator('[type=submit]').click();
  await page.getByText('revised',{exact:true}).waitFor();
  await page.reload();
  for(const i of [0,1]){
    await el('[data-arc=export]').click();
    const event=page.waitForEvent('download');
    await page.locator('.arc-edit .arc-toolbar button').nth(i).click();
    const dl=await event;
    const body=(await import('node:fs')).readFileSync(await dl.path(),'utf8');
    assert.ok(body.includes('revised')&&!body.includes('unshared note'));
    if(i){
      const json=JSON.parse(body);
      assert.equal(json.statements.length,2);
      assert.equal(json.statements[1].seq,json.statements[0].corrects);
      assert.equal(json.statements[0].ref.version,0);
    }else assert.ok(body.includes('&lt;script&gt;')&&!body.includes('<script>'));
  }
});

test('Business tools save across reloads without changing the ledger or dispatching work', async t=>{
  const {page,project,read}=await workspace(t,'zh-CN');
  const url=project('tools').url+'?view=canvas';
  await page.goto(url);
  const initial=await read();
  const el=s=>page.locator(s).first();
  for (const group of [1,2,3,4,0]) {
    await el('[data-tool-group="'+group+'"]').click();
    await el(group ? '.tool-detail > div' : '.cv-tools').waitFor();
  }
  for(const [tool,add] of Object.entries({
    marketing:'.gr-add',calendar:'.gr-add',experiments:'[data-st-add]',unit:'',
    personas:'[data-st-add]',positioning:'[data-st-add]',cashflow:'',readiness:'[data-vb=edit0]',
    flywheel:'.gr-add',retrospective:'[data-st-add]',
  })){
    await page.goto(url+'&tool='+tool);
    await el('[data-business-tool="'+tool+'"][aria-pressed=true]').waitFor();
    if(add)await el('.tool-detail '+add).click();
    const form=el('dialog[open] form,.tool-detail form');
    await form.waitFor();
    for(const f of await form.locator('input:not([type=hidden]),textarea').all()) {
      const type=await f.getAttribute('type');
      const v=type==='number'?'5':type==='date'?'2026-12-01':type==='month'?'2026-12':'test '+tool;
      await f.fill(v);
    }
    const event=page.waitForResponse(r=>r.url().endsWith('/api/tools')&&!!r.request().postDataJSON().item);
    await form.locator('[type=submit]').click();
    const saved=await event;
    // Chrome can discard the previous document's response body on reload.
    const body=await saved.text();
    assert.equal(saved.status(),200,tool+' '+body);
    const expected=JSON.parse(body);
    const next=page.waitForResponse(r=>r.url().endsWith('/api/tools') &&
      r.request().postDataJSON()?.tool===tool && !r.request().postDataJSON()?.item);
    await page.reload();
    assert.deepEqual(await (await next).json(),expected,tool);
  }
  const latest=await read();
  assert.deepEqual(latest.journey,initial.journey);
  assert.deepEqual(latest.items,initial.items);
});

test('Creation bulk review keeps explicit consent, scoped exports and unread reminders separate', async t=>{
  const {page,project}=await workspace(t,'zh-CN');
  const url=project('batch').url+'?view=creation&new=1';
  const drafts=Array.from({length:14},(_,i)=>({
    id:'entry-'+i,kind:i===12?'创意':'需求',title:'记录 '+i,status:'pending',
    date:'2026-12-18',unseen:i!==13,evidence:[{type:'note',text:'private '+i,at:'2026-12-18'}],
  }));
  const statements=[{seq:1,saved:'2026-12-18',title:'已确认',links:[]}];
  const seen=[],batches=[];
  await page.route('**/api/creation/archive',route=>route.fulfill({
    json:{project:'批量核对',instance:'fixture',recent:[],counts:{},statements,review:{drafts}},
  }));
  await page.route('**/api/creation/seen',route=>{
    const {ids}=route.request().postDataJSON();
    seen.push(...ids);
    for(const d of drafts)if(ids.includes(d.id))d.unseen=false;
    return route.fulfill({json:{ok:true}});
  });
  await page.route('**/api/creation/batch',route=>{
    const body=route.request().postDataJSON();
    batches.push(body);
    if(batches.length===1)return route.fulfill({status:409,json:{error:'conflict'}});
    for(const d of drafts)if(body.ids.includes(d.id))d.status='confirmed';
    return route.fulfill({json:{saved:body.ids.length}});
  });
  await page.route('**/archive-pdf.js',route=>route.fulfill({
    contentType:'text/javascript',body:'export async function archivePDF(options){window.pdfOptions=options}',
  }));
  const el=selector=>page.locator(selector);
  const pdf=async()=>{
    await page.evaluate(()=>delete window.pdfOptions);
    await el('[data-arc=pdf]').click();
    return (await page.waitForFunction(()=>window.pdfOptions)).jsonValue();
  };
  await page.goto(url);
  await el('[data-filter=new][aria-pressed=true]').waitFor();
  assert.equal(await el('.arc-unseen').count(),13);
  assert.ok(await el('[data-arc=batch]').isDisabled());
  await el('[data-all]').check();
  await el('[data-arc=clear]').click();
  assert.equal(await el('[data-select]:checked').count(),0);
  await el('.arc-kind select').selectOption('需求');
  assert.equal((await pdf()).rows.length,12);
  await el('[data-select=entry-2]').check();
  const exported=await pdf();
  assert.equal(exported.confirmed,false);
  assert.deepEqual(exported.rows,[drafts[2]]);
  assert.deepEqual(seen,[]);
  await el('[data-entry=entry-2]>summary').click();
  await el('[data-entry=entry-2] .arc-unseen').waitFor({state:'detached'});
  assert.deepEqual(seen,['entry-2']);
  assert.deepEqual(batches,[]);
  await el('[data-all]').check();
  await el('[data-arc=batch]').click();
  const form=el('.arc-batch');
  const submit=form.locator('[type=submit]');
  assert.ok(await submit.isDisabled());
  assert.deepEqual(batches,[]);
  await form.locator('input').check();
  await submit.click();
  await form.locator('[role=alert]').waitFor();
  assert.equal(await el('[data-select]:checked').count(),12);
  await submit.click();
  await el('[data-filter=pending] b').filter({hasText:/^2$/}).waitFor();
  const expected={ids:drafts.slice(0,12).map(d=>d.id),confirmed:true};
  assert.deepEqual(batches,[expected,expected]);
  await el('[data-filter=confirmed]').click();
  const confirmed=await pdf();
  assert.equal(confirmed.confirmed,true);
  assert.deepEqual(confirmed.rows,statements);
  assert.ok(!JSON.stringify(confirmed).includes('private'));
});

test('Creation batch files only the selected drafts and downloads the confirmed PDF',async t=>{
  const {page,project,read}=await workspace(t,'zh-CN');
  const url=project('approval').url;
  await page.goto(url+'?view=creation');
  const {session}=await read();
  const headers={'X-HandoffDeck-Session':session};
  for(const body of ['记录每个版本的反馈。','用彩色便签标记灵感。','首页增加项目简介。']){
    const response=await page.request.post(url+'api/notes',{headers,data:{body}});
    assert.equal(response.status(),201);
  }
  const el=s=>page.locator(s);
  await el('[data-arc=organize]').click();
  await el('[data-all]').check();
  const skipped=el('[data-select]').first();
  await skipped.uncheck();
  const omitted=await skipped.getAttribute('data-select');
  await el('[data-arc=batch]').click();
  await el('.arc-batch input').check();
  await el('.arc-batch [type=submit]').click();
  await el('[data-filter=confirmed]').filter({hasText:'2'}).click();
  const archive=await (await page.request.post(url+'api/creation/archive',{headers,data:{}})).json();
  assert.deepEqual(archive.review.drafts.filter(d=>d.status==='pending').map(d=>d.id),[omitted]);
  assert.equal(archive.statements.length,2);
  assert.ok(archive.statements.every(s=>s.links.length===1&&!('text' in s.links[0])));
  const event=page.waitForEvent('download');
  await el('[data-arc=pdf]').click();
  const pdf=(await import('node:fs')).readFileSync(await (await event).path());
  assert.equal(pdf.subarray(0,5).toString(),'%PDF-');
});

test('Creation candidates stay private until explicit review, even after rescan', async t=>{
  const {page,project,read}=await workspace(t,'zh-CN');
  const root=project('creation').url;
  await page.goto(root+'?view=creation');
  const {session}=await read();
  const reply=await page.request.post(root+'api/notes',{headers:{'X-HandoffDeck-Session':session},data:{body:'private example'}});
  assert.equal(reply.status(),201);
  const click=selector=>page.locator(selector).first().click();
  await click('[data-arc=organize]');
  await click('[data-arc=exclude]');
  await page.locator('[data-filter=excluded]').filter({hasText:'1'}).click();
  await click('[data-arc=restore]');
  await page.locator('[data-filter=pending]').filter({hasText:'1'}).click();
  await click('.arc-evidence>summary');
  assert.equal(await page.locator('.arc-draft blockquote').innerText(),'private example');
  await click('[data-arc=verify]');
  const form=page.locator('.arc-edit form');
  assert.ok((await form.locator('[name=human]').inputValue()).includes('private example'));
  for(const key of ['title','human'])await form.locator('[name='+key+']').fill('safe text');
  await form.locator('[type=checkbox]').check();
  await form.locator('[type=submit]').click();
  await page.locator('[data-filter=confirmed]').filter({hasText:'1'}).waitFor();
  const loaded=page.waitForResponse(r=>r.url().endsWith('/api/creation/archive'));
  await click('[data-arc=organize]');
  assert.deepEqual((await (await loaded).json()).review.drafts.map(d=>d.status),['confirmed']);
  await click('[data-arc=export]');
  const event=page.waitForEvent('download');
  await page.locator('.arc-edit .arc-toolbar button').last().click();
  const text=(await import('node:fs')).readFileSync(await (await event).path(),'utf8');
  assert.ok(!text.includes('private example'));
  assert.equal(JSON.parse(text).statements[0].links[0].type,'note');
});

test('Today opens only the exact owner task, rechecks on return and never clears a failed scan', async t => {
  const {page, project, hub, read, run} = await workspace(t, 'zh-CN');
  project('one');
  const target = project('two');
  const home = hub().url;
  await page.goto(home);
  const p = (await read('/api/projects')).projects.find(r => r.instance === target.instance);
  const command = (...args) => run(board, '--project', p.path, '--expect-instance', p.instance, ...args);
  const day = new Date().toLocaleDateString('sv-SE');
  const task = command('add', '本周方案', '--owner', 'joint', '--human-step', '选择 A 或 B <试用>',
    '--starts', day, '--ends', day);
  command('add', '整理记录', '--owner', 'ai', '--priority', 'P0', '--starts', day, '--ends', day);
  let plans = 0;
  page.on('request', req => { if (new URL(req.url()).pathname === '/api/today') plans++; });
  await page.setViewportSize({width:360, height:740});
  await page.reload();
  const owner = page.locator('#ownerToday');
  await owner.getByText('选择 A 或 B <试用>', {exact:true}).waitFor();
  assert.match(await owner.innerText(), /晚 1 天/);
  assert.equal(await page.locator('#todayFocus').isVisible(), false);
  assert.equal(await page.locator('.matrix-row').count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 360);
  const button = owner.locator('button.primary');
  const rect = await button.boundingBox();
  assert.ok(rect.y + rect.height <= 740);
  await button.press('Enter');
  await page.waitForURL(url => url.searchParams.get('instance') === p.instance && url.hash === '#' + task.id);
  await page.locator('dialog[open]').waitFor();
  command('update', task.id, '--version', String(task.version), '--status', 'done');
  await page.goto(home);
  await owner.getByText('可以放心关掉接力板了。').waitFor();
  assert.equal(plans, 0);
  await page.route('**/api/attention', r => r.abort(), {times:1});
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await owner.locator('[data-recheck]').waitFor();
  assert.doesNotMatch(await owner.innerText(), /放心/);
  await owner.locator('[data-recheck]').click();
  await owner.getByText('可以放心关掉接力板了。').waitFor();
  await page.click('#planMode');
  await page.locator('#todayFocus .focus-card').first().waitFor();
  await page.locator('#brandHome').click();
  await owner.getByText('可以放心关掉接力板了。').waitFor();
});

test('A researched decision needs an explicit vote, syncs the exact task once and rejects changed evidence', async t => {
  const { page, project, hub, read, run, execute } = await workspace(t, 'zh-CN');
  const target = project('first');
  project('second');
  const home = hub().url;
  await page.goto(home);
  const p = (await read('/api/projects')).projects.find(row => row.instance === target.instance);
  const command = (...args) => run(board, '--project', p.path, '--expect-instance', p.instance, ...args);
  const task = command('add', '请确认发行方式', '--owner', 'human', '--note', '等待核实');
  const dependency = command('add', '核实条件', '--owner', 'human');
  const manager = fileURLToPath(new URL('../scripts/hub.py', import.meta.url));
  const proposal = version => execute(JSON.stringify({
    question:'优先核实哪项？', options:[{label:'甲',reason:'少投入'}, {label:'乙',reason:'维护更简单'}],
    recommended:0, checked:new Date().toLocaleDateString('sv-SE'), effect:'advance',
    next:'等待核实。', delay:'暂不影响测试。', refs:[{id:dependency.id, version, name:'往来记录'}],
    evidence:[{source:'发布说明', fact:'<img onerror=alert(1)>', url:'https://example.org/'}],
  }), manager, 'prepare-decision', '--instance', p.instance, '--task', task.id, '--version', '0');
  proposal(0);
  await page.reload();
  const inbox = page.locator('#ownerToday');
  const submit = inbox.locator('[data-confirm-choice]');
  await submit.waitFor();
  const overview = page.url();
  assert.ok(await submit.isDisabled());
  assert.equal(await inbox.locator('input:checked').count(), 0);
  assert.equal(await inbox.locator('.ballot-proof img').count(), 0);
  await inbox.locator('.ballot-proof summary').click();
  assert.equal(await inbox.locator('.ballot-refs button').getAttribute('data-id'), dependency.id);
  const second = inbox.getByRole('radio').nth(1);
  await second.check();
  assert.equal(command('show', task.id).version, 0);
  command('update', dependency.id, '--version', '0', '--append-note', '补齐了证明');
  await submit.click();
  await inbox.getByRole('alert').filter({hasText:'重新核对'}).waitFor();
  assert.equal(command('show', task.id).version, 0);
  proposal(1);
  await inbox.locator('[data-recheck]').click();
  await inbox.locator('fieldset:enabled').waitFor();
  assert.ok(await submit.isDisabled());
  await second.focus();
  await second.press('Space');
  await submit.press('Enter');
  await inbox.locator('.ballot-receipt').waitFor();
  assert.equal(page.url(), overview);
  assert.match(await inbox.innerText(), /已同步.*乙.*进行中/s);
  const record = command('show', task.id);
  assert.equal(record.version, 1);
  assert.equal(record.status, 'active');
  assert.match(record.note, /^等待核实[\s\S]*本人选择「乙」/);
  assert.equal(command('show', dependency.id).status, 'todo');
  await page.reload();
  await inbox.locator('.ballot-receipt > button').click();
  await page.waitForURL(url => url.searchParams.get('instance') === p.instance && url.hash === '#' + task.id);
  await page.locator('dialog[open]').waitFor();
});

test('Local decision watch prepares project and plan choices without a visit or an approval', async t => {
  const { page, project, hub, run, execute, read } = await workspace(t, 'zh-CN');
  const origin = project('候选');
  const other = project('计划');
  run(hubScript, 'relay-enable', '--instance', other.instance);
  const p = run(hubScript, 'list').projects.find(r => r.instance === origin.instance);
  const command = (...args) => run(board, '--project', p.path, '--expect-instance', p.instance, ...args);
  const original = command('add', '首轮体验选精简版还是完整版？', '--owner', 'human',
    '--note', '建议精简版，主流程已可用。完整版还需等导入。');
  const { fingerprint } = run(hubScript, 'backlog-inbox', '--instance', other.instance).jobs[0];
  execute(JSON.stringify({
    decision: '先定范围', gaps: { launch: '缺验证', revenue: '尚无收入' },
    items: [{ key:'pilot', title:'入口选搜索还是分类？', owner:'human', phase:'product',
      depends_on:[], reason:'影响首次使用', criteria:'建议搜索，已有索引。分类仍需整理。',
      impact:5, urgency:5, effort:1, focus:'build', kind:'feature', outcome:'experience' }]
  }), hubScript, 'record-backlog', '--instance', other.instance, '--fingerprint', fingerprint);
  run(hubScript, 'decision-watch', 'enable');
  const home = hub().url;
  await page.setViewportSize({width:390, height:760});
  await page.goto(home);
  const owner = page.locator('#ownerToday');
  await owner.locator('.owner-rest summary').waitFor();
  assert.deepEqual(command('show', original.id), original);
  const more = owner.locator('.owner-rest');
  const reviewOther = async () => {
    if (await more.getAttribute('open') === null) await more.locator('summary').click();
    const target = more.locator('[data-review-choice]');
    const token = await target.getAttribute('data-review-choice');
    await target.click();
    await owner.locator(`[data-ballot="${token}"]`).waitFor();
  };
  await reviewOther();
  if (!(await owner.locator('#ballotQuestion').innerText()).includes('入口')) await reviewOther();
  await owner.getByText(/写入项目笔记/).waitFor();
  assert.equal(await owner.locator('input:checked').count(), 0);
  await owner.locator('label').last().click();
  await owner.locator('[data-confirm-choice]').click();
  const receipt = owner.locator('.ballot-receipt');
  await receipt.getByText(/已记入项目笔记/).waitFor();
  assert.match(await receipt.innerText(), /分类/);
  await receipt.locator('button').click();
  await page.waitForURL(u => u.searchParams.get('instance') === other.instance && u.hash.startsWith('#N-'));
  await page.locator('#noteReader[open]').waitFor();
  assert.match(await page.locator('#noteReader .reader-body').innerText(), /本人选择「分类」/);
  assert.equal((await read()).items.filter(t => t.title.includes('入口')).length, 0);
  assert.deepEqual(command('show', original.id), original);
});

test('Project collection keeps local chats and project stage independent of daily sync', async t => {
  const { page, project, hub, read, candidate } = await workspace(t, 'zh-CN');
  const one = project('alpha');
  const two = project('beta');
  const base = join(candidate('alpha','访谈记录'), '..', '..');
  const codex = join(base, 'codex');
  mkdirSync(codex, {recursive:true});
  const id = '11111111-1111-1111-1111-111111111111';
  execFileSync(process.env.PYTHON || 'python3', ['-B','-c', `
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("CREATE TABLE threads(id,cwd,source,archived,name,updated_at)")
    for i, folder in enumerate(('alpha','beta')):
        db.execute("INSERT INTO threads VALUES(?,?,'vscode',0,?,1707002000)",
                   (sys.argv[2].replace("1",str(i+1)), sys.argv[3]+"/"+folder+"/访谈记录", folder+"<notes>"))
`, join(codex,'state_5.sqlite'), id, base]);
  const errors = [], posts = [];
  page.on('pageerror', err => errors.push(err.message));
  page.on('request', req => { if (req.method() === 'POST') posts.push(new URL(req.url()).pathname); });
  await page.goto(hub().url + '?lang=zh&tab=collection');
  await page.locator('[data-shelf=daily]').click();
  const row = page.locator(`.shelf-row[data-project="${one.instance}"]`);
  assert.equal(await page.locator('[data-shelf-pick], [data-shelf-all]').count(), 0);
  const choose = row.locator('[data-sync-member]');
  await choose.click();
  await row.waitFor({state:'detached'});
  assert.deepEqual((await read('/api/projects')).daily_scope.instances, [two.instance]);
  await page.locator('[data-shelf=stored]').click();
  await row.locator('[data-edit-stage]').click();
  await page.selectOption('#stage', 'paused');
  await page.fill('#memo', '等真实付款反馈后决定是否继续。'.repeat(10));
  await page.click('#stageForm button[type=submit]');
  await row.locator('.phase-paused').waitFor();
  await page.reload();
  await row.locator('.phase-paused').waitFor();
  assert.equal(posts.includes('/api/project-threads'), false);
  await row.locator('[data-project-chats]').click();
  const chat = page.locator('.project-chats a');
  await chat.waitFor();
  assert.equal(await chat.count(), 1);
  assert.equal(await chat.getAttribute('href'), 'codex://threads/' + id);
  assert.equal(await chat.locator('span').innerText(), 'alpha<notes>');
  await page.click('#popup [data-close]');
  await page.selectOption('#shelfStage', 'planning');
  assert.equal(await row.count(), 0);
  await page.selectOption('#shelfStage', 'paused');
  await page.fill('#find', 'no-such-project');
  assert.equal(await row.count(), 0);
  await page.fill('#find', '反馈');
  await row.locator('[data-archive]').selectOption('pending');
  await row.waitFor({state:'detached'});
  await page.click('[data-shelf=archive]');
  const saved = page.locator(`.archived-row[data-project="${one.instance}"]`);
  await saved.locator('.phase-paused').waitFor();
  assert.equal(await saved.locator('[data-archive]').inputValue(), 'pending');
  await saved.locator('[data-restore]').click();
  await saved.waitFor({state:'detached'});
  await page.click('[data-shelf=stored]');
  await page.fill('#find', '反馈');
  await row.locator('summary').click();
  for (const width of [1380,980,390,320]) {
    await page.setViewportSize({width, height:720});
    await choose.scrollIntoViewIfNeeded();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.ok(await row.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    assert.ok(await row.locator('.shelf-name').isVisible());
    if (width < 400) assert.ok(await row.evaluate(el =>
      el.querySelector('.shelf-actions').clientWidth >= el.clientWidth - 2));
  }
  await choose.click();
  await row.waitFor({state:'detached'});
  const data = await read('/api/projects');
  assert.deepEqual(data.daily_scope.instances, [one.instance, two.instance].sort());
  assert.equal(data.projects.find(p => p.instance === one.instance).stage, 'paused');
  assert.ok(!posts.some(p => /pulse|dispatch|open|chat-send/.test(p)));
  assert.deepEqual(errors, []);
});

test('Project collection groups unconnected Codex projects without adding boards or syncing', async t => {
  const { page, hub, candidate, execute, read } = await workspace(t, 'zh-CN');
  const base = join(candidate('alpha', 'example'), '..', '..');
  const codex = join(base, 'codex');
  mkdirSync(codex, {recursive: true});
  const ids = ['1','2','3'].map(x => '11111111-1111-1111-1111-' + x.repeat(12));
  execFileSync(process.env.PYTHON || 'python3', ['-B','-c', `
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("CREATE TABLE threads(id,source,archived,updated_at)")
    for i, uid in enumerate(sys.argv[2:]):
        db.execute("INSERT INTO threads VALUES(?,'vscode',0,?)", (uid,1707002000+i))
`, join(codex,'state_5.sqlite'), ...ids]);
  const app = hub(), errors = [], posts = [];
  const tool = fileURLToPath(new URL('../scripts/hub.py', import.meta.url));
  const item = { name:'朗读 <试用>', aliases:['旧名称'], group:'app', stage:'local',
    summary:'听文章'.repeat(35), progress:'读到上一次停下的位置。'.repeat(12),
    threads:ids.slice(0,2).map(id => ({id,title:'阅读 <随记>'})) };
  const data = execute(JSON.stringify({revision:0, items:[
    item, {...item, name:'小店', aliases:[], group:'web', stage:'prototype', threads:[{id:ids[2],title:'页面'}]},
  ]}), tool, 'chat-shelf', '--expect-instance', app.instance, '--save');
  assert.equal(data.count, 2);
  page.on('pageerror', err => errors.push(err.message));
  page.on('request', req => { if (req.method() === 'POST') posts.push(new URL(req.url()).pathname); });
  await page.goto(app.url + '?lang=zh&tab=overview');
  await page.waitForSelector('[data-tab=collection]');
  const info = await read('/api/projects');
  assert.equal(info.projects.length, 0);
  assert.deepEqual(info.chat_shelf, data);
  assert.ok(!posts.includes('/api/chat-shelf'));
  await page.click('[data-tab=collection]');
  const rows = page.locator('.chat-entry');
  await rows.first().waitFor();
  assert.equal(await rows.count(), 2);
  assert.equal(await page.locator('a.chat-link').getAttribute('href'), 'codex://threads/' + ids[2]);
  await page.selectOption('#shelfGroup', 'app');
  await page.selectOption('#shelfStage', 'prototype');
  assert.equal(await rows.count(), 0);
  await page.selectOption('#shelfStage', 'local');
  await page.fill('#find', '旧名称');
  assert.equal(await rows.count(), 1);
  assert.equal(await rows.locator('h3').innerText(), item.name);
  await rows.locator('button').click();
  const links = page.locator('.project-chats a');
  assert.deepEqual(await links.evaluateAll(els => els.map(a => a.getAttribute('href'))),
    [ids[1],ids[0]].map(id => 'codex://threads/' + id));
  assert.equal(await links.first().locator('span').innerText(), '阅读 <随记>');
  await page.click('#popup [data-close]');
  for (const width of [1380, 960, 390, 320]) {
    await page.setViewportSize({width, height:720});
    await rows.locator('button').scrollIntoViewIfNeeded();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.ok(await rows.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  }
  await page.click('[data-shelf=daily]');
  assert.equal(await rows.count(), 0);
  await page.click('[data-shelf=stored]');
  assert.equal(await rows.count(), 2);
  assert.equal(posts.filter(path => path === '/api/chat-shelf').length, 1);
  assert.deepEqual((await read('/api/projects')).daily_scope, info.daily_scope);
  assert.deepEqual(errors, []);

  // Persist one review, then ensure that sorting, navigation and reloading remain passive.
  const cmd = [tool, 'shelf-review', '--expect-instance', app.instance];
  const inbox = execute(undefined, ...cmd);
  const ratings = {};
  for (const {key, group} of inbox.items) {
    const fast = group === 'app';
    ratings[key] = {market:Array(5).fill(fast ? 5 : 9), cash:fast ? 8 : 3, fit:8, access:7,
      route:'product', days:fast ? 3 : 30, reason:'看交付能力',trial:'看是否有人实付',refs:[]};
  }
  execute(JSON.stringify({token:inbox.token, ratings}), ...cmd, '--save');
  await page.reload();
  const ranked = page.locator('.launch-row');
  await ranked.first().waitFor();
  assert.equal(await ranked.first().locator('h3').innerText(),item.name);
  await page.selectOption('#shelfOrder', 'potential');
  assert.equal(await ranked.first().locator('h3').innerText(), '小店');
  await page.selectOption('#shelfOrder', 'priority');
  const topScore = await ranked.first().locator('.rank-meter.priority b').innerText();
  await ranked.first().locator('select[data-archive]').selectOption('pass');
  await page.locator('[data-shelf=archive] b').filter({hasText:/^1$/}).waitFor();
  assert.equal(await ranked.count(), 1);
  assert.equal(await ranked.locator('.rank-index').innerText(), '01');
  assert.equal(await ranked.locator('h3').innerText(), '小店');
  await page.selectOption('#shelfOrder', 'group');
  assert.equal(await rows.count(), 1);
  await page.reload();
  await ranked.first().waitFor();
  assert.equal(await ranked.count(), 1);
  await page.click('[data-shelf=archive]');
  await page.fill('#find', '旧名称');
  assert.equal(await ranked.locator('h3').innerText(), item.name);
  assert.equal(await ranked.locator('.rank-meter.priority b').innerText(), topScore);
  await ranked.locator('button.chat-link').click();
  assert.equal(await links.count(), 2);
  await page.keyboard.press('Escape');
  await ranked.locator('select[data-archive]').selectOption('pending');
  await page.waitForSelector('[data-archive] option[value=pending][selected]', {state:'attached'});
  await page.click('[data-shelf=stored]');
  await page.selectOption('#shelfOrder', 'potential');
  assert.equal(await ranked.first().locator('h3').innerText(),'小店');
  await ranked.first().locator('[data-check-rank]').click();
  await page.getByText('看是否有人实付').waitFor();
  await page.keyboard.press('Escape');
  await page.selectOption('#shelfGroup','web');
  assert.equal(await ranked.count(),1);
  assert.equal(posts.includes('/api/shelf-review'),false);
  const [response] = await Promise.all([
    page.waitForResponse(r=>r.url().endsWith('/api/shelf-review')),
    page.click('[data-review-shelf]'),
  ]);
  assert.equal(response.status(),200);
  assert.equal(Object.keys((await response.json()).rows).length,2);
  await page.reload();
  await ranked.first().waitFor();
  assert.equal(await ranked.count(), 1);
  await page.click('[data-shelf=archive]');
  assert.equal(await ranked.locator('[data-archive]').inputValue(), 'pending');
  await ranked.locator('[data-restore]').click();
  await page.locator('.archived-row').waitFor({state:'detached'});
  await page.click('[data-shelf=stored]');
  assert.equal(await ranked.count(), 2);
  assert.equal(await ranked.first().locator('h3').innerText(), item.name);
  assert.equal(await ranked.first().locator('.rank-meter.priority b').innerText(), topScore);
  await page.selectOption('#shelfGroup','app');
  assert.equal(await ranked.count(), 1);
  const all = page.locator('[data-shelf-all]');
  const picks = page.locator('[data-shelf-pick]');
  await all.check();
  await page.selectOption('#shelfGroup','');
  assert.ok(await all.evaluate(el => el.indeterminate));
  assert.equal(await picks.first().isChecked(), true);
  await page.selectOption('#shelfOrder','potential');
  assert.equal(await picks.last().isChecked(), true);
  await all.check();
  assert.equal(await page.locator('[data-shelf-pick]:checked').count(), 2);
  await page.selectOption('#shelfGroup','web');
  await page.selectOption('#shelfGroup','');
  assert.equal(await page.locator('[data-shelf-pick]:checked').count(), 1);
  await page.locator('[data-shelf-clear]').click();
  assert.equal(await page.locator('[data-shelf-pick]:checked').count(), 0);
  await page.selectOption('#shelfOrder','group');
  await rows.first().locator('[data-shelf-pick]').check();
  await rows.last().locator('[data-shelf-pick]').check();
  const initialWrites = posts.filter(path=>path==='/api/shelf-archive').length;
  const batch = async status => {
    const [result] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/api/shelf-archive')),
      page.click(`[data-shelf-batch="${status}"]`),
    ]);
    assert.equal(result.status(), 200);
    assert.equal(result.request().postDataJSON().keys.length, 2);
    await page.locator('.shelf-batch').waitFor({state:'hidden'});
  };
  await batch('pending');
  assert.equal(await rows.count(), 0);
  await page.reload();
  await page.click('[data-shelf=archive]');
  await all.check();
  await batch('pass');
  assert.deepEqual(await page.locator('[data-archive]').evaluateAll(els => els.map(e => e.value)), ['pass','pass']);
  await all.check();
  await batch('restore');
  await page.click('[data-shelf=stored]');
  assert.equal(await ranked.count(), 2);
  assert.equal(await all.isChecked(), false);
  assert.equal(posts.filter(path=>path==='/api/shelf-archive').length, initialWrites + 3);
  assert.equal(posts.filter(path=>path==='/api/shelf-review').length,1);
  assert.deepEqual((await read('/api/projects')).daily_scope,info.daily_scope);
  assert.deepEqual(errors, []);
});
