import { html, icon, send } from './common.js';
import { dependencyMap } from './hub.decisions.js';
import { isEnglish, tr } from './i18n.js';
import { projectArt } from './pathway.js';
import { dispatchTerms, projectLabel, quotaText, reviewList } from './development.js';

const kinds = {
  all: tr('全部', 'All'),
  feature: tr('开发', 'Build'),
  improve: tr('优化', 'Improve'),
  fix: tr('修复', 'Fix'),
  mine: tr('我参与', 'Mine'),
};
const outcomes = {
  launch: tr('推进上线', 'Launch'),
  revenue: tr('促进变现', 'Revenue'),
  experience: tr('改善体验', 'Experience'),
  delivery: tr('完成交付', 'Delivery'),
  support: tr('辅助工作', 'Support'),
  measurement: tr('数据统计', 'Analytics'),
};
const sources = {
  manager: tr('AI 项目经理', 'AI manager'),
  task: tr('项目待办', 'Board task'),
  rule: tr('规则建议', 'Rule-based'),
};
const phases = {
  product: tr('产品体验', 'Product'),
  release: tr('正式上线', 'Launch'),
  sales: tr('成交', 'Sales'),
  delivery: tr('交付', 'Delivery'),
  operate: tr('运营', 'Operations'),
};
const states = {
  ready: tr('可先排队', 'Ready'),
  manual: tr('待我处理', 'My turn'),
  waiting: tr('等待前置', 'Waiting'),
  scheduled: tr('已确认等前置', 'Approved, waiting'),
  active: tr('进行中', 'In progress'),
  later: tr('已暂缓', 'On hold'),
  done: tr('已完成', 'Done'),
};
const owners = { ai: 'AI', human: tr('我', 'Me'), joint: tr('我和 AI', 'Me + AI') };
const stateOf = item => item.state || 'ready';
const kindOf = item => item.state === 'manual' || item.owner === 'human' || item.owner === 'joint' ? 'mine' : item.kind;
// Older managers sent only immediately dispatchable AI tasks. New roadmaps must opt in explicitly.
const canDispatch = item => stateOf(item) === 'ready' && kindOf(item) !== 'mine' &&
  (item.dispatchable === true || (item.state === undefined && item.dispatchable === undefined)) &&
  (item.requires || []).every(dep => dep.state === 'done');
const canSelect = item => item.selectable === undefined ? canDispatch(item)
  : item.selectable === true && item.owner === 'ai' && (canDispatch(item) || item.state === 'waiting');
const canRecord = item => item.can_check === true && item.state === 'manual' &&
  ['human', 'joint'].includes(item.owner) && !item.task_id && (item.requires || []).every(dep => dep.state === 'done');

const heldReasons = new Map([
  ['项目已暂缓，不参与开发派工', 'Project on hold'],
  ['未启用开发派工', 'Development dispatch is off'],
  ['无法核对项目资料，请检查原接力板', 'Could not read the original board'],
  ['暂无新增可派工任务', 'No new tasks available'],
]);
const stale = tr('待复评', 'Needs review');
const criteria = tr('验收标准', 'Acceptance criteria');

function scope(items) {
  const n = new Set(items.map(item => item.instance)).size;
  return tr(`${items.length} 项 · ${n} 个项目`,
    `${items.length} ${items.length === 1 ? 'task' : 'tasks'} · ${n} ${n === 1 ? 'project' : 'projects'}`);
}

function projectGaps(item) {
  if (!item) return '';
  const sections = [
    [tr('上线条件', 'Launch'), item.gaps?.launch],
    [tr('变现条件', 'Revenue'), item.gaps?.revenue],
    [tr('待我拍板', 'Your decision'), item.decision, 'decision'],
  ].filter(([, value]) => value);
  if (!sections.length) return '';
  return `<dl class="backlog-gaps">${sections.map(([label, value, style = '']) =>
    `<div class="${style}"><dt>${label}</dt><dd>${html(value)}</dd></div>`).join('')}</dl>`;
}

