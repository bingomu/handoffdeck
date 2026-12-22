import { html, options } from './common.js';
import { tr } from './i18n.js';
import { money, periodValues, rate } from './ledger.js';

const stamp = (p) => (p.start === p.end ? p.start : p.start + ' – ' + p.end);
const number = (n) => (n === null ? '—' : n.toLocaleString('en-US'));
const ledgerTitle = tr('经营记录', 'Operating metrics');
const visitor = tr('访问人数', 'Visitors');
const core = tr('完成核心操作', 'Activated users');
const buyer = tr('付费人数', 'Paying users');
const periodPath = [ledgerTitle, ['visitors', visitor], ['activated', core], ['buyers', buyer]];
// Each pair must count the same unit. Never divide users by downloads, or join independent providers.
const paths = {
  play: [
    tr('本机试玩', 'Local playtest'),
    ['start', tr('开局次数', 'Starts')],
    ['finish', tr('结算次数', 'Finishes')],
  ],
  game: [
    tr('外部试玩', 'External playtest'),
    ['players', tr('试玩人数', 'Players')],
    ['completions', tr('完成试玩人数', 'Players finishing')],
  ],
  desktop: [tr('桌面应用', 'Desktop app'), ['activations', tr('激活人数', 'Activations')], ['buyers', buyer]],
  ai: [
    tr('生成工具', 'AI tool'),
    ['generations', tr('成功生成次数', 'Generations')],
    ['exports', tr('导出次数', 'Exports')],
  ],
  editorial: [
    tr('内容生产', 'Editorial activity'),
    ['submitted', tr('非示例提交', 'Submissions')],
    ['approved', tr('过审文稿', 'Approved scripts')],
    ['delivered', tr('交付定稿', 'Final drafts')],
  ],
  search_console: [
    'Google Search Console',
    ['impressions', tr('展示次数', 'Impressions')],
    ['clicks', tr('点击次数', 'Clicks')],
  ],
};
const tips = {
  game: tr('核对试玩引导和首局难度', 'Review the tutorial and first-round difficulty'),
  desktop: tr('检查激活后能否顺利找到购买入口', 'Check whether activated users can find the purchase flow'),
  ai: tr('检查生成结果和导出流程', 'Check output quality and the export flow'),
  editorial: tr('检查文稿审核与定稿流程', 'Check script review and finalization'),
  open_source: tr('检查安装指引与首次运行体验', 'Review installation and first use'),
  internal: tr('检查试产流程与成果复用', 'Review pilot runs and reuse of their outputs'),
  search_console: tr('核对搜索意图与页面标题', 'Compare search intent with the page title'),
};
function category(project) {
  const sources = project?.pulse?.sources || [];
  const usage = sources.find((s) => s.provider === 'usage')?.scope;
  if (Object.hasOwn(tips, project?.kind)) return project.kind;
  if (Object.hasOwn(paths, usage)) return usage;
  if (sources.some((s) => s.provider === 'play')) return 'game';
  if (sources.some((s) => s.provider === 'editorial')) return 'editorial';
  const description = [project?.kind, project?.profile?.summary, project?.profile?.business?.channels].join(
    ' ',
  );
  if (/开源|open[- ]source/i.test(description)) return 'open_source';
  if (/内部工具|内部生产|internal tool/i.test(description)) return 'internal';
  if (/游戏|试玩|steam|\bgame\b/i.test(description)) return 'game';
  if (/桌面|插件|desktop|macos|extension/i.test(description)) return 'desktop';
  if (/生成式|生成工具|\bai\b/i.test(description)) return 'ai';
  return '';
}

function sourcesFor(project, p) {
  const { sources = [], signals = [] } = project?.pulse || {};
  const groups = [];
  for (const source of sources) {
    const { provider, scope } = source;
    const key = provider === 'usage' ? scope : provider;
    if (!Object.hasOwn(paths, key)) continue;
    const path = paths[key];
    const records = (project?.history?.observations?.length ? project.history.observations : signals)
      .filter(
        (r) => r.provider === provider && path.slice(1).some(([k]) => Number.isSafeInteger(r.metrics[k])),
      )
      .sort((a, b) => b.date.localeCompare(a.date));
    if (records.length) groups.push({ key, path, records, stale: source.state !== 'synced' });
  }
  groups.sort(
    (a, b) => Number(a.stale) - Number(b.stale) || b.records[0].date.localeCompare(a.records[0].date),
  );
  if (p || !groups.length) {
    const group = {
      key: 'period',
      path: periodPath,
      records: [{ date: p ? stamp(p) : '', metrics: p ? periodValues(p) : {} }],
    };
    if (p && !periodPath.slice(1).some(([k]) => group.records[0].metrics[k] !== null)) groups.push(group);
    else groups.unshift(group);
  }
  return groups;
}

