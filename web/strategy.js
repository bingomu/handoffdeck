import { html, options } from './common.js';
import { tr } from './i18n.js';

// These records belong only to the editable showcase. A real project starts empty.
export function strategySample(tool) {
  const samples = {
    experiments: [
      { stage: 'idea', title: tr('付款前试看一页', 'Preview one page before checkout'),
        hypothesis: tr('看清自己照片的打印细节后，更多人会购买高清导出。', 'Seeing their own photos at print quality will encourage more creators to buy.'),
        method: tr('随机给半数首次成册用户开放一页高清试看，价格保持 ¥49。', 'Offer half of new creators a one-page HD preview at random. Keep the price at ¥49.'),
        criteria: tr('7 天付费率达到 8% 且高于对照组。', 'Seven-day paid conversion reaches 8% and exceeds control.'),
        stop: tr('退款比例上升就暂停扩大测试。', 'Pause expansion if the refund rate rises.') },
      { stage: 'running', title: tr('从路线攻略进入样册', 'Album previews in trail guides'),
        hypothesis: tr('真实路线的样册比功能介绍更能吸引爱好者试排。', 'Albums from real trails will attract more first-time creators than feature lists.'),
        method: tr('两篇攻略轮换展示样册和产品介绍。', 'Rotate sample albums and feature lists on two guides.'),
        criteria: tr('各累计 500 次访问，样册组首次成册率高出 3 个百分点。', 'After 500 visits per variant, first album rate is 3 points higher with samples.') },
      { stage: 'reviewed', title: tr('回家后整理照片费时吗？', 'Is sorting photos a chore?'),
        hypothesis: tr('整理照片是徒步后做画册的主要阻力。', 'Sorting is a major barrier to making an album.'),
        method: tr('访谈 12 名徒步者，回顾上一次旅行。', 'Ask 12 hikers about their last trip.'),
        criteria: tr('超过一半整理照片用时超过一小时。', 'More than half spent over an hour sorting.'),
        result: tr('12 人中有 8 人超过一小时。保留按路线自动分章。', '8 of 12 spent over an hour. Keep automatic chapters.'),
        decision: 'keep' },
    ],
    personas: [
      { title: tr('周末徒步领队', 'Weekend hike leader'), when: tr('一天拍了几百张照片，队友都在等分享', 'My group is waiting for hundreds of photos'),
        job: tr('按路线把照片分好章节', 'Group photos by trail section'), outcome: tr('当天就能发给大家', 'Share the album that evening'),
        alternative: tr('手动挑片，再分批发到群里', 'Pick photos by hand and send batches to a group chat'),
        evidence: tr('12 名受访者中 8 人整理照片超过一小时，尚需单独访谈领队。', '8 of 12 hikers spent over an hour sorting. Interview leaders separately.') },
      { title: tr('想留纪念的旅行者', 'Travel keepsake maker'), when: tr('准备打印一本送给同行的朋友', 'I want to print an album for a friend'),
        job: tr('先看清楚一页实拍照片的细节', 'Check print detail on one page'), outcome: tr('确信值得付费导出', 'Feel confident paying for an export'),
        alternative: tr('打印店打样后再决定', 'Order a proof at a print shop') },
    ],
    positioning: [
      { title: tr('山行画册', 'Trailbook'), role: 'own', x: 85, y: 82, reason: tr('按路线分章，离线排版后直接打印导出。', 'Automatic chapters and offline, print-ready export.') },
      { title: tr('系统相册', 'Built-in photo album'), role: 'other', x: 93, y: 30, reason: tr('随手分享容易，按路线排版还要手动整理。', 'Easy to share, but sorting by trail is manual.') },
      { title: tr('专业排版软件', 'Page layout software'), role: 'other', x: 22, y: 90, reason: tr('能精细控制印刷版式，学习和排版耗时。', 'Fine print control with a steep learning curve.') },
      { title: tr('手工拼图', 'Manual collage'), role: 'other', x: 40, y: 38, reason: tr('适合少量照片，批量处理费力。', 'Works with a few photos. Hard to scale.') },
    ],
    retrospective: [
      { title: tr('11 月 · 从成册到付费', 'November · From creation to purchase'), date: '2026-11-30',
        goal: tr('新增成册用户，保持 8% 付费率。', 'Grow first albums and maintain 8% paid conversion.'),
        result: tr('3,000 人首次成册，180 人购买。付费率由 8% 降到 6%。', '3,000 first albums and 180 buyers. Conversion fell from 8% to 6%.'),
        keep: tr('保留路线攻略，新成册人数环比增加 1,200。', 'Keep trail guides. First albums rose by 1,200 month over month.'),
        change: tr('付费率下滑原因待查，暂缓扩大推广。', 'Investigate conversion before expanding promotion.'),
        next: tr('对照测试一页高清试看，7 天后比较付费率。', 'Test a one-page HD preview and compare conversion after seven days.') },
    ],
  };
  return (samples[tool] || []).map((row, i) => ({ ...row, id: `demo-${tool}-${i + 1}` }));
}