function related(label, items) {
  if (!items.length) return '';
  return `<b>${label}</b><ul class="backlog-related">${items.map(item =>
    `<li><button type="button" data-related="${html(item.id)}"><span>${item.order ? '#' + html(item.order) + ' · ' : ''}${states[stateOf(item)]}</span>${html(item.title)}</button></li>`).join('')}</ul>`;
}

function prerequisites(pending, single) {
  if (!pending.length) return '';
  const first = pending[0];
  const prefix = tr('先完成', 'Needs');
  if (single && pending.every(item => item.order)) {
    const links = pending.map(item =>
      `<button type="button" data-related="${html(item.id)}" title="${html(item.title)}"
        aria-label="${prefix} #${html(item.order)} · ${html(item.title)}">#${html(item.order)}</button>`);
    return `<span class="backlog-prereqs">${prefix} ${links.join(' ')}${pending.length === 1 ? ' ' + html(first.title) : ''}</span>`;
  }
  return prefix + ' ' + html(first.title) +
    (pending.length > 1 ? tr(` 等 ${pending.length} 项`, ` + ${pending.length - 1} more`) : '');
}

function taskRow(item, projects, gaps, steps, next, single, allowCheck) {
  const name = projectLabel(item, projects);
  const { evidence = [], factors = [] } = item;
  const outcome = outcomes[item.outcome];
  const origin = kindOf(item) === 'mine' ? owners[item.owner] : kinds[item.kind];
  const score = Math.max(0, Math.min(100, Number(item.score) || 0));
  const state = stateOf(item);
  const selectable = canSelect(item);
  const ready = selectable && canDispatch(item);
  const tag = ready ? 'label' : 'div';
  const requires = (item.requires || []).map(dep => steps.get(dep.id) || dep);
  const pending = requires.filter(dep => dep.state !== 'done');
  const linked = item.task_id && !ready && state !== 'done';
  const waiting = (state === 'waiting' || state === 'scheduled') && pending.length;
  const step = item.order ? `#${html(item.order)}` : '';
  const identity = single && step ? `<span class="backlog-step">${step}</span>` : projectArt(item);
  const phase = phases[item.phase];
  const caption = single && step ? phase : name;
  const detail = single && step ? origin : [phase, origin].filter(Boolean).join(' · ');
  const blockedBy = waiting ? prerequisites(pending, single) : '';
  const title = selectable && !ready
    ? `<label for="pick-${html(item.id)}">${html(item.title)}</label>` : html(item.title);
  return `<li class="backlog-row" data-step-id="${html(item.id)}" data-state="${html(state)}" tabindex="-1">
    <${tag} class="backlog-main">
      ${selectable ? `<input type="checkbox" autocomplete="off" id="pick-${html(item.id)}" data-backlog-task="${html(item.id)}" aria-label="${name} · ${html(item.title)}">` :
        `<span class="backlog-marker" aria-hidden="true">${state === 'done' ? '✓' : state === 'manual' ? icon('pencil') : ''}</span>`}
      <span class="backlog-project">${identity}<span>${caption}<small>${detail}${item.outdated ? `<em>${stale}</em>` : ''}</small></span></span>
      <span class="backlog-task">
        <strong><span class="backlog-type ${html(ready ? item.outcome || item.kind : state)}">${ready ? outcome || kinds[item.kind] : states[state]}</span>${title}</strong>
        <span>${blockedBy || html(item.reason)}</span>
        ${linked ? `<button type="button" data-project="${html(item.instance)}" data-visit="launch" data-id="${html(item.task_id)}">
          ${tr('在项目接力板更新进度', 'Update progress on the project board')} ${icon('arrow')}</button>` : ''}
      </span>
      <span class="backlog-priority ${html(item.priority)}">
        <span>${html(item.priority)}</span><b>${score}</b>
        <span role="meter" aria-label="${tr('优先级分数', 'Priority score')}" aria-valuenow="${score}" style="--score:${score}%"></span>
      </span>
    </${tag}>
    ${canRecord(item) ? `<button type="button" data-milestone="${html(item.id)}" aria-haspopup="dialog" ${allowCheck ? '' : 'disabled'}>${tr('记录完成', 'Mark done')}</button>` : ''}
    <details>
      <summary>${tr('依据与验收', 'Why & criteria')}<span class="sr"> · ${name} · ${html(item.title)}</span>${icon('down')}
        ${next.length ? `<span class="backlog-next">${tr(`后续 ${next.length} 项`, `${next.length} next`)}</span>` : ''}
      </summary>
      <div class="backlog-proof">
        ${(requires.length || next.length) ? `<button type="button" data-map-id="${html(item.id)}">${tr('查看决策地图', 'View decision map')} →</button>` : ''}
        ${related(tr('前置任务', 'Prerequisites'), requires)}
        ${related(tr('后续任务', 'Next steps'), next)}
        ${waiting ? `<b>${tr('原因', 'Reason')}</b><p>${html(item.reason)}</p>` : ''}
        <b>${tr('任务来源', 'Source')}</b><p>${[sources[item.source], owners[item.owner], outcome].filter(Boolean).join(' · ')}</p>
        ${gaps}
        ${factors.length ? `<b>${tr('为什么排在这里', 'How this ranks')}</b><div class="backlog-factors">${factors.map(f => `<span>${html(f)}</span>`).join('')}</div>` : ''}
        ${evidence.length ? `<b>${tr('项目依据', 'Evidence')}</b><ul>${evidence.map(e => `<li>${html(e)}</li>`).join('')}</ul>` : ''}
        <b>${criteria}</b><p>${html(item.criteria)}</p>
      </div>
    </details>
  </li>`;
}

