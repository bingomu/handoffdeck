import {
  launchPlan,
  finance,
  excerpt,
  businessFields,
  stepFields,
  readBusiness,
  switchSection,
  updateEstimate,
} from './business.js';
import { tr, isEnglish } from './i18n.js';
import { html, icon, options } from './common.js';
import { belongs, owners } from './channels.js';
import { createReader } from './note-reader.js';
import { strategyMap } from './mind.js';
import { projectUsage } from './history.js';
import { whiteboard } from './whiteboard.js';

const $ = (selector) => document.querySelector(selector);
const kinds = {
  thought: tr('思考', 'Reflection'),
  idea: tr('功能想法', 'Feature idea'),
  improvement: tr('改进点', 'Improvement'),
};
const notebookTabs = {
  all: tr('全部笔记', 'All notes'),
  free: tr('未转待办', 'Unlinked'),
  linked: tr('已转待办', 'Linked'),
  archive: tr('已归档', 'Archived'),
};
const north = tr('北极星指标', 'North Star metric');
const goals = tr('目标与关键结果', 'Objectives & key results');
const labels = {
  summary: tr('项目简介', 'Overview'),
  mission: tr('使命', 'Mission'),
  vision: tr('愿景', 'Vision'),
};
const empty = tr('尚未填写', 'Not set');
const pinLabel = (pinned) => (pinned ? tr('取消置顶', 'Unpin') : tr('置顶', 'Pin'));
const closeButton = `<button type="button" class="iconbtn" data-close aria-label="${tr('关闭', 'Close')}">${icon('close')}</button>`;
const dates = new Intl.DateTimeFormat(isEnglish ? 'en' : 'zh-CN', {
  dateStyle: 'medium',
  timeStyle: 'short',
});
const ordered = (notes) =>
  [...notes.values()].sort(
    (a, b) => Number(b.pinned) - Number(a.pinned) || b.updated_at.localeCompare(a.updated_at),
  );
const noteURL = (note) => '/api/notes/' + encodeURIComponent(note.id);

function measure({ current, target, unit }, featured = false) {
  if (!featured && !current && !target) return unit ? html(unit) : '';
  const ratio = current && +current >= 0 && +target > 0 ? Math.min(1, +current / +target) : null;
  if (featured) {
    const star = `<svg class="orbit" viewBox="0 0 100 100" aria-hidden="true">
      ${ratio === null ? `<ellipse cx="50" cy="50" rx="49" ry="23" transform="rotate(-35 50 50)"/>
        <circle cx="50" cy="50" r="38" stroke-dasharray="2 6"/><circle cx="79" cy="25" r="5" fill="#e49223"/>`
        : `<circle cx="50" cy="50" r="41" stroke-width="8"/>
        <circle cx="50" cy="50" r="41" stroke-width="8" stroke="currentColor" transform="rotate(-90 50 50)" pathLength="100" stroke-dasharray="${ratio * 100} 100"/>`}
      <path d="M50 18Q54 46 78 50Q54 54 50 82Q46 54 22 50Q46 46 50 18" fill="currentColor" stroke="none"/>
      <path d="M50 18Q54 46 78 50H50V82Q46 54 22 50H50Z" fill="#f5a82f" stroke="none"/>
    </svg>`;
    const value = (label, v, field) => `<div><small>${label}</small>${v
      ? `<strong>${html(v)}<em>${html(unit)}</em></strong>`
      : `<button class="plain" data-profile="${field}" aria-label="${tr('录入北极星指标', 'Add North Star value')} · ${label}">${tr('待录入', 'Add value')}</button>`}</div>`;
    const stacked = Math.max(current.length, target.length) + unit.length > 7;
    return `<div class="measurement${stacked ? ' long-measure' : ''}">${value(tr('目标', 'Target'), target, 'metricTarget')}
      ${value(tr('当前', 'Current'), current, 'metricCurrent')}${star}</div>`;
  }
  const values = !current
    ? `${tr('目标', 'Target')} <strong>${html(target)}</strong> ${html(unit)}`
    : `<strong>${html(current)}</strong> / ${html(target || '—')} ${html(unit)}`;
  const accessible = tr('当前值 / 目标值', 'Current / Target');
  return `<div class="measurement" title="${accessible}">
    <span><span class="sr">${accessible} </span>${values}</span>
    ${ratio !== null ? `<progress aria-label="${accessible}" value="${ratio}" max="1"></progress>` : ''}
  </div>`;
}

function objectives(okrs) {
  return okrs
    .map(
      ({ objective, results }, index) => `
    <article class="objective">
      <h3><span>O${index + 1}</span><b>${excerpt(objective, 45)}</b></h3>
      ${
        results
          .map(
            (r, i) => `<div class="key-result">
        <small>KR${i + 1}</small><span>${excerpt(r.title, 42)}</span>${measure(r)}
      </div>`,
          )
          .join('') || `<p class="quiet">${tr('还没有关键结果', 'No key results yet')}</p>`
      }
    </article>`,
    )
    .join('');
}

