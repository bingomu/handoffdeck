import { html, icon } from './common.js';
import { tr } from './i18n.js';
import { money, periodValues as values } from './ledger.js';

const metrics = {
  visitors: tr('访问人数', 'Visitors'),
  activated: tr('激活人数', 'Activated'),
  buyers: tr('付费人数', 'Payers'),
  paid: tr('付费率', 'Conversion'),
  returning: tr('回访人数', 'Returning'),
  gross: tr('销售总额', 'Gross sales'),
  net: tr('经营净额', 'Net result'),
};
const expenses = {
  refunds: tr('退款', 'Refunds'),
  marketing: tr('获客投入', 'Acquisition spend'),
  costs: tr('其他支出', 'Other costs'),
};
const monetary = (key) => key === 'gross' || key === 'net' || Object.hasOwn(expenses, key);
const range = (p) => (p.start === p.end ? p.start : p.start + ' – ' + p.end);
const days = (p) => 1 + (Date.parse(p.end) - Date.parse(p.start)) / 86400000;
const format = (value, digits = 0) => value.toLocaleString('en-US', { maximumFractionDigits: digits });

function display(key, value) {
  if (value === null) return '—';
  if (monetary(key)) return money(value);
  if (key === 'paid') {
    if (value > 0 && value < 0.1) return '<0.1%';
    if (value < 100 && value > 99.9) return '<100%';
    return format(value, 1) + '%';
  }
  return format(value);
}

function delta(key, value, previous) {
  const difference = value - previous;
  if (!difference) return tr('持平', 'Unchanged');
  const sign = difference > 0 ? '+' : '−';
  const abs = Math.abs(difference);
  if (key === 'paid') {
    const size = abs < 0.01 ? '<0.01' : format(abs, 2);
    return (difference > 0 ? '↑ ' : '↓ ') + size + tr(' 个百分点', ' pp');
  }
  return sign + display(key, abs);
}

function empty() {
  return `<div class="insight-blank">
   <svg aria-hidden="true" viewBox="0 0 210 148">
    <g stroke="none">
     <ellipse cx="103" cy="134" rx="89" ry="8" fill="#e9b976" opacity=".27"/>
     <path fill="#d6cf7a" d="M51 128Q6 131 8 93q29-2 43 35"/>
     <path fill="#9f9e49" d="M51 128Q18 93 40 68q24 11 11 60"/>
     <g transform="rotate(-7 102 69)">
       <rect x="48" y="15" width="108" height="115" rx="12" fill="#cb5528"/>
       <rect x="48" y="12" width="108" height="114" rx="12" fill="#f78b40"/>
       <rect x="56" y="20" width="92" height="98" rx="7" fill="#fffdf5"/>
       <path d="M74 48h54M74 63h31M74 78h21M74 93h14" stroke="#f3d6ae" stroke-width="6"/>
       <rect x="78" y="6" width="48" height="22" rx="8" fill="#e8a023"/>
       <rect x="78" y="4" width="48" height="20" rx="8" fill="#ffcc46"/>
       <rect x="92" y="10" width="20" height="6" rx="3" fill="#eaaa29"/>
     </g>
     <path d="M159 99l28 28" stroke="#a54522" stroke-width="17"/>
     <path d="M160 99l27 27" stroke="#e4622c" stroke-width="13"/>
     <circle cx="135" cy="79" r="38" fill="#d57f1f"/>
     <circle cx="135" cy="76" r="38" fill="#ffc545"/>
     <circle cx="135" cy="76" r="30" fill="#fff6dc"/>
     <path d="M115 63q6-9 17-10" stroke="#fff" stroke-width="5"/>
     <path d="M121 76l10 9 18-20" stroke="#87933e" stroke-width="7"/>
     <path fill="#ffa725" d="M181 25l4 10 11 4-11 4-4 11-4-11-10-4 10-4zM25 46l3 7 7 2-7 3-3 7-2-7-7-3 7-2z"/>
    </g>
   </svg>
   <div><h2>${tr('从第一期真实数据开始', 'Start with one real period')}</h2>
   <p>${tr('先记一周的访问和付费人数，看看有多少访客愿意付费。把优化建议转成待办，下周再来对比变化。', 'Enter a week of visitors and payers to see conversion. Create a task from a suggestion, then compare results next week.')}</p></div>
  </div>`;
}