function heldProjects(held, projects) {
  if (!held.length) return '';
  return `<details class="backlog-held">
    <summary>${tr('暂不能派工', 'Not ready for dispatch')} · ${held.length} ${icon('down')}</summary>
    <ul>${held.map(p => `<li><strong>${projectLabel(p, projects)}</strong>${html((isEnglish && heldReasons.get(p.reason)) || p.reason)}${projectGaps(p)}</li>`).join('')}</ul>
  </details>`;
}

function breakdown(items) {
  const ready = items.filter(canDispatch).length;
  const wait = items.length - ready;
  return tr(`可先排队 ${ready} · 等待前置 ${wait}`, `Ready ${ready} · Waiting ${wait}`);
}

// Include prerequisites hidden by filters, without adding them to the user's selection.
function blockers(items, steps) {
  const pending = [...items];
  const seen = new Set(items.map(i => i.id));
  const missing = [], manual = [], held = [];
  while (pending.length) {
    for (const dep of pending.pop().requires || []) {
      if (seen.has(dep.id)) continue;
      seen.add(dep.id);
      const step = steps.get(dep.id) || dep;
      if (step.state === 'done') continue;
      if (canSelect(step)) missing.push(step);
      else if (step.state === 'later') held.push(step);
      else if (step.state === 'manual' || (step.state === 'waiting' && step.owner !== 'ai')) manual.push(step);
      pending.push(step);
    }
  }
  return [
    [tr('未勾选的前置任务，不会自动派工', 'Unselected prerequisites stay unapproved'), missing],
    [tr('需要你参与的前置事项', 'Prerequisites that need you'), manual],
    [tr('已暂缓的前置任务', 'Prerequisites on hold'), held],
  ].filter(([, rows]) => rows.length).map(([label, rows]) =>
    `<details class="backlog-blockers"><summary>${label} · ${rows.length}</summary>
      <ul>${rows.map(row => `<li>${html(row.project)} · ${html(row.title)}</li>`).join('')}</ul>
    </details>`).join('');
}

