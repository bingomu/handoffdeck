import {
  labels,
  axisScore,
  priorityDetails,
  trustDetails,
  scoreGuide,
  stagesOfProof,
  coverageLine,
} from './investment.js';
import { quadrants, toggleMap, toggleZoom, projectMark } from './plot.js';
import { html, icon } from './common.js';
import { tr } from './i18n.js';
import { stages } from './hub.portfolio.js';

const directions = { desc: tr('高分优先', 'Highest first'), asc: tr('低分优先', 'Lowest first') };
const confidence = {
  low: tr('证据有限', 'Limited evidence'),
  medium: tr('部分验证', 'Some evidence'),
  high: tr('证据较充分', 'Stronger evidence'),
};
const criteria = [
  ['idea', 10, tr('明确了谁需要解决什么问题吗？', 'Is there a clear audience and problem?')],
  ['product', 20, tr('有可用的产品或可试玩版本吗？', 'Is there a usable or playable build?')],
  ['usage', 20, tr('用户完成了试玩、激活或生成吗？', 'Did people play, activate or generate?')],
  ['demand', 20, tr('有人复玩、回访、导出或加入愿望单吗？', 'Did people return, export or wishlist?')],
  ['return', 20, tr('有付费、节省或外部贡献吗？', 'Are there buyers, savings or outside contributions?')],
  ['economics', 10, tr('回报能覆盖开发与维护成本吗？', 'Do returns cover development and upkeep?')],
];
const pendingProof = tr('待验证', 'Pending');
const art = {
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-5m0-3v-.2"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2 6m2-12v6h-6"/>',
  next: '<path d="m9 6 6 6-6 6"/>',
  ai: '<path d="M10 4Q9 11 2 13q7 1 8 8 1-7 8-8-7-2-8-9Zm9-2v6m-3-3h6"/>',
  desc: '<path d="M3 5h12M3 12h8M3 19h4M18 9v12m-4-4 4 4 4-4"/>',
  asc: '<path d="M3 5h4M3 12h8M3 19h12M18 3v12m-4-8 4-4 4 4"/>',
};
const glyph = (name) => `<svg aria-hidden="true" viewBox="0 0 24 24">${art[name]}</svg>`;
const how = tr('评分方法', 'Scoring guide');
const source = (r) => (r.engine === 'qwen' ? tr('本机 AI', 'Local AI') : tr('规则评分', 'Rule-based'));

const format = (n) => Number(n).toLocaleString('en-US', { maximumFractionDigits: 1 });
const preference = 'handoffdeck:value:allocation-sort';
let sort = 'desc';
try {
  if (localStorage.getItem(preference) === 'asc') sort = 'asc';
} catch {
  // Private sessions can still sort the current view.
}
let hidePaused = false;
let current = new Map();

function breakdown({ project: p, report: r }) {
  const detail = r.parts
    .map((part) => {
      const known = Number.isFinite(part.score);
      return `<div class="value-part" data-part="${html(part.key)}" data-state="${html(part.state)}">
      <div><b>${html(part.label)}</b>
      <span class="value-meter" aria-hidden="true">${known ? `<i style="width:${(100 * part.score) / part.max}%"></i>` : ''}</span>
      <strong>${part.state === 'zero' ? `<small>${tr('实测', 'Measured')} </small>` : ''}${known ? format(part.score) : tr('待补', 'Missing')} <small>/ ${format(part.max)}</small></strong></div>
      <p>${html(part.evidence)}</p></div>`;
    })
    .join('');
  return `<section class="value-breakdown" data-project="${html(p.instance)}">
    <div class="value-intro">
      <b>${r.verification == null ? tr('待验证，暂无观测', 'Pending observations') : tr(`已验证至少 ${r.verification} 分`, `At least ${r.verification} points verified`)}</b>
      <div>${confidence[r.confidence] || ''}${r.draft ? ' · ' + tr('含待确认资料', 'Includes draft inputs') : ''}</div>
    </div>
    <p class="proof-key">${tr('只合计有数据的环节。待补项留空，0 分表示有记录但尚未得分。', 'Only observed stages count. A zero is an observed result that earns no points. Missing stages stay blank.')}</p>
    ${detail}
    <div class="value-proposal"><small>${source(r)}</small> <b>${html(r.action)}</b><p>${html(r.reason)}</p></div>
    <div class="actions">
      <button type="button" data-visit="home">${tr('项目首页', 'Project home')}</button>
      <button type="button" data-visit="canvas">${tr('商业工具', 'Business tools')}</button>
      <button type="button" data-visit="journey">${tr('商业路径', 'Business journey')}</button>
      <button type="button" data-visit="analytics" class="primary">${tr('数据分析', 'Analytics')} ${icon('arrow')}</button>
    </div>
  </section>`;
}