function home(profile, notes, tasks, localAI, writing, history, demo) {
  const { summary, mission, vision, metric, okrs } = profile;
  const done = tasks.filter((t) => t.status === 'done').length;
  const mine = tasks.filter((t) => belongs(t, 'mine'));
  const active = tasks.filter((t) => t.status === 'active' && !belongs(t, 'mine'));
  const next = [...mine, ...active, ...tasks.filter((t) => t.status === 'todo' && !belongs(t, 'mine'))].slice(
    0,
    3,
  );
  const recent = ordered(notes)
    .filter((n) => !n.archived)
    .slice(0, 3);
  const plan = profile.business;
  return `<div class="home-stack"><section class="paper brief">
      <div class="section-title"><h2>${icon('channel-home')}${labels.summary}${profile.draft ? `<span class="pending-plan">${tr('初稿 · 待确认', 'Draft for review')}</span>` : ''}</h2>
        ${demo ? '' : `<button type="button" class="plain" data-open-library>${tr('版本与交付物', 'Versions & files')} →</button>`}
        <div class="profile-actions">
        <button class="plain" data-draft ${writing ? 'disabled' : ''}>${writing ? tr('正在起草…', 'Drafting…') : localAI ? tr('AI 起草', 'Draft with AI') : tr('模板起草', 'Use template')}</button>
        <button class="plain" id="editProfile" data-profile="summary">${icon('pencil')}${tr('编辑资料', 'Edit profile')}</button></div>
      </div>
      ${plan.aliases ? `<p class="project-alias">${tr('别名或原名', 'Also known as')}　${excerpt(plan.aliases, 40)}</p>` : ''}
      <p class="summary${summary ? '' : ' quiet'}">${excerpt(summary || tr('写下这个项目为谁解决什么问题。', 'Describe who this project serves and what it solves.'))}</p>
      <dl>${[
        ['mission', mission],
        ['vision', vision],
      ]
        .map(
          ([key, value]) => `<div>
        <dt>${labels[key]}</dt><dd>${excerpt(value || empty, 34)}</dd></div>`,
        )
        .join('')}
      </dl>
    </section>
    ${projectUsage(history)}
    ${launchPlan(profile)}
    <section class="paper goals">
      <div class="section-title"><h2>${icon('channel-list')}OKR <span>${goals}</span></h2>
        <button class="plain" data-profile="okrFields">${icon(okrs.length ? 'pencil' : 'plus')}${okrs.length ? tr('编辑', 'Edit') : tr('添加目标', 'Add objective')}</button>
      </div>
      ${objectives(okrs) || `<p class="quiet">${tr('写下这一阶段的目标，再列出能验证目标的关键结果。', 'Set a goal for this phase and add measurable key results.')}</p>`}
    </section>
    </div><div class="home-stack">
    <section class="paper north">
      <div class="section-title"><h2><svg viewBox="0 0 26 26" aria-hidden="true"><path d="M13 1 15.8 10.2 25 13l-9.2 2.8L13 25l-2.8-9.2L1 13l9.2-2.8z" fill="currentColor" stroke="none"/></svg>${north}</h2>
        <button class="plain" data-profile="metricName" aria-label="${tr('编辑北极星指标', 'Edit North Star metric')}">${icon('pencil')}</button>
      </div>
      ${
        metric.name
          ? `<h3>${excerpt(metric.name, 43)}</h3>${
              metric.current || metric.target
                ? measure(metric, true)
                : `<button class="north-create" data-profile="metricCurrent">${tr('填写当前值与目标值', 'Enter current and target values')} →</button>`
            }`
          : `<p>${tr('哪个数字最能说明用户从项目中获得了价值？', 'Which number best reflects the value users get?')}</p>
        <button class="north-create" data-profile="metricName">${tr('设置指标', 'Set metric')} →</button>`
      }
    </section>
    ${finance(profile)}
    <section class="paper work-now">
      <div class="section-title"><h2>${icon('channel-board')}${tr('当前进展', 'Current work')}</h2>
        <button class="plain" data-view="board">${tr('看板', 'Board')} →</button></div>
      ${
        tasks.length
          ? `<div class="completion"><progress max="${tasks.length}" value="${done}" aria-label="${tr('任务进度', 'Task progress')}"></progress>
        <span>${done} / ${tasks.length} ${tr('已完成', 'done')}</span></div>`
          : ''
      }
      ${mine.length ? `<button class="needs" data-launch-first="human">${tr(`需我参与 ${mine.length} 项`, `Needs me · ${mine.length}`)} →</button>` : ''}
      ${
        next
          .map(
            (t) => `<button class="home-row" data-open="${html(t.id)}"><span>${html(t.title)}</span>
        <small>${owners[t.owner]}</small></button>`,
          )
          .join('') || `<p class="quiet">${tr('暂无待推进的任务。', 'No active or pending work.')}</p>`
      }
    </section>
    <section class="paper recent">
      <div class="section-title"><h2>${icon('channel-notes')}${tr('笔记', 'Notes')}</h2>
        <button class="plain" data-view="notes">${tr('查看全部', 'View all')} →</button></div>
      ${
        recent
          .map(
            (n) => `<button class="home-row" aria-haspopup="dialog" data-read-note="${html(n.id)}" style="--note-color:${ink(n)}">
        <small class="kind ${n.kind}">${n.pinned ? icon('pin') : ''}${kinds[n.kind]}</small><span>${html(n.body)}</span></button>`,
          )
          .join('') ||
        `<button class="plain" data-new-note>${icon('plus')}${tr('记下第一个想法', 'Capture a first idea')}</button>`
      }
    </section></div>`;
}