function confirmation(items, projects, listing) {
  const steps = new Map(listing.items.map(item => [item.id, item]));
  return `<section class="dev-dialog backlog-review">
    <h3 tabindex="-1">${scope(items)}</h3>
    <p class="backlog-breakdown">${breakdown(items)}</p>
    <p>${tr('只安排本次勾选的任务。前置任务验收通过后，自动按优先级继续。', 'Only selected tasks are approved. They run by priority when all prerequisites pass. Independent work continues.')}</p>
    ${blockers(items, steps)}
    ${reviewList(items, item => `<li>
      <div>${projectArt(item)}<b>${projectLabel(item, projects)}</b><span>· ${html(item.priority)}</span>
        <span class="backlog-type ${stateOf(item)}">${states[stateOf(item)]}</span></div>
      <strong>${html(item.title)}</strong>
      ${canDispatch(item) ? '' : `<p class="backlog-deps">${tr('先完成', 'Needs')}　${(item.requires || [])
        .filter(dep => dep.state !== 'done').map(dep => html(dep.title)).join(tr('、', ', '))}</p>`}
      ${item.outdated ? `<p class="backlog-warning">${tr('项目资料有变化，这条建议待复评。', 'Project details have changed. This suggestion needs review.')}</p>` : ''}<p>${criteria}　${html(item.criteria)}</p>
    </li>`)}
    ${dispatchTerms(listing.quota, items)}
    <p role="alert" class="formerror"></p>
    <div class="actions">
      <button type="button" data-close>${tr('返回修改', 'Back')}</button>
      <button type="button" class="primary" data-backlog-confirm>${tr(`确认派工 · ${items.length} 项`, `Approve ${items.length}`)}</button>
    </div>
  </section>`;
}

