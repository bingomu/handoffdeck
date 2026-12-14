import { ownerChip } from './channels.js';
import { tr } from './i18n.js';

export const tracks = {
  main: tr('主干 · 先完成', 'Main · first'),
  branch: tr('分支 · 后续迭代', 'Branch · later'),
  unassigned: tr('待归类', 'Unsorted'),
};
export const trackName = (row) =>
  ({ main: tr('主干', 'Main'), branch: tr('分支', 'Branch') })[row.track] || tracks.unassigned;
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
    tr(' 已完成', ' done') +
    (active(rows) ? ' · ' + active(rows) + tr(' 进行中', ' in progress') : '');
  function task(row) {
    const id = html(row.id),
      busy = pending.has(row.id),
      priority = row.priority === '暂缓' ? tr('暂缓', 'On hold') : row.priority;
    return `<div class="map-task ${row.status}" data-map-task="${id}">
      <input class="check" type="checkbox" data-check="${id}" aria-label="${tr('完成：', 'Complete ')}${html(row.title)}" ${row.status === 'done' ? 'checked' : ''} ${busy ? 'disabled' : ''}>
      <div><button class="map-task-name" data-open="${id}">${html(row.title)}</button>
      <div class="map-task-meta">${ownerChip(row)}<span class="map-status tone-${row.status}"><i></i>${states[row.status]}</span>${priority ? '<span>' + html(priority) + '</span>' : ''}</div>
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
          <span class="map-node-progress"><progress max="${core.length}" value="${completed(core)}" aria-label="${html(stage.title)}${tr('主干待办进度', ' main tasks')}"></progress>${summary(core)}</span>
        </button><div class="map-task-list" id="node-${coreKey}" ${coreOpen ? '' : 'hidden'}>${contents(core)}</div>`
            : `<div class="map-node-empty"><strong>${html(stage.title)}</strong><p>${tr('当前筛选下无主干事项', 'No matching main tasks')}</p></div>`
        }
      </div>
      <div class="map-branch-node">${
        later.length
          ? `<button class="map-node-toggle" data-map-toggle="${branchKey}" aria-expanded="${branchOpen}" aria-controls="node-${branchKey}">
        <span class="map-node-top"><span class="branch-label">${tracks.branch}</span><svg aria-hidden="true"><use href="#down"/></svg></span>
        <span class="map-branch-title">${html(stage.branch)}</span><small>${summary(later)}</small>
        </button><div class="map-task-list" id="node-${branchKey}" ${branchOpen ? '' : 'hidden'}>${contents(later)}</div>`
          : `<p class="map-no-branch">${tr('当前筛选下无分支', 'No matching branches')}</p>`
      }</div>
      </section>`;
    })
    .join('');
  const unsorted = items.filter((r) => r.track === 'unassigned');
  const filtered = scope !== 'all' || trackScope !== 'all';
  target.innerHTML = `<div class="map-root">
    <span class="map-root-symbol" aria-hidden="true"><svg><use href="#handoff-mark"/></svg></span>
    <div><h2>${tr('本次交付', 'Current release')}</h2><p>${tr('主干列出优先完成的任务，分支保留后续改进。', 'Complete main tasks first. Use branches for later improvements.')}</p></div>
    <div class="map-root-count"><strong>${completed(main)}<span> / ${main.length}</span></strong><small>${filtered ? tr('当前筛选 · ', 'Filtered · ') : ''}${tr('主干待办已完成', 'Main tasks done')}</small></div>
  </div>
  <div class="map-toolbar"><p>${tr('展开环节查看待办和办理人', 'Expand a stage to see tasks and owners.')}</p><button data-map-expand="${openNodes.length ? 'collapse' : 'main'}">${openNodes.length ? tr('收起全部', 'Collapse all') : tr('展开主干', 'Expand main')}</button></div>
  <div class="map-tree">${rows || `<p class="empty">${tr('当前筛选下没有已归类事项。', 'No assigned workstreams match this filter.')}</p>`}</div>
  ${unsorted.length ? `<section class="map-unsorted"><button class="map-node-toggle" data-map-toggle="unassigned" aria-expanded="${openNodes.includes('unassigned')}" aria-controls="node-unassigned"><span class="map-node-top"><strong>${tracks.unassigned} · ${unsorted.length}${tr(' 项', '')}</strong><svg aria-hidden="true"><use href="#down"/></svg></span><small>${tr('点开事项，可设置主干／分支与所属环节。', 'Open a task to choose a workstream and stage.')}</small></button><div class="map-task-list" id="node-unassigned" ${openNodes.includes('unassigned') ? '' : 'hidden'}>${contents(unsorted)}</div></section>` : ''}
  `;
}
