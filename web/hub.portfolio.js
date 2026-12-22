import { html, icon, options } from './common.js';
import { projectArt } from './pathway.js';
import { backlogLink } from './development.js';
import { tr } from './i18n.js';

export const stages = {
  planning: tr('策划', 'Planning'),
  development: tr('开发', 'In development'),
  ready: tr('待发布', 'Ready to launch'),
  released: tr('已发布', 'Released'),
  operating: tr('运营中', 'Operating'),
  paused: tr('暂缓', 'On hold'),
  unknown: tr('待归类', 'Unclassified'),
};
export const income = {
  earning: tr('有收入', 'Earning'),
  none: tr('暂无收入', 'No revenue'),
  unknown: tr('收入未确认', 'Unconfirmed'),
};
const badge = (key) => `<span class="phase phase-${key}">${stages[key]}</span>`;
export const statusLine = (p) =>
  `<button class="status-line" data-edit-stage>${badge(p.stage)} <span class="money-${p.revenue}">${income[p.revenue]} ${icon('pencil')}</span></button>`;

function projectHeading(p, projectName, draft = false) {
  return `<div class="deck-title">
    <h2><button class="project-link" data-visit="home" ${p.available ? '' : 'disabled'}>
      ${projectArt(p)}<span>${projectName(p)}${p.demo ? ' · ' + tr('示例', 'Demo') : ''}</span>
    </button></h2>
    <button data-edit-stage class="edit-row" aria-label="${tr('更新', 'Update')} ${html(p.project)}" title="${tr('更新项目进展', 'Update progress')}">${icon('pencil')}</button>
  </div>
  <div class="deck-status">
    <button class="phase-cell" data-edit-stage>${badge(p.stage)}</button>
    <button data-edit-stage class="money-cell money-${p.revenue}">${income[p.revenue]}</button>
    ${draft ? draftLabel : ''}
  </div>`;
}

const unavailable = `<p class="warning">${tr('项目失联，请检查项目位置', 'Unavailable. Check the project folder.')}</p>`;

// Keep the entire text in the disclosure so search matches are readable on small screens.
function preview(detail, label = '') {
  if (!detail) return '';
  const line = `${label}<span class="deck-copy">${detail}</span>`;
  return detail.length <= 12 && !detail.includes('\n')
    ? `<p class="deck-brief">${line}</p>`
    : `<details class="deck-fold"><summary>${line}${icon('down')}</summary></details>`;
}

function progressRow(p, projectName) {
  const { counts, stage_note, profile } = p;
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const pending = counts.active + counts.todo;
  const note = stage_note || profile.summary || '';
  const guide = !stage_note && profile.draft ? draftLabel : '';
  const tasks = !total
    ? `<button class="deck-start" data-visit="board">
        ${tr('暂无任务', 'No tasks yet')} <b>${tr('打开待办看板', 'Open task board')} ${icon('arrow')}</b>
      </button>`
    : `<div class="deck-tasks">
      <span>${tr('任务完成', 'Tasks done')} <strong>${counts.done} / ${total}</strong></span>
      <progress max="${total}" value="${counts.done}" aria-label="${tr('已完成任务', 'Tasks done')}"></progress>
    </div>
    <div class="mini-links">
      <button data-visit="board">${tr('待推进', 'Open')} <b>${pending}</b></button>
      ${p.mine.length ? `<button class="mine-link" data-visit="mine">${tr('需我参与', 'Needs me')} <b>${p.mine.length}</b></button>` : ''}
      ${p.ready ? `<button data-visit="ai">${tr('AI 办理', 'AI')} <b>${p.ready}</b></button>` : ''}
    </div>`;
  return `<article class="deck-card portfolio-row" data-project="${html(p.instance)}">
    ${projectHeading(p, projectName)}
    ${p.available ? tasks : unavailable}
    ${note ? `<div class="outlook">${preview(html(note), guide)}</div>` : ''}
  </article>`;
}