// One suggestion anchored to a specific period. Trends are evidence, not causes.
function suggestion(p, current, previous) {
  const { visitors, activated, buyers, paid, returning, net, gross } = current;
  const conflict = ['activated', 'buyers', 'returning'].find(
    (k) => visitors !== null && current[k] > visitors,
  );
  if (conflict)
    return [
      tr('核对人数统计范围', 'Check who was counted'),
      tr(
        `${metrics[conflict]}为 ${format(current[conflict])}，超过 ${format(visitors)} 位访客。核对渠道、时段和去重方式。`,
        `${metrics[conflict]} total ${format(current[conflict])} against ${format(visitors)} visitors. Check channels, dates and deduplication.`,
      ),
    ];
  if (net < 0) {
    const highest = Object.keys(expenses).sort((a, b) => current[b] - current[a])[0];
    return [
      tr(`复查本期${expenses[highest]}`, `Review ${expenses[highest].toLowerCase()}`),
      tr(
        `本期收支缺口为 ${p.currency} ${money(-net)}。${expenses[highest]}为 ${money(current[highest])}，是最大扣减项。核对明细，找出下一期可减少的一笔。`,
        `Net loss was ${p.currency} ${money(-net)}. The largest deduction was ${expenses[highest].toLowerCase()} at ${money(current[highest])}. Review the breakdown for one avoidable cost.`,
      ),
    ];
  }
  if (visitors === 0)
    return [
      tr('验证访问数据是否正常采集', 'Verify visit tracking'),
      tr(
        '本期记录了 0 位访客。核对站点访问记录和渠道链接，确认统计是否遗漏。',
        'No visitors were recorded. Review access logs and campaign links for tracking gaps.',
      ),
    ];
  if (activated === 0 && visitors > 0)
    return [
      tr('检查首次使用流程', 'Check onboarding'),
      tr(
        `${format(visitors)} 位访客中无人完成核心操作。用新用户身份走一遍流程，核对入口和事件记录。`,
        `None of ${format(visitors)} visitors completed the key action. Test the first visit and check the event log.`,
      ),
    ];
  if (paid === 0)
    return [
      tr('排查付费入口', 'Inspect the purchase flow'),
      tr(
        `本期有 ${format(visitors)} 位访客，付费人数为 0。先确认是否已开放购买，再检查价格展示和支付入口。`,
        `No payers among ${format(visitors)} visitors. Check whether sales are open, then inspect pricing and checkout.`,
      ),
    ];
  if (previous && previous.paid !== null && paid !== null && previous.paid > paid)
    return [
      tr('按渠道复查付费率下降的环节', 'Review conversion by channel'),
      tr(
        `付费率较上一期下降，本期 ${format(visitors)} 位访客中有 ${format(buyers)} 位付费。按渠道对比两期数据，核对降幅最大的渠道。`,
        `Conversion fell. This period, ${format(buyers)} of ${format(visitors)} visitors paid. Compare both periods by channel to locate the biggest drop.`,
      ),
    ];
  if (visitors === null || buyers === null)
    return [
      tr('补齐付费率所需数据', 'Complete conversion tracking'),
      tr(
        '付费率需要同一周期内去重的访问和付费人数。核对两项来源，补录缺失值。',
        'Use unique visitor and payer counts from the same period. Check both sources and add missing values.',
      ),
    ];
  if (gross === 0 && buyers > 0)
    return [
      tr('核对付款和销售记录', 'Reconcile payments and sales'),
      tr(
        `已记录 ${format(buyers)} 位付费用户，销售总额为 0。核对统计时区、订单状态和结算时间。`,
        `${format(buyers)} payers were recorded with zero gross sales. Check time zones, payment status and settlement dates.`,
      ),
    ];
  if (net === null)
    return [
      tr('核对本期收支', 'Reconcile this period'),
      tr(
        '经营净额还缺数据。核对销售额、退款、获客投入及其他支出，只有确认无发生的项目才填 0。',
        'Check gross sales, refunds, acquisition spend and other costs. Enter zero only for confirmed zeros.',
      ),
    ];
  if (returning === 0)
    return [
      tr('复查用户第二次访问的路径', 'Review the return visit'),
      tr(
        '本期回访人数为 0。检查回访识别方式，再确定哪项功能值得用户回来使用。',
        'No returning visitors were recorded. Check how repeat visits are identified and what could bring visitors back.',
      ),
    ];
  return [
    tr('对比各渠道的付费表现', 'Compare sales channels'),
    tr(
      `本期 ${format(visitors)} 位访客中有 ${format(buyers)} 位付费。按渠道拆分这两项数据，选一个渠道测试新的购买提示。`,
      `${format(buyers)} of ${format(visitors)} visitors paid. Break both counts down by channel and choose one channel to test a new purchase prompt.`,
    ),
  ];
}