function funnel(project, p, chosen) {
  const groups = sourcesFor(project, p);
  const group = groups.find((g) => g.key === chosen.source) || groups[0];
  const { key, path, records, stale } = group;
  const period = key === 'period';
  const record = records.find((r) => r.date === chosen.day) || records[0];
  const points = path.slice(1).map(([k, label]) => {
    const n = record.metrics[k];
    return { label, n: Number.isSafeInteger(n) && n >= 0 ? n : null };
  });
  const peak = Math.max(1, ...points.map((v) => v.n));
  const differences = [];
  const rows = points
    .map(({ label, n }, i) => {
      const prior = points[i - 1]?.n;
      const ratio = i ? rate(n, prior) : '';
      if (i && ratio !== '—') {
        const name = points[i - 1].label + ' → ' + label;
        differences.push(
          `${name} · ${number(n)} / ${number(prior)} · ${tr('相差', 'Difference')} ${number(prior - n)}`,
        );
      }
      const part = (n * 100) / peak;
      return `<div class="eco-stage">
      <div><span>${label}</span><strong>${number(n)}</strong></div>
      <div class="eco-track" aria-hidden="true">${
        n === null
          ? ''
          : `<svg viewBox="0 0 100 20" preserveAspectRatio="none"><rect x="${(100 - part) / 2}" width="${part}" height="20"/></svg>`
      }</div>
      ${i ? `<small>${tr('占上一步', 'vs previous')} <b>${ratio}</b></small>` : ''}
    </div>`;
    })
    .join('');
  const kind = period ? category(project) : key === 'play' ? 'game' : key;
  const suggested = {
    game: tr('可将首次完成试玩记为核心操作。', 'Use finishing a first playtest as an activation milestone.'),
    desktop: tr(
      '可将首次完成安装并使用记为核心操作。',
      'Consider counting a first successful use after installation.',
    ),
    ai: tr('可将首次成功生成记为核心操作。', 'Consider counting the first successful generation.'),
    internal: tr('可记录首次试产及复用人数。', 'Track first pilots and repeat users.'),
    open_source: tr('可记录首次运行及复用人数。', 'Track first runs and repeat users.'),
  };
  if (period && !p) {
    return `<div class="eco-heading"><h2>${tr('转化漏斗', 'Conversion funnel')}</h2></div>
      <ol class="eco-steps">${points.map((v) => `<li>${v.label}</li>`).join('')}</ol>
      <p>${suggested[kind] || tr('按同一周期记录各步人数，查看相邻两步的占比。', 'Record people per step for a single period to compare adjacent stages.')}</p>
      <button type="button" data-eco-record>${tr('录入人数', 'Record users')}</button>`;
  }
  const reversed = points.some(({ n }, i) => i && points[i - 1].n !== null && n > points[i - 1].n);
  const missing = points.filter((v) => v.n === null).map((v) => v.label);
  const tip =
    reversed || missing.length
      ? tr('核对来源和两步的统计范围', 'Check the source and stage definitions')
      : tips[kind] || tr('检查首次使用与付款流程', 'Review onboarding and checkout');
  const summary = points.map((v) => v.label + ' ' + number(v.n)).join(' → ');
  const note = period
    ? tr(
        '各项按周期分别去重。核心操作以经营记录的定义为准。',
        'Each stage counts unique users independently. Activation follows the operating record.',
      )
    : tr('仅比较同一来源、同一天的记录。', 'Only counts from this source on this day are compared.');
  const warning = reversed
    ? tr('后一步数量更高，请先核对统计范围。', 'A later count is higher. Check how each step is counted.')
    : missing.length
      ? tr('待补充', 'Missing') + ' · ' + missing.join(' / ')
      : tr(
          '各步占比只表示数量关系，无法追踪个人流失。',
          'These ratios compare totals and cannot track individual drop-off.',
        );
  const context = [path[0], record.date, p && period ? p.source : ''].filter(Boolean).join(' · ');
  const evidence = [context, summary, ...differences, warning].join('\n');
  const sources = Object.fromEntries(groups.map((g) => [g.key, g.path[0]]));
  return `<div class="eco-heading"><h2>${tr('转化漏斗', 'Conversion funnel')}</h2>
    ${groups.length > 1 ? `<select data-eco-source aria-label="${tr('漏斗来源', 'Funnel source')}">${options(sources, key)}</select>` : `<span>${path[0]}</span>`}</div>
    ${
      period
        ? ''
        : `<div class="eco-day">${stale ? tr('上次同步记录', 'Last available snapshot') : tr('统计日', 'Recorded day')}
      ${records.length > 1 ? `<select data-eco-day aria-label="${tr('选择统计日', 'Select a day')}">${options(Object.fromEntries(records.map((r) => [r.date, r.date])), record.date)}</select>` : html(record.date)}</div>`
    }
    <div class="eco-stages">${rows}</div>
    <p>${warning}</p>
    <details><summary>${tr('查看依据与跟进', 'Evidence and follow-up')}</summary>
      <p>${html(context)}</p>${differences.map((line) => `<p>${line}</p>`).join('')}<p>${note} ${tr('缺项、分母为零或后一步更多时不计算占比。', 'No ratio for missing counts, a zero base or an increase.')}</p>
      <p>${tip}</p>
      ${period && !p?.provider ? `<button type="button" data-eco-follow>${tr('查看本期建议', 'Review period suggestion')}</button>` : `<button type="button" data-insight-task="${tip}" data-insight-note="${html(evidence)}">${tr('转为待办', 'Create task')}</button>`}
    </details>`;
}

