const dayMs = 86400000;
const stamp = (value) => Date.parse(value + 'T00:00:00Z');
export const owners = { human: '你办理', joint: '共同办理', ai: 'AI 办理', unassigned: '待分配' };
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
    target.innerHTML =
      '<div class="timeline-empty">尚无已排期事项。点下方任务的「排期」，保存起止日期后即可看到时间条。</div>';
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
        const range = r.starts === r.ends ? r.starts : r.starts + ' 至 ' + r.ends;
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
          html(r.title + '，' + range) +
          '" title="' +
          html(range) +
          '"></button></div></div>'
        );
      })
      .join('');
    target.innerHTML =
      '<div class="g-title"><h2>已排期 <small>' +
      planned.length +
      '</small></h2><span>' +
      label(start) +
      ' 至 ' +
      label(start + (days - 1) * dayMs) +
      '</span></div><div class="g-chart"><div class="g-row g-head"><span>事项／计划日期</span><div class="g-axis">' +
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
          '" aria-label="排期：' +
          html(r.title) +
          '">排期</button></div>',
      )
      .join('') || (unscheduled.length ? '没有匹配的事项。' : '全部事项均已排期。');
  if (found.length > limit)
    backlog.innerHTML +=
      '<button class="lane-more" data-more-schedule>再显示 ' +
      Math.min(12, found.length - limit) +
      ' 项</button>';
}

// Derive the two views from project tasks. No code or private project documents are read.
export function renderStructure(view, items, { html, modules, roadmap, states }) {
  const panel = document.querySelector('#diagramView');
  const flow = view === 'workflow';
  const open = new Set(Array.from(panel.querySelectorAll('details[open]'), (d) => d.dataset.group));
  const nodes = flow
    ? [...Object.entries(roadmap.stages), ['', { title: '待归类' }]]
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
      <summary><strong>${html(node.title)}</strong><span>已完成 ${done} / ${rows.length}</span></summary>
      <div class="node-tasks">${links}</div>
    </details></li>`;
  }
  const known = nodes.filter(([key]) => Boolean(key));
  const rest = flow ? section(nodes[nodes.length - 1]) : '';
  const body = known.map(section).join('');
  const title = flow ? '按任务阶段查看交付流程' : '按项目模块查看任务结构';
  const tree = flow
    ? ''
    : `<div class="diagram-root">${html(document.querySelector('#projectName').textContent)}</div>`;
  const content = body
    ? tree + '<ol class="diagram-nodes ' + (flow ? 'flow' : 'architecture') + '">' + body + '</ol>'
    : '';
  panel.innerHTML = items.length
    ? `
    <p class="node-intro">${title}，展开节点可编辑待办。</p>${content}
    ${rest ? '<ul class="diagram-nodes unclassified">' + rest + '</ul>' : ''}
    `
    : '<p class="empty">添加待办并选择环节和模块后，这里会显示项目结构。</p>';
}