export function createBacklog({ panel, search, dialog, modal, say, session, activity }) {
  const request = body => send('/api/development', session(), body);
  const active = () => panel.classList.contains('backlog');
  const selected = new Set();
  let listing, projects, visible, signature, error, busy = false, submitting = false;
  const map = { id: '', open: false, simulate: false };
  let mapScope = '', linkToMap = false;
  let requestedMap = new URLSearchParams(location.search).get('map');
  let project = '', kind = 'all', state = '', query = '', targetId = '';
  const chosen = () => listing.items.filter(item => canSelect(item) && selected.has(item.id));

  function update() {
    const batch = chosen();
    const hidden = batch.length - visible.filter(item => selected.has(item.id)).length;
    for (const box of panel.querySelectorAll('[data-backlog-task]')) {
      box.checked = selected.has(box.dataset.backlogTask);
    }
    const all = panel.querySelector('[data-backlog-all]');
    if (all) {
      const count = batch.length - hidden;
      all.checked = count === visible.filter(canSelect).length;
      all.indeterminate = count > 0 && !all.checked;
    }
    panel.querySelector('[data-backlog-plan]').textContent = batch.length ? breakdown(batch) :
      tr('未确认时不会开发或测试', 'No coding or tests before approval');
    panel.querySelector('[data-backlog-count]').textContent = batch.length
      ? tr('已选 ', 'Selected ') + scope(batch) +
        (hidden ? tr(` · 含筛选外 ${hidden} 项`, ` · ${hidden} outside filters`) : '')
      : tr('勾选后核对范围，确认才派工', 'Select tasks, then confirm');
    panel.querySelector('.backlog-selection').hidden = !batch.length && !visible.some(canSelect);
    panel.querySelector('[data-backlog-clear]').hidden = !batch.length;
    panel.querySelector('[data-backlog-review]').disabled =
      !batch.length || !!error || !listing.online || listing.paused || !listing.token;
  }

  function render() {
    if (!listing) {
      panel.innerHTML = error
        ? `<p role="alert">${html(error)} <button data-backlog-refresh>${tr('重试', 'Retry')}</button></p>`
        : `<p role="status">${tr('正在读取项目与待办…', 'Reading project boards…')}</p>`;
      return;
    }
    const { items, held, quota, paused, online } = listing;
    const focused = document.activeElement;
    if (requestedMap) {
      const entry = items.find(t => t.id === requestedMap);
      requestedMap = null;
      if (entry) {
        targetId = entry.id;
        project = entry.instance;
        linkToMap = true;
      }
    }
    const mapKey = JSON.stringify([project, query]);
    map.open = panel.querySelector('.dm')?.open ?? map.open;
    if (mapScope !== mapKey || targetId) {
      mapScope = mapKey;
      map.id = targetId;
      map.simulate = false;
      if (targetId) map.open = linkToMap;
    }
    if (!items.some(t => t.id === map.id)) { map.id = ''; map.simulate = false; }
    const focusId = focused.closest('.backlog-row')?.dataset.stepId;
    const opened = new Set([...panel.querySelectorAll('.backlog-row:has(details[open])')].map(row => row.dataset.stepId));
    const showHeld = project || (panel.querySelector('.backlog-held')?.open ?? !items.length);
    projects = [...new Map([...items, ...held].map(p => [p.instance, p])).values()];
    const reviews = new Map(items.filter(p => p.gaps || p.decision).map(p => [p.instance, p]));
    const unavailable = project && !projects.some(p => p.instance === project);
    // Resolve links against the complete roadmap. Filters never change dependency order or eligibility.
    const steps = new Map(items.map(t => [t.id, t]));
    const successors = new Map();
    for (const item of items) {
      for (const dep of item.requires || []) {
        if (!successors.has(dep.id)) successors.set(dep.id, []);
        successors.get(dep.id).push(item);
      }
    }
    const scoped = items.filter(item => {
      if (project && item.instance !== project) return false;
      const review = reviews.get(item.instance);
      return !query || [item.title, item.project, item.reason, item.criteria, outcomes[item.outcome], phases[item.phase],
        review?.gaps?.launch, review?.gaps?.revenue, review?.decision, ...(item.evidence || [])]
        .join(' ').toLowerCase().includes(query);
    });
    const matches = state === 'selectable' ? scoped.filter(canSelect)
      : scoped.filter(item => !state || stateOf(item) === state);
    visible = kind === 'all' ? matches : matches.filter(item => kindOf(item) === kind);
    const types = Object.entries(kinds).map(([key, label]) => [
      key, label, key === 'all' ? matches.length : matches.filter(t => kindOf(t) === key).length,
    ]).filter(([key, , count]) => count || kind === key || key === 'all');
    const counts = Object.fromEntries(Object.keys(states).map(key => [key, scoped.filter(item => stateOf(item) === key).length]));
    const selectable = scoped.filter(canSelect).length;
    const offered = visible.filter(canSelect);
    const needsMe = counts.manual;
    const summary = project || query ? tr(`共 ${scoped.length} 项`, `${scoped.length} total`) : scope(items);
    const status = paused ? tr('派工已暂停，请在今日重点恢复', 'Resume dispatch in Today')
      : !online ? tr('派工离线，请先启动本机项目经理', 'Dispatcher offline. Start the local manager.')
      : quotaText(quota);
    const empty = items.length ? tr('没有符合筛选条件的任务。', 'No matching tasks.')
      : tr('暂无可派发的任务。', 'No tasks ready to dispatch.');
    panel.innerHTML = `<div class="backlog-overview">
      <strong>${summary}</strong>
      <span>${tr(`${selectable} 项可勾选 · ${needsMe} 项待我处理`, `${selectable} selectable · ${needsMe} need me`)}</span>
      <span>${tr('按前置关系和优先级排序', 'Prerequisites first, then priority')}</span>
      <span class="backlog-service">${html(status)}</span>
    </div>
    ${error ? `<p role="alert">${html(error)} <button data-backlog-refresh>${tr('重试', 'Retry')}</button></p>` : ''}
    ${heldProjects(held.filter(p => !project || p.instance === project), projects)}
    <section class="backlog-board">
      <div class="backlog-filters" ${!items.length ? 'hidden' : ''}>
        <span class="select-shell">
          <select id="backlogProject" aria-label="${tr('按项目筛选', 'Filter by project')}">
            <option value="">${tr('全部项目', 'All projects')}</option>
            ${unavailable ? `<option value="${html(project)}" selected>${tr('所选项目不可用', 'Project unavailable')}</option>` : ''}
            ${projects.map(p => `<option value="${html(p.instance)}" ${project === p.instance ? 'selected' : ''}>${projectLabel(p, projects)}</option>`).join('')}
          </select>${icon('down')}
        </span>
        <span class="select-shell">
          <select id="backlogState" aria-label="${tr('按状态筛选', 'Filter by status')}">
            <option value="">${tr('全部状态', 'All statuses')}</option>
            ${selectable || state === 'selectable' ? `<option value="selectable" ${state === 'selectable' ? 'selected' : ''}>${tr('可勾选', 'Selectable')} · ${selectable}</option>` : ''}
            ${Object.entries(states).filter(([key]) => counts[key] || key === state).map(([key, name]) =>
              `<option value="${key}" ${state === key ? 'selected' : ''}>${name} · ${counts[key]}</option>`).join('')}
          </select>${icon('down')}
        </span>
        <div role="group" aria-label="${tr('按类型筛选', 'Filter by type')}">
          ${types.map(([key, label, count]) =>
            `<button data-backlog-kind="${key}" aria-pressed="${key === kind}">${label}<span>${count}</span></button>`).join('')}
        </div>
      </div>
      ${projectGaps(reviews.get(project))}
      ${dependencyMap(scoped, steps, successors, map, states, owners)}
      ${offered.length ? `<div class="backlog-bulk">
        <label><input type="checkbox" data-backlog-all autocomplete="off">
          ${tr(`全选当前 ${offered.length} 项`, `Select all ${offered.length} here`)}</label>
        <span>${breakdown(offered)}</span>
      </div>` : ''}
      ${visible.length ? `<ol class="backlog-list">${visible.map(item =>
        taskRow(item, projects, project ? '' : projectGaps(reviews.get(item.instance)), steps,
          successors.get(item.id) || [], !!project, !error && listing.token)).join('')}</ol>`
        : `<p class="empty">${empty} ${items.length ? `<button data-backlog-reset>${tr('清除筛选', 'Clear filters')}</button>` : ''}</p>`}
    </section>
    <div class="backlog-selection" ${!items.length ? 'hidden' : ''}>
      <div><strong aria-live="polite" data-backlog-count></strong>
        <small data-backlog-plan></small>
      </div>
      <button type="button" data-backlog-clear>${tr('清空', 'Clear')}</button>
      <button type="button" data-backlog-review aria-haspopup="dialog" class="primary" disabled>${tr('核对范围', 'Review scope')}${icon('arrow')}</button>
    </div>`;
    if (showHeld) panel.querySelector('.backlog-held')?.setAttribute('open', '');
    update();
    for (const row of panel.querySelectorAll('.backlog-row')) {
      const id = row.dataset.stepId;
      if (opened.has(id)) row.querySelector('details').open = true;
      if (id === focusId) {
        const selector = focused.matches('summary') ? 'summary' : focused.matches('[data-milestone]') ? '[data-milestone]' : 'input';
        (row.querySelector(selector) || row).focus({ preventScroll: true });
      }
    }
    if (targetId && visible.some(item => item.id === targetId)) {
      if (linkToMap && panel.querySelector('.dm [data-map-pick]')?.value === targetId) centerMap(targetId);
      else jumpTo(targetId);
      targetId = '';
    }
  }

  async function refresh() {
    if (!active() || busy || dialog.open || !session()) return;
    busy = true;
    try {
      const next = await request({ action: 'backlog' });
      if (!active() || dialog.open) return;
      // A fresh token alone never needs a redraw. Preserve only exact proposals across revisions.
      const signatureNext = JSON.stringify([next.items, next.held, quotaText(next.quota), next.online, next.paused]);
      if (listing && signatureNext === signature && !error) {
        listing = next;
        return;
      }
      const current = new Map(next.items.map(item => [item.id, JSON.stringify(item)]));
      const before = selected.size;
      for (const item of listing?.items || [])
        if (current.get(item.id) !== JSON.stringify(item)) selected.delete(item.id);
      if (before > selected.size) say(tr('有任务已更新或移除，已取消对应勾选。', 'Changed or removed tasks were deselected.'));
      signature = signatureNext;
      listing = next;
      error = '';
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
    if (active() && !dialog.open) render();
  }

  panel.addEventListener('toggle', event => {
    if (!active() || !event.target.matches('.dm')) return;
    const url = new URL(location.href);
    if (event.target.open) url.searchParams.set('map', event.target.querySelector('select').value);
    else url.searchParams.delete('map');
    history.replaceState(null, '', url);
  }, true);

  function centerMap(id) {
    const graph = panel.querySelector('.dm');
    if (!graph) return jumpTo(id);
    map.id = id;
    graph.open = true;
    const next = graph.querySelector('[data-map-pick]');
    next.focus({ preventScroll: true });
    graph.scrollIntoView({ block: 'start' });
  }
  function selectMap(id) {
    map.id = id;
    map.simulate = false;
    render();
    centerMap(id);
  }
  function jumpTo(id) {
    const step = listing.items.find(item => item.id === id);
    if (!step) return;
    if (!visible.includes(step)) {
      project = step.instance;
      query = search.value = state = '';
      kind = 'all';
      render();
      say(tr('已显示该项目的完整清单。', 'Showing the full project roadmap.'));
    }
    const target = panel.querySelector(`[data-step-id="${CSS.escape(id)}"]`);
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: 'center' });
  }

  function record(id) {
    const item = listing.items.find(t => t.id === id);
    if (!item || !canRecord(item) || error || !listing.token) return;
    const { token } = listing;
    modal(`<section class="dev-dialog backlog-check">
      <h3>${projectLabel(item, projects)}</h3>
      <strong>${html(item.title)}</strong>
      <p>${criteria}　${html(item.criteria)}</p>
      <label class="field">${tr('完成依据', 'Evidence of completion')}
        <input required name="evidence" maxlength="160" autocomplete="off" aria-describedby="evidenceHelp">
      </label>
      <p id="evidenceHelp">${tr('请简述实际结果，勿填个人信息、链接或密钥。仅在总览记录进度。已确认的后续任务满足条件后会自动执行。', 'Describe the result without personal details, links or secrets. This updates the roadmap. Approved work will proceed when ready.')}</p>
      <p role="alert" class="formerror"></p>
      <div class="actions">
        <button type="button" data-close>${tr('取消', 'Cancel')}</button>
        <button type="button" class="primary" data-save-milestone disabled>${tr('确认已完成', 'Confirm completion')}</button>
      </div>
    </section>`, tr('记录已完成的事项', 'Record a completed step'));
    const input = dialog.querySelector('[name=evidence]');
    const save = dialog.querySelector('[data-save-milestone]');
    input.oninput = () => { save.disabled = !input.value.trim(); };
    input.focus();
    save.onclick = async () => {
      const evidence = input.value.trim();
      if (submitting || !evidence || save.disabled) return;
      submitting = dialog.inert = true;
      try {
        await request({ action: 'milestone', token, id, evidence });
      } catch (err) {
        dialog.querySelector('.formerror').textContent = err.message;
        dialog.addEventListener('close', refresh, { once: true });
        return;
      } finally {
        submitting = dialog.inert = false;
      }
      dialog.close();
      say(tr('已记录完成。已确认的后续任务会在条件满足后继续。', 'Marked done. Approved work will proceed when ready.'));
      await refresh();
    };
  }

  function review() {
    const items = chosen();
    if (!items.length || !listing.online || listing.paused || error) return;
    const body = { action: 'approve', token: listing.token, ids: items.map(item => item.id) };
    modal(confirmation(items, projects, listing), tr('核对派工范围', 'Review selected work'));
    dialog.querySelector('h3').focus();
    const button = dialog.querySelector('[data-backlog-confirm]');
    button.onclick = async () => {
      if (submitting || button.disabled) return;
      submitting = dialog.inert = true;
      button.textContent = tr('正在提交…', 'Submitting…');
      button.disabled = true;
      let result;
      try {
        result = await request(body);
      } catch (err) {
        selected.clear();
        const message = err.data ? err.message : tr('未收到回执，请先核对开发记录。', 'No receipt. Check Activity before retrying.');
        dialog.querySelector('.formerror').textContent = message;
        button.hidden = true;
        dialog.querySelector('.actions [data-close]').textContent = tr('返回清单', 'Back to list');
        dialog.addEventListener('close', () => {
          if (active()) {
            update();
            refresh();
          }
        }, { once: true });
        return;
      } finally {
        submitting = dialog.inert = false;
      }
      selected.clear();
      listing = signature = null;
      kind = 'all';
      state = project = '';
      dialog.close();
      activity(result);
      say(tr(`已确认 ${items.length} 项，进度见开发记录。`, `${items.length} confirmed. Check Activity for progress.`));
    };
  }

  dialog.addEventListener('cancel', event => { if (submitting) event.preventDefault(); });
  panel.addEventListener('change', event => {
    const input = event.target;
    if (input.matches('[data-map-pick]')) return selectMap(input.value);
    if (input.id === 'backlogProject' || input.id === 'backlogState') {
      if (input.id === 'backlogProject') project = input.value;
      else state = input.value;
      kind = 'all';
      render();
      panel.querySelector('#' + input.id).focus({ preventScroll: true });
    } else if (input.matches('[data-backlog-all]')) {
      for (const item of visible.filter(canSelect)) {
        if (input.checked) selected.add(item.id);
        else selected.delete(item.id);
      }
      update();
    } else if (input.matches('[data-backlog-task]')) {
      if (input.checked) selected.add(input.dataset.backlogTask);
      else selected.delete(input.dataset.backlogTask);
      update();
    }
  });
  panel.addEventListener('click', event => {
    if (!active()) return;
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.mapId) return selectMap(button.dataset.mapId);
    if (button.hasAttribute('data-simulate')) {
      map.id = panel.querySelector('[data-map-pick]').value;
      map.simulate = !map.simulate;
      render();
      panel.querySelector('[data-simulate]')?.focus({ preventScroll: true });
      return;
    }
    if (button.dataset.related) jumpTo(button.dataset.related);
    else if (button.dataset.milestone) record(button.dataset.milestone);
    else if (button.dataset.backlogKind) {
      kind = button.dataset.backlogKind;
      render();
      panel.querySelector('[data-backlog-kind][aria-pressed=true]').focus({ preventScroll: true });
    } else if (button.matches('[data-backlog-clear]')) {
      selected.clear();
      update();
    } else if (button.matches('[data-backlog-reset]')) {
      state = project = search.value = query = '';
      kind = 'all';
      render();
    } else if (button.matches('[data-backlog-review]')) review();
    else if (button.matches('[data-backlog-refresh]')) refresh();
  });
  return {
    refresh,
    filterProject(instance, target = '', showMap = false) {
      linkToMap = showMap;
      targetId = target;
      if (active()) query = null;
      state = '';
      project = instance;
      kind = 'all';
    },
    show(q) {
      if (active() && query === q) return;
      panel.className = 'backlog';
      query = q;
      render();
    },
  };
}