const amounts = {
  gross: tr('销售总额', 'Gross sales'),
  refunds: tr('退款', 'Refunds'),
  marketing: tr('获客投入', 'Acquisition'),
  costs: tr('其他支出', 'Other costs'),
  net: tr('经营净额', 'Net result'),
};
function waterfall(p) {
  const heading = `<div class="eco-heading"><h2>${tr('盈利瀑布图', 'Profit waterfall')}</h2><span>${html(p?.currency)}</span></div>`;
  if (p?.provider)
    return heading + `<p>${tr('此来源没有提供收支。收入、退款和成本保持未知。','This source has no financial data. Sales, refunds and costs remain unknown.')}</p>
    <a class="hist-example" target="_blank" rel="noopener noreferrer" href="/showcase.html?lang=${tr('zh','en')}#analytics">${tr('查看盈利瀑布演示','Explore a sample waterfall')} ↗</a>`;
  if (!p)
    return (
      heading +
      `<p>${tr('补齐同一周期的销售额、退款、获客投入和其他支出，就能看到每笔支出如何影响经营净额。', 'Add sales, refunds, acquisition and other costs for one period to see the effect of each expense.')}</p>
    <button type="button" data-eco-record>${tr('录入收支', 'Record finances')}</button>`
    );
  const values = periodValues(p);
  const { net, gross } = values;
  const missing = Object.keys(amounts).filter((k) => k !== 'net' && values[k] === null);
  const low = Math.min(0, net);
  const scale = Math.max(1, gross - low);
  const x = (cents) => ((cents - low) * 100) / scale;
  let balance = 0;
  const rows = Object.entries(amounts)
    .map(([key, label]) => {
      const amount = values[key];
      const expense = key !== 'gross' && key !== 'net';
      const from = expense ? balance : 0;
      const to = net === null ? null : expense ? balance - amount : amount;
      balance = to;
      const negative = expense || amount < 0;
      const value = amount === null ? '—' : (negative && amount !== 0 ? '−' : '') + money(Math.abs(amount));
      const bar =
        net === null
          ? ''
          : `<span class="eco-bar"><svg viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
        <line class="eco-axis" x1="${x(0)}" x2="${x(0)}" y1="0" y2="32"/>
        ${key === 'gross' ? '' : `<line x1="${x(key === 'net' ? to : from)}" x2="${x(key === 'net' ? to : from)}" y1="0" y2="8"/>`}
        ${key === 'net' ? '' : `<line x1="${x(to)}" x2="${x(to)}" y1="${amount === 0 ? 8 : 24}" y2="32"/>`}
        <rect x="${x(Math.min(from, to))}" width="${(Math.abs(to - from) * 100) / scale}" y="8" height="16"/>
      </svg></span>`;
      return `<div data-eco-amount="${key}" class="${negative ? 'eco-out' : 'eco-in'}">
      <span>${label}</span>${bar}<b>${value}</b></div>`;
    })
    .join('');
  let message;
  if (missing.length) {
    message = tr('待补充', 'Missing') + ' · ' + missing.map((k) => amounts[k]).join(' / ');
  } else if (!gross) {
    message = tr('销售额为零，无法计算净额占比。', 'No margin ratio with zero sales.');
  } else if (net < 0) {
    const pct =
      -net <= gross
        ? rate(-net, gross)
        : ((-net * 100) / gross).toLocaleString('en-US', { maximumFractionDigits: 1 }) + '%';
    message = tr('亏损占销售额', 'Loss as a share of sales') + ' ' + pct;
  } else {
    message = tr('净额占销售额', 'Net as a share of sales') + ' ' + rate(net, gross);
  }
  const long = Object.keys(amounts).some((k) => Math.abs(values[k]) >= 100000000);
  return (
    heading +
    `<div class="eco-amounts ${long ? 'is-wide' : ''}">${rows}</div>
    <p>${message}</p>
    <details><summary>${tr('核对收支', 'Check the figures')}</summary>
      <p>${html([stamp(p), p.source].filter(Boolean).join(' · '))}</p>
      <p>${tr('经营净额 = 销售额 − 退款 − 获客投入 − 其他支出（含手续费）。四项均需有记录。', 'Net = gross sales − refunds − acquisition − other costs (including fees). All four inputs are required.')}</p>
      <button type="button" data-eco-record>${tr('编辑记录', 'Edit period')}</button>
    </details>`
  );
}