let allocationWeights = {};
const states = {
  pending: tr('待调研', 'Pending'),
  changed: tr('想法有更新', 'Idea changed'),
  queued: tr('待复查', 'Review queued'),
  expired: tr('调研已过期', 'Outdated'),
  incomplete: tr('待补想法', 'Needs a brief'),
};
const factors = {
  size: tr('市场规模', 'Reachable market'),
  demand: tr('用户需求', 'Customer need'),
  edge: tr('竞争空间', 'Competitive edge'),
  money: tr('变现潜力', 'Monetization'),
  cost: tr('开发成本', 'Cost advantage'),
};
let weights = {};
let axis = '';
try {
  axis = localStorage.getItem(preference + ':axis') || '';
} catch {}
const scored = (r, key) => Number.isFinite(axisScore(r, key));
const value = (r, key) => (scored(r, key) ? format(axisScore(r, key)) : key === 'proof' ? pendingProof : '—');

function guide() {
  return `<div class="value-guide">${scoreGuide(allocationWeights)}
    <h3>${labels.market} · ${tr('从零开始，值得做吗？', 'Worth starting from scratch?')}</h3>
    <p>${tr('AI 按公开资料独立打分。每项 0–10 分，乘以权重后折算成百分制。越容易以较低成本做出可验证的版本，成本项得分越高。', 'AI rates public evidence from 0 to 10 per factor, then scales the weighted sum to 100. Lower cost earns more points.')}</p>
    <div class="op-weights">${Object.entries(factors)
      .map(([k, name]) => `<span>${name}<b>${weights[k]}%</b></span>`)
      .join('')}</div>
    <p>${tr('按客户价值评估，0–2 分极弱，3–4 分偏弱，5–6 分中等，7–8 分强，9–10 分突出。需求判断相差一档会改变总分 2.5 分。分数接近时，优先试成本低的方案。', '0–2 adverse, 3–4 challenging, 5–6 plausible, 7–8 strong, 9–10 exceptional. A one-point shift in demand moves the score 2.5 points. Try the cheaper test when scores are close.')}</p>
    <p>${tr('同类产品的销量、评论和用户数只能作为参考。人日是从零开发的估算。调研满 30 天或想法变更后会重新排队，资料不足时留空。', 'Comparable products are proxies. Person-days are estimates. Changes to the brief and reports 30 days old trigger a fresh review. Missing scores stay blank.')}</p>
    <h3>${labels.proof} · ${tr('自己的项目证实了什么？', 'What has this product proven?')}</h3>
    <p>${tr('横轴显示已验证的分数下限，外圈显示 6 个环节中有数据的比例。0 分也算有记录，缺数据留空。全部缺失时显示待验证，暂不入图。', 'X shows the lower bound supported by evidence. The ring shows the share of six stages with observations, including zero scores. Missing stages stay blank. Projects with no observations remain off the chart.')}</p>
    ${criteria.map(([key, max, question]) => `<div class="value-criterion"><b data-part="${key}">${stagesOfProof[key]} · ${max}</b><span>${question}</span></div>`).join('')}
    <p>${tr('按项目类型选取证据。游戏看试玩、复玩和愿望单，桌面应用看激活与回访，AI 产品看生成和导出。内部工具看实际采用和节省，开源项目看外部安装与贡献，通用商业项目看留存和实收。', 'Evidence varies by project. Games use playtests, replays and wishlists. Desktop apps use activation and return visits. AI products use generation and exports. Internal tools use adoption and savings. Open source uses installs and contributions. Other businesses use retention and payments.')}</p>
  </div>`;
}

