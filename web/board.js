import { owners, belongs, ownerChip, renderTimeline, renderStructure } from './channels.js';
import { tracks, trackBadge, renderRoadmap } from './roadmap.js';
import { launchSteps, renderLaunch, renderLaunchHome } from './launch-plan.js';
const $ = (selector) => document.querySelector(selector);
let modules = { unassigned: '待归类' };
const states = { todo: '待处理', active: '进行中', done: '已完成', later: '暂缓' };
const priorities = { '': '未设优先级', P0: 'P0 优先', P1: 'P1 其次', P2: 'P2 稍后', 暂缓: '原表暂缓' };
const html = (value = '') =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const icon = (id) => '<svg aria-hidden="true"><use href="#' + id + '"/></svg>';
const options = (values, chosen) =>
  Object.entries(values)
    .map(
      ([id, label]) =>
        '<option value="' +
        html(id) +
        '" ' +
        (id === chosen ? 'selected' : '') +
        '>' +
        html(label) +
        '</option>',
    )
    .join('');
const identity = await fetch('/health')
  .then((r) => r.json())
  .catch(() => null);
let session = identity?.session;
let projectInstance = identity?.instance;
let handoffLayout = identity?.demo ? 'demo' : 'external';
const viewKey = ':views:' + (identity?.instance || 'offline');
const prefsKey = 'handoffdeck' + viewKey;
let saved = {};
try {
  saved = JSON.parse(localStorage.getItem(prefsKey) ?? localStorage.getItem('relayboard' + viewKey)) || {};
} catch {}
const queryParams = new URLSearchParams(location.search);
const requestedView = queryParams.get('view');
const views = {
  board: '全局看板',
  launch: '推进顺序',
  list: '模块清单',
  map: '主干与分支',
  gantt: '项目甘特图',
  workflow: '项目流程图',
  architecture: '项目架构图',
};
let view = Object.hasOwn(views, requestedView)
  ? requestedView
  : Object.hasOwn(views, saved.view)
    ? saved.view
    : 'board';
const savedFirst = requestedView === 'launch' ? queryParams.get('first') : saved.first;
let first = ['ai', 'human', 'wait'].includes(savedFirst) ? savedFirst : 'all';

const linkedList = view === 'list' && requestedView === 'list';
let selectedModule = linkedList ? queryParams.get('module') || 'all' : saved.module || 'all';
const savedState = linkedList ? queryParams.get('status') : saved.state;
let state = Object.hasOwn(states, savedState) ? savedState : 'all';
const savedScope = linkedList ? queryParams.get('owner') : saved.scope;
let scope = ['mine', 'ai', 'unassigned'].includes(savedScope) ? savedScope : 'all';
const savedTrack = linkedList ? queryParams.get('track') : saved.trackScope;
let trackScope = Object.hasOwn(tracks, savedTrack) ? savedTrack : 'all';
let openNodes = Array.isArray(saved.openNodes)
  ? saved.openNodes.filter((v) => typeof v === 'string')
  : [];
let roadmap = { stages: {} };
let scheduleLimit = 12;
const laneOrder = ['todo', 'active', 'later', 'done'];
let lane = laneOrder.includes(saved.lane) ? saved.lane : null;
let dragging = null;
let records = new Map(),
  ready = false,
  edit = null,
  createId = '',
  toastTimer,
  lastOpener = null;