const fields = {
  price: tr('单价', 'Unit price'),
  quantity: tr('销售数量', 'Units sold'),
  cost: tr('每份变动成本', 'Cost per unit'),
  fixed: tr('固定支出', 'Fixed costs'),
};
// Integer cents, including large scenarios where price × quantity exceeds Number.MAX_SAFE_INTEGER.
function scenario(values) {
  const cents = (s) => {
    const [whole, fraction = ''] = s.split('.');
    return BigInt(whole + fraction.padEnd(2, '0'));
  };
  const decimal = (amount) => {
    const abs = amount < 0n ? -amount : amount;
    return (amount < 0n ? '−' : '') + number(abs / 100n) + '.' + String(abs % 100n).padStart(2, '0');
  };
  const invalid = Object.keys(fields).filter(
    (k) => values[k] && !(k === 'quantity' ? /^\d{1,12}$/ : /^\d{1,12}(\.\d{1,2})?$/).test(values[k]),
  );
  if (invalid.length)
    return `<p class="eco-error">${invalid.map((k) => fields[k]).join(' / ')} · ${tr('数量填非负整数，金额填非负数，最多两位小数。', 'Use whole units and non-negative amounts with up to two decimals.')}</p>`;
  if (Object.keys(fields).some((k) => !values[k]))
    return `<p>${tr('请填齐四项。变动成本包括每份手续费，没有支出请填 0。', 'Complete all four fields. Include per-sale fees in unit costs. Enter 0 for no cost.')}</p>`;
  const price = cents(values.price),
    fixed = cents(values.fixed);
  const quantity = BigInt(values.quantity);
  const contribution = price - cents(values.cost);
  const result = quantity * contribution - fixed;
  const target = contribution > 0n ? (fixed + contribution - 1n) / contribution : null;
  const breakeven =
    target === null
      ? contribution === 0n && fixed === 0n
        ? tr('始终持平', 'Always even')
        : tr('增销无法回本', 'No gain from more sales')
      : number(target);
  const columns = [
    [tr('销售额', 'Sales'), decimal(price * quantity)],
    [tr('每份贡献', 'Contribution per unit'), decimal(contribution)],
    [tr('保本销量', 'Break-even units'), breakeven],
    [tr('预计盈亏', 'Projected result'), decimal(result)],
  ];
  const next =
    target === null
      ? tr('检查定价或降低每份成本。', 'Review pricing and per-unit costs.')
      : target > quantity
        ? tr(
            `还需售出 ${number(target - quantity)} 份才能保本。`,
            `Sell ${number(target - quantity)} more to break even.`,
          )
        : tr('预计可覆盖固定支出。', 'Projected contribution covers fixed costs.');
  return `<div class="eco-results ${result < 0n ? 'eco-loss' : ''}">${columns.map(([k, v]) => `<span>${k}<strong>${v}</strong></span>`).join('')}</div><p>${next}</p>`;
}