function noteCard(n, task, states, filter) {
  const id = html(n.id);
  const color = ink(n);
  const preset = noteColors.some(([c]) => c === color);
  const chip = `<small class="kind ${n.kind}">${kinds[n.kind]}</small>`;
  return `<article class="paper note-card ${n.kind}${preset ? ' preset-paper' : ''}" style="--note-color:${color}">
    <div class="section-title">${chip}<time datetime="${html(n.updated_at)}">${html(dates.format(new Date(n.updated_at)))}</time>
      <button class="plain" aria-label="${pinLabel(n.pinned)}" title="${pinLabel(n.pinned)}" aria-pressed="${n.pinned}" data-pin="${id}">${icon('pin')}</button></div>
    <button class="note-body" aria-haspopup="dialog" data-read-note="${id}">${html(n.body)}</button>
    ${n.tags?.length ? `<div class="note-tags">${n.tags.map(tag =>
        `<button type="button" data-tag="${html(tagKey(tag))}" aria-pressed="${filter === tagKey(tag)}">${hashTag(tag)}</button>`
      ).join('')}</div>` : ''}
    <div class="note-actions">
      ${
        task
          ? `<button data-open="${html(task.id)}" class="linked-task">
        <span>${states[task.status]}</span>${html(task.title)} →</button>`
          : `<button class="convert" data-convert="${id}">${tr('转为待办', 'Turn into task')} →</button>`
      }
      <button class="plain" data-note="${id}">${tr('编辑', 'Edit')}</button>
      <button class="plain" data-archive="${id}">${n.archived ? tr('恢复', 'Restore') : tr('归档', 'Archive')}</button>
    </div>
  </article>`;
}

const metricLabels = {
  current: tr('当前值', 'Current'),
  target: tr('目标值', 'Target'),
  unit: tr('单位', 'Unit'),
};
function valuesFields(data, primary = false) {
  return `<div class="numbers">${Object.entries(metricLabels)
    .map(
      ([k, label]) => `
    <label class="field">${label}<input name="${k}" ${primary ? `id="metric${k[0].toUpperCase() + k.slice(1)}"` : ''}
      type="text" maxlength="32" ${k === 'unit' ? '' : 'inputmode="decimal"'} value="${html(data[k])}"></label>`,
    )
    .join('')}</div>`;
}
const removeField = (text) =>
  `<button class="iconbtn" aria-label="${text}" title="${text}" type="button" data-remove>${icon('close')}</button>`;
function resultFields(r = {}) {
  return `<div class="kr-fields">
    <div class="input-row"><label class="field">${tr('关键结果', 'Key result')}
      <input name="result" type="text" maxlength="400" required value="${html(r.title)}"></label>
      ${removeField(tr('删除关键结果', 'Remove key result'))}</div>
    ${valuesFields(r)}
  </div>`;
}
function goalFields(o = { results: [] }) {
  return `<section class="goal-fields">
    <div class="input-row"><label class="field">${tr('目标', 'Objective')}
      <input type="text" name="objective" required maxlength="400" value="${html(o.objective)}"></label>
      ${removeField(tr('删除目标', 'Remove objective'))}</div>
    ${o.results.map(resultFields).join('')}
    <button type="button" class="plain" data-add-result>${icon('plus')}${tr('添加关键结果', 'Add key result')}</button>
  </section>`;
}
function profileForm(p, preview) {
  return `<form id="profileForm" class="formpad">
    <div class="dialoghead"><h2 id="profileTitle">${tr('编辑项目资料', 'Edit project profile')}</h2>${closeButton}</div>
    <div class="profile-sections">
      <button type="button" data-section="basic">${tr('资料与 OKR', 'Profile & OKRs')}</button>
      <button type="button" data-section="business">${tr('发布与营收', 'Release & revenue')}</button>
    </div>
    ${preview ? `<p class="preview-status" role="status">${preview === 'qwen' ? tr('本机 AI 初稿', 'Local AI draft') : tr('本次使用本机模板', 'Local template used')} · ${tr('保存后生效', 'Save to apply')}</p>` : ''}
    <div id="profileFields">
    <div class="brief-fields">${Object.entries(labels)
      .map(
        ([key, label]) => `<label class="field">${label}
      <textarea id="${key}" maxlength="2000" rows="2">${html(p[key])}</textarea></label>`,
      )
      .join('')}</div>
    <label class="field">${tr('别名或原名', 'Also known as')}<input id="aliases" type="text" maxlength="240" value="${html(p.business.aliases)}"></label>
    <h3>${north}</h3>
    <div id="northFields">
      <label class="field">${tr('指标名称', 'Metric name')}
        <input id="metricName" type="text" maxlength="170" placeholder="${tr('例如，每周成功完成的交接数', 'e.g. Successful handoffs per week')}" value="${html(p.metric.name)}">
      </label>${valuesFields(p.metric, true)}
    </div>
    <h3>OKR · ${goals}</h3>
    <div id="okrFields">${p.okrs.map(goalFields).join('')}</div>
    <button type="button" class="plain" data-add-objective>${icon('plus')}${tr('添加目标', 'Add objective')}</button>
    </div>
    ${businessFields(p.business)}
    ${submitArea(tr('保存资料', 'Save profile'), false, true, p.draft)}
  </form>`;
}

function readProfile(version) {
  const fields = (node) =>
    Object.fromEntries([...node.querySelectorAll('.numbers input')].map((i) => [i.name, i.value.trim()]));
  const okrs = [...document.querySelectorAll('.goal-fields')].map((el) => ({
    objective: el.querySelector('[name=objective]').value.trim(),
    results: [...el.querySelectorAll('.kr-fields')].map((row) => ({
      title: row.querySelector('[name=result]').value.trim(),
      ...fields(row),
    })),
  }));
  return {
    version,
    summary: $('#summary').value,
    mission: $('#mission').value,
    vision: $('#vision').value,
    metric: { name: $('#metricName').value.trim(), ...fields($('#northFields')) },
    okrs,
    business: readBusiness($('#profileForm')),
    draft: !$('#confirmedPlan').checked,
  };
}

function submitArea(label, convert = false, plan = false, draft = false) {
  return `<div class="save-area">
    <p class="formerror" role="alert"></p>
    <div class="actions">${plan ? `<label class="review-flag"><input type="checkbox" id="confirmedPlan" ${draft ? '' : 'checked'}>${tr('已确认方案', 'Plan reviewed')}</label>` : ''}${
      convert
        ? `<button type="button" id="saveToTask">${tr('保存并转待办', 'Save & create task')}</button>`
        : `<button type="button" data-close>${tr('取消', 'Cancel')}</button>`
    }
      <button type="submit" class="primary">${label}</button></div></div>`;
}