const stages = { idea: tr('待验证', 'Planned'), running: tr('进行中', 'Running'), reviewed: tr('已复盘', 'Reviewed') };
const decisions = { pending: tr('待判断', 'Undecided'), keep: tr('继续', 'Continue'), change: tr('调整', 'Revise'), stop: tr('停止', 'Stop') };
const roles = { own: tr('本项目', 'Our project'), other: tr('替代方案', 'Alternative') };
const ease = tr('易用性', 'Ease of use');
const coverage = tr('核心需求覆盖度', 'Core needs met');
const observation = tr('实际结果', 'Observed outcome');
const fields = {
  experiments: [
    ['title', tr('实验名称', 'Experiment'), 'text', true],
    ['stage', tr('进度', 'Stage'), stages],
    ['decision', tr('复盘决定', 'Review decision'), decisions],
    ['hypothesis', tr('要验证的假设', 'Hypothesis'), 'area', true],
    ['method', tr('怎么验证', 'Method'), 'area'],
    ['criteria', tr('达到什么条件算成功', 'Success criteria'), 'area', true],
    ['stop', tr('何时停止', 'When to stop'), 'area'],
    ['result', observation, 'area'],
  ],
  personas: [
    ['title', tr('用户群体', 'Audience'), 'text', true],
    ['when', tr('当我遇到什么情境', 'When…'), 'area', true],
    ['job', tr('我想完成什么', 'I want to…'), 'area', true],
    ['outcome', tr('希望得到什么结果', 'So I can…'), 'area', true],
    ['alternative', tr('现在用什么办法', 'Current workaround'), 'area'],
    ['evidence', tr('访谈、行为记录与出处', 'Interview notes, behavior and sources'), 'area'],
  ],
  positioning: [
    ['title', tr('产品或替代方案名称', 'Product or alternative'), 'text', true],
    ['role', tr('类型', 'Type'), roles],
    ['x', `${ease} (0–100)`, 'number', true],
    ['y', `${coverage} (0–100)`, 'number', true],
    ['reason', tr('评分依据与差异', 'Rating rationale and differences'), 'area', true],
  ],
  retrospective: [
    ['title', tr('复盘主题', 'Review topic'), 'text', true],
    ['date', tr('复盘日期', 'Reviewed on'), 'date', true],
    ['goal', tr('原定目标', 'Original goal'), 'area'],
    ['result', observation, 'area', true],
    ['keep', tr('继续做', 'Keep'), 'area'],
    ['change', tr('要调整', 'Change'), 'area'],
    ['next', tr('下一步行动与验收标准', 'Next step and success criteria'), 'area', true],
  ],
};

const copy = {
  experiments: [tr('新建实验', 'New experiment'), tr('先约定成功条件，再用实测结果决定是否继续。', 'Define success before testing. Review the outcome before investing further.')],
  personas: [tr('添加画像', 'Add persona'), tr('用用户的口吻描述情境、任务和期望结果。', 'Describe the situation, job and desired outcome in the user’s words.')],
  positioning: [tr('添加定位', 'Add position'), tr('同一使用场景下的主观比较，两个维度均为 0–100 分，越高越好。', 'Compare options for the same use case. Both ratings are subjective, from 0 to 100. Higher is better.')],
  retrospective: [tr('新建复盘', 'New review'), tr('对照目标和结果，决定下一轮保留与改变的做法。', 'Compare goals with outcomes and decide what to keep or change.')],
};

