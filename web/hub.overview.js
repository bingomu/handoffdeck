import { priorityTag, priorityOrder } from './investment.js';
import { tr } from './i18n.js';
import { html, icon } from './common.js';
import {
  keys,
  steps,
  stateText,
  owners,
  dot,
  focusKey,
  late,
  review,
  isOpen,
  projectArt,
} from './pathway.js';
import { stages, income } from './hub.portfolio.js';
import { usageLine } from './history.js';
import { results } from './ledger.js';

const short = [
  tr('问题', 'Idea'),
  tr('验证', 'Test'),
  tr('交付', 'Build'),
  tr('上线', 'Launch'),
  tr('获客', 'Reach'),
  tr('付费', 'Sales'),
  tr('留存', 'Return'),
  tr('盈利', 'Profit'),
];
const enabled = (p) => p.available && p.journey?.steps;
const openSteps = (p) => keys.map((k) => p.journey.steps[k]).filter(isOpen);
const modes = {
  all: [tr('全部', 'All projects'), () => true],
  blocked: [tr('受阻', 'Blocked'), (p) => enabled(p) && openSteps(p).some((s) => s.state === 'blocked')],
  due: [tr('逾期', 'Overdue'), (p) => enabled(p) && openSteps(p).some(late)],
  review: [tr('待确认', 'For review'), (p) => enabled(p) && p.journey.draft],
  paid: [tr('已验证付费', 'Sales verified'), (p) => enabled(p) && p.journey.steps.pay.state === 'proven'],
};
// Each chart filters the same set of projects as the journey rows.
const stagePalette = {
  planning: '#e492a4',
  development: '#ef7042',
  ready: '#f7b434',
  released: '#98a445',
  operating: '#707d2b',
  paused: '#bd9071',
  unknown: '#cebca4',
};
const graphFilters = {
  ...Object.fromEntries(Object.keys(stages).map((k) => ['stage-' + k, [stages[k], (p) => p.stage === k]])),
  ...Object.fromEntries(
    keys.map((k) => [
      'issue-' + k,
      [steps[k][0] + tr('受阻', ' blocked'), (p) => enabled(p) && p.journey.steps[k].state === 'blocked'],
    ]),
  ),
  ...Object.fromEntries(Object.keys(income).map((k) => ['income-' + k, [income[k], (p) => p.revenue === k]])),
};
function distribution(projects, filter) {
  const counts = Object.keys(stages)
    .map((k) => [k, projects.filter(graphFilters['stage-' + k][1]).length])
    .filter(([, n]) => n);
  const total = projects.length;
  let current = 0;
  const slices = counts
    .map(([key, n]) => {
      const x = current,
        part = (100 * n) / total;
      current += part;
      const gap = counts.length === 1 ? 0 : Math.min(part / 3, 1);
      const faded = filter.startsWith('stage-') && filter !== 'stage-' + key;
      return `<circle data-slice="stage-${key}" cx="64" cy="64" r="51" pathLength="100" stroke="${stagePalette[key]}" stroke-dasharray="${part - gap} ${100 - part + gap}" stroke-dashoffset="${-x - gap / 2}" opacity="${faded ? 0.4 : 1}"><title>${stages[key]} · ${n}</title></circle>`;
    })
    .join('');
  const chart = `<div class="pie-total">
   <svg viewBox="0 0 128 128" aria-hidden="true"><g stroke-width="21" fill="none" transform="rotate(-90 64 64)">${slices}</g></svg>
   <strong>${total}</strong><span>${tr('个项目', 'projects')}</span>
 </div>`;
  const list = counts
    .map(
      ([key, count]) =>
        `<button data-matrix-filter="stage-${key}" aria-pressed="${filter === 'stage-' + key}"><i style="background:${stagePalette[key]}"></i><span>${stages[key]}</span><b>${count}</b></button>`,
    )
    .join('');
  return `<section class="phase-pie"><h2>${tr('项目分布', 'Portfolio mix')}</h2><div>${chart}<div class="pie-list">${list}</div></div></section>`;
}
function blocks(projects, filter) {
  const counts = keys
    .map((k) => [k, projects.filter(graphFilters['issue-' + k][1]).length])
    .filter(([, n]) => n)
    .sort((a, b) => b[1] - a[1]);
  const total = counts.reduce((n, [, count]) => n + count, 0);
  const visible = projects.filter(enabled).length;
  const lines = counts
    .map(
      ([
        key,
        count,
      ]) => `<button data-matrix-filter="issue-${key}" aria-pressed="${filter === 'issue-' + key}">
   <span>${steps[key][0]}</span><i><span style="width:${(100 * count) / visible}%"></span></i><b>${count}</b></button>`,
    )
    .join('');
  const empty = tr('当前没有标记为受阻的环节', 'No reported blockers');
  return `<section class="barriers">
  <h2>${tr('哪里受阻', 'Blockers')}<span>${tr('共 ' + total + ' 处', total + ' steps')}</span></h2>
  <div class="bar-list">${lines || `<p>${empty}</p>`}</div>
 </section>`;
}
const sprout = `<svg viewBox="0 0 150 132" class="harvest" aria-hidden="true">
  <ellipse cx="78" cy="114" rx="63" ry="9" fill="#f6bf69" opacity=".35"/>
  <path d="M93 83Q97 51 82 32" fill="none" stroke="#767b26" stroke-width="4"/>
  <path d="M90 49Q84 15 53 20Q59 52 90 49" fill="#94a437"/>
  <path d="M92 59Q105 18 136 28Q129 62 92 59" fill="#6e8829"/>
  <path d="m67 30 24 20m3 8 29-22" fill="none" stroke="#e3df8a" stroke-width="2"/>
  <g stroke="#d47913" stroke-width="1.1">
  ${[100, 88, 76].map((y) => `<g transform="translate(53 ${y - 8})"><path d="M0 0h78v10C78 24 0 24 0 10Z" fill="#ffa923"/><ellipse cx="39" rx="39" ry="10" fill="#ffdb62"/><ellipse cx="39" rx="29" ry="6" fill="#ffc235"/><path stroke="#ffeb95" stroke-width="2" d="M13 9v7m6-6v7m7-6v7m7-6v7"/></g>`).join('')}
  <g transform="rotate(-19 43 88)"><circle cx="43" cy="88" r="29" fill="#f28920"/><circle cx="39" cy="86" r="29" fill="#ffdf60"/><circle cx="39" cy="86" r="22" fill="#ffbc2a"/><path stroke="none" fill="#fff1a6" d="M39 69Q41 84 55 86 41 88 39 103 36 88 23 86 36 84 39 69"/></g>
  </g><path fill="#f9981b" d="m27 18 3 10 10 3-10 3-3 11-3-11-10-3 10-3zm84-12 2 6 6 2-6 2-2 6-2-6-6-2 6-2zm26 56 2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>
</svg>`;
function incomeChart(projects, filter) {
  const count = (k) => projects.filter(graphFilters['income-' + k][1]).length;
  const unverified = count('unknown') === projects.length;
  const main = unverified ? 'unknown' : 'earning';
  const others = unverified ? ['earning', 'none'] : ['none', 'unknown'];
  return `<section class="income-chart">
  <h2>${tr('收入情况', 'Revenue status')}</h2>${sprout}
  <button data-matrix-filter="income-${main}" aria-pressed="${filter === 'income-' + main}"><strong>${count(main)}</strong> ${unverified ? tr('个待核实', 'unconfirmed') : tr('个有收入', 'earning')}</button>
  <div>${others.map((k) => `<button aria-pressed="${filter === 'income-' + k}" data-matrix-filter="income-${k}">${k === 'unknown' ? tr('未确认', 'Unknown') : income[k]} <b>${count(k)}</b></button>`).join('')}</div>
 </section>`;
}
function dashboard(projects, filter) {
  if (!projects.length) return '';
  return `<div class="orchard">${distribution(projects, filter)}${blocks(projects, filter)}${incomeChart(projects, filter)}</div>`;
}