const text = (value) => (typeof value === 'string' ? html(value.trim()) : '');
const notSet = `<span class="not-set">${tr('未填写', 'Not set')}</span>`;
export const draftLabel = `<span class="draft-label">${tr('建议稿 · 待确认', 'Draft for review')}</span>`;
const amount = (value) => (typeof value === 'string' && /^\d{1,12}(?:\.\d{1,2})?$/.test(value) ? value : '');

function revenueProgress(current, target) {
  // An empty actual is unknown. A recorded zero is a real observation.
  if (!current || !(Number(target) > 0)) return '';
  const percent = (Number(current) / Number(target)) * 100;
  let label = percent.toLocaleString('en-US', { maximumFractionDigits: 1 });
  if (percent > 0 && percent < 0.1) label = '&lt;0.1';
  if (percent > 99.9 && percent < 100) label = '&lt;100';
  return `<div class="revenue-progress"><progress aria-label="${tr('营收进度', 'Revenue progress')}"
    value="${Math.min(100, percent)}" max="100"></progress><b>${label}%</b></div>`;
}

function businessRow(p, projectName) {
  const plan = p.profile.business || {};
  const [price, current, target, cost] = [plan.price, plan.current, plan.target, plan.cost].map(amount);
  const currency = typeof plan.currency === 'string' && /^[A-Z]{3}$/.test(plan.currency) ? plan.currency : '';
  const money = (value) => {
    if (!value) return notSet;
    const [units, decimals] = value.split('.');
    const grouped = Number(units).toLocaleString('en-US');
    return `${currency || tr('币种待定', 'Currency TBD')} ${grouped}${decimals ? '.' + decimals : ''}`;
  };
  const channels = text(plan.channels);
  const pricing = text(plan.pricing);
  const period = text(plan.period);
  const aliases = text(plan.aliases);
  const populated = channels || price || pricing || period || current || target || cost;
  const item = (label, value) => `<div><span>${label}</span><strong>${money(value)}</strong></div>`;
  const extra = [
    [tr('周期', 'Period'), period],
    [tr('定价', 'Pricing'), pricing],
    [tr('预算上限', 'Budget cap'), cost && money(cost)],
    [tr('别名', 'Aliases'), aliases],
  ].filter(([, value]) => value);
  const body = !p.available
    ? unavailable
    : !populated
      ? `<p class="business-empty">${tr('点击项目名填写经营目标', 'Open the project to add goals.')}</p>`
      : `<div class="business-revenue">
         <div class="deck-amounts">
           ${item(tr('实际营收', 'Revenue'), current)}
           ${item(p.profile.draft ? tr('建议目标', 'Proposed target') : tr('目标', 'Target'), target)}
         </div>
         ${revenueProgress(current, target)}
       </div>
       <div class="deck-price"><span>${tr('单价', 'Unit price')}</span> <strong>${money(price)}</strong></div>
       ${preview(channels || tr('未填写', 'Not set'), `<span>${tr('渠道', 'Channels')}</span>`)}`;
  return `<article class="deck-card business-row" data-project="${html(p.instance)}">
    ${projectHeading(p, projectName, p.profile.draft)}
    ${body}
    ${p.available ? `<button type="button" class="deck-canvas" data-visit="canvas">${tr('商业工具','Business tools')} ${icon('arrow')}</button>` : ''}
    ${
      extra.length
        ? `<details class="deck-more">
        <summary>${tr('查看详情', 'Details')}${icon('down')}</summary>
        <dl>${extra.map(([label, value]) => `<dt>${label}</dt><dd>${value}</dd>`).join('')}</dl>
      </details>`
        : ''
    }
  </article>`;
}