// Only surface project context as a reference or editable draft, never as measured results.
function reference(tool, project) {
  const review = project.canvasReview?.stale ? {} : project.canvasReview || {};
  const market = project.market?.report || {};
  const drafts = project.canvasDraft?.entries || {};
  const value = key => project.canvas?.entries?.[key]?.text || review.entries?.[key]?.text || drafts[key];
  const latest = [...(project.journey?.periods || []), project.history?.latest, ...(project.history?.periods || [])]
    .filter(Boolean).sort((a, b) => String(b.end).localeCompare(String(a.end)))[0];
  const fromPeriod = latest && [
    [tr('访问', 'Visitors'), latest.visitors], [tr('激活', 'Activations'), latest.activated],
    [tr('购买', 'Buyers'), latest.buyers], [tr('收入', 'Gross'), latest.gross, latest.currency],
    [tr('回访', 'Returning'), latest.returning], [tr('退款', 'Refunds'), latest.refunds, latest.currency],
    [tr('推广费', 'Marketing'), latest.marketing, latest.currency], [tr('其他成本', 'Other costs'), latest.costs, latest.currency],
  ].filter(([, v]) => v != null && String(v).trim() && Number.isFinite(Number(v)))
    .map(([k, v, unit]) => `${k} ${Number(v).toLocaleString('en-US')} ${unit || ''}`.trim()).join(' · ');
  const metrics = fromPeriod && [`${latest.start} – ${latest.end}`, fromPeriod, latest.source].filter(Boolean).join('　');
  const [label, text, draft] = {
    experiments: [tr('项目中的验证建议', 'Suggested project test'), review.test || market.test,
      { method: review.test || market.test, stop: review.stop || market.stop }],
    personas: [tr('目标用户线索', 'Audience clue'), value('customers') || market.audience,
      { title: value('customers') || market.audience, when: project.journey?.steps?.idea?.evidence }],
    positioning: [tr('本项目价值主张', 'Our value proposition'), value('value') || market.thesis || project.profile?.summary,
      { title: project.project, role: 'own', reason: value('value') || market.thesis || project.profile?.summary }],
    retrospective: [tr('项目近况', 'Project context'), metrics || review.summary, { result: metrics || review.summary }],
  }[tool];
  return { label, text, draft };
}

const line = (label, value) => value
  ? `<span class="st-line"><small>${label}</small><span>${html(value)}</span></span>` : '';
const edit = (row, body, cls = '') => `<button type="button" class="st-card ${cls}" data-st-row="${html(row.id)}">${body}</button>`;

function board(rows) {
  const actions = { idea: tr('记录假设', 'Plan a test'), running: tr('补记进行中的实验', 'Log an active test'), reviewed: tr('补记实验结果', 'Log a past result') };
  return `<div class="st-board">${Object.entries(stages).map(([stage, label]) => {
    const group = rows.filter(row => (Object.hasOwn(stages, row.stage) ? row.stage : 'idea') === stage);
    return `<div class="st-lane ${stage}">
      <h3>${label}<small>${group.length}</small></h3>
      ${group.map(row => edit(row, `<strong>${html(row.title)}</strong>
        <span>${html(row.hypothesis)}</span>
        ${line(tr('成功条件', 'Success criteria'), row.criteria)}
        ${line(observation, row.result)}
        ${stage === 'reviewed' ? `<b class="st-tag">${html(decisions[row.decision] || decisions.pending)}</b>` : ''}
        <span class="st-edit">${tr('查看与更新', 'View & update')} ↗</span>`)).join('')}
      ${group.length ? '' : `<button type="button" class="st-open" data-st-add="${stage}">＋ ${actions[stage]}</button>`}
    </div>`;
  }).join('')}</div>`;
}