const noteColors = [
  ['#ffcf5c', tr('便签黄', 'Yellow')],
  ['#79bcf5', tr('天空蓝', 'Sky blue')],
  ['#e995c2', tr('樱花粉', 'Blossom')],
  ['#64d5b6', tr('薄荷绿', 'Mint')],
  ['#ffa66b', tr('杏橙', 'Apricot')],
  ['#c6a1e4', tr('丁香紫', 'Lilac')],
  ['#f48f96', tr('西柚红', 'Grapefruit')],
  ['#afcf77', tr('青柠绿', 'Lime')],
];
const ink = (note) => /^#[\da-f]{6}$/i.test(note.color) ? note.color.toLowerCase() : noteColors[0][0];
const hashTag = tag => '#' + html(tag);
const tagKey = text => text.toLowerCase();

function noteExtras(n) {
  const custom = tr('自定义颜色', 'Custom color');
  const hint = tr('输入标签后按回车，或用逗号分隔', 'Press Enter or separate tags with commas');
  return `<div class="note-palette" role="group" aria-label="${tr('笔记颜色', 'Note color')}">
    ${noteColors.map(([color, name]) => `<button type="button" data-swatch="${color}" style="--swatch:${color}"
      aria-label="${name}" title="${name}"></button>`).join('')}
    <label class="pick-color" title="${custom}">
      <input type="color" id="noteColor" aria-label="${custom}" value="${ink(n)}">
    </label>
  </div>
  <div class="note-tag-head">
    <label for="noteTags">${tr('标签', 'Tags')} <span>${tr('选填', 'Optional')}</span></label>
    <button type="button" id="suggestTags" class="plain">
      ${icon('spark-note')}
      ${tr('AI 建议标签', 'Suggest with AI')}
    </button>
  </div>
  <div class="tag-input">
    <span id="chosenTags"></span>
    <input type="text" id="noteTags" autocomplete="off" aria-description="${hint}" aria-describedby="tagAdvice">
  </div>
  <div id="tagAdvice" role="status"></div>`;
}

