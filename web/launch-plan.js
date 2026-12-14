import { owners } from './channels.js';
import { tr } from './i18n.js';

const filters = {
  all: tr('全部待办', 'All open'),
  ai: owners.ai,
  human: tr('需要我参与', 'Needs me'),
  wait: owners.unassigned,
};
const trackRank = { main: 0, unassigned: 1, branch: 2 };

function group(row) {
  if (row.owner === 'joint' || row.owner === 'human') return 'human';
  return row.owner === 'ai' ? 'ai' : 'wait';
}

function activeTask(row) {
  return row.status === 'todo' || row.status === 'active';
}

// Stages guide the reading order. They do not impose task dependencies.
export function launchSteps(roadmap, records) {
  const stages = Object.entries(roadmap.stages).sort(([, a], [, b]) => a.order - b.order);
  const byId = new Map(stages.map(([id, stage]) => [id, { ...stage, items: [] }]));
  const other = { title: tr('待归类', 'Unsorted'), items: [] };
  for (const row of records.values()) (byId.get(row.stage) || other).items.push(row);
  const steps = [...byId.values(), other].filter((step) => step.items.length);
  for (const step of steps) {
    step.items.sort(
      (a, b) =>
        Number(b.status === 'active') - Number(a.status === 'active') ||
        trackRank[a.track] - trackRank[b.track] ||
        (a.priority || 'Z').localeCompare(b.priority || 'Z'),
    );
  }
  return steps;
}

function nextAction(row, html, className) {
  if (group(row) !== 'human' || !row.human_step || !activeTask(row)) return '';
  return `<p class="${className}">${tr('你的下一步', 'Your next step')} · ${html(row.human_step)}</p>`;
}

export function renderLaunchHome(panel, steps, { html, scope, trackScope }) {
  const first = { mine: 'human', ai: 'ai', unassigned: 'wait' }[scope] || 'all';
  for (const step of steps) {
    const row = step.items.find(
      (item) =>
        activeTask(item) &&
        (first === 'all' || group(item) === first) &&
        (trackScope === 'all' || item.track === trackScope),
    );
    if (!row) continue;
    const label = row.status === 'active' ? tr('进行中', 'In progress') : tr('下一项', 'Up next');
    panel.hidden = false;
    panel.innerHTML = `<div>
      <p class="next-label">${label} · ${html(step.title)} · ${owners[row.owner]}</p>
      <h2><button class="launch-next-title" data-open="${html(row.id)}">${html(row.title)}</button></h2>
      ${nextAction(row, html, 'next-instruction')}
    </div><button class="primary" data-launch-first="${first}">${tr('查看推进顺序', 'View next steps')} →</button>`;
    return;
  }
  panel.hidden = true;
  panel.replaceChildren();
}

export function renderLaunch(target, roadmap, steps, records, { html, states, first }) {
  if (!steps.length) {
    target.innerHTML = `<p class="empty">${tr(
      '还没有待办。添加任务后，可以在这里按阶段查看。',
      'Add a task to see your next steps by stage.',
    )}</p>`;
    return;
  }
  const rows = steps.flatMap((step) => step.items);
  const current = rows.filter(activeTask);
  const counts = { all: current.length, ai: 0, human: 0, wait: 0 };
  for (const row of current) counts[group(row)]++;
  const buttons = Object.entries(filters)
    .map(
      ([key, label]) =>
        `<button data-launch-first="${key}" aria-pressed="${key === first}">${label} <span>${counts[key]}</span></button>`,
    )
    .join('');

  function task(row) {
    return `<li class="launch-task" data-launch-task="${html(row.id)}">
      <div class="launch-task-head">
        <button class="launch-task-title" data-open="${html(row.id)}">${html(row.title)}</button>
        <span class="launch-meta"><span class="launch-role role-${group(row)}">${owners[row.owner]}</span>
          <small>${html(states[row.status])}</small></span>
      </div>${nextAction(row, html, 'launch-action')}
    </li>`;
  }
  const sections = steps
    .map((step) => {
      const shown = step.items.filter(
        (row) => activeTask(row) && (first === 'all' || group(row) === first),
      );
      if (!shown.length) return '';
      const number = step.order == null ? '' : `<span>${html(step.order)}</span>`;
      return `<section class="launch-stage"><h2>${number}${html(step.title)}</h2>
      <ul class="launch-tasks">${shown.map(task).join('')}</ul></section>`;
    })
    .join('');

  function archive(status) {
    const items = rows.filter((row) => row.status === status);
    if (!items.length || first !== 'all') return '';
    const open = target.querySelector(`[data-disclosure="${status}"]`)?.open;
    return `<details class="launch-archive" data-disclosure="${status}" ${open ? 'open' : ''}>
      <summary>${html(states[status])} <span>${items.length}${tr(' 项', '')}</span></summary>
      <ul>${items.map(task).join('')}</ul></details>`;
  }
  target.innerHTML = `<nav class="launch-filters" aria-label="${tr('按办理人筛选', 'Filter by owner')}">${buttons}</nav>
    ${sections || `<p class="empty">${tr('当前没有符合条件的待办。', 'No open tasks match this filter.')}</p>`}
    ${archive('later')}${archive('done')}`;
}