export function portfolio(list, selectedStage, selectedIncome, projectName, business) {
  const visible = list.filter(
    (p) => (!selectedStage || p.stage === selectedStage) && (!selectedIncome || p.revenue === selectedIncome),
  );
  const stageTotals = Object.keys(stages).map((key) => ({
    key,
    count: list.filter((p) => p.stage === key).length,
  }));
  const strip = stageTotals
    .filter(({ count }) => count)
    .map(
      ({ key, count }) =>
        `<label class="phase-${key}" for="filter-stage-${key}" style="flex-grow:${count}" title="${stages[key]} · ${count}"></label>`,
    )
    .join('');
  const filter = (field, key, label, count, selected) =>
    `<button id="filter-${field}-${key}" data-${field}="${key}" class="phase-${key}" aria-pressed="${selected === key}">${label}<b>${count}</b></button>`;
  const stageButtons = stageTotals
    .filter(({ count, key }) => count || selectedStage === key)
    .map(({ key, count }) => filter('stage', key, stages[key], count, selectedStage))
    .join('');
  const byStage = list.filter((p) => !selectedStage || p.stage === selectedStage);
  const incomeButtons = Object.entries(income)
    .map(([key, label]) => {
      if (key !== 'earning' && selectedIncome !== key && !list.some((p) => p.revenue === key)) return '';
      return filter('revenue', key, label, byStage.filter((p) => p.revenue === key).length, selectedIncome);
    })
    .join('');
  const grouped = Object.keys(stages).flatMap((key) => visible.filter((p) => p.stage === key));
  const empty = !list.length
    ? tr('没有匹配的项目。', 'No matching projects.')
    : tr('当前阶段与收入条件下没有项目。', 'No projects with this stage and revenue status.');
  const row = business ? businessRow : progressRow;
  return `<div class="deck-stages" role="group" aria-label="${tr('按项目阶段筛选', 'Filter by project stage')}">
      ${strip ? `<div class="deck-strip" aria-hidden="true">${strip}</div>` : ''}
      <div class="deck-filters">
        ${filter('stage', '', tr('全部阶段', 'All stages'), list.length, selectedStage)}${stageButtons}
      </div>
    </div>
    <div class="portfolio-options">
      <div class="portfolio-mode" role="group" aria-label="${tr('看板内容', 'Portfolio view')}">
        <button data-mode="progress" aria-pressed="${!business}">${tr('项目进展', 'Progress')}</button>
        <button data-mode="business" aria-pressed="${business}">${tr('经营目标', 'Business goals')}</button>
      </div>
      <div class="income-filters" role="group" aria-label="${tr('按收入筛选', 'Filter by revenue')}">
        ${filter('revenue', '', tr('不限收入', 'All revenue'), byStage.length, selectedIncome)}${incomeButtons}
      </div>
      <div class="dev-links">
        <button type="button" data-dev-link aria-haspopup="dialog">${icon('plus')}${tr('单项目安排', 'Plan one project')}</button>
        ${backlogLink}
      </div>
    </div>
    ${
      visible.length
        ? `<div class="deck-grid">${grouped.map((p) => row(p, projectName)).join('')}</div>`
        : `<p class="empty">${empty} <button data-reset>${tr('清除筛选', 'Reset filters')}</button></p>`
    }`;
}

export function editStage(p, modal, run, save) {
  const field = (id, label, values) =>
    `<label class="field">${label}<span class="select-shell"><select id="${id}">${options(values, p[id])}</select>${icon('down')}</span></label>`;
  modal(
    `<form id="stageForm">
    <div class="controlrow">${field('stage', tr('项目阶段', 'Project stage'), stages)}
      ${field('revenue', tr('收入情况', 'Revenue status'), income)}</div>
    <label class="field">${tr('当前进展', 'Latest progress')}<textarea id="memo" maxlength="500" rows="3" placeholder="${tr('记录版本、验证结果或下一步', 'Version, evidence or next step')}">${html(p.stage_note)}</textarea></label>
    <p class="detailaside">${tr('选择最近确认的收入情况。还没有核实就保留「收入未确认」。', 'Use the latest verified revenue status. Leave it unconfirmed if unsure.')}</p>
    <p class="formerror" role="alert"></p>
    <div class="actions"><button type="button" data-close>${tr('取消', 'Cancel')}</button>
    <button class="primary" type="submit">${tr('保存', 'Save')}</button></div>
  </form>`,
    html(p.project),
  );
  const form = document.querySelector('#stageForm');
  let version = p.stage_version;
  form.onsubmit = (event) => {
    event.preventDefault();
    run(form, async () => {
      try {
        await save({
          stage: form.querySelector('#stage').value,
          revenue: form.querySelector('#revenue').value,
          stage_note: form.querySelector('#memo').value,
          stage_version: version,
        });
      } catch (err) {
        const current = err.data?.current;
        if (err.data?.code !== 'stage_conflict' || !current) throw err;
        const box = form.querySelector('.formerror');
        box.innerHTML = `${tr('另一窗口已更新为', 'Another window saved')} ${stages[current.stage]} · ${income[current.revenue]}<br>${html(current.stage_note)}
          <br><button type="button" id="merge">${tr('已核对，保留我的输入继续编辑', 'Review my changes against this version')}</button>`;
        form.querySelector('button[type=submit]').disabled = true;
        box.querySelector('#merge').onclick = () => {
          version = current.stage_version;
          form.querySelector('button[type=submit]').disabled = false;
          box.textContent = '';
        };
      }
    });
  };
}