function marketDetail(r) {
  const m = r.market,
    study = m.report;
  const first = {
    incomplete: tr(
      '在项目首页补一句话，说明谁遇到了什么问题。',
      'Describe a customer and problem on the project home page.',
    ),
    changed: tr(
      '想法或简介有变化，原调研暂时退出排名。',
      'The brief changed. The old study is no longer ranked.',
    ),
    pending: tr(
      '已加入 AI 调研队列。收集可信的公开来源后再打分。',
      'Queued. A score will appear after public sources are reviewed.',
    ),
    expired: tr(
      '旧报告已满 30 天，复查期间不参与排名。',
      'This study is 30 days old and excluded until refreshed.',
    ),
    queued: tr('已请求复查，暂时保留有效期内的评分。', 'Update requested. The current score remains valid.'),
  };
  const handoff =
    m.status === 'incomplete'
      ? '<button data-visit="home">' + tr('完善简介', 'Edit brief') + '</button>'
      : `<div class="op-handoff">
       <p>${tr('已设定时任务时，Agent 会在下次运行时联网查证。独立使用可复制给有联网能力的 AI。', 'A scheduled agent checks public sources on its next run. Otherwise copy the request to a web-enabled agent.')}</p>
       <div class="actions">${m.status === 'ready' ? `<button data-research-request>${tr('重新调研', 'Queue update')}</button>` : ''}
       <button data-research-copy>${tr('复制调研请求给 AI', 'Copy request for AI')}</button></div>
       <small role="status"></small></div>`;
  if (!study)
    return `<section class="op-study"><h3>${states[m.status]}</h3><p>${first[m.status]}</p>${handoff}</section>`;
  const link = (i) =>
    `<a href="${html(study.sources[i - 1].url)}" title="${html(study.sources[i - 1].title)}" aria-label="${html(study.sources[i - 1].title)}" target="_blank" rel="noopener noreferrer">[${i}]</a>`;
  return `<section class="op-study">
    ${first[m.status] ? `<p class="op-warning">${first[m.status]}</p>` : ''}
    <div class="op-overview">
      <div><strong>${tr('AI 判断', 'AI assessment')}</strong> <small>${html(m.reviewed)} · ${study.sources.length} ${tr('条来源', 'sources')}</small></div>
      <p>${html(study.thesis)}</p><p>${html(study.audience)}</p>
    </div>
    <div class="op-test"><h3>${r.stage === 'paused' ? tr('如重启，先验证', 'If resumed') : tr('先验证', 'First test')}</h3><p>${html(study.test)}</p>
      <h3>${tr('何时停手或调整', 'Stop or pivot when')}</h3><p>${html(study.stop)}</p></div>
    <div class="op-dimensions">${Object.entries(factors)
      .map(([key, name]) => {
        const f = study.factors[key];
        return `<div class="op-factor"><div><b>${name}</b><small>${weights[key]}%</small><span class="value-meter"><i style="width:${10 * f.rating}%"></i></span><strong>${f.rating}<small> / 10</small></strong></div>
        <p>${html(f.why)} ${f.refs.map(link).join(' ')}</p></div>`;
      })
      .join('')}</div>
    <details class="op-sources"><summary>${tr('查看原始来源与事实', 'Sources and observations')} · ${study.sources.length}</summary>
      ${study.sources.map((s, i) => `<div><a href="${html(s.url)}" target="_blank" rel="noopener noreferrer">[${i + 1}] ${html(s.title)} ↗</a><p>${html(s.fact)}</p></div>`).join('')}
    </details>${handoff}</section>`;
}

function details(entry, metric) {
  const { project: p, report: r } = entry;
  return `<section class="op-details" data-project="${html(p.instance)}">
    <div class="op-tabs">${Object.entries(labels)
      .map(
        ([key, label]) =>
          `<button data-metric="${key}" aria-pressed="${metric === key}">${label} <b class="${scored(r, key) ? '' : 'unscored'}">${value(r, key)}</b></button>`,
      )
      .join('')}</div>
    <div class="proof-summary">
      ${coverageLine(r)}
      <span>${r.parts.filter((part) => Number.isFinite(part.score)).length}/${r.parts.length} ${tr('个环节有数据', 'stages observed')}</span>
    </div>
    ${metric === 'priority' ? priorityDetails(r, allocationWeights) : metric === 'trust' ? trustDetails(r, factors) : metric === 'proof' ? breakdown(entry) : marketDetail(r)}</section>`;
}

