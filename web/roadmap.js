import { ownerChip } from './channels.js';

export const tracks = { main: '主干 · 先完成', branch: '分支 · 后续迭代', unassigned: '待归类' };
export const trackName = (row) =>
  ({ main: '主干', branch: '分支', unassigned: '待归类' })[row.track] || '待归类';
export function trackBadge(row, html) {
  return (
    '<span class="track-badge track-' +
    html(row.track || 'unassigned') +
    '">' +
    trackName(row) +
    '</span>'
  );
}

// The map is a view of the existing records: task IDs, statuses and edits are shared.
export function renderRoadmap(items, { roadmap, html, states, openNodes, pending, scope, trackScope }) {
  const target = document.querySelector('#roadmapView');
  const main = items.filter((r) => r.track === 'main'),
    branch = items.filter((r) => r.track === 'branch');
  const completed = (rows) => rows.filter((r) => r.status === 'done').length;
  const active = (rows) => rows.filter((r) => r.status === 'active').length;
  const summary = (rows) =>
    completed(rows) +
    ' / ' +
    rows.length +
    ' 已完成' +
    (active(rows) ? ' · ' + active(rows) + ' 进行中' : '');
  function task(row) {
    const id = html(row.id),
      busy = pending.has(row.id);
    return `<div class="map-task ${row.status}" data-map-task="${id}">
      <input class="check" type="checkbox" data-check="${id}" aria-label="完成：${html(row.title)}" ${row.status === 'done' ? 'checked' : ''} ${busy ? 'disabled' : ''}>
      <div><button class="map-task-name" data-open="${id}">${html(row.title)}</button>
      <div class="map-task-meta">${ownerChip(row)}<span class="map-status tone-${row.status}"><i></i>${states[row.status]}</span>${row.priority ? '<span>' + html(row.priority) + '</span>' : ''}</div>
      ${scope === 'mine' && row.human_step ? '<p class="my-step">' + html(row.human_step) + '</p>' : ''}</div></div>`;
  }
  function contents(rows) {
    const order = { active: 0, todo: 1, later: 2, done: 3 };
    return rows
      .slice()
      .sort((a, b) => order[a.status] - order[b.status])
      .map(task)
      .join('');
  }
  const entries = Object.entries(roadmap.stages || {});
  const rows = entries
    .map(([id, stage]) => {
      const core = main.filter((r) => r.stage === id),
        later = branch.filter((r) => r.stage === id);
      if (!core.length && !later.length) return '';
      const coreKey = id + ':main',
        branchKey = id + ':branch',
        coreOpen = openNodes.includes(coreKey),
        branchOpen = openNodes.includes(branchKey);
      return `<section class="map-stage ${id === 'workspace' ? 'foundation' : ''}" aria-label="${html(stage.title)}">
      <div class="map-spine"><span>${html(stage.order)}</span></div>
      <div class="map-main-node ${core.length && completed(core) === core.length ? 'complete' : ''}">
        ${
          core.length
            ? `<button class="map-node-toggle" data-map-toggle="${coreKey}" aria-expanded="${coreOpen}" aria-controls="node-${coreKey}">
          <span class="map-node-top"><strong>${html(stage.title)}</strong><svg aria-hidden="true"><use href="#down"/></svg></span>
          <span class="map-outcome">${html(stage.outcome)}</span>
          <span class="map-node-progress"><progress max="${core.length}" value="${completed(core)}" aria-label="${html(stage.title)}主干待办进度"></progress>${summary(core)}</span>
        </button><div class="map-task-list" id="node-${coreKey}" ${coreOpen ? '' : 'hidden'}>${contents(core)}</div>`
            : `<div class="map-node-empty"><strong>${html(stage.title)}</strong><p>当前筛选下无主干事项</p></div>`
        }
      </div>
      <div class="map-branch-node">${
        later.length
          ? `<button class="map-node-toggle" data-map-toggle="${branchKey}" aria-expanded="${branchOpen}" aria-controls="node-${branchKey}">
        <span class="map-node-top"><span class="branch-label">分支 · 后续迭代</span><svg aria-hidden="true"><use href="#down"/></svg></span>
        <span class="map-branch-title">${html(stage.branch)}</span><small>${summary(later)}</small>
        </button><div class="map-task-list" id="node-${branchKey}" ${branchOpen ? '' : 'hidden'}>${contents(later)}</div>`
          : '<p class="map-no-branch">当前筛选下无分支</p>'
      }</div>
      </section>`;
    })
    .join('');
  const unsorted = items.filter((r) => r.track === 'unassigned');
  const filtered = scope !== 'all' || trackScope !== 'all';
  target.innerHTML = `<div class="map-root">
    <span class="map-root-symbol" aria-hidden="true"><svg><use href="#handoff-mark"/></svg></span>
    <div><h2>本次交付</h2><p>主干列出优先完成的任务，分支保留后续改进。</p></div>
    <div class="map-root-count"><strong>${completed(main)}<span> / ${main.length}</span></strong><small>${filtered ? '当前筛选 · ' : ''}主干待办已完成</small></div>
  </div>
  <div class="map-toolbar"><p>展开环节查看待办和办理人</p><button data-map-expand="${openNodes.length ? 'collapse' : 'main'}">${openNodes.length ? '收起全部' : '展开主干'}</button></div>
  <div class="map-tree">${rows || '<p class="empty">当前筛选下没有已归类事项。</p>'}</div>
  ${unsorted.length ? `<section class="map-unsorted"><button class="map-node-toggle" data-map-toggle="unassigned" aria-expanded="${openNodes.includes('unassigned')}" aria-controls="node-unassigned"><span class="map-node-top"><strong>待归类 · ${unsorted.length} 项</strong><svg aria-hidden="true"><use href="#down"/></svg></span><small>点开事项，可设置主干／分支与所属环节。</small></button><div class="map-task-list" id="node-unassigned" ${openNodes.includes('unassigned') ? '' : 'hidden'}>${contents(unsorted)}</div></section>` : ''}
  `;
}