const chatGroups = {
  web: 'Web', extension: tr('插件', 'Extensions'), app: tr('应用', 'Apps'),
  game: tr('游戏', 'Games'), creative: tr('创作工具', 'Creative tools'),
  content: tr('内容与服务', 'Content & services'), skill: 'Skill',
};
const chatStages = { ...stages, prototype: tr('原型', 'Prototype'), local: tr('本机可用', 'Local build') };
const groupTitle = (title, n) => `<h2 class="shelf-heading">${title} <span>${n}</span></h2>`;
const shelfKey = p => p.threads ? 'c-' + p.threads[0].id : 'b-' + p.instance;
const archiveLabels = {pending:tr('待定','Undecided'), pass:tr('暂不投入','Not pursuing')};

function shelfCheckbox(p) {
  const label = tr('选择项目', 'Select project') + ' · ' + html(p.name || p.project);
  return `<label class="shelf-pick"><input type="checkbox" autocomplete="off" data-shelf-pick="${html(shelfKey(p))}" aria-label="${label}"></label>`;
}

function shelfTools(total, archived, review) {
  const scores = review ? `<div class="rank-tools">
    <span>${tr('基于存档','Saved data')} ${html(new Date(review.reviewed).toLocaleString(undefined,{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}))} · ${tr('仅手动复评','Manual only')}</span>
    <button data-rank-method>${tr('评分依据','Scoring')}</button>
    <button data-review-shelf title="${tr('仅在本机重算候选和仓库的评分，保留你的取舍','Recalculate saved scores locally without changing your archive')}">${tr('重新评估','Reassess')}</button>
  </div>` : '';
  if (!total) return scores;
  const all = tr(`全选当前 ${total} 项`, `Select all ${total} shown`);
  return `<div class="shelf-tools">
    <label class="shelf-all"><input type="checkbox" autocomplete="off" data-shelf-all aria-label="${all}">
      <span aria-live="polite" data-shelf-count>${all}</span></label>
    ${scores}
    <div class="shelf-batch" hidden>
      <button data-shelf-clear>${tr('取消选择','Clear')}</button>
      <button data-shelf-batch="pending">${archiveLabels.pending}</button>
      <button data-shelf-batch="pass">${archiveLabels.pass}</button>
      ${archived ? `<button class="primary" data-shelf-batch="restore">${tr('放回候选','Restore')}</button>` : ''}
    </div>
  </div>`;
}

function archiveControl(p, status) {
  const key = html(shelfKey(p)), name = html(p.name || p.project);
  const label = status ? tr('仓库分类','Archive status') : tr('移入仓库','Archive');
  const restore = tr('放回候选','Restore');
  return `<div class="shelf-move">
    <span class="select-shell"><select data-archive="${key}" aria-label="${name} · ${label}">
      ${status ? '' : `<option disabled selected value="">${label}</option>`}
      ${options(archiveLabels, status)}
    </select>${icon('down')}</span>
    ${status ? `<button data-restore="${key}" aria-label="${name} · ${restore}">${restore}</button>` : ''}
  </div>`;
}