function scoreCell(r, key) {
  const points = axisScore(r, key);
  return `<span class="dual-score ${key}"><small>${labels[key]}</small>
    <strong class="${Number.isFinite(points) ? '' : 'unscored'}">${value(r, key)}</strong>
    <span class="value-meter">${Number.isFinite(points) ? `<i style="width:${points}%"></i>` : ''}</span></span>`;
}

function row({ project: p, report: r, rank, duplicate }, key) {
  const name = html(p.project) + (duplicate ? ' · ' + html(p.instance.slice(0, 8)) : '');
  const stage = stages[p.stage] || stages.unknown;
  const m = r?.market;
  const hint = !p.available
    ? tr('项目暂不可读', 'Unavailable')
    : p.demo
      ? tr('示例不参与排名', 'Demo excluded')
      : tr('等待评估', 'Awaiting review');
  const caption =
    m?.status === 'ready' ? `${m.report.sources.length} ${tr('条来源', 'sources')}` : states[m?.status];
  const estimate = m?.report?.factors.cost.why.match(/(\d+\s*[–—~-]\s*\d+)\s*(?:人日|person.days)/i)?.[1];
  const effort =
    estimate && key === 'market' && scored(r, 'market')
      ? tr(`从零试做约 ${estimate} 人日`, `Pilot estimate · ${estimate} person-days`)
      : '';
  const a = r?.investment;
  const statement =
    key === 'priority' && a?.move
      ? a.move.split(/(?<=。)|(?<=\.)\s/)[0]
      : key === 'priority' && a?.status === 'changed'
        ? tr('目标或资源已变，等待复评', 'Context changed. Review pending.')
        : (key === 'priority' || key === 'trust') && a?.status === 'pending'
          ? tr('市场调研已完成，等待投入评估', 'Research ready. Personal review pending.')
          : key === 'trust' && a?.limits
            ? a.limits
            : key === 'proof' && r?.action
              ? r.action
              : scored(r, 'market')
                ? m.report.thesis.split(/(?<=。)|(?<=\.)\s/)[0]
                : m?.status === 'incomplete'
                  ? tr('添加项目简介', 'Add a brief')
                  : tr('等 AI 核对市场与竞品', 'Awaiting market research');
  return `<article class="value-row" data-project="${html(p.instance)}" data-value-score="${axisScore(r, key) ?? ''}" data-rank="${rank || ''}">
    <span class="value-rank">${rank || '–'}</span>
    <button class="value-identity" type="button" data-visit="home" title="${name}" ${p.available ? '' : 'disabled'}>
      ${projectMark(p)}<span><b>${name}</b><small>${stage}${caption ? ' · ' + caption : ''}</small></span></button>
    ${
      m
        ? `<button type="button" class="value-report" data-value-details aria-label="${name} · ${Object.entries(
            labels,
          )
            .map(([k, l]) => l + ' ' + value(r, k))
            .join(' · ')} · ${tr('查看依据', 'Details')}">
       ${Object.keys(labels)
         .map((k) => scoreCell(r, k))
         .join('')}
       <span class="value-next"><span>${html(statement)}</span>${effort ? `<small>${html(effort)}</small>` : ''}</span>${glyph('next')}</button>`
        : `<span>${hint}</span>`
    }
    </article>`;
}

const sortButtons = (dict, attribute, selected) =>
  `<div class="value-sort">${Object.entries(dict)
    .map(
      ([k, label]) =>
        `<button type="button" data-value-${attribute}="${k}" aria-pressed="${k === selected}">${attribute === 'sort' ? glyph(k) : ''}${label}</button>`,
    )
    .join('')}</div>`;