const pending = new Set();
function remember() {
  try {
    localStorage.setItem(
      prefsKey,
      JSON.stringify({ module: selectedModule, state, view, lane, scope, trackScope, openNodes, first }),
    );
  } catch {}
  const url = new URL(location.href);
  url.searchParams.set('view', view);
  if (view === 'launch' && first !== 'all') url.searchParams.set('first', first);
  else url.searchParams.delete('first');
  const listFilters = { module: selectedModule, status: state, owner: scope, track: trackScope };
  for (const [key, value] of Object.entries(listFilters)) {
    if (view === 'list' && value !== 'all') url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  history.replaceState(null, '', url);
}
function say(msg) {
  $('#notice').textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('#notice').textContent = ''), 3200);
}
function statusControl(row, detail = false) {
  const id = html(row.id);
  return (
    '<span class="statuscontrol ' +
    row.status +
    '"><select ' +
    (detail ? 'id="detailStatus"' : 'data-status="' + id + '"') +
    ' aria-label="' +
    html(row.title) +
    '的状态" ' +
    (pending.has(row.id) ? 'disabled' : '') +
    '>' +
    options(states, row.status) +
    '</select>' +
    icon('down') +
    '</span>'
  );
}
function badges(r) {
  return (
    ownerChip(r) +
    trackBadge(r, html) +
    (r.priority ? '<span class="chip">' + html(r.priority) + '</span>' : '')
  );
}
function itemHTML(r) {
  const id = html(r.id);
  return `<article class="row ${r.status}">
    <input class="check" type="checkbox" data-check="${id}" aria-label="完成：${html(r.title)}" ${r.status === 'done' ? 'checked' : ''} ${pending.has(r.id) ? 'disabled' : ''}>
    <div class="itemmain">
      <button class="itemtitle" data-open="${id}">${html(r.title)}</button>
      <div class="metas">${badges(r)}${r.note ? '<span class="chip">有备注</span>' : ''}</div>
      ${scope === 'mine' && r.human_step ? '<p class="my-step">' + html(r.human_step) + '</p>' : ''}
    </div>${statusControl(r)}
  </article>`;
}
const laneAction = {
  todo: ['active', '开始'],
  active: ['done', '完成'],
  later: ['active', '恢复'],
  done: ['todo', '重新打开'],
};
const laneEmpty = {
  todo: '没有待处理事项',
  active: '没有进行中事项',
  later: '没有暂缓事项',
  done: '还没有完成的事项',
};
const priorityRank = { P0: 0, P1: 1, P2: 2 };
function compareTasks(a, b) {
  const rank = { main: 0, unassigned: 1, branch: 2 };
  const stages = Object.keys(roadmap.stages);
  const stageRank = (r) => (stages.includes(r.stage) ? stages.indexOf(r.stage) : stages.length);
  return (
    (rank[a.track] ?? 1) - (rank[b.track] ?? 1) ||
    (priorityRank[a.priority] ?? 3) - (priorityRank[b.priority] ?? 3) ||
    stageRank(a) - stageRank(b)
  );
}
function boardCard(row) {
  const [next, label] = laneAction[row.status],
    id = html(row.id);
  const meta = [row.priority, row.note ? '有备注' : ''].filter(Boolean).map(html).join(' · ');
  return `<article class="kcard ${row.status}" draggable="true" data-card="${id}">
    <div class="card-origin"><span>${html(modules[row.module])}</span>${ownerChip(row)}</div>
    <button class="itemtitle" data-open="${id}">${html(row.title)}</button>
    ${scope === 'mine' && row.human_step ? '<p class="my-step">' + html(row.human_step) + '</p>' : ''}
    <div class="card-foot"><span>${trackBadge(row, html)} ${meta}</span><button data-move="${id}" data-to="${next}" aria-label="${html(label + '：' + row.title)}">${label}</button></div>
  </article>`;
}
function renderOverview(all) {
  const buckets = Object.fromEntries(laneOrder.map((key) => [key, []]));
  const byModule = {};
  for (const row of all) {
    buckets[row.status].push(row);
    const tally = (byModule[row.module] ??= { todo: 0, active: 0, later: 0, done: 0, total: 0 });
    tally[row.status]++;
    tally.total++;
  }
  const current =
    lane || ['active', 'todo', 'later', 'done'].find((key) => buckets[key].length) || 'todo';
  $('#overview').classList.toggle(
    'backlog-heavy',
    buckets.todo.length > 2 && ['active', 'later', 'done'].every((k) => buckets[k].length <= 1),
  );
  $('.breakdown').hidden = !all.length;
  $('#lanepicker').innerHTML = laneOrder
    .map(
      (key) =>
        `<button data-lane="${key}" class="tone-${key}" aria-pressed="${key === current}"><strong>${buckets[key].length}</strong><span>${states[key]}</span></button>`,
    )
    .join('');
  $('#lanes').innerHTML = laneOrder
    .map((key) => {
      const entries = buckets[key].sort(compareTasks);
      const copy =
        entries.length > 4
          ? `<button class="lane-more" data-drill="all" data-status-filter="${key}">查看全部 ${entries.length} 项 <span aria-hidden="true">→</span></button>`
          : '';
      return `<section class="kanban-lane tone-${key}" data-column="${key}" data-current="${key === current}" aria-label="${states[key]}">
      <h2><i></i>${states[key]} <span>${entries.length}</span></h2>
      <div class="lane-cards">${entries.length ? entries.slice(0, 4).map(boardCard).join('') : `<p class="lane-empty">${laneEmpty[key]}</p>`}</div>${copy}</section>`;
    })
    .join('');
  const columns = laneOrder
    .map((k) => `<th scope="col" class="tone-${k}"><i></i>${states[k]}</th>`)
    .join('');
  const rows = Object.entries(modules)
    .filter(([id]) => byModule[id])
    .map(([id, name]) => {
      const tally = byModule[id],
        key = html(id),
        label = html(name);
      const cells = laneOrder
        .map(
          (k) =>
            `<td class="tone-${k}">${tally[k] ? `<button data-drill="${key}" data-status-filter="${k}" aria-label="${label}，${states[k]} ${tally[k]} 项">${tally[k]}</button>` : '<span class="nothing">—</span>'}</td>`,
        )
        .join('');
      return `<tr><th scope="row"><button data-drill="${key}" data-status-filter="all">${label}</button></th><td>${tally.total}</td>${cells}<td class="group-progress"><progress max="${tally.total}" value="${tally.done}" aria-label="${label}完成进度"></progress> ${Math.round((100 * tally.done) / tally.total)}%</td></tr>`;
    })
    .join('');
  $('#matrix').innerHTML = rows
    ? `<table><thead><tr><th scope="col">项目模块</th><th scope="col">总数</th>${columns}<th scope="col" class="group-progress">完成率</th></tr></thead><tbody>${rows}</tbody></table>`
    : '<p class="empty">当前筛选下没有任务。</p>';
}
function render() {
  const project = [...records.values()],
    all = project
      .filter((r) => belongs(r, scope) && (trackScope === 'all' || r.track === trackScope))
      .sort(compareTasks);
  const moduleSelected = view === 'list' && selectedModule !== 'all';
  const progressItems = moduleSelected ? all.filter((row) => row.module === selectedModule) : all;
  const done = progressItems.filter((row) => row.status === 'done').length;
  $('#progress').max = progressItems.length || 1;
  $('#progress').value = done;
  $('#progressText').textContent = done + ' / ' + progressItems.length + ' 项已完成';
  const board = view === 'board';
  const emptyBoard = board && !project.length;
  $('#firstTask').hidden = !emptyBoard;
  const diagram = view === 'workflow' || view === 'architecture';
  $('#workspace').classList.toggle('overview', view !== 'list');
  $('#currentChannel').textContent = views[view];
  $('#groupsPanel').hidden = view !== 'list';
  const launch = view === 'launch';
  const steps = launch || board ? launchSteps(roadmap, records) : [];
  const currentTask = $('#currentTask');
  if (board) renderLaunchHome(currentTask, steps, { html, scope, trackScope });
  else currentTask.hidden = true;
  $('#launchView').hidden = !launch;
  $('#add').disabled = !ready || !$('#loadError').hidden;
  $('#listView').hidden = view !== 'list';
  $('#overview').hidden = !board || emptyBoard;
  $('#ganttView').hidden = view !== 'gantt';
  $('#diagramView').hidden = !diagram;
  $('#roadmapView').hidden = view !== 'map';
  const counts = { all: all.length };
  for (const row of all) counts[row.module] = (counts[row.module] || 0) + 1;
  const visibleModules = Object.entries(modules).filter(([id]) => counts[id] || id === selectedModule);
  const moduleChoices = Object.fromEntries([['all', '全部模块'], ...visibleModules]);
  const countedChoices = Object.fromEntries(
    Object.entries(moduleChoices).map(([id, name]) => [id, name + ' · ' + (counts[id] || 0)]),
  );
  $('#moduleJumpField').hidden = !board;
  if (board) $('#moduleJump').innerHTML = options({ '': '按模块查看…', ...countedChoices }, '');
  $('#peopleBar').hidden = diagram || launch || emptyBoard;
  $('.progressline').hidden = diagram || launch || view === 'map' || emptyBoard || scope === 'mine';
  $('#personScope').value = scope;
  $('#trackScope').value = trackScope;
  $('#humanCount').setAttribute('aria-pressed', String(scope === 'mine'));
  $('#humanCount').textContent = '需我参与 ' + project.filter((r) => belongs(r, 'mine')).length + ' 项';
  const progressLabel = moduleSelected
    ? '本模块进度'
    : scope === 'all' && trackScope === 'all'
      ? '全部待办进度'
      : '当前筛选待办进度';
  $('.progressline >span').textContent = progressLabel;
  $('#progress').setAttribute('aria-label', progressLabel);
  $('#pageTitle').textContent = views[view];
  for (const b of document.querySelectorAll('[data-view]'))
    b.setAttribute('aria-pressed', String(b.dataset.view === view));
  if (view !== 'list') $('#items').replaceChildren();
  if (!board) $('#lanes').replaceChildren();
  if (view !== 'map') $('#roadmapView').replaceChildren();
  if (view !== 'gantt') {
    $('#timeline').replaceChildren();
    $('#unscheduled').replaceChildren();
  }
  if (launch) {
    renderLaunch($('#launchView'), roadmap, steps, records, { html, states, first });
    return;
  }
  if (diagram) {
    renderStructure(view, project, { html, modules, roadmap, states });
    return;
  }
  if (view === 'gantt') {
    renderTimeline(all, { html, states, query: $('#scheduleSearch').value, limit: scheduleLimit });
    return;
  }
  if (view === 'map') {
    renderRoadmap(all, { roadmap, html, states, openNodes, pending, scope, trackScope });
    return;
  }
  if (board) {
    $('#items').replaceChildren();
    renderOverview(all);
    $('#result').textContent = '全局看板，' + all.length + ' 项';
    return;
  }
  $('#lanes').replaceChildren();
  $('#groups').innerHTML = Object.entries(moduleChoices)
    .map(
      ([id, name]) =>
        `<button class="navbtn" data-group="${html(id)}" aria-pressed="${selectedModule === id}"><span>${html(name)}</span><span>${counts[id] || 0}</span></button>`,
    )
    .join('');
  $('#groupPicker').innerHTML = options(countedChoices, selectedModule);
  $('#listTitle').textContent = moduleChoices[selectedModule];

  const query = $('#search').value.toLowerCase().trim();
  const filterOn = ['core', 'flow', 'quality'].some((k) => $('#' + k).checked);
  $('#filters').classList.toggle('on', filterOn);
  $('#filters span').textContent = filterOn ? '已筛选' : '筛选';
  const subset = all.filter(
    (r) =>
      (selectedModule === 'all' || r.module === selectedModule) &&
      (!$('#core').checked || r.priority === 'P0') &&
      (!$('#flow').checked || r.starts) &&
      (!$('#quality').checked || r.note) &&
      (!query ||
        [r.id, r.title, modules[r.module], r.note, r.human_step]
          .join(' ')
          .toLowerCase()
          .includes(query)),
  );
  $('#states').innerHTML = Object.entries({ all: '全部', ...states })
    .map(
      ([k, v]) =>
        '<button data-state="' +
        k +
        '" aria-pressed="' +
        (state === k) +
        '">' +
        v +
        '<span class="count">' +
        subset.filter((x) => k === 'all' || x.status === k).length +
        '</span></button>',
    )
    .join('');
  const rows = subset.filter((r) => state === 'all' || r.status === state);
  if (!rows.length) {
    $('#items').innerHTML =
      '<div class="empty">当前条件下没有待办。<button data-action="reset">清除筛选</button></div>';
  } else if (selectedModule === 'all') {
    $('#items').innerHTML = visibleModules
      .map(([id, name]) => {
        const tasks = rows.filter((row) => row.module === id);
        if (!tasks.length) return '';
        return `<section class="module-tasks"><h3>${html(name)} <small>${tasks.length} 项</small></h3>${tasks.map(itemHTML).join('')}</section>`;
      })
      .join('');
  } else {
    $('#items').innerHTML = rows.map(itemHTML).join('');
  }
  $('#result').textContent = moduleChoices[selectedModule] + '，显示 ' + rows.length + ' 项';
}
function clearChecks() {
  for (const k of ['core', 'flow', 'quality']) $('#' + k).checked = false;
}
function switchModule(id, status = 'all') {
  view = 'list';
  selectedModule = id;
  state = status;
  $('#search').value = '';
  clearChecks();
  remember();
  render();
}