function chatLink(p) {
  const [latest] = p.threads;
  const n = p.threads.length;
  const label = html(p.name) + ' · ' + tr('查看原对话', 'View source chat');
  return n > 1
    ? `<button class="chat-link" data-snapshot-chats="${html(latest.id)}" aria-label="${label} (${n})">${n} ${tr('条对话', 'chats')}${icon('arrow')}</button>`
    : `<a class="chat-link" href="codex://threads/${html(latest.id)}" aria-label="${label}">${tr('原对话', 'Open chat')}${icon('arrow')}</a>`;
}

function chatRow(p) {
  const [latest] = p.threads;
  return `<article class="chat-entry">
    ${shelfCheckbox(p)}
    <div><div class="chat-name"><h3>${html(p.name)}</h3><span class="phase phase-${html(p.stage)}">${chatStages[p.stage]}</span></div>
      <p>${html(p.summary)}</p></div>
    <p class="chat-progress">${html(p.progress)}</p>
    <div class="chat-origin">${chatLink(p)}<time datetime="${html(latest.updated_at)}">${html(new Date(latest.updated_at).toLocaleDateString())}</time>${archiveControl(p)}</div>
  </article>`;
}

const paths = {
  product: tr('产品销售', 'Product'), service: tr('服务试单', 'Service'),
  game: tr('游戏发行', 'Game'), channel: tr('内容与引流', 'Audience'), internal: tr('内部工具', 'Internal'),
};
const priorityLabel = tr('投入优先级','Priority'), marketLabel = tr('商业潜力','Potential');
const timebox = r => r.paused ? tr('暂缓','On hold') : !r.days ? tr('暂不排期','Unscheduled')
  : r.days === 60 ? tr('试卖需 30 天以上','Over 30 days to test')
  : tr(`约 ${r.days} 天可试卖`, `~${r.days} days to test`);

export function reviewMethod() {
  return `<div class="rank-report">
    <h3>${priorityLabel}</h3>
    <p>${tr('首笔收款路径 30% · 商业潜力 25% · 试卖速度 20% · 外部限制少 15% · 可复用资源 10%。',
      'Payment path 30% · potential 25% · launch speed 20% · low friction 15% · reusable assets 10%.')}</p>
    <p>${tr('试卖速度含准备周期 15% 和现有阶段 5%。天数从决定启动后算起，假设已有可用的收款方式。暂缓项目的投入优先级为 0，保留商业潜力。优先级同分时先看试卖速度，再看商业潜力。',
      'Trial preparation contributes 15% and stage 5%. Estimates assume an available checkout. On hold means zero priority, with potential retained. Speed then potential break priority ties.')}</p>
    <h3>${marketLabel}</h3>
    <p>${tr('沿用市场规模 20%、需求强度 25%、竞争优势 20%、变现空间 20%、成本优势 15%。独立于项目进度。竞品套餐只用来判断替代方案和收费空间。',
      'Market size 20%, demand 25%, advantage 20%, monetization 20%, cost efficiency 15%. Competitors inform these estimates independently of project stage.')}</p>
    <h3>${tr('只在点击时复评','Manual reviews only')}</h3>
    <p>${tr('分数用于比较，不代表成功率。服务费、导流和节时分别看，不能证明软件有人付费。重新评估会更新候选和仓库的分数，保留你的取舍。复评沿用上次的方案假设，读取已保存的对话摘要、项目阶段、有效市场研究与近期经营记录。不会扫描新对话、联网、调用模型或派工。',
      'Scores are estimates, not probabilities. Service fees, referrals and savings do not prove software sales. A manual review updates scores for candidates and archived projects while keeping your choices. It uses prior assumptions, saved chat summaries, stages, valid studies and recent operating records. No chat scans, web requests, models or dispatch.')}</p>
  </div>`;
}