function calculator(p, project, draft) {
  const plan = project?.profile?.business;
  const currency = p?.currency || plan?.currency || '';
  const price = plan?.currency === currency && /^\d{1,12}(\.\d{1,2})?$/.test(plan?.price) ? plan.price : '';
  const values = { price, quantity: '1', cost: '', fixed: '', ...draft };
  return `<details class="eco-model" data-eco-currency="${html(currency)}">
    <summary>${tr('单品利润测算', 'Unit economics')} ${html(currency)} <span>${tr('仅模拟', 'Scenario only')}</span></summary>
    <div class="eco-fields">${Object.entries(fields)
      .map(
        ([key, label]) =>
          `<label>${label}<input type="text" inputmode="${key === 'quantity' ? 'numeric' : 'decimal'}" maxlength="${key === 'quantity' ? 12 : 15}" data-eco-field="${key}" value="${html(values[key])}"></label>`,
      )
      .join('')}</div>
    <div data-eco-result aria-live="polite">${scenario(values)}</div>
    <p>${price ? (project.profile?.draft ? tr('草案单价', 'Draft price') : tr('项目计划单价', 'Planned price')) + ' ' + html(price) + ' · ' : ''}${tr('预计盈亏 =（单价 − 每份变动成本）× 销量 − 固定支出。模拟不会写入经营记录。', 'Projected result = (price − unit cost) × units − fixed costs. Scenarios do not change operating records.')}</p>
  </details>`;
}

export function createEconomics(root, selectPeriod) {
  const chosen = {};
  const drafts = new Map();
  let project, p;
  root.addEventListener('change', ({ target }) => {
    if (target.matches('[data-eco-period]')) {
      chosen.source = 'period';
      selectPeriod(Number(target.value), !!p?.provider);
      root.querySelector('[data-eco-period]')?.focus({ preventScroll: true });
      return;
    }
    const source = target.matches('[data-eco-source]');
    if (!source && !target.matches('[data-eco-day]')) return;
    const area = target.closest('.eco-funnel');
    if (source) {
      chosen.source = target.value;
      chosen.day = '';
    } else chosen.day = target.selectedIndex ? target.value : '';
    const wasOpen = area.querySelector('details')?.open;
    area.innerHTML = funnel(project, p, chosen);
    if (wasOpen) area.querySelector('details').open = true;
    area.querySelector(source ? '[data-eco-source]' : '[data-eco-day]')?.focus({ preventScroll: true });
  });
  root.addEventListener('click', (e) => {
    if (e.target.closest('[data-eco-follow]')) {
      const action = root.querySelector('.insight-next');
      action?.scrollIntoView({ block: 'center' });
      action?.querySelector('button')?.focus({ preventScroll: true });
      return;
    }
    if (!e.target.closest('[data-eco-record]')) return;
    root.querySelector(p && !p.provider ? '#ledger [data-edit-period]' : '[data-collect="manual"]')?.click();
  });
  root.addEventListener('input', ({ target }) => {
    if (!target.matches('[data-eco-field]')) return;
    const model = target.closest('.eco-model');
    const currency = model.dataset.ecoCurrency;
    const draft = drafts.get(currency) || {};
    draft[target.dataset.ecoField] = target.value.trim();
    drafts.set(currency, draft);
    const all = Array.from(model.querySelectorAll('input'), (el) => [el.dataset.ecoField, el.value.trim()]);
    model.querySelector('[data-eco-result]').innerHTML = scenario(Object.fromEntries(all));
  });

  return (current, periods, selected) => {
    project = current;
    p = periods[selected];
    const currency = p?.currency || project?.profile?.business?.currency || '';
    const dates = Object.fromEntries(periods.map((v, i) => [i, stamp(v) + " · " + (v.provider ? v.source : v.currency)]));
    const heading = !p
      ? ''
      : `<div class="eco-heading"><h2>${p.provider ? tr('自动经营周期','Synced period') + (p.stale ? tr(' · 历史',' · Historical'):'') : tr('经营周期', 'Operating period')}</h2>
      ${periods.length > 1 ? `<select data-eco-period aria-label="${tr('选择经营周期', 'Select operating period')}">${options(dates, String(selected))}</select>` : `<span>${html(dates[0])}</span>`}
      </div>`;
    return `<section class="economics" data-synced="${!!p?.provider}">${heading}
      <div class="eco-panels">
        <section class="eco-funnel">${funnel(project, p, chosen)}</section>
        <section class="eco-waterfall">${waterfall(p)}</section>
      </div>
      ${calculator(p, project, drafts.get(currency))}
    </section>`;
  };
}