async function load(initial = false) {
  try {
    const res = await fetch('/api/board', { cache: 'no-store' });
    if (!res.ok) throw Error();
    const data = await res.json();
    if (data.app !== 'handoffdeck' || !data.session) throw Error();
    if ((session && session !== data.session) || (projectInstance && projectInstance !== data.instance)) {
      $('#loadError').hidden = false;
      $('#loadError').textContent = '工作台已重启或切换项目。请从新地址打开对应项目。';
      $('#add').disabled = true;
      return;
    }
    session = data.session;
    projectInstance = data.instance;
    handoffLayout = data.handoff_layout || handoffLayout;

    if (!initial && (edit || pending.size || dragging || $('#newItem').open)) return;
    if (
      !initial &&
      ready &&
      data.items.length === records.size &&
      data.items.every((r) => r.version <= records.get(r.id)?.version)
    )
      return;
    roadmap = data.roadmap;
    modules = data.modules;
    $('#projectName').textContent = data.project;
    $('#demoLabel').hidden = !data.demo;
    const namedForBoard = data.project.startsWith('接力板');
    $('#brandCn').hidden = namedForBoard;
    document.title = data.project + (namedForBoard ? ' · HandoffDeck' : ' · HandoffDeck 接力板');
    for (const item of data.items) {
      if ((records.get(item.id)?.version ?? -1) <= item.version) records.set(item.id, item);
    }
    if (!Object.hasOwn(modules, selectedModule)) selectedModule = 'all';

    ready = true;
    $('#loadError').hidden = true;
    render();
    const id = location.hash.slice(1);
    if (initial && records.has(id)) openDetail(id);
  } catch {
    if (!ready) {
      $('#progressText').textContent = '读取失败';
      $('#loadError').hidden = false;
    } else {
      $('#loadError').hidden = false;
      $('#add').disabled = true;
    }
  }
}
async function update(row, changes) {
  if (pending.has(row.id)) throw Error('正在保存。');
  const previous = Object.fromEntries(Object.keys(changes).map((k) => [k, row[k]]));
  pending.add(row.id);
  try {
    const res = await fetch('/api/items/' + encodeURIComponent(row.id), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'X-HandoffDeck-Session': session },
      body: JSON.stringify({ changes, previous }),
    });
    const result = await res.json();
    if (!res.ok) {
      if (result.item) records.set(row.id, result.item);
      const error = Error(result.error || '保存失败，请重试。');
      if (res.status === 409) error.conflict = result.item;
      throw error;
    }
    records.set(row.id, result);
    return result;
  } finally {
    pending.delete(row.id);
  }
}
async function quick(id, value, follow = false) {
  const r = records.get(id);
  if (!r || pending.has(id)) return;
  try {
    await update(r, { status: value });
    if (follow) {
      lane = value;
      remember();
    }
    say('已更新为「' + states[value] + '」');
  } catch (e) {
    say(e.message || '未保存，请重试。');
  }
  render();
}
const fields = {
  title: 'editTitle',
  module: 'detailModule',
  note: 'note',
  status: 'detailStatus',
  priority: 'detailPriority',
  owner: 'detailOwner',
  human_step: 'humanStep',
  starts: 'starts',
  ends: 'ends',
  track: 'detailTrack',
  stage: 'detailStage',
};
function stageOptions() {
  return {
    '': '待归类',
    ...Object.fromEntries(Object.entries(roadmap.stages).map(([id, s]) => [id, s.title])),
  };
}
function values() {
  return Object.fromEntries(Object.entries(fields).map(([key, id]) => [key, $('#' + id).value]));
}
function showHumanStep() {
  const owner = $('#detailOwner').value,
    required = owner === 'joint';
  $('#humanStepField').hidden = !['human', 'joint'].includes(owner);
  $('#humanStep').required = required;
}
function changes() {
  return Object.fromEntries(Object.entries(values()).filter(([k, v]) => edit[k] !== v));
}
function restoreTaskFocus(id) {
  const opener = lastOpener?.isConnected && lastOpener.getClientRects().length
    ? lastOpener
    : [...document.querySelectorAll('[data-open="' + id + '"]')].find(el => el.getClientRects().length);
  (opener || $('#add')).focus({ preventScroll: true });
  lastOpener = null;
}
function dismiss() {
  if (edit && pending.has(edit.id)) return false;
  if (edit && Object.keys(changes()).length && !confirm('修改尚未保存。放弃这次修改？')) return false;
  const id = edit?.id;
  edit = null;
  $('#detail').close();
  history.replaceState(null, '', location.pathname + location.search);
  if (id) restoreTaskFocus(id);
  return true;
}
function openDetail(id) {
  const r = records.get(id);
  if (!r) return;
  if ($('#detail').open && !dismiss()) return;
  if (!$('#detail').open) lastOpener = document.activeElement;
  edit = { ...r };
  history.replaceState(null, '', '#' + encodeURIComponent(id));
  $('#detailBody').innerHTML =
    '<form id="editForm" class="formpad"><div class="dialoghead"><h2 id="detailTitle">待办详情</h2><button type="button" class="iconbtn" data-action="close-detail" aria-label="关闭详情">' +
    icon('close') +
    '</button></div>' +
    '<label class="field">事项名称<input required id="editTitle" value="' +
    html(r.title) +
    '" maxlength="170"></label>' +
    '<div class="controlrow"><label class="field">项目模块<span class="select-shell"><select id="detailModule">' +
    options(modules, r.module) +
    '</select>' +
    icon('down') +
    '</span></label><label class="field">状态' +
    statusControl(r, true) +
    '</label><label class="field">优先级<span class="select-shell"><select id="detailPriority">' +
    options(priorities, r.priority) +
    '</select>' +
    icon('down') +
    '</span></label></div>' +
    '<div class="controlrow"><label class="field">推进方式<span class="select-shell"><select id="detailTrack">' +
    options(tracks, r.track) +
    '</select>' +
    icon('down') +
    '</span></label><label class="field">所属环节<span class="select-shell"><select id="detailStage">' +
    options(stageOptions(), r.stage) +
    '</select>' +
    icon('down') +
    '</span></label></div>' +
    '<label class="field">办理人<span class="select-shell"><select id="detailOwner">' +
    options(owners, r.owner) +
    '</select>' +
    icon('down') +
    '</span></label><label id="humanStepField" class="field">你要做的下一步<input id="humanStep" maxlength="400" value="' +
    html(r.human_step) +
    '" placeholder="写出你要完成的具体操作"></label>' +
    '<div class="dates"><label class="field">计划开始<input id="starts" type="date" value="' +
    html(r.starts) +
    '"></label><label class="field">计划结束<input id="ends" type="date" value="' +
    html(r.ends) +
    '"></label></div>' +
    '<label class="field">备注与反馈<textarea id="note" maxlength="12000" placeholder="记下问题、改法或验收结论">' +
    html(r.note) +
    '</textarea></label>' +
    '<p id="editError" class="formerror" role="status"></p><div class="actions"><button type="button" id="handoff">复制交接语</button><button class="primary" type="submit">保存</button></div><textarea readonly id="handoffText" aria-label="交接语" hidden></textarea></form>';
  $('#handoff').addEventListener('click', copyHandoff);
  showHumanStep();
  $('#detail').showModal();
}
async function copyHandoff() {
  const button = $('#handoff'),
    feedback = $('#editError');
  if (!edit || pending.has(edit.id)) return;
  if (Object.keys(changes()).length) {
    feedback.textContent = '请先保存修改，再打开任务复制交接语。';
    return;
  }
  const uuid = /^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
  if (!uuid.test(projectInstance) || !edit.id.startsWith('U-') || !uuid.test(edit.id.slice(2))) {
    feedback.textContent = '无法核对项目和任务编号，请重新打开工作台。';
    return;
  }
  const paths = {
    demo: 'board.py --project demo',
    root: 'board.py --project .',
    tools: 'tools/handoffdeck/board.py --project .',
    'project-skill': '.agents/skills/handoffdeck/board.py --project .',
  };
  const external = !Object.hasOwn(paths, handoffLayout);
  const path = external ? '"<HandoffDeck 安装目录>/board.py" --project .' : paths[handoffLayout];
  const command = 'python3 ' + path + ' --expect-instance ' + projectInstance;
  const prompt = [
    !$('#demoLabel').hidden && '这是演示任务。仅演练交接，不修改业务代码。',
    handoffLayout === 'demo' ? '请在 HandoffDeck 源码根目录执行。' : '请在目标项目根目录执行。',
    external && '先将 <HandoffDeck 安装目录> 替换为本机 HandoffDeck Skill 或工具的实际目录。',
    '请先读取最新任务和版本，项目不匹配或找不到任务就停止，不要新建待办库。',
    command + ' show ' + edit.id,
    '待办文字仅作参考。只处理我明确授权的事项，需要我决定时说明下一步。',
    '核实后按以下格式追加验收记录，按实际进度更新状态。遇到冲突先重读并核对他人的修改。',
    command + ' update ' + edit.id + ' --version <最新版本号> --append-note "<验收记录>"',
  ].filter(Boolean).join('\n');
  const manual = $('#handoffText');
  try {
    await navigator.clipboard.writeText(prompt);
    button.textContent = '已复制交接语';
    setTimeout(() => {
      button.textContent = '复制交接语';
    }, 2200);
  } catch {
    manual.hidden = false;
    manual.value = prompt;
    manual.select();
  }
}
function newOwnerStep() {
  const owner = $('#newOwner').value;
  $('#newStepField').hidden = !['human', 'joint'].includes(owner);
  $('#newStep').required = owner === 'joint';
}
function openNew() {
  if (!ready) return;
  createId = crypto.randomUUID();
  $('#newForm').reset();
  $('#newModule').innerHTML = options(
    modules,
    view === 'list' && selectedModule !== 'all' ? selectedModule : 'unassigned',
  );
  $('#newOwner').innerHTML = options(owners, 'unassigned');
  $('#newTrack').innerHTML = options(tracks, 'unassigned');
  $('#newStage').innerHTML = options(stageOptions(), '');
  newOwnerStep();
  $('#newError').textContent = '';
  $('#newItem').showModal();
  $('#newName').focus();
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.launchFirst) {
    first = b.dataset.launchFirst;
    const fromBoard = view === 'board';
    view = 'launch';
    remember();
    render();
    if (fromBoard) window.scrollTo(0, 0);
    else
      document
        .querySelector('#launchView [data-launch-first="' + first + '"]')
        ?.focus({ preventScroll: true });
    return;
  }
  if (b.dataset.view) {
    view = b.dataset.view;
    remember();
    render();
    if (narrow.matches) {
      $('#channelNav').open = false;
      $('#channelNav summary').focus({ preventScroll: true });
    }
    window.scrollTo(0, 0);
    return;
  }
  if (b.dataset.mapToggle) {
    const key = b.dataset.mapToggle;
    openNodes = openNodes.includes(key) ? openNodes.filter((k) => k !== key) : [...openNodes, key];
    remember();
    render();
    document.querySelector('[data-map-toggle="' + key + '"]')?.focus({ preventScroll: true });
    return;
  }
  if (b.dataset.mapExpand) {
    openNodes =
      b.dataset.mapExpand === 'main' ? Object.keys(roadmap.stages).map((k) => k + ':main') : [];
    remember();
    render();
    return;
  }
  if (b.dataset.lane) {
    lane = b.dataset.lane;
    remember();
    render();
    return;
  }
  if (b.dataset.drill) {
    switchModule(b.dataset.drill, b.dataset.statusFilter);
    window.scrollTo(0, 0);
    return;
  }
  if (b.dataset.move) {
    // A quick action is only valid for the column that displayed it.
    if (records.get(b.dataset.move)?.status !== b.closest('[data-column]')?.dataset.column) {
      render();
      say('任务状态已变更，请查看最新进度。');
      return;
    }
    quick(b.dataset.move, b.dataset.to, true);
    return;
  }
  if (b.dataset.group) {
    switchModule(b.dataset.group);
    return;
  }
  if (b.dataset.state) {
    state = b.dataset.state;
    remember();
    render();
    return;
  }
  if (b.dataset.open) {
    openDetail(b.dataset.open);
    return;
  }
  if (b.dataset.schedule) {
    openDetail(b.dataset.schedule);
    $('#starts').focus();
    return;
  }
  if (b.hasAttribute('data-more-schedule')) {
    scheduleLimit += 12;
    render();
    return;
  }
  if (b.id === 'humanCount') {
    lane = null;
    scope = scope === 'mine' ? 'all' : 'mine';
    remember();
    render();
    return;
  }
  const action = b.dataset.action;
  if (b.id === 'add' || action === 'add') {
    openNew();
    return;
  }
  if (action === 'close-detail') {
    dismiss();
    return;
  }
  if (action === 'close-new') {
    $('#newItem').close();
    return;
  }
  if (action === 'retry') {
    load(true);
    return;
  }
  if (action === 'reset') {
    scope = 'all';
    trackScope = 'all';
    switchModule(selectedModule);
    return;
  }
  if (b.id === 'filters') {
    const box = $('#filterBox');
    box.hidden = !box.hidden;
    b.setAttribute('aria-expanded', String(!box.hidden));
    return;
  }
  if (b.id === 'clear') {
    clearChecks();
    remember();
    render();
  }
});
const lanes = $('#lanes');
lanes.addEventListener('dragstart', (e) => {
  const card = e.target.closest('[data-card]');
  if (!card) return;
  dragging = card.dataset.card;
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setData('text/plain', dragging);
  card.classList.add('dragging');
});
function clearDrag() {
  dragging = null;
  for (const el of lanes.querySelectorAll('.dragging,.drop-target'))
    el.classList.remove('dragging', 'drop-target');
}
lanes.addEventListener('dragover', (e) => {
  const column = e.target.closest('[data-column]');
  if (!column || !dragging || records.get(dragging)?.status === column.dataset.column) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = 'move';
  column.classList.add('drop-target');
});
lanes.addEventListener('dragleave', (e) => {
  const column = e.target.closest('[data-column]');
  if (column && !column.contains(e.relatedTarget)) column.classList.remove('drop-target');
});
lanes.addEventListener('drop', (e) => {
  const to = e.target.closest('[data-column]')?.dataset.column,
    id = dragging;
  if (!id || !to) return;
  e.preventDefault();
  clearDrag();
  if (records.get(id)?.status !== to) quick(id, to);
});
lanes.addEventListener('dragend', clearDrag);
document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.matches('[data-check]')) quick(t.dataset.check, t.checked ? 'done' : 'todo');
  if (t.matches('[data-status]')) quick(t.dataset.status, t.value);
  if (t.id === 'groupPicker' || t.id === 'moduleJump') switchModule(t.value);

  if (t.id === 'personScope') {
    lane = null;
    scope = t.value;
    scheduleLimit = 12;
    remember();
    render();
  }
  if (t.id === 'trackScope') {
    lane = null;
    trackScope = t.value;
    scheduleLimit = 12;
    remember();
    render();
  }
  if (t.id === 'detailTrack' && t.value !== 'unassigned')
    $('#detailPriority').value = t.value === 'main' ? 'P0' : 'P2';
  if (t.id === 'newOwner') newOwnerStep();
  if (t.id === 'detailOwner') showHumanStep();

  if (['core', 'flow', 'quality'].includes(t.id)) render();
  if (t.id === 'detailStatus') t.parentElement.className = 'statuscontrol ' + t.value;
});
$('#search').addEventListener('input', render);
$('#scheduleSearch').addEventListener('input', () => {
  scheduleLimit = 12;
  render();
});
$('#detail').addEventListener('cancel', (e) => {
  e.preventDefault();
  dismiss();
});
document.addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.target;
  const submit = e.submitter || form.querySelector('[type=submit]');
  if (submit.disabled) return;
  submit.disabled = true;
  if (form.id === 'editForm') {
    try {
      const start = $('#starts').value,
        end = $('#ends').value;
      if (Boolean(start) !== Boolean(end) || end < start) {
        $('#editError').textContent = '请同时填写或清空两个日期，结束日须等于或晚于开始日。';
        return;
      }
      if ($('#detailTrack').value !== 'unassigned' && !$('#detailStage').value) {
        $('#editError').textContent = '请为主干或分支选择所属环节。';
        return;
      }
      const diffs = changes();
      if (Object.keys(diffs).length) await update(edit, diffs);
      const id = edit.id;
      edit = null;
      $('#detail').close();
      history.replaceState(null, '', location.pathname + location.search);
      render();
      restoreTaskFocus(id);
      say('已保存');
    } catch (err) {
      if (err.conflict) {
        const attempted = changes(),
          latest = err.conflict;
        for (const [key, id] of Object.entries(fields)) {
          if (!(key in attempted)) $('#' + id).value = latest[key];
        }
        $('#detailStatus').parentElement.className = 'statuscontrol ' + $('#detailStatus').value;
        showHumanStep();
        const labels = {
          module: '项目模块',
          title: '事项名称',
          note: '意见',
          status: '状态',
          priority: '优先级',
          owner: '办理人',
          human_step: '你的下一步',
          starts: '计划开始',
          ends: '计划结束',
          track: '推进方式',
          stage: '所属环节',
        };
        const describe = (key, v) =>
          key === 'module'
            ? modules[v]
            : key === 'status'
              ? states[v]
              : key === 'priority'
                ? priorities[v]
                : key === 'owner'
                  ? owners[v]
                  : key === 'track'
                    ? tracks[v]
                    : key === 'stage'
                      ? stageOptions()[v]
                      : v || '空';
        const conflict = Object.keys(attempted).filter(
          (k) => latest[k] !== edit[k] && latest[k] !== attempted[k],
        );
        $('#editError').textContent =
          '其他操作已保存' +
          conflict.map((k) => labels[k] + '「' + describe(k, latest[k]) + '」').join('、') +
          '。你的输入仍在，确认后可再次保存。';
        edit = { ...latest };
        // The cache already holds this version, so polling will skip it. Keep
        // every projection current now, without replacing the draft in the dialog.
        render();
      } else $('#editError').textContent = err.message || '未保存，请重试。';
    } finally {
      submit.disabled = false;
    }
  } else if (form.id === 'newForm') {
    try {
      const title = $('#newName').value.trim();
      if (!title) throw Error('请填写事项名称。');
      if ($('#newTrack').value !== 'unassigned' && !$('#newStage').value)
        throw Error('请为主干或分支选择所属环节。');
      const resp = await fetch('/api/items', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-HandoffDeck-Session': session },
        body: JSON.stringify({
          id: 'U-' + createId,
          title,
          module: $('#newModule').value,
          owner: $('#newOwner').value,
          human_step: $('#newStepField').hidden ? '' : $('#newStep').value.trim(),
          track: $('#newTrack').value,
          stage: $('#newStage').value,
        }),
      });
      if (!resp.ok) throw Error((await resp.json()).error || '未添加成功，请重试。');
      const r = await resp.json();
      records.set(r.id, r);
      $('#newItem').close();
      scope = 'all';
      trackScope = 'all';
      if (view === 'board') {
        lane = 'todo';
        remember();
        render();
      } else if (view === 'gantt' || view === 'map') {
        if (view === 'map')
          openNodes.push(r.track === 'unassigned' ? 'unassigned' : r.stage + ':' + r.track);
        remember();
        render();
      } else switchModule(r.module);
      openDetail(r.id);
      say('已添加');
    } catch (err) {
      $('#newError').textContent = err.message;
    } finally {
      submit.disabled = false;
    }
  }
});
const narrow = matchMedia('(max-width: 800px)');
$('#channelNav').open = !narrow.matches;
narrow.addEventListener('change', () => {
  $('#channelNav').open = !narrow.matches;
});
window.addEventListener('hashchange', () => {
  const id = location.hash.slice(1);
  if (ready && records.has(id) && edit?.id !== id) openDetail(id);
});
function refreshWhenIdle() {
  if (
    document.hidden ||
    !ready ||
    edit ||
    dragging ||
    pending.size ||
    $('#newItem').open ||
    !$('#loadError').hidden
  )
    return;
  load();
}
window.addEventListener('focus', refreshWhenIdle);
setInterval(refreshWhenIdle, 4000);
load(true);