export function reviewDetail(r, p) {
  const bars = (labels, values) => labels.map((label, i) =>
    `<div class="rank-factor"><span>${label}</span><progress aria-label="${label}" max="10" value="${values[i]}"></progress><b>${values[i]}</b></div>`).join('');
  const market = tr('市场规模|用户需求|竞争优势|变现空间|成本优势','Market size|Demand|Edge|Monetization|Cost efficiency');
  const personal = tr('收款路径|准备速度|现有阶段|外部限制少|资源匹配','Payment path|Speed|Readiness|Low friction|Fit');
  const context = p.threads ? [p.summary, p.progress, new Date(p.threads[0].updated_at).toLocaleDateString()]
    : [p.profile.summary, p.stage_note];
  return `<div class="rank-report">
    <div class="rank-test"><h3>${r.paused ? tr('恢复条件','Revisit when') : tr('验证标准','Test criterion')} · ${timebox(r)}</h3>
      <p>${html(r.trial)}</p></div>
    <h3>${tr('项目进展','Progress')}</h3>
    <p>${context.filter(Boolean).map(x=>html(x)).join(' ')}</p>
    ${r.buyers ? `<p>${tr('最近经营期记录了买家和销售额','Buyers and sales in the latest period')} · ${html(r.buyers)}</p>` : ''}
    <div class="rank-pair"><div><h3>${priorityLabel} · ${r.priority}</h3>${bars(personal.split('|'),[r.cash,r.speed,r.ready,r.access,r.fit])}</div>
      <div><h3>${marketLabel} · ${r.potential}</h3>${bars(market.split('|'),r.market)}</div></div>
    <p>${tr('各项满分 10 分。投入优先级另计商业潜力 25%，试卖时间和通过标准均为估计。','Factors are out of ten. Potential adds 25% to priority. Trial windows and targets are estimates.')}</p>
    ${r.refs.length ? `<h3>${r.study ? tr('原市场调研','Market study') + ' · ' + html(r.study) : tr('同类产品与替代方案','Comparable products')}</h3>
      <div class="rank-refs">${r.refs.map(ref=>`<a href="${html(ref.url)}" rel="noopener noreferrer" target="_blank">${html(ref.title)} ↗</a>`).join('')}</div>` : ''}
  </div>`;
}

function ranking(items, projectName, review, order, archive) {
  const entries = items.map(p => {
    const key = shelfKey(p);
    return {p, key, result:review?.rows[key]};
  });
  const by = order === 'potential' ? ['potential', 'priority', 'speed'] : ['priority', 'speed', 'potential'];
  entries.sort((a,b) => {
    if (archive) {
      if (archive[a.key] !== archive[b.key]) return archive[a.key] === 'pending' ? -1 : 1;
      return (a.p.name || a.p.project).localeCompare(b.p.name || b.p.project);
    }
    for (const key of by) {
      const diff = (b.result?.[key] ?? -1) - (a.result?.[key] ?? -1);
      if (diff) return diff;
    }
    return a.key.localeCompare(b.key);
  });
  const gauge = (name, key, r) => `<span class="rank-meter ${key}"><span>${name}</span>
    <b>${r[key]}</b><progress aria-label="${name}" value="${r[key]}" max="100"></progress></span>`;
  return `<div class="shelf-list ranked-list">${entries.map(({p, key, result:r}, i) => {
    const chat = Boolean(p.threads), scored = r?.priority != null;
    const disabled = p.available ? '' : 'disabled';
    const name = chat ? html(p.name) : `<button class="rank-name" data-visit="home" ${disabled}>${projectName(p)}</button>`;
    const source = chat ? chatLink(p) : `<button class="chat-link" data-project-chats ${disabled}>${tr('相关对话','Chats')}${icon('arrow')}</button>`;
    const stale = r?.changed || (!chat && r && r.stage !== p.stage);
    return `<article class="launch-row${archive ? ' archived-row' : ''}" ${chat ? '' : `data-project="${html(p.instance)}"`}>
      ${shelfCheckbox(p)}
      ${archive ? '' : `<span class="rank-index">${scored ? String(i+1).padStart(2,'0') : '–'}</span>`}
      <div class="rank-body">
        <div class="chat-name"><h3>${name}</h3><span class="phase phase-${html(p.stage)}">${chatStages[p.stage]}</span>
          ${scored ? `<span class="rank-route">${paths[r.route]}${r.paused ? '' : ' · ' + timebox(r)}</span>` : ''}</div>
        <p>${html(scored ? r.reason : (p.summary || p.profile?.summary))}</p>
        ${stale ? `<small>${tr('进度已有变化，分数沿用上次评估','Progress changed since the last review')}</small>` : ''}
      </div>
      ${scored ? `<div class="rank-scores">${gauge(priorityLabel,'priority',r)}${gauge(marketLabel,'potential',r)}</div>`
        : `<span class="rank-route">${tr('待补充评估依据','Awaiting assessment')}</span>`}
      <div class="rank-actions">
        ${scored ? `<button class="rank-open" data-check-rank="${html(key)}" aria-label="${html(p.name || p.project)} · ${tr('验证方案','Test plan')}">${r.paused ? tr('恢复条件','Revisit') : tr('验证方案','Test plan')}</button>` : ''}
        ${source}
      </div>
      ${archiveControl(p, archive?.[key])}
    </article>`;
  }).join('')}</div>`;
}