function bindNoteExtras(form, n, write, changed) {
  const color = form.querySelector('#noteColor');
  const swatches = form.querySelectorAll('[data-swatch]');
  function paint() {
    form.style.setProperty('--note-color', color.value);
    for (const b of swatches) b.setAttribute('aria-pressed', String(b.dataset.swatch === color.value));
  }
  for (const b of swatches) b.onclick = () => {
    color.value = b.dataset.swatch;
    paint();
    changed();
  };
  color.oninput = paint;
  paint();

  const input = form.querySelector('#noteTags');
  const chosen = form.querySelector('#chosenTags');
  const body = form.querySelector('#noteBody');
  const suggest = form.querySelector('#suggestTags');
  const advice = form.querySelector('#tagAdvice');
  const tags = [...(n.tags || [])];
  let suggestions = [], source = '', pending = false;
  function renderTags() {
    chosen.innerHTML = tags.map((tag, i) => `<button type="button" data-remove-tag="${i}"
      aria-label="${tr('移除标签', 'Remove tag')} ${html(tag)}">${hashTag(tag)}${icon('close')}</button>`).join('');
    input.placeholder = tags.length ? tr('再加一个', 'Add tag') : tr('回车或逗号分隔', 'Enter or comma to add');
    const available = suggestions.filter(tag => !tags.some(t => tagKey(t) === tagKey(tag)));
    suggest.disabled = pending || !body.value.trim() || tags.length >= 12;
    const message = suggestions.length && !available.length ? tr('建议标签均已添加', 'Suggested tags already added') : source;
    advice.innerHTML = html(message) + (available.length && tags.length < 12
      ? `<div class="tag-suggestions">${available.map(tag =>
          `<button type="button" data-suggest-tag="${html(tag)}">+ ${html(tag)}</button>`).join('')}
         ${available.length > 1 && available.length + tags.length <= 12
             ? `<button type="button" class="plain" data-add-all>${tr('全部添加', 'Add all')}</button>` : ''}</div>`
      : '');
  }
  function add(additions = []) {
    const incoming = [...input.value.split(/[,，、\n]/), ...additions];
    const next = [...tags];
    for (const item of incoming) {
      const tag = item.trim().replace(/^[#＃]+/, '').trim();
      if (!tag || next.some(t => tagKey(t) === tagKey(tag))) continue;
      if ([...tag].length > 24 || next.length >= 12) {
        input.setCustomValidity(tr('最多 12 个标签，每个不超过 24 字。', 'Up to 12 tags, 24 characters each.'));
        if (!form.inert) input.reportValidity();
        return false;
      }
      next.push(tag);
    }
    if (next.length !== tags.length) changed();
    tags.push(...next.slice(tags.length));
    input.value = '';
    input.setCustomValidity('');
    renderTags();
    return true;
  }
  input.oninput = () => input.setCustomValidity('');
  input.onkeydown = e => {
    if (!e.isComposing && ['Enter', ',', '，', '、'].includes(e.key)) {
      e.preventDefault();
      add();
    }
  };
  chosen.onclick = e => {
    const button = e.target.closest('[data-remove-tag]');
    if (!button) return;
    tags.splice(Number(button.dataset.removeTag), 1);
    input.setCustomValidity('');
    changed();
    renderTags();
    input.focus();
  };
  body.oninput = () => {
    source = '';
    suggestions = [];
    advice.replaceChildren();
    suggest.disabled = pending || !body.value.trim() || tags.length >= 12;
  };
  advice.onclick = e => {
    const button = e.target.closest('button');
    if (!button) return;
    add(button.hasAttribute('data-add-all') ? suggestions : [button.dataset.suggestTag]);
  };
  suggest.onclick = async () => {
    if (!add() || tags.length >= 12) return;
    pending = true;
    suggest.disabled = true;
    advice.textContent = tr('正在本机提取标签…', 'Finding tags on this device…');
    const text = body.value;
    try {
      const result = await write('/api/notes/suggest-tags', { body: text, lang: isEnglish ? 'en' : 'zh' });
      if (body.value !== text) return;
      suggestions = result.tags;
      source = result.source === 'model' ? tr('本机 AI 建议', 'Local AI suggestions')
        : tr('AI 未提供结果，已改用本机关键词建议', 'No AI result. Local keyword suggestions');
      if (!suggestions.length) source = tr('本机未找到合适标签，可以手动添加。', 'No local suggestions. Try adding your own.');
    } catch {
      if (body.value !== text) return;
      suggestions = [];
      source = tr('建议暂不可用，可手动添加或重试。', 'Suggestions unavailable. Add a tag or try again.');
    } finally {
      pending = false;
      if (form.isConnected) renderTags();
    }
  };
  renderTags();
  return () => {
    if (!add()) throw Error(input.validationMessage);
    return { tags, color: color.value };
  };
}

function showNoteSaveError(error, err) {
  const legacy = ['请提供有效的笔记变更字段。', '包含未知的笔记字段。'].includes(err.data?.error);
  if (legacy) {
    error.textContent = tr('旧版接力板无法保存颜色和标签。请从项目总览重新打开这个项目。',
      'This older board cannot save colors or tags. Reopen the project from All projects.');
  } else if (err instanceof TypeError && !err.data) {
    error.textContent = tr('无法确认是否保存成功。请检查本机连接后重试。',
      'Could not confirm the save. Check the local connection and retry.');
  } else if (err.data?.code !== 'session_changed') return;
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.textContent = tr('复制正文', 'Copy text');
  copy.onclick = async () => {
    const body = $('#noteBody');
    try {
      await navigator.clipboard.writeText(body.value);
      copy.textContent = tr('已复制正文', 'Text copied');
    } catch {
      body.focus();
      body.select();
      copy.textContent = tr('已选中正文，请手动复制', 'Text selected. Copy manually.');
    }
  };
  error.append(copy);
}

function noteForm(n) {
  return `<form id="noteForm" class="formpad">
    <div class="dialoghead"><h2 id="noteTitle">${n.id ? tr('编辑笔记', 'Edit note') : tr('记笔记', 'New note')}</h2>${closeButton}</div>
    <label class="field">${tr('正文', 'Note')}
      <textarea id="noteBody" required maxlength="12000" rows="5" placeholder="${tr('哪里可以改进？下次想做什么？', 'What would you like to improve or try next?')}">${html(n.body)}</textarea></label>
    ${noteExtras(n)}
    <div class="note-options">
      <label class="field">${tr('分类', 'Category')}<span class="select-shell">
        <select id="noteKind">${options(kinds, n.kind)}</select>${icon('down')}</span></label>
      <label><input type="checkbox" id="pinned" ${n.pinned ? 'checked' : ''}> ${tr('置顶', 'Pin to top')}</label>
    </div>
    ${n.task_id ? `<p class="detailaside">${tr('已关联待办。编辑笔记不会改动待办备注。', 'Linked to a task. Editing this note leaves its task unchanged.')}</p>` : ''}
    ${submitArea(tr('保存笔记', 'Save note'), !n.task_id)}
  </form>`;
}

export function projectWorkspace({ records, states, render, openNew, say, write }) {
  let profile,
    localAI = false,
    attempted = false,
    writing = false,
    tab = 'all',
    saving = false,
    dirty = false;
  const notes = new Map();
  const profileDialog = $('#profileDialog'),
    noteDialog = $('#noteDialog');
  const kind = $('#noteFilter'),
    tagFilter = $('#noteTagFilter'),
    search = $('#noteSearch');
  kind.innerHTML = options({ all: tr('全部分类', 'All categories'), ...kinds }, 'all');
  const homeView = $('#homeView');
  const mind = strategyMap(homeView);
  const wall = whiteboard($('#noteWall'), $('#wallToggle'), { ink, say, records, states, listNotes });
  let context = {};
  let projectHistory, demo;
  function expand(button, open) {
    button.setAttribute('aria-expanded', String(open));
    button.previousElementSibling.hidden = !open;
    button.parentElement.firstElementChild.hidden = open;
    button.textContent = open ? tr('收起', 'Less') : tr('展开', 'More');
  }
  homeView.addEventListener('click', (event) => {
    if (event.target.closest('[data-usage-detail]')) return $('#channelNav [data-view="analytics"]').click();
    const button = event.target.closest('[data-expand]');
    if (button) expand(button, button.getAttribute('aria-expanded') !== 'true');
  });

  function keep(note, position = notes.size) {
    const previous = notes.get(note.id);
    if (previous?.version >= note.version) return false;
    // Older processes can serve new assets without sending paper metadata.
    // Space out the fallback swatches and keep each preview stable on edits.
    if (!note.color) note = { ...note, color: previous?.color || noteColors[position % noteColors.length][0] };
    notes.set(note.id, note);
    return true;
  }
  function sync(data) {
    localAI = data.local_ai && !data.demo;
    demo = data.demo;
    projectHistory = data.history;
    let changed = !profile || data.profile.version > profile.version;
    if (changed) profile = data.profile;
    changed ||= context.journey?.version !== data.journey?.version || context.project !== data.project ||
      JSON.stringify(context.market) !== JSON.stringify(data.market);
    context = { instance: data.instance, project: data.project, journey: data.journey, market: data.market };
    data.notes.forEach((note, i) => {
      changed = keep(note, data.notes.length - 1 - i) || changed;
    });
    return changed;
  }

  function listNotes() {
    const q = search.value.trim().toLowerCase();
    const tags = new Map();
    for (const n of notes.values()) {
      for (const tag of n.tags || []) tags.set(tagKey(tag), tag);
    }
    const current = tagFilter.value;
    tagFilter.parentElement.hidden = !tags.size;
    tagFilter.replaceChildren(new Option(tr('全部标签', 'All tags'), ''));
    for (const [key, tag] of [...tags].sort(([a], [b]) => a.localeCompare(b))) {
      tagFilter.add(new Option('#' + tag, key, false, key === current));
    }
    const filter = tagFilter.value;
    const matches = ordered(notes).filter(
      (n) =>
        (kind.value === 'all' || n.kind === kind.value) &&
        (!filter || n.tags?.some(t => tagKey(t) === filter)) &&
        (!q || [n.body, records.get(n.task_id)?.title, ...(n.tags || []).map(t => '#' + t)].join(' ').toLowerCase().includes(q)),
    );
    const all = matches.filter((n) => !n.archived);
    const groups = {
      all,
      free: all.filter((n) => !n.task_id),
      linked: all.filter((n) => n.task_id),
      archive: matches.filter((n) => n.archived),
    };
    $('#noteStates').innerHTML = Object.entries(notebookTabs)
      .map(
        ([value, title]) =>
          `<button aria-pressed="${value === tab}" data-tab="${value}">${title}<span class="count">${groups[value].length}</span></button>`,
      )
      .join('');
    const shown = groups[tab];
    const message =
      q || filter || kind.value !== 'all'
        ? tr('没有匹配的笔记。', 'No matching notes.')
        : tab === 'all'
          ? tr('想到一个功能或遇到一个问题，先记下来。', 'Capture a feature, a problem or a thought.')
          : tr('这个分类下还没有笔记。', 'There are no notes here yet.');
    const canvas = wall.show(context, notes, shown, message);
    $('#noteCards').hidden = canvas;
    $('#noteCards').innerHTML = canvas ? '' : (
      shown.map((n) => noteCard(n, records.get(n.task_id), states, filter)).join('') ||
      `<div class="empty">${message}</div>`);
    $('#result').textContent = notebookTabs[tab] + ' · ' + shown.length;
  }
  search.addEventListener('input', listNotes);
  kind.addEventListener('change', listNotes);
  tagFilter.addEventListener('change', listNotes);
  function show(view, tasks) {
    if (view === 'home') {
      if (!attempted && localAI && !profile.version && !profile.summary && !writing) {
        attempted = true;
        writing = true;
        queueMicrotask(firstDraft);
      }
      const open = [...homeView.querySelectorAll('[data-expand]')].map((b) => b.getAttribute('aria-expanded') === 'true');
      const pricing = homeView.querySelector('.pricing-info')?.open;
      homeView.innerHTML = home(profile, notes, tasks, localAI, writing, projectHistory, demo);
      if (homeView.dataset.version === String(profile.version)) {
        homeView.querySelectorAll('[data-expand]').forEach((b, i) => {
          if (open[i]) expand(b, true);
        });
        if (pricing) homeView.querySelector('.pricing-info').open = true;
      }
      homeView.dataset.version = profile.version;
      mind.show({ ...context, profile, notes: ordered(notes).filter(n => !n.archived), tasks, states });
    } else listNotes();
  }

  function close(dialog) {
    if (saving || (dirty && !confirm(tr('放弃尚未保存的修改？', 'Discard unsaved changes?')))) return;
    dirty = false;
    dialog.close();
    render();
  }
  for (const dialog of [profileDialog, noteDialog]) {
    dialog.addEventListener('input', () => {
      dirty = true;
    });
    dialog.addEventListener('cancel', (e) => {
      e.preventDefault();
      close(dialog);
    });
    dialog.addEventListener('click', (e) => {
      if (e.target.closest('[data-close]')) close(dialog);
    });
  }
  window.addEventListener('beforeunload', (e) => {
    if (dirty || saving) {
      e.preventDefault();
      e.returnValue = true;
    }
  });

  function handleSave(dialog, save) {
    dialog.querySelector('form').onsubmit = async (e) => {
      e.preventDefault();
      if (saving) return;
      const form = e.currentTarget;
      const error = form.querySelector('.formerror');
      error.textContent = '';
      saving = true;
      form.inert = true;
      try {
        const followUp = await save();
        dirty = false;
        dialog.close();
        render();
        if (followUp) followUp();
        else say(dialog === noteDialog ? tr('笔记已保存', 'Note saved') : tr('资料已保存', 'Profile saved'));
      } catch (err) {
        error.textContent = err.message;
        if (dialog === noteDialog) showNoteSaveError(error, err);
        const latest = err.data?.note || err.data?.profile;
        if (latest) {
          if (err.data.note) keep(latest);
          else profile = latest;
          // Show the latest record alongside the draft. A stale submit cannot overwrite it.
          const compare = document.createElement('details');
          compare.innerHTML = `<summary>${tr('查看新版本，当前输入已保留', 'Review latest version · your draft is preserved')}</summary>`;
          const text = document.createElement('div');
          text.textContent = err.data.note
            ? [latest.body, latest.color, ...(latest.tags || []).map(t => '#' + t)].join('\n')
            : [
                latest.summary,
                latest.mission,
                latest.vision,
                latest.metric.name,
                ...Object.values(latest.business).filter((v) => typeof v === 'string' && v),
                ...latest.business.milestones.map((m) => [m.when, m.goal].join(' · ')),
                [latest.metric.current, latest.metric.target, latest.metric.unit].join(' '),
                ...latest.okrs.flatMap((o) => [
                  o.objective,
                  ...o.results.map((r) => [r.title, r.current, r.target, r.unit].join(' ')),
                ]),
              ].join('\n');
          compare.append(text);
          error.append(compare);
          const reload = document.createElement('button');
          reload.type = 'button';
          reload.textContent = tr('重新载入新版本', 'Load latest');
          reload.onclick = () => {
            close(dialog);
            if (!dialog.open) err.data.note ? editNote(latest.id) : editProfile('summary');
          };
          error.append(reload);
        }
      } finally {
        form.inert = false;
        saving = false;
        if (dialog === noteDialog && dialog.open && error.textContent) {
          error.scrollTop = 0;
          error.scrollIntoView({ block: 'nearest' });
        }
      }
    };
  }

  const lang = isEnglish ? 'en' : 'zh';
  async function firstDraft() {
    try {
      const result = await write('/api/profile/draft', { version: 0, lang });
      if (result.engine === 'qwen' && !profile.version && !profileDialog.open && !dirty && !saving) {
        const saved = await write('/api/profile', result.profile, 'PATCH');
        if (saved.version > profile.version) profile = saved;
      } else if (result.engine !== 'qwen' && !profile.version) {
        say(tr('本机 AI 暂不可用。可重试或直接编辑。', 'Local AI unavailable. Retry or edit directly.'));
      }
    } catch (err) {
      if (err.data?.profile) profile = err.data.profile;
      else say(err.message);
    } finally {
      writing = false;
      if (!document.querySelector('dialog[open]')) render();
    }
  }

  function startDraft() {
    const version = profile.version;
    const full =
      profile.summary &&
      profile.mission &&
      profile.vision &&
      profile.metric.name &&
      profile.okrs.length &&
      profile.business.channels &&
      profile.business.milestones.length;
    profileDialog.innerHTML = `<form id="draftForm" class="formpad">
      <div class="dialoghead"><h2 id="profileTitle">${localAI ? tr('AI 起草项目资料', 'Draft with AI') : tr('用模板起草', 'Use a template')}</h2>${closeButton}</div>
      <p class="quiet">${localAI ? tr('本机模型会参考项目名、已有简介和最多 5 条待办标题。没有简介、待办和补充说明时，会参考项目 README 开头的文字（最多 500 字）。保存前可预览。', 'The local model uses the project name, description and up to five task titles. Without a description, tasks or context it uses up to 500 characters from the project README. Review before saving.') : tr('未连接本机 AI。可用模板整理资料，保存前可自行编辑。', 'Local AI is unavailable. You can review and edit a template before saving.')}</p>
      <label class="field">${tr('起草范围', 'Scope')}
        <select name="mode">
        <option value="fill" ${full ? 'disabled' : ''}>${tr('只补空白', 'Fill missing sections')}</option>
        <option value="position" ${full ? 'selected' : ''}>${tr('重写简介、使命和愿景', 'Rewrite overview, mission and vision')}</option>
        </select></label>
      <label class="field">${tr('补充说明（选填）', 'Additional context (optional)')}
        <textarea name="context" maxlength="800" rows="4" placeholder="${tr('例如，为徒步爱好者制作离线地图，计划在应用商店一次性收费。', 'Who is it for? What do you plan to release?')}"></textarea></label>
      ${submitArea(tr('生成初稿', 'Generate draft'))}
    </form>`;
    profileDialog.showModal();
    profileDialog.scrollTop = 0;
    const form = $('#draftForm');
    const button = form.querySelector('[type=submit]');
    form.addEventListener('submit', () => {
      button.textContent = tr('正在起草…', 'Drafting…');
    });
    dirty = false;
    handleSave(profileDialog, async () => {
      try {
        const result = await write('/api/profile/draft', {
          version,
          lang,
          ...Object.fromEntries(new FormData(form)),
        });
        return () => editProfile('summary', result.profile, result.engine);
      } finally {
        button.textContent = tr('生成初稿', 'Generate draft');
      }
    });
  }

  function editProfile(target, value = profile, preview = '') {
    const version = value.version;
    profileDialog.innerHTML = profileForm(value, preview);
    const form = $('#profileForm');
    for (const key of Object.keys(labels)) $('#' + key).value = value[key];
    profileDialog.showModal();
    switchSection(form, $('#' + target).closest('#businessFields') ? 'business' : 'basic');
    form.addEventListener(
      'invalid',
      (e) => switchSection(form, e.target.closest('#businessFields') ? 'business' : 'basic'),
      true,
    );
    updateEstimate(form);
    const currency = form.querySelector('#currency');
    let enteredCurrency = Boolean(currency.value);
    form.addEventListener('input', (e) => {
      if (!e.target.closest('#businessFields')) return;
      if (e.target === currency) enteredCurrency = true;
      if (!enteredCurrency && !currency.value && e.target.inputMode === 'decimal' && e.target.value)
        currency.value = tr('CNY', 'USD');
      updateEstimate(form);
    });
    if (target === 'okrFields') {
      if (!value.okrs.length) $('[data-add-objective]').click();
      $('[name=objective]').focus();
    } else {
      $('#' + target).focus();
      if (target === 'summary') profileDialog.scrollTop = 0;
      else if (profileDialog.scrollTop > 0) $('#' + target).scrollIntoView({ block: 'center' });
    }
    dirty = Boolean(preview);
    handleSave(profileDialog, async () => {
      profile = await write('/api/profile', readProfile(version), 'PATCH');
    });
  }
  profileDialog.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.section) {
      switchSection($('#profileForm'), b.dataset.section);
      return;
    }
    if (b.id === 'addStep') {
      $('#stepFields').insertAdjacentHTML('beforeend', stepFields());
      $('.step-fields:last-child input').focus();
    } else if (b.hasAttribute('data-remove')) {
      const section = b.closest('.kr-fields, .goal-fields, .step-fields');
      if (
        [...section.querySelectorAll('input,textarea')].some((i) => i.value) &&
        !confirm(tr('移除这项内容？保存资料后生效。', 'Remove this entry when you save?'))
      )
        return;
      section.remove();
    } else if (b.hasAttribute('data-add-objective')) {
      $('#okrFields').insertAdjacentHTML('beforeend', goalFields());
      $('.goal-fields:last-child [name=objective]').focus();
    } else if (b.hasAttribute('data-add-result')) {
      b.insertAdjacentHTML('beforebegin', resultFields());
      b.previousElementSibling.querySelector('input').focus();
    } else return;
    dirty = true;
  });

  const reader = createReader({ write, editNote, kinds, dates, ink });
  function readNote(id) {
    const note = notes.get(id);
    if (note) reader(note);
  }
  // The rest of the card opens the same reader without intercepting its own controls.
  $('#noteCards').addEventListener('click', (event) => {
    if (saving || event.target.closest('button, a')) return;
    const body = event.target.closest('.note-card')?.querySelector('[data-read-note]');
    if (body) {
      body.focus({ preventScroll: true });
      readNote(body.dataset.readNote);
    }
  });

  function editNote(id) {
    const n = id ? notes.get(id) : {
      body: '', kind: 'thought', pinned: false, color: noteColors[Math.floor(Math.random() * noteColors.length)][0],
    };
    if (!n) return;
    dirty = false;
    const key = id || 'N-' + crypto.randomUUID();
    noteDialog.innerHTML = noteForm(n);
    $('#noteBody').value = n.body;
    // A textarea normalizes line endings. A color-only edit must not rewrite the text.
    const original = { body: $('#noteBody').value, pinned: n.pinned, kind: n.kind, color: ink(n), tags: n.tags || [] };
    const readExtras = bindNoteExtras($('#noteForm'), n, write, () => { dirty = true; });
    noteDialog.showModal();
    $('#noteBody').focus();
    const convertButton = $('#saveToTask');
    if (convertButton)
      convertButton.onclick = () => {
        const form = $('#noteForm');
        if (form.reportValidity()) {
          form.dataset.convert = 'yes';
          form.requestSubmit();
        }
      };
    $('#noteBody').onkeydown = (e) => {
      if (!e.isComposing && (e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault();
        $('#noteForm').requestSubmit();
      }
    };
    handleSave(noteDialog, async () => {
      const toTask = $('#noteForm').dataset.convert;
      delete $('#noteForm').dataset.convert;
      const data = { ...readExtras(), body: $('#noteBody').value, kind: $('#noteKind').value, pinned: $('#pinned').checked };
      if (!data.body.trim()) throw Error(tr('请先写下内容。', 'Write something first.'));
      let saved = n;
      if (id) {
        const changes = Object.fromEntries(Object.entries(data).filter(([key, value]) =>
          key === 'tags' ? JSON.stringify(value) !== JSON.stringify(original.tags) : value !== original[key]));
        if (Object.keys(changes).length) saved = await write(noteURL(n), { version: n.version, changes }, 'PATCH');
      } else {
        saved = await write('/api/notes', { ...data, id: key });
      }
      keep(saved);
      if (!id) {
        tab = 'all';
        kind.value = 'all';
        tagFilter.value = '';
        search.value = '';
      }
      if (toTask) return () => openNew(saved);
    });
  }

  async function change(n, changes) {
    if (saving) return;
    saving = true;
    try {
      keep(await write(noteURL(n), { version: n.version, changes }, 'PATCH'));
      if ('archived' in changes)
        say(
          changes.archived
            ? tr('已移到「已归档」', 'Archived')
            : tr('已恢复到全部笔记', 'Restored to all notes'),
        );
    } catch (err) {
      if (err.data?.note) keep(err.data.note);
      say(err.message);
    } finally {
      saving = false;
      render();
    }
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b || saving) return;
    const d = b.dataset;
    if (d.profile) editProfile(d.profile);
    if (b.hasAttribute('data-draft')) startDraft();
    if (b.id === 'addNote' || b.hasAttribute('data-new-note')) editNote();
    if (d.readNote) readNote(d.readNote);
    if (d.note) editNote(d.note);
    if (d.tag) {
      tagFilter.value = tagFilter.value === d.tag ? '' : d.tag;
      listNotes();
      tagFilter.focus();
    }
    if (d.tab) {
      tab = d.tab;
      listNotes();
      $('[data-tab="' + tab + '"]').focus({ preventScroll: true });
    }
    if (d.convert) openNew(notes.get(d.convert));
    if (d.pin) change(notes.get(d.pin), { pinned: !notes.get(d.pin).pinned });
    if (d.archive) change(notes.get(d.archive), { archived: !notes.get(d.archive).archived });
  });

  async function convert(n, task) {
    try {
      const result = await write(noteURL(n) + '/convert', { version: n.version, task });
      keep(result.note);
      if (tab === 'free') tab = 'linked';
      return result.item;
    } catch (err) {
      if (err.data?.note) {
        keep(err.data.note);
        render();
      }
      throw err;
    }
  }
  function source(id) {
    const n = [...notes.values()].find((note) => note.task_id === id);
    return n
      ? `<button class="plain source-link" type="button" data-source-note="${html(n.id)}">${icon('channel-notes')}${tr('查看原笔记', 'View original note')} →</button>`
      : '';
  }
  return { show, sync, source, convert, readNote, busy: () => saving || wall.busy() };
}
