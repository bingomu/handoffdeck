import { html, icon } from './common.js';
import { projectArt } from './pathway.js';
import { results } from './ledger.js';
import { tr } from './i18n.js';
import { sourceActions, sourceName } from './sources.js';
import { coverageLabel, coverageRing, stagesOfProof, kinds } from './investment.js';

const latestPeriod = p => {
  const saved = p.journey.periods[0], auto = p.history?.latest;
  return auto && (!saved || auto.end > saved.end) ? auto : saved;
};
const recorded = (p) => p.available && !!latestPeriod(p);
const modes = {
  all: tr('全部', 'All'),
  reporting: tr('已有记录', 'Recorded'),
  pending: tr('暂无周期', 'No periods'),
  unavailable: tr('无法读取', 'Unavailable'),
};
const group = (p) => (!p.available ? 'unavailable' : recorded(p) ? 'reporting' : 'pending');
const dateLabel = (p) => (p.start === p.end ? p.start : p.start + ' – ' + p.end);
const open = tr('查看分析', 'Analyze');
const first = tr('补充记录', 'Add period');

export function validationCoverage(projects, name) {
  const rows = projects.filter((p) => !p.demo && Number.isFinite(p.coverage) && Array.isArray(p.missing));
  if (!rows.length) return '';
  const gaps = rows.filter((p) => p.missing.length).length;
  return `<details class="pulse-coverage">
    <summary><b>${coverageLabel}</b>
      <span>${gaps ? tr(`${gaps} 个项目有缺口`, gaps === 1 ? '1 project with gaps' : `${gaps} projects with gaps`) : tr('各环节均有记录', 'All stages observed')}</span>
      ${icon('arrow')}
    </summary>
    <p>${tr('按 6 个验证环节中有数据的比例计算。实测为零也算有记录。', 'Coverage counts observed stages out of six, including measured zeros.')}</p>
    <div>${rows
      .map((p) => {
        const missing = p.missing.map((k) => stagesOfProof[k]).join(tr('、', ', '));
        return `<article data-project="${html(p.instance)}">
        <button data-visit="analytics">
          <span>${coverageRing(p.coverage)} ${p.coverage}%</span>
          <b>${name(p)}</b><small>${kinds[p.kind] || kinds.general}</small>
          <small>${missing ? tr('待补 · ', 'Missing · ') + missing : tr('六项齐全', 'All stages observed')}</small>
        </button>
      </article>`;
      })
      .join('')}</div>
  </details>`;
}

export function pickProject(projects, name, entry, modal) {
  const title = sourceName(entry);
  if (!title) return;
  modal(
    `<div class="source-picker">
 ${projects
   .map(
     (p) => `<article data-project="${html(p.instance)}">
   <button type="button" data-visit="analytics" data-entry="${entry}" ${p.journey.periods.length >= 120 ? 'disabled' : ''}>
    ${projectArt(p)}<span>${name(p)}</span>
    <small>${p.journey.periods.length >= 120 ? tr('已达上限', 'Full') : p.journey.periods.length ? html(p.journey.periods[0].end) : first}</small> ${icon('arrow')}
   </button></article>`,
   )
   .join('')}
 </div>`,
    title + ' · ' + tr('选择项目', 'Choose a project'),
  );
}

function summary(p, name) {
  const latest = latestPeriod(p),
    result = results(latest);
  const count = (k) => (latest[k] === '' ? '—' : Number(latest[k]).toLocaleString('en-US'));
  const stats = [
    [tr('访问人数', 'Visitors'), count('visitors')],
    [tr('付费人数', 'Payers'), count('buyers')],
    [tr('付费率', 'Conversion'), result.paid],
    [tr('销售总额', 'Gross sales'), result.gross],
    [tr('经营净额', 'Net result'), result.net],
  ];
  return `<article data-project="${html(p.instance)}">
 <button class="analytics-line" data-visit="analytics">
  <span class="analytics-identity">${projectArt(p)}<span><b>${name(p)}</b>
  <small>${html(dateLabel(latest))} · ${latest.provider ? html(latest.source) + (latest.stale?tr(" · 历史"," · Historical"):"") : html(latest.currency)}</small></span></span>
  <span class="analytics-values">${stats.map(([key, value]) => `<span><small>${key}</small><b>${value}</b></span>`).join('')}</span>
  <span class="analytics-go">${open} ${icon('arrow')}</span>
 </button></article>`;
}

export function analyticsHub(projects, name, filter, localAI) {
  if (!projects.length) return `<p class="empty">${tr('没有匹配的项目。', 'No matching projects.')}</p>`;
  const totals = { all: projects.length, reporting: 0, pending: 0, unavailable: 0 };
  for (const p of projects) totals[group(p)]++;
  const valid = projects.length - totals.unavailable;
  const rows = projects.filter((p) => filter === 'all' || group(p) === filter);
  const recent = rows
    .filter(recorded)
    .sort((a, b) => latestPeriod(b).end.localeCompare(latestPeriod(a).end));
  const remaining = rows.filter((p) => !recorded(p));
  const metrics = recent.length
    ? `<section class="analytics-recent"><h2>${tr('各项目最近一期', 'Latest period per project')}</h2>
 ${recent.map((p) => summary(p, name)).join('')}</section>`
    : '';
  const pending = remaining.length
    ? `<div class="analytics-pending">${remaining
        .map(
          (p) => `<article data-project="${html(p.instance)}">
 <button data-visit="analytics" ${p.available ? '' : 'disabled'}>
  ${projectArt(p)}<b>${name(p)}</b><span>${p.available ? p.history ? tr('查看项目历史','View history') : first : modes.unavailable} ${p.available ? icon('arrow') : ''}</span>
 </button></article>`,
        )
        .join('')}</div>`
    : '';
  return `<section class="analytics-intro">
 <div class="coverage">
   <div class="coverage-gauge" style="--coverage:${valid ? (100 * totals.reporting) / valid : 0}%" aria-hidden="true">
     <svg viewBox="0 0 32 32"><path d="M6 25V14h3v11zM15 25V5h3v20zM24 25V10h3v15z"/></svg>
   </div>
   <div><h2>${!valid ? tr('项目暂不可读', 'Projects unavailable') : totals.reporting ? tr(`经营周期记录 · ${totals.reporting} / ${valid} 个项目`, `Recorded periods · ${totals.reporting} / ${valid}`) : tr('补充经营记录', 'Add operating periods')}</h2>
   <p>${!valid ? tr('请在项目卡片中检查路径和访问权限。', 'Review paths and access in Project cards.') : totals.reporting ? tr('按各项目实际周期和币种展示。点击项目查看趋势与优化建议。', 'Each project keeps its own dates and currency. Open a project to explore trends.') : tr('补充同一周期的访客、付费人数和收支，查看付费率与经营净额。', 'Add visitors, payers, sales and costs for the same period to see conversion and net results.')}</p></div>
 </div>
 ${valid ? sourceActions(false, localAI) : ''}
 </section>
 <div class="analytics-filters">${Object.entries(modes)
   .filter(([k]) => k !== 'unavailable' || totals[k] || filter === k)
   .map(
     ([k, v]) =>
       `<button data-datafilter="${k}" aria-pressed="${filter === k}">${v} <b>${totals[k]}</b></button>`,
   )
   .join('')}</div>
 ${metrics}${pending}
 ${rows.length ? '' : `<p class="empty">${tr('当前分组暂无项目。', 'No projects in this group.')}</p>`}`;
}