export function collection(rows, projectName, { view, stage, counts, filtered, shelf, group, match, order }) {
  const daily = view === 'daily', archived = view === 'archive';
  const archive = shelf?.archive?.entries || {};
  const included = p => daily || Boolean(archive[shelfKey(p)]) === archived;
  const sources = daily ? [] : (shelf?.items || []).filter(included);
  const review = shelf?.review;
  const hasReview = view === 'stored' && Boolean(review?.revision);
  const sort = hasReview ? `<span class="select-shell"><select id="shelfOrder" aria-label="${tr('排序方式','Sort by')}">${options({
    priority:tr('按投入优先级','Highest priority'), potential:tr('按商业潜力','Highest potential'),
    group:tr('分类浏览','Browse by category')}, order)}</select>${icon('down')}</span>` : '';
  const groups = Object.keys(chatGroups).filter(k => sources.some(p => p.group === k) || group === k);
  const connected = tr('已有接力板', 'With boards');
  const choices = Object.fromEntries(groups.map(k => [k, chatGroups[k]]));
  const select = groups.length || group ? `<span class="select-shell"><select id="shelfGroup" aria-label="${tr('项目分类','Category')}">${options({'':tr('全部分类','All categories'), ...choices, connected}, group)}</select>${icon('down')}</span>` : '';
  const n = Object.keys(archive).length;
  const controls = `<div class="shelf-filters">
    <div role="group" aria-label="${tr('项目列表', 'Project lists')}">
      <button data-shelf="stored" aria-pressed="${view === 'stored'}">${tr('候选', 'Candidates')} <b>${counts.stored-n}</b></button>
      <button data-shelf="daily" aria-pressed="${daily}">${tr('每日同步', 'Daily sync')} <b>${counts.daily}</b></button>
      <button data-shelf="archive" aria-pressed="${archived}">${tr('仓库', 'Archive')} <b>${n}</b></button>
    </div>
    <span class="shelf-selects">${select}<span class="select-shell"><select id="shelfStage" aria-label="${tr('项目阶段', 'Project stage')}">${options({'':tr('全部阶段','All stages'), ...(!daily && shelf?.count ? chatStages : stages)}, stage)}</select>${icon('down')}</span>${sort}</span>
  </div>`;
  if (!daily && shelf?.loading) return controls + `<p role="status">${tr('正在读取合集…', 'Loading collection…')}</p>`;
  if (!daily && shelf?.error) return controls + `<p role="alert">${html(shelf.error)} <button data-reload-chats>${tr('重试', 'Retry')}</button></p>`;
  const hint = daily
    ? tr('移入合集将停止日常同步，保留项目进度和历史。', 'Move a project to saved only to stop daily sync and keep its history.')
    : groups.length
      ? tr(`其中 ${sources.length} 个项目来自 Codex，进展截至所示对话日期，不自动同步。`,
           `${sources.length} projects from Codex. Progress reflects the dated chats and does not sync automatically.`)
      : tr('仅查看已有进度。更改阶段不会启动开发或开启同步。', 'Showing saved progress. Changing a stage won’t start work or sync.');
  const visible = group && group !== 'connected' ? [] : rows.filter(p => included(p) && (!stage || stage === p.stage));
  const chats = sources.filter(p => (!group || p.group === group) && (!stage || p.stage === stage) &&
    match(p.name, ...p.aliases, p.summary, p.progress, chatGroups[p.group], chatStages[p.stage], ...p.threads.map(t => t.title)));
  const empty = filtered || stage || group ? tr('没有匹配的项目。', 'No matching projects.')
    : daily ? tr('尚未选择每日同步的项目。', 'No projects selected for daily sync.')
      : archived ? tr('仓库为空。在候选项目旁选择「移入仓库」，可以标为待定或暂不投入。','Use Archive on a candidate to set it aside.')
      : n ? tr('暂无候选项目。可从仓库放回。','No candidates. You can restore projects from the archive.')
      : tr('暂无候选项目。可从「每日同步」移入。', 'Move a project here from Daily sync.');
  const tools = daily ? '' : shelfTools(visible.length + chats.length, archived, hasReview ? review : null);
  if (archived || (hasReview && order !== 'group')) {
    const items = [...chats, ...visible];
    return controls + tools + (items.length ? ranking(items, projectName, review, order, archived ? archive : null)
      : `<p class="empty">${empty}</p>`);
  }
  const sections = groups.filter(key => !group || key === group).map(key => {
    const items = chats.filter(p => p.group === key);
    return items.length ? groupTitle(chatGroups[key], items.length) + `<div class="shelf-list">${items.map(chatRow).join('')}</div>` : '';
  }).join('');
  return controls + tools + `<p class="shelf-hint">${hint}</p>` + sections +
    (visible.length && groups.length ? groupTitle(connected, visible.length) : '') +
    (visible.length ? `<div class="shelf-list">${visible.map(p => {
      const total = Object.values(p.counts).reduce((sum, n) => sum + n, 0);
      const detail = p.available ? p.stage_note || p.profile.summary : tr('项目目录不可用', 'Project unavailable');
      const disabled = p.available ? '' : 'disabled';
      return `<article class="shelf-row" data-project="${html(p.instance)}">
        ${daily ? '' : shelfCheckbox(p)}
        <div class="shelf-info">
          <h2><button class="shelf-name" data-visit="home" ${disabled}>${projectArt(p)}<span>${projectName(p)}</span></button></h2>
          ${detail ? preview(html(detail)) : ''}
        </div>
        <button class="shelf-stage" data-edit-stage title="${tr('更新项目进展','Update progress')}">${badge(p.stage)}${icon('pencil')}</button>
        <button class="shelf-tasks" data-visit="board" ${disabled}>
          ${tr('待办', 'Tasks')} <b>${p.available ? p.counts.done + ' / ' + total : '—'}</b>
          <progress aria-label="${tr('已完成待办', 'Tasks completed')}" value="${p.counts.done}" max="${total || 1}"></progress>
        </button>
        <div class="shelf-actions">
          <button data-project-chats ${disabled}>${tr('相关对话', 'Chats')}</button>
          <button data-sync-member="${!daily}" ${daily ? '' : disabled}>${daily ? tr('移入合集', 'Save only') : tr('加入每日同步', 'Add to daily sync')}</button>
          ${daily ? '' : archiveControl(p)}
        </div>
      </article>`;
    }).join('')}</div>` : sections ? '' : `<p class="empty">${empty}</p>`);
}

export function projectChats(data) {
  const rows = data.threads.filter(t => /^[a-f0-9-]{36}$/i.test(t.id));
  if (!rows.length) return `<p>${data.available ? tr('这个项目还没有可打开的对话。', 'No chats found for this project.')
    : tr('未找到可用的本机 Codex 对话索引。', 'Local Codex chat index unavailable.')}</p>`;
  return `<div class="project-chats">${rows.map(t =>
    `<a href="codex://threads/${t.id}"><span>${html(t.title)}</span><time>${html(new Date(t.updated_at).toLocaleDateString())}</time>${icon('arrow')}</a>`
  ).join('')}</div>`;
}