function personas(rows) {
  return `<div class="st-people">${rows.map((row, i) => edit(row, `
    <span class="st-row"><b class="st-number">${i + 1}</b><strong>${html(row.title)}</strong>
      <b class="st-tag">${row.evidence ? tr('有记录', 'Notes added') : tr('待验证', 'Hypothesis')}</b></span>
    <span class="st-path">${line(tr('当我', 'When'), row.when)}${line(tr('我想', 'I want to'), row.job)}${line(tr('以便', 'So I can'), row.outcome)}</span>
    ${line(tr('现有做法', 'Workaround'), row.alternative)}${line(tr('依据', 'Evidence'), row.evidence)}
    <span class="st-edit">${tr('编辑画像', 'Edit persona')} ↗</span>`)).join('')}</div>`;
}

function retrospective(rows) {
  const latestFirst = [...rows].sort((a, b) => String(b.date).localeCompare(String(a.date)));
  return `<div class="st-timeline">${latestFirst.map(row => edit(row, `
    <span class="st-row"><b class="st-tag">${html(row.date)}</b><strong>${html(row.title)}</strong></span>
    ${line(tr('目标', 'Goal'), row.goal)}${line(observation, row.result)}
    <span class="st-path">${line(tr('继续做', 'Keep'), row.keep)}${line(tr('要调整', 'Change'), row.change)}${line(tr('下一步', 'Next step'), row.next)}</span>
    <span class="st-edit">${tr('编辑复盘', 'Edit review')} ↗</span>`)).join('')}</div>`;
}

function positioning(rows) {
  const point = n => Math.min(100, Math.max(0, Number(n) || 0));
  const score = row => `${ease} ${point(row.x)} · ${coverage} ${point(row.y)}`;
  const plot = rows.map((row, i) => `<button type="button" data-st-row="${html(row.id)}"
    class="st-point ${row.role === 'own' ? 'st-own' : ''}" style="left:${point(row.x)}%;bottom:${point(row.y)}%"
    title="${html(row.title)} · ${score(row)}" aria-label="${i + 1} · ${html(row.title)} · ${score(row)}">${i + 1}</button>`).join('');
  return `<div class="st-map">
    <div class="st-graph"><b>↑ ${coverage}</b>
      <div class="st-plot"><span class="st-top">100</span><span class="st-zero">0</span><span class="st-end">100</span>
        ${plot || `<button type="button" class="st-open" data-st-add>＋ ${copy.positioning[0]}</button>`}</div>
      <b>${ease} →</b>
    </div>
    <div class="st-legend">${rows.map((row, i) => edit(row, `
      <span class="st-row"><b class="st-number">${i + 1}</b><strong>${html(row.title)}</strong>
        <small>${html(roles[row.role] || roles.other)}</small></span>
      <b>${score(row)}</b><span>${html(row.reason)}</span>`, row.role === 'own' ? 'st-own' : '')).join('')}</div>
  </div>`;
}

function input([name, label, type, required], row) {
  const value = html(row[name]);
  const attrs = `name="${name}" ${required ? 'required' : ''}`;
  const control = typeof type === 'object'
    ? `<select ${attrs}>${options(type, row[name])}</select>`
    : type === 'area' ? `<textarea ${attrs} rows="2" maxlength="3000">${value}</textarea>`
      : `<input ${attrs} type="${type}" value="${value}" ${type === 'number' ? 'min="0" max="100" step="any"' : 'maxlength="3000"'}>`;
  const wide = type === 'text' || type === 'area' || name === 'role';
  return `<label class="${wide ? 'st-wide' : ''}"><span>${label}${required ? ' *' : ''}</span>${control}</label>`;
}