function matrixRow(p, name) {
  const id = html(p.instance);
  const count = p.counts,
    total = Object.values(count).reduce((v, t) => v + t, 0);
  const taskRate = total ? tr('任务 ', 'Tasks ') + Math.round((100 * count.done) / total) + '%' : '';
  const project = `<button class="matrix-name" data-visit="home" ${p.available ? '' : 'disabled'}>
    ${projectArt(p)}
    <span><b>${name(p)} ${priorityTag(p)}</b><small>${[stages[p.stage], taskRate, p.journey?.draft ? review : ''].filter(Boolean).join(' · ')}</small><small data-tracked-project="${id}" hidden></small></span></button>`;
  if (!enabled(p))
    return `<article class="matrix-row" data-project="${id}">${project}<span class="unreachable">${tr('无法读取项目，请在项目卡片中核对路径。', 'Unavailable. Check its path in Project cards.')}</span></article>`;
  const j = p.journey,
    focus = focusKey(j),
    step = j.steps[focus];
  const label = late(step)
    ? tr('复查逾期', 'Overdue')
    : isOpen(step)
      ? steps[focus][0]
      : tr('已核对', 'Reviewed');
  return `<article class="matrix-row" data-project="${id}">${project}
    <div class="matrix-activity"><div class="matrix-signals">${keys
      .map((k, i) => {
        const s = j.steps[k],
          title = steps[k][0] + ' · ' + stateText[s.state];
        return `<button type="button" data-hop="${k}" title="${html(title + ' — ' + (s.evidence || steps[k][1]))}" aria-label="${html(p.project)} · ${title}">${dot(s.state)}<small>${short[i]}</small></button>`;
      })
      .join('')}</div>${usageLine(p)}</div>
    <button class="matrix-focus" data-hop="${focus}">
      <span class="step-label is-${step.state}">${label}</span><b>${step.action ? owners[step.owner] : tr('记录依据', 'Review')}</b>${icon('arrow')}</button>
  </article>`;
}
function observations(projects, name) {
  const rows = projects.filter((p) => enabled(p) && p.journey.periods.length);
  if (!rows.length) return '';
  return `<section class="observations"><h2>${tr('最近一期经营数据', 'Latest period by project')}</h2>
  ${rows
    .map((p) => {
      const period = p.journey.periods[0],
        result = results(period);
      return `<article data-project="${p.instance}"><button data-visit="analytics">${name(p)} ${icon('arrow')}</button>
       <span>${period.start} – ${period.end}</span>
       <span>${tr('付费率', 'Paid conversion')} <b>${result.paid}</b></span>
       <span>${tr('经营净额', 'Net result')} <b>${period.currency} ${result.net}</b></span></article>`;
    })
    .join('')}</section>`;
}
export function overview(projects, filter, name) {
  projects = [...projects].sort(priorityOrder);
  const graph = graphFilters[filter];
  const subset = projects.filter((graph || modes[filter])[1]);
  return `${dashboard(projects, filter)}<div class="matrix-filters">${Object.entries(modes)
    .map(
      ([k, [text, predicate]]) =>
        `<button data-matrix-filter="${k}" aria-pressed="${filter === k}">${text} <span>${projects.filter(predicate).length}</span></button>`,
    )
    .join(
      '',
    )}${graph ? `<button class="remove-filter" data-matrix-filter="all" aria-label="${tr('取消筛选', 'Clear filter')} · ${graph[0]}">${graph[0]} ${subset.length}${icon('close')}</button>` : ''}</div>
   <section class="matrix">
    <div class="matrix-head"><div class="matrix-title"><h2>${tr('从想法到盈利', 'From idea to profit')}</h2><button type="button" data-tab="value">${tr('投入优先级 ↓ · 投资四象限', 'Priority ↓ · Quadrants')} ${icon('arrow')}</button></div>
     <div class="matrix-legend">${['proven', 'active', 'blocked', 'unknown', 'skip'].map((s) => `<span>${dot(s)}${stateText[s]}</span>`).join('')}</div>
    </div>
    ${
      subset.length
        ? `<div class="matrix-labels"><span>${tr('项目', 'Project')}</span><div>${short.map((label) => `<span>${label}</span>`).join('')}</div>
     <span>${tr('当前重点', 'Focus')}</span></div>${subset.map((p) => matrixRow(p, name)).join('')}`
        : `<div class="matrix-empty">${tr('没有符合条件的项目。', 'No matching projects.')} <button data-reset>${tr('清除筛选', 'Clear filters')}</button></div>`
    }
   </section>${observations(subset, name)}`;
}
export function inspectStep(p, k, modal) {
  const s = p.journey.steps[k],
    proof = html(s.evidence || tr('暂无记录', 'No evidence recorded'));
  modal(
    `<div class="hop-info" data-project="${html(p.instance)}">
   <div class="station-row"><span class="step-label is-${s.state}">${stateText[s.state]}</span>${p.journey.draft ? `<span class="path-draft">${tr('初稿 · 待确认', 'Draft for review')}</span>` : ''}</div>
   <p class="step-question">${steps[k][1]}</p>
   <h3>${tr('判断依据', 'Evidence')}</h3><p>${proof}</p>
   <h3>${tr('下一步', 'Next action')}${s.action ? ' · ' + owners[s.owner] : ''}</h3>
   <p>${html(s.action || tr('尚未安排', 'Not set'))}</p>
   ${s.due ? `<p class="${late(s) ? 'overdue' : ''}">${tr('复查日期', 'Review date')} ${s.due}</p>` : ''}
   <div class="actions"><button data-close>${tr('关闭', 'Close')}</button>
   <button class="primary" data-visit="journey" data-target-step="${k}">${tr('进入商业路径', 'Open journey')} ${icon('arrow')}</button></div></div>`,
    html(p.project) + ' · ' + steps[k][0],
  );
}
export function attention(projects, name) {
  const list = projects
    .filter(enabled)
    .flatMap((p) => keys.map((k) => ({ p, k, s: p.journey.steps[k] })))
    .filter(({ s }) => late(s) || s.state === 'blocked')
    .sort(
      (a, b) =>
        Number(!!late(b.s)) - Number(!!late(a.s)) || (a.s.due || '9999').localeCompare(b.s.due || '9999'),
    );
  if (!list.length) return '';
  return `<h3>${tr('逾期复查与阻碍', 'Overdue reviews and blockers')} · ${list.length}</h3>
   <ol>${list.map(({ p, k, s }) => `<li><b>${name(p)} · ${steps[k][0]}</b> ${late(s) ? s.due : stateText[s.state]}<p>${html(s.evidence)}</p>${s.action ? `<p>${owners[s.owner]} · ${html(s.action)}</p>` : ''}</li>`).join('')}</ol>`;
}