let selected = 'market';
export function valueView(projects, reports, options = {}) {
  if (!projects.length) return `<p class="empty">${tr('没有匹配的项目。', 'No matching projects.')}</p>`;
  weights = options.weights || {};
  allocationWeights = options.allocation_weights || {};
  const index = new Map(reports.map((r) => [r.instance, r]));
  const names = new Set(),
    duplicate = new Set();
  for (const p of projects) {
    if (names.has(p.project)) duplicate.add(p.project);
    names.add(p.project);
  }
  const list = projects
    .filter((p) => !hidePaused || p.stage !== 'paused')
    .map((p) => ({
      project: p,
      report: p.available && !p.demo ? index.get(p.instance) : null,
      duplicate: duplicate.has(p.project),
    }));
  const researched = list.filter((e) => scored(e.report, 'market')).length;
  const due = list.filter(
    (e) => e.report?.market && !['incomplete', 'ready'].includes(e.report.market.status),
  ).length;
  selected = Object.hasOwn(labels, axis)
    ? axis
    : list.some((e) => scored(e.report, 'priority'))
      ? 'priority'
      : researched || due || !list.some((e) => scored(e.report, 'proof'))
        ? 'market'
        : 'proof';
  const number = (e) => axisScore(e.report, selected);
  const valid = list.filter((e) => scored(e.report, selected)).sort((a, b) => number(b) - number(a));
  valid.forEach((e, i) => {
    e.rank = i && number(valid[i - 1]) === number(e) ? valid[i - 1].rank : i + 1;
  });
  if (sort === 'asc') valid.sort((a, b) => number(a) - number(b));
  const sorted = valid.concat(list.filter((e) => !scored(e.report, selected)));
  current = new Map(sorted.map((e) => [e.project.instance, e]));
  return `<section class="value-board" data-axis="${selected}">
    <div class="value-toolbar">
      <div role="status">${glyph('ai')}<b>${tr('AI 投入建议', 'AI priorities')}</b>
        <span>${tr(`已调研 ${researched} 项`, `${researched} reviewed`)}${due ? tr(` · 待调研 ${due} 项`, ` · ${due} queued`) : ''}</span></div>
      <button data-value-how ${options.weights ? '' : 'disabled'}>${glyph('info')}${how}</button>
      <button data-value-run ${options.pending || !index.size ? 'disabled' : ''}>${glyph('refresh')}${tr('刷新验证', 'Refresh validation')}</button>
    </div>
    ${quadrants(list, options.thresholds)}
    <div class="value-controls">${sortButtons(labels, 'axis', selected)}${sortButtons(directions, 'sort', sort)}
      ${projects.some((p) => p.stage === 'paused') ? `<label><input type="checkbox" data-value-hide ${hidePaused ? 'checked' : ''}>${tr('隐藏暂缓', 'Hide paused')}</label>` : ''}
    </div>
    <div class="value-fields" aria-hidden="true"><span>${tr('项目', 'Project')}</span><div>
      ${Object.entries(labels)
        .map(([k, label]) => `<span class="${k}">${label}</span>`)
        .join(
          '',
        )}<span>${selected === 'priority' ? tr('建议先做', 'Next action') : selected === 'trust' ? tr('调研依据', 'Evidence') : selected === 'market' ? tr('AI 判断', 'AI assessment') : tr('下一步验证', 'Next test')}</span></div></div>
    ${sorted.map((e) => row(e, selected)).join('') || `<p class="empty">${tr('当前项目均已暂缓。', 'All matching projects are paused.')}</p>`}
  </section>`;
}