function editor(panel, {tool, save, remove}, row) {
  const modal = panel.querySelector('dialog');
  const editing = Boolean(row.id);
  const title = editing ? tr('编辑记录', 'Edit entry') : copy[tool][0];
  modal.setAttribute('aria-label', title);
  modal.innerHTML = `<form>
    <div class="st-row"><h3>${title}</h3>
      <button class="st-close" type="button" aria-label="${tr('关闭', 'Close')}">×</button></div>
    <div class="st-fields">${fields[tool].map(field => input(field, row)).join('')}</div>
    <div class="st-foot"><div class="st-error" role="alert"></div>
    <div class="st-actions">${editing ? `<button type="button" class="st-delete">${tr('删除', 'Delete')}</button>` : ''}
      <button type="button" class="st-cancel">${tr('取消', 'Cancel')}</button>
      <button type="submit" class="st-primary">${tr('保存', 'Save')}</button></div></div>
    </form>`;
  const form = modal.querySelector('form');
  const error = form.querySelector('[role=alert]');
  let pending = false;
  const close = () => { if (!pending) modal.close(); };
  form.querySelector('.st-close').onclick = close;
  form.querySelector('.st-cancel').onclick = close;
  modal.oncancel = event => { if (pending) event.preventDefault(); };
  const run = async action => {
    if (pending) return;
    pending = true;
    error.textContent = '';
    for (const el of form.elements) el.disabled = true;
    try {
      await action();
      modal.close();
    } catch (failure) {
      error.textContent = failure.message || tr('未保存，请重试。', 'Changes could not be saved. Try again.');
      error.scrollIntoView({block: 'nearest'});
    } finally {
      pending = false;
      for (const el of form.elements) el.disabled = false;
    }
  };
  if (editing) form.querySelector('.st-delete').onclick = () => {
    if (confirm(tr('确认删除这条记录？', 'Delete this entry?'))) run(() => remove(row.id));
  };
  form.onsubmit = event => {
    event.preventDefault();
    const item = editing ? { id: row.id } : {};
    for (const [key, label, type, required] of fields[tool]) {
      const control = form.elements.namedItem(key);
      const text = control.value.trim();
      if (!text && (required || (key === 'result' && item.stage === 'reviewed'))) {
        error.textContent = tr(`请填写「${label}」。`, `Please fill in “${label}”.`);
        control.focus();
        return;
      }
      item[key] = type === 'number' ? Number(text) : text;
    }
    if (item.decision && item.decision !== 'pending' && item.stage !== 'reviewed') {
      error.textContent = tr('请先把进度改为「已复盘」，再记录复盘决定。', 'Set the stage to Reviewed to record a decision.');
      return;
    }
    run(() => save(item));
  };
  modal.showModal();
  modal.scrollTop = 0;
}

// The host replaces the view after successful writes. Events belong to this render only.
export function renderStrategy(root, context) {
  const { tool, project, records = [] } = context;
  const [create, hint] = copy[tool];
  const ref = reference(tool, project);
  const panel = document.createElement('div');
  panel.className = 'st-panel';
  const view = { experiments: board, personas, positioning, retrospective }[tool];
  const content = view(records);
  panel.innerHTML = `<div class="st-row st-bar"><span>${hint}</span>
      ${tool === 'positioning' && !records.length ? '' : `<button type="button" class="st-primary" data-st-add>＋ ${create}</button>`}</div>
    ${ref.text ? `<div class="st-ref st-row"><span><b>${ref.label}</b>　${html(ref.text)}</span>
      <button type="button" data-st-draft>${tr('带入新草稿', 'Use in draft')} ↗</button></div>` : ''}
    ${content}<dialog class="st-editor"></dialog>`;
  root.replaceChildren(panel);
  panel.onclick = event => {
    const trigger = event.target.closest('[data-st-row], [data-st-add], [data-st-draft]');
    if (!trigger) return;
    const {stRow, stAdd, stDraft} = trigger.dataset;
    const row = stRow ? records.find(entry => entry.id === stRow) : stDraft !== undefined ? ref.draft : {};
    if (!row) return;
    const today = new Date();
    const date = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0,10);
    editor(panel, context, { stage: stAdd || 'idea', role: records.length ? 'other' : 'own', date, ...row });
  };
  if (tool === 'positioning') {
    // A matching legend row brings even a coincident point to the front.
    const points = panel.querySelectorAll('.st-point');
    const cards = panel.querySelectorAll('.st-card');
    const active = (index, state) => {
      points[index].classList.toggle('st-highlight', state);
      cards[index].classList.toggle('st-highlight', state);
    };
    cards.forEach((card, index) => {
      for (const element of [card, points[index]]) {
        element.onmouseenter = element.onfocus = () => active(index, true);
        element.onmouseleave = element.onblur = () => active(index, false);
      }
    });
  }
}
