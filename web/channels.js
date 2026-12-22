import { tr } from './i18n.js';

const dayMs = 86400000;
const stamp = (value) => Date.parse(value + 'T00:00:00Z');
export const owners = {
  human: tr('你办理', 'You'),
  joint: tr('共同办理', 'Shared'),
  ai: tr('AI 办理', 'AI'),
  unassigned: tr('待分配', 'Unassigned'),
};
export function belongs(row, scope) {
  return (
    scope === 'all' ||
    (scope === 'mine'
      ? ['human', 'joint'].includes(row.owner) && !['done', 'later'].includes(row.status)
      : row.owner === scope)
  );
}
export function ownerChip(row) {
  const owner = Object.hasOwn(owners, row.owner) ? row.owner : 'unassigned';
  return '<span class="who who-' + owner + '">' + owners[owner] + '</span>';
}
export function renderTimeline(items, { html, states, query, limit }) {
  const target = document.querySelector('#timeline'),
    backlog = document.querySelector('#unscheduled');
  const planned = items
    .filter((r) => r.starts && r.ends)
    .sort((a, b) => a.starts.localeCompare(b.starts) || a.ends.localeCompare(b.ends));
  if (!planned.length) {
    target.innerHTML = `<div class="timeline-empty">${tr(
      '尚无已排期事项。点下方任务的「排期」，保存起止日期后即可看到时间条。',
      'No tasks scheduled. Choose Schedule below and save a start and end date to see a task on the chart.',
    )}</div>`;
  } else {
    const start = stamp(planned[0].starts),
      end = Math.max(...planned.map((r) => stamp(r.ends)));
    const days = Math.max(7, Math.round((end - start) / dayMs) + 1);
    const step = Math.max(1, Math.ceil(days / 4)),
      label = (ts) => new Date(ts).toISOString().slice(0, 10);
    const ticks = [],
      grid = [];
    for (let i = 0; i < days; i += step) {
      const left = (100 * i) / days + '%';
      ticks.push(
        '<span style="left:' +
          left +
          '">' +
          label(start + i * dayMs).slice(days > 300 ? 0 : 5) +
          '</span>',
      );
      if (i) grid.push('<i aria-hidden="true" style="left:' + left + '"></i>');
    }
    const rows = planned
      .map((r) => {
        const left = (100 * (stamp(r.starts) - start)) / (days * dayMs);
        const width = (100 * ((stamp(r.ends) - stamp(r.starts)) / dayMs + 1)) / days;
        const range = r.starts === r.ends ? r.starts : r.starts + tr(' 至 ', ' to ') + r.ends;
        return (
          '<div class="g-row"><button class="g-name" data-open="' +
          html(r.id) +
          '">' +
          html(r.title) +
          '<small>' +
          html(range) +
          ' · ' +
          ownerChip(r) +
          ' · ' +
          states[r.status] +
          '</small></button><div class="g-track">' +
          grid.join('') +
          '<button class="g-bar tone-' +
          r.status +
          '" style="left:' +
          left +
          '%;width:' +
          width +
          '%" data-open="' +
          html(r.id) +
          '" aria-label="' +
          html(r.title + tr('，', ', ') + range) +
          '" title="' +
          html(range) +
          '"></button></div></div>'
        );
      })
      .join('');
    target.innerHTML =
      '<div class="g-title"><h2>' + tr('已排期', 'Scheduled') + ' <small>' +
      planned.length +
      '</small></h2><span>' +
      label(start) +
      tr(' 至 ', ' to ') +
      label(start + (days - 1) * dayMs) +
      '</span></div><div class="g-chart"><div class="g-row g-head"><span>' +
      tr('事项／计划日期', 'Task / dates') + '</span><div class="g-axis">' +
      ticks.join('') +
      '</div></div>' +
      rows +
      '</div>';
  }
  const unscheduled = items.filter((r) => !r.starts);
  document.querySelector('#unscheduledCount').textContent = unscheduled.length;
  const found = unscheduled.filter((r) =>
    (r.id + ' ' + r.title).toLowerCase().includes(query.trim().toLowerCase()),
  );
  backlog.innerHTML =
    found
      .slice(0, limit)
      .map(
        (r) =>
          '<div class="unsched-row"><span>' +
          html(r.title) +
          '</span>' +
          ownerChip(r) +
          '<button data-schedule="' +
          html(r.id) +
          '" aria-label="' + tr('排期：', 'Schedule ') +
          html(r.title) +
          '">' + tr('排期', 'Schedule') + '</button></div>',
      )
      .join('') || (unscheduled.length
        ? tr('没有匹配的事项。', 'No matching tasks.')
        : tr('全部事项均已排期。', 'All tasks are scheduled.'));
  if (found.length > limit) {
    const count = Math.min(12, found.length - limit);
    backlog.innerHTML += `<button class="lane-more" data-more-schedule>${tr(
      `再显示 ${count} 项`, `Show ${count} more`,
    )}</button>`;
  }
}

// Task lists supplement the source map without mapping responsibilities to code.
export function renderStructure(view, items, { html, modules, roadmap, states }) {
  const panel = document.querySelector('#diagramTasks');
  const flow = view === 'workflow';
  const open = new Set(Array.from(panel.querySelectorAll('details[open]'), (d) => d.dataset.group));
  const nodes = flow
    ? [...Object.entries(roadmap.stages), ['', { title: tr('待归类', 'Unsorted') }]]
    : Object.entries(modules).map(([id, title]) => [id, { title }]);
  function section([key, node]) {
    const rows = items.filter((item) => item[flow ? 'stage' : 'module'] === key);
    if (!rows.length) return '';
    const name = view + '-' + key;
    const links = rows
      .map(
        (row) =>
          `<button data-open="${html(row.id)}"><span>${html(row.title)}</span><small class="tone-${html(row.status)}">${html(states[row.status])}</small></button>`,
      )
      .join('');
    const done = rows.filter((row) => row.status === 'done').length;
    return `<li><details data-group="${html(name)}" ${open.has(name) ? 'open' : ''}>
      <summary><strong>${html(node.title)}</strong><span>${tr('已完成', 'Done')} ${done} / ${rows.length}</span></summary>
      <div class="node-tasks">${links}</div>
    </details></li>`;
  }
  const known = nodes.filter(([key]) => Boolean(key));
  const rest = flow ? section(nodes[nodes.length - 1]) : '';
  const body = known.map(section).join('');
  if (!flow) {
    panel.innerHTML = items.length ? `<details data-group="module-tasks" ${open.has('module-tasks') ? 'open' : ''}>
      <summary class="node-intro">${tr('按职责查看待办', 'Tasks by responsibility')} · ${items.length}</summary>
      <ul class="diagram-nodes unclassified">${body}</ul>
    </details>` : '';
    return;
  }
  const title = tr('按任务阶段查看交付流程，展开节点可编辑待办。', 'Expand a stage to review and edit its tasks.');
  const content = body ? '<ol class="diagram-nodes flow">' + body + '</ol>' : '';
  panel.innerHTML = items.length
    ? `
    <p class="node-intro">${title}</p>${content}
    ${rest ? '<ul class="diagram-nodes unclassified">' + rest + '</ul>' : ''}
    `
    : `<p class="empty">${tr(
        '添加待办并选择环节和模块后，这里会显示项目结构。',
        'Add a task and select its stage and module to see it here.',
      )}</p>`;
}
