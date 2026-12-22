import { html, icon, send } from './common.js';
import { tr } from './i18n.js';

export function connectByName({ modal, run, session, localAI, manual, complete, describe }) {
  const $ = (key) => document.querySelector(key);
  const find = tr('查找项目', 'Find projects');
  const title = localAI ? tr('AI 帮我接入', 'Connect with AI') : tr('按名称接入项目', 'Connect by name');
  modal(
    `<form id="lookup">
    <label class="field">${tr('想接入哪些项目？', 'Which projects would you like to connect?')}
      <textarea id="query" rows="2" maxlength="600" required placeholder="${tr('例如，帮我接入山野手记、画室、旅行地图', 'For example, connect Field Notes, Studio and Atlas')}"></textarea>
    </label>
    <p class="detailaside">${
      localAI
        ? tr(
            '本机 Qwen 从这句话中识别项目名，只在本机查找，确认后接入。',
            'Local Qwen reads only this request. Review local matches before connecting.',
          )
        : tr(
            '用逗号隔开多个名称。只在本机查找，确认后接入。',
            'Separate names with commas. Review local matches before connecting.',
          )
    }</p>
    <div class="lookup-tools">
      <button id="more" type="button">${tr('发现更多项目', 'Find more projects')}</button>
      <button type="submit" class="primary">${icon('search-icon')}<span>${find}</span></button>
    </div>
    <p class="formerror" role="alert"></p>
    </form>
    <div id="matchReport" role="status"></div>
    <form id="connectBatch" hidden>
      <div id="suggestions"></div>
      <p class="formerror" role="alert"></p>
      <div class="batch-footer"><p class="detailaside" id="whatChanges"></p>
      <div class="actions"><button type="button" data-close>${tr('关闭', 'Close')}</button>
        <button type="submit" id="apply" class="primary"></button>
      </div></div>
    </form>
    <button id="manual" type="button">${tr('按文件夹接入', 'Choose a folder')}</button>
    <details class="codex-help">
      <summary>${tr('没找到？让 Codex 帮我接入', 'Missing a project? Ask Codex')}</summary>
      <p>${tr(
        '把这段话发到接力板项目经理对话，或在对应项目中直接说「把这个项目接入接力板」。',
        'Paste this in the manager chat, or ask Codex to connect the current project.',
      )}</p>
      <textarea id="request" readonly rows="3" aria-label="${tr('接入指令', 'Connection prompt')}"></textarea>
      <button type="button" id="copyRequest">${tr('复制接入指令', 'Copy request')}</button>
    </details>`,
    title,
  );
  const form = $('#lookup'),
    query = $('#query'),
    batch = $('#connectBatch');
  let candidates = [];
  $('#manual').onclick = manual;
  function reset() {
    batch.hidden = true;
    $('#matchReport').textContent = '';
    $('#request').value =
      tr(
        '请把以下项目接入我的接力板总览。请帮我定位真实工作目录，复用已有库，缺少库时在原项目内新建，核对是否接入成功。同名不确定时先让我选择。项目名为 ',
        'Please find and connect these projects to HandoffDeck. Reuse their boards or create missing boards in the project folders. If ambiguous, ask which folder to use. Verify the result. Project names are ',
      ) + JSON.stringify(query.value.trim() || tr('当前项目', 'current project'));
    $('#copyRequest').textContent = tr('复制接入指令', 'Copy request');
  }
  query.oninput = reset;
  reset();
  $('#copyRequest').onclick = async () => {
    try {
      await navigator.clipboard.writeText($('#request').value);
      $('#copyRequest').textContent = tr('已复制', 'Copied');
    } catch {
      $('#request').select();
    }
  };
  const selected = () =>
    [...batch.querySelectorAll('input:checked:not(:disabled)')].map((el) => candidates[Number(el.value)]);
  function count() {
    const items = selected(),
      total = items.length;
    $('#apply').disabled = !total;
    $('#apply').textContent = total
      ? tr(`接入所选 ${total} 个项目`, `Connect selected (${total})`)
      : tr('请选择项目', 'Select projects');
    const create = items.filter((item) => !item.has_board).length;
    $('#whatChanges').textContent = create
      ? tr(
          `将在 ${create} 个项目目录中创建空白接力板，原文件不变。其他格式的待办可交给 Codex 单独导入。`,
          `Creates ${create} empty board(s) without changing source files. Ask Codex to import other task formats separately.`,
        )
      : '';
  }
  function present(data) {
    candidates = data.candidates;
    const groups = new Map();
    candidates.forEach((item, i) => {
      if (!groups.has(item.matched)) groups.set(item.matched, []);
      groups.get(item.matched).push(i);
    });
    const report = data.suggested
      ? [
          groups.size
            ? tr(
                '按最近修改排序，勾选要接入的项目。',
                'Most recently modified first. Select projects to connect.',
              )
            : tr('常用目录下未发现其他项目。', 'No other projects found in common folders.'),
        ]
      : [
          data.engine === 'qwen'
            ? tr('本机 AI 识别', 'Local AI recognized') + ' · ' + data.recognized.join('、')
            : tr('已按名称在本机查找', 'Searched by name locally'),
        ];
    if (data.unmatched.length) report.push(tr('未找到', 'No match') + ' · ' + data.unmatched.join('、'));
    if (data.truncated)
      report.push(
        data.suggested
          ? tr('最多列出 20 组，也可输入名称查找。', 'Showing up to 20 groups. You can also search by name.')
          : tr('结果较多，已优先列出最匹配的位置。', 'Showing the closest matches only.'),
      );
    $('#matchReport').textContent = report.join('\n');
    batch.hidden = !groups.size;
    $('#suggestions').innerHTML = [...groups]
      .map(([name, ids]) => {
        const first = candidates[ids[0]],
          connected = first.connected;
        const item = (idx) => {
          const c = candidates[idx];
          const state = c.connected
            ? tr('已接入', 'Connected')
            : c.has_board
              ? tr('沿用已有库', 'Reuse board')
              : tr('新建接力板', 'New board');
          return `<label class="suggestion">
          ${c.connected ? '' : `<input type="checkbox" name="candidate-${ids[0]}" value="${idx}" ${ids.length === 1 && !data.suggested ? 'checked' : ''}>`}
          <span><b>${html(c.name)}</b><small>${html(c.path)}</small></span>
          <em>${state}</em></label>`;
        };
        if (ids.length === 1 || connected) return `<div class="choice">${item(ids[0])}</div>`;
        return `<div class="choice"><strong>${html(name)} · ${tr('请选择一个位置', 'Choose one location')}</strong>
        ${item(ids[0])}<details><summary>${tr('查看其他位置', 'Other locations')} (${ids.length - 1})</summary>
        ${ids.slice(1).map(item).join('')}</details></div>`;
      })
      .join('');
    $('#apply').hidden = candidates.every((c) => c.connected) || !batch.querySelector('input');
    batch.querySelector('.formerror').textContent = '';
    count();
  }
  batch.onchange = (event) => {
    const el = event.target;
    if (el.checked)
      for (const other of batch.querySelectorAll('input'))
        if (other !== el && other.name === el.name) other.checked = false;
    count();
  };
  $('#more').onclick = () => {
    run(form, async () => {
      reset();
      const result = await send('/api/suggestions', session);
      present({ ...result, suggested: true });
    });
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    run(form, async () => {
      reset();
      const label = form.querySelector('.primary span');
      label.textContent = tr('正在查找…', 'Searching…');
      try {
        const result = await send('/api/assist', session, { query: query.value });
        present(result);
      } finally {
        label.textContent = find;
      }
    });
  };
  batch.onsubmit = (event) => {
    event.preventDefault();
    const items = selected();
    if (!items.length) return;
    run(batch, async () => {
      const failures = [],
        success = [];
      form.inert = true;
      try {
        for (const item of items) {
          try {
            const p = await send('/api/projects', session, {
              path: item.path,
              name: item.name,
              create: !item.has_board,
              lang: tr('zh','en'),
            });
            item.connected = true;
            const input = batch.querySelector('input[value="' + candidates.indexOf(item) + '"]');
            for (const option of batch.querySelectorAll('input')) {
              if (option.name === input.name) {
                option.checked = false;
                option.disabled = true;
              }
            }
            input.closest('label').querySelector('em').textContent = tr('已接入', 'Connected');
            success.push(p);
          } catch (err) {
            failures.push(item.name + ' · ' + describe(err));
          }
        }
        count();
        await complete(success, failures.length);
        if (failures.length) batch.querySelector('.formerror').textContent = failures.join('\n');
      } finally {
        form.inert = false;
      }
    });
  };
  query.focus();
}