export function bindValue(panel, { redraw, rescore, modal, say, dialog, queue, updateContext }) {
  const open = (entry, key) => modal(details(entry, key), html(entry.project.project));
  dialog.addEventListener('submit', async (event) => {
    const form = event.target;
    if (!form.matches('[data-allocation-form]')) return;
    event.preventDefault();
    const instance = form.closest('[data-project]').dataset.project;
    const a = current.get(instance).report.investment;
    const note = form.elements.note.value.trim();
    const msg = form.querySelector('[role=status]');
    if (note === a.note) {
      msg.textContent = tr('请先修改补充资料。', 'No changes yet.');
      return;
    }
    const save = form.querySelector('[type=submit]');
    save.disabled = true;
    try {
      await updateContext({ instance, note, fingerprint: a.fingerprint });
      dialog.close();
      say(tr('已保存在本机，等待 AI 复评', 'Saved locally. Review queued.'));
    } catch {
      msg.textContent = tr(
        '未能保存。请保留输入并刷新后重试。',
        'Could not save. Keep your text and refresh.',
      );
    } finally {
      save.disabled = false;
    }
  });
  dialog.addEventListener('click', async (event) => {
    const button = event.target.closest('button');
    const entry = current.get(button?.closest('.op-details')?.dataset.project);
    if (!entry) return;
    if (button.dataset.metric) {
      const note = dialog.querySelector('[data-allocation-form] textarea');
      if (note && note.value !== note.defaultValue) {
        note.closest('form').querySelector('[role=status]').textContent = tr(
          '请先保存补充资料或还原修改。',
          'Save or revert your note first.',
        );
        note.closest('details').open = true;
        note.focus();
        return;
      }
      open(entry, button.dataset.metric);
      dialog.querySelector('[data-metric][aria-pressed=true]')?.focus({ preventScroll: true });
      return;
    }
    const box = button.closest('.op-handoff');
    if (!box) return;
    const target = box.querySelector('[role=status]');
    const uid = entry.project.instance;
    button.disabled = true;
    try {
      if (button.hasAttribute('data-research-copy')) {
        const prompt = tr(
          `请用接力板 handoffdeck 的 scripts/hub.py 按 SKILL.md 复评实例 ${uid}。缺少有效报告时先做 research 与 record-research。再用 investments --instance ${uid} 读取本机资源目标，用 record-investment 记录个人投入判断和调研可信度，核对四项分数。只用匿名品类检索，不外发私有数据，不付费。`,
          `Use HandoffDeck scripts/hub.py research --instance ${uid}. Follow SKILL.md for market research if needed. Run investments --instance ${uid}, record-investment and verify all four scores. Use generic public searches only, no private data or paid calls.`,
        );
        try {
          await navigator.clipboard.writeText(prompt);
          target.textContent = tr('已复制', 'Copied');
        } catch {
          target.innerHTML = `<textarea readonly aria-label="${tr('调研请求', 'Research request')}">${html(prompt)}</textarea>`;
          target.firstElementChild.select();
        }
      } else if (button.hasAttribute('data-research-request')) {
        await queue({ instance: uid, fingerprint: entry.report.market.fingerprint });
        target.textContent = tr('已加入下一轮市场调研', 'Queued for the next research run');
        button.hidden = true;
      }
    } catch {
      target.textContent = tr('未能加入，请刷新后重试。', 'Could not queue. Refresh and retry.');
    } finally {
      button.disabled = false;
    }
  });
  panel.addEventListener('change', (event) => {
    if (!event.target.matches('[data-value-hide]')) return;
    hidePaused = event.target.checked;
    redraw();
    panel.querySelector('[data-value-hide]')?.focus({ preventScroll: true });
  });
  panel.addEventListener('click', async (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-quad-toggle')) {
      toggleMap();
      redraw();
      panel.querySelector('[data-quad-toggle]')?.focus({ preventScroll: true });
      return;
    }
    if (button.hasAttribute('data-quad-zoom')) {
      toggleZoom();
      redraw();
      panel.querySelector('[data-quad-zoom]')?.focus({ preventScroll: true });
      return;
    }
    if (button.dataset.awaitProof) {
      const entry = current.get(button.dataset.awaitProof);
      if (entry) open(entry, 'proof');
      return;
    }
    if (button.dataset.zoneProject) {
      const entry = current.get(button.dataset.zoneProject);
      if (entry) open(entry, entry.report.investment?.parts ? 'priority' : 'market');
      return;
    }
    if (button.hasAttribute('data-value-how')) return modal(guide(), how);
    if (button.hasAttribute('data-value-details')) {
      const entry = current.get(button.closest('[data-project]').dataset.project);
      if (entry) {
        const metric = Object.keys(labels).find((k) => event.target.closest('.dual-score.' + k));
        open(entry, metric || (selected === 'proof' || scored(entry.report, selected) ? selected : 'market'));
      }
      return;
    }
    if (button.dataset.valueSort || button.dataset.valueAxis) {
      const kind = button.dataset.valueSort ? 'sort' : 'axis';
      if (kind === 'sort') sort = button.dataset.valueSort;
      else axis = button.dataset.valueAxis;
      try {
        localStorage.setItem(preference + (kind === 'sort' ? '' : ':axis'), kind === 'sort' ? sort : axis);
      } catch {}
      redraw();
      panel.querySelector(`[data-value-${kind}][aria-pressed=true]`)?.focus({ preventScroll: true });
    }
    if (button.hasAttribute('data-value-run')) {
      button.disabled = true;
      try {
        await rescore();
      } catch {
        say(tr('重新评估失败。', 'Could not refresh.'));
      } finally {
        if (button.isConnected) button.disabled = false;
      }
    }
  });
}