let chosen;
function trend(periods, selected, key) {
  const p = periods[selected];
  const first = Math.min(selected, Math.max(0, periods.length - 6));
  const rows = periods
    .slice(first, first + 6)
    .map((period, i) => {
      const mismatch = days(period) !== days(p) || (monetary(key) && period.currency !== p.currency);
      const value = mismatch ? null : values(period)[key];
      return { period, index: first + i, mismatch, value };
    })
    .reverse();
  const points = rows.map(({ value }) => value ?? 0);
  const includeYear = rows[0].period.start.slice(0, 4) !== rows.at(-1).period.start.slice(0, 4);
  const min = Math.min(0, ...points);
  const max = Math.max(0, ...points);
  const scale = max - min || 1;
  const unit = monetary(key) ? ' · ' + p.currency : '';
  const current = values(p)[key];
  const prior = rows.find((row) => row.index === selected + 1);
  const comparable = prior && prior.value !== null && current !== null;
  const change = comparable ? tr('较上一期 ', 'vs previous ') + delta(key, current, prior.value) : '';
  const note = rows.some((row) => row.mismatch)
    ? tr(
        '仅比较天数相同的周期，金额还需币种相同。',
        'Only equal lengths are compared. Amounts must share a currency.',
      )
    : periods.length === 1
      ? tr('再记录一期即可比较变化。', 'Add another period to compare changes.')
      : '';
  return `<div class="insight-readout">
      <span>${metrics[key] ?? expenses[key]}${html(unit)}</span><strong>${html(display(key, current))}</strong>
      <span>${html(change)}</span>
    </div>
    <div class="insight-bars">${rows
      .map(({ period, index, mismatch, value }) => {
        const text = mismatch ? tr('不可比', 'N/A') : display(key, value);
        const label =
          range(period) +
          ' · ' +
          (metrics[key] ?? expenses[key]) +
          ' ' +
          text +
          (monetary(key) ? ' ' + period.currency : '');
        return `<button type="button" data-show-period="${index}" aria-pressed="${index === selected}" title="${html(label)}" aria-label="${html(label)}">
        <time>${html(period.start.slice(includeYear ? 2 : 5).replaceAll('-', '/'))}</time>
        <span class="insight-track" style="--origin:${(100 * -min) / scale}%">
          <i style="left:${(100 * (Math.min(value ?? 0, 0) - min)) / scale}%;width:${(100 * Math.abs(value ?? 0)) / scale}%" class="${value < 0 ? 'loss' : ''}"></i></span>
        <span>${html(text)}</span></button>`;
      })
      .join('')}</div>
    ${note ? `<small>${note}</small>` : ''}`;
}

export function insights(journey, selected = 0) {
  const periods = journey.periods;
  if (!periods.length) return empty();
  if (!periods[selected]) selected = 0;
  const p = periods[selected],
    prior = periods[selected + 1];
  const current = values(p);
  const previous = prior && days(p) === days(prior) ? values(prior) : null;
  const [title, reason] = suggestion(p, current, previous);
  const note = [range(p), reason, p.source].filter(Boolean).join('\n');
  const records = periods.map(values);
  const allowed = Object.keys(metrics).filter((k) => records.some((v) => v[k] !== null));
  // An incomplete period can contain only individual expenses.
  if (!allowed.some((k) => current[k] !== null))
    allowed.push(...Object.keys(expenses).filter((k) => current[k] !== null));
  const active = allowed.includes(chosen)
    ? chosen
    : (['paid', 'gross', 'visitors', ...allowed].find((k) => current[k] !== null) ?? allowed[0]);
  const controls = allowed
    .map(
      (k) =>
        `<button type="button" data-insight-metric="${k}" aria-pressed="${k === active}">${metrics[k] ?? expenses[k]}</button>`,
    )
    .join('');
  const charts = [active, ...allowed.filter((k) => k !== active)]
    .filter(Boolean)
    .map(
      (k) =>
        `<div data-insight-chart="${k}" ${k === active ? '' : 'hidden'}>${trend(periods, selected, k)}</div>`,
    )
    .join('');
  return `<div class="insight-panel">
    ${
      allowed.length
        ? `<section class="insight-trend">
      <div class="insight-title"><h2>${tr('周期趋势', 'Period trends')}</h2><span>${html(range(p))}</span></div>
      <div class="insight-controls">${controls}</div>
      <div aria-live="polite">${charts}</div>
    </section>`
        : ''
    }
    <section class="insight-next">
      <div class="insight-title"><h2><svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10l2 2 4-4"/></svg>${tr('建议先查', 'Suggested check')}</h2></div>
      <h3>${html(title)}</h3><p>${html(reason)}</p>
      <button type="button" data-insight-task="${html(title)}" data-insight-note="${html(note)}">${icon('plus')}${tr('转为待办', 'Create task')}</button>
    </section>
  </div>`;
}

export function bindInsights(root) {
  root.addEventListener('click', (e) => {
    const control = e.target.closest('[data-insight-metric]');
    if (!control) return;
    chosen = control.dataset.insightMetric;
    const section = control.closest('.insight-trend');
    for (const b of section.querySelectorAll('[data-insight-metric]'))
      b.setAttribute('aria-pressed', b === control);
    for (const chart of section.querySelectorAll('[data-insight-chart]'))
      chart.hidden = chart.dataset.insightChart !== chosen;
  });
}
