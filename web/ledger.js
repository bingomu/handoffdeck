import { html, icon } from './common.js';
import { tr } from './i18n.js';

const users = ['visitors', 'activated', 'buyers', 'returning'];
const amounts = ['gross', 'refunds', 'marketing', 'costs'];
const labels = {
  visitors: tr('访问人数', 'Visitors'),
  activated: tr('完成核心操作', 'Activated users'),
  buyers: tr('付费人数', 'Paying users'),
  returning: tr('回访人数', 'Returning users'),
  gross: tr('销售总额', 'Gross sales'),
  refunds: tr('退款', 'Refunds'),
  marketing: tr('获客投入', 'Acquisition spend'),
  costs: tr('其他支出', 'Other costs'),
};
const missing = '—';
const count = (s) => (/^\d{1,12}$/.test(s) ? Number(s) : null);
const number = (n) => (n === null ? missing : n.toLocaleString('en-US'));
const cents = (s) => (/^\d{1,12}(?:\.\d{1,2})?$/.test(s) ? Math.round(Number(s) * 100) : null);
export function money(n) {
  return n === null
    ? missing
    : (n / 100).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
}
const dates = (p) => html(p.start === p.end ? p.start : p.start + ' – ' + p.end);
const currency = (p) => html(p.currency);
const netLabel = tr('经营净额', 'Net result');
const payerLabel = tr('获客投入 / 付费人数', 'Spend per paying user');
const rateLabel = tr('付费率', 'Paid conversion');
const editLabel = tr('编辑记录', 'Edit period');
const addLabel = tr('记录周期', 'Add period');

export function rate(part, visitors) {
  if (part === null || !visitors || part > visitors) return missing;
  const pct = (100 * part) / visitors;
  if (pct > 0 && pct < 0.1) return '&lt;0.1%';
  if (pct > 99.9 && pct < 100) return '&lt;100%';
  return pct.toLocaleString('en-US', { maximumFractionDigits: 1 }) + '%';
}

// All four entries are required. Integer cents keep subtraction exact within the input limits.
export function periodValues(p) {
  const [visitors, activated, buyers, returning] = users.map((k) => count(p[k]));
  const [gross, refunds, marketing, costs] = amounts.map((k) => cents(p[k]));
  const net = [gross, refunds, marketing, costs].includes(null) ? null : gross - refunds - marketing - costs;
  const paid = visitors && buyers !== null && buyers <= visitors ? (100 * buyers) / visitors : null;
  return { visitors, activated, buyers, returning, paid, gross, net, refunds, marketing, costs };
}

export function results(p) {
  const { net, gross, buyers, visitors, marketing } = periodValues(p);
  const spend = buyers && marketing !== null ? Math.round(marketing / buyers) : null;
  const tone = net > 0 ? 'positive' : net < 0 ? 'negative' : '';
  return {
    net: `<strong class="ledger-${tone}">${money(net)}</strong>`,
    spend: money(spend),
    paid: rate(buyers, visitors),
    gross: money(gross),
  };
}

function report(p) {
  const visitors = count(p.visitors);
  const { net, spend } = results(p);
  const reach = users
    .map((key) => {
      const n = count(p[key]);
      const pct = rate(n, visitors);
      const bar =
        pct === missing
          ? ''
          : `<div class="ledger-bar" aria-hidden="true">
      <i style="width:${Math.min(100, (100 * n) / visitors)}%"></i></div>`;
      return `<div class="ledger-user"><dt>${labels[key]}</dt><dd>${number(n)}</dd>
      <dd>${pct}</dd>${bar}</div>`;
    })
    .join('');
  const cash = amounts
    .map((key) => `<div><dt>${labels[key]}</dt><dd>${money(cents(p[key]))}</dd></div>`)
    .join('');
  return `<div class="ledger-panels">
    <section><div class="ledger-line"><h3>${tr('用户转化', 'Conversion')}</h3>
      <span>${tr('占访问人数', 'Share of visitors')}</span></div>
      <dl>${reach}</dl></section>
    <section><div class="ledger-line"><h3>${tr('收支明细', 'Income and expenses')}</h3>
      <span>${currency(p)}</span></div><dl class="ledger-cash">${cash}
      <div class="ledger-total"><dt>${netLabel}</dt><dd>${net}</dd></div>
      <div><dt>${payerLabel}</dt><dd>${spend}</dd></div>
    </dl></section>
  </div>
  ${p.source ? `<p class="ledger-source"><b>${tr('渠道与依据', 'Channels and sources')}</b>${html(p.source)}</p>` : ''}
  <p class="ledger-note">${tr(
    '回访人数指本期来访的老用户。获客投入按本期全部付费用户均摊。缺少数据或分母为零时显示「—」。',
    'Returning visitors used the product before this period. Spend is divided by all payers. A dash means missing data or a zero denominator.',
  )}</p>`;
}

function history(periods, selected) {
  if (periods.length < 2) return '';
  const headers = [tr('周期', 'Period'), labels.visitors, labels.buyers, rateLabel, labels.gross, netLabel];
  return `<details class="ledger-history" ${periods.length < 5 ? 'open' : ''}>
    <summary>${tr('历史对比', 'Compare periods')} · ${periods.length}</summary>
    <div class="ledger-columns" aria-hidden="true">${headers.map((label) => `<span>${label}</span>`).join('')}</div>
    ${periods
      .map((p, index) => {
        const r = results(p);
        const cells = [
          number(count(p.visitors)),
          number(count(p.buyers)),
          r.paid,
          money(cents(p.gross)),
          r.net,
        ];
        return `<button type="button" class="ledger-columns" data-show-period="${index}" aria-pressed="${index === selected}">
        <span>${dates(p)} · ${currency(p)}</span>
        ${cells.map((v, i) => `<span><small>${headers[i + 1]}</small>${v}</span>`).join('')}
      </button>`;
      })
      .join('')}
  </details>`;
}

export function ledger(journey, selected = 0, includeAdd = true) {
  const periods = journey.periods;
  const p = periods[selected];
  return `<section id="ledger" aria-labelledby="ledgerTitle">
    <header class="ledger-line"><h2 id="ledgerTitle">${tr('经营记录', 'Operating metrics')}</h2>
      ${
        !includeAdd
          ? ''
          : periods.length < 120
            ? `<button type="button" class="ledger-primary" data-add-period>${icon('plus')}${addLabel}</button>`
            : `<span>${tr('已达 120 条上限', '120-period limit reached')}</span>`
      }
    </header>
    ${
      p
        ? `<div class="ledger-line ledger-date">
      <strong>${dates(p)}</strong><button type="button" data-edit-period="${selected}">${icon('pencil')}${editLabel}</button>
      </div>${report(p)}${history(periods, selected)}`
        : `<p class="ledger-empty">${tr(
            '从有数据的一周或一个月开始。先记访问和付费人数，就能看到付费率。补齐销售额、退款和两项支出后，再看经营净额。',
            'Start with a week or month. Enter visitors and paying users to see conversion. Add sales, refunds and both expenses to see your net result.',
          )}</p>`
    }
  </section>`;
}

function editor(p) {
  const fields = (keys, mode) =>
    keys
      .map(
        (k) =>
          `<label class="field">${labels[k]}<input type="text" inputmode="${mode}" name="${k}" value="${html(p?.[k])}"></label>`,
      )
      .join('');
  return `<form id="periodForm" class="formpad" novalidate autocomplete="off">
    <div class="dialoghead"><h2 id="periodTitle">${p ? editLabel : addLabel}</h2>
      <button type="button" data-dismiss class="iconbtn" aria-label="${tr('关闭', 'Close')}">${icon('close')}</button></div>
    <div class="ledger-fields ledger-dates">
      <label class="field">${tr('开始日期', 'Start date')}<input required type="date" name="start" value="${html(p?.start)}"></label>
      <label class="field">${tr('结束日期', 'End date')}<input required type="date" name="end" value="${html(p?.end)}"></label>
      <label class="field">${tr('币种', 'Currency')}<input required type="text" name="currency" list="periodCurrencies" placeholder="CNY / USD" value="${html(p?.currency)}"></label>
      <datalist id="periodCurrencies">${['CNY', 'USD', 'EUR', 'GBP', 'HKD', 'JPY', 'CAD', 'TWD'].map((c) => `<option value="${c}"></option>`).join('')}</datalist>
    </div>
    <p class="ledger-note">${tr('起止日都计入本期。未知留空，确认没有时填 0。', 'Both dates are inclusive. Leave unknowns blank. Enter 0 for a confirmed zero.')}</p>
    <fieldset><legend>${tr('用户人数', 'Unique users')}</legend>
      <div class="ledger-fields">${fields(users, 'numeric')}</div>
      <p class="ledger-note">${tr('各项按人去重。回访指本期来访、此前也使用过产品的用户。', 'Count each person once per metric. Returning users also visited before this period.')}</p>
    </fieldset>
    <fieldset><legend>${tr('收支', 'Income and expenses')}</legend>
      <div class="ledger-fields">${fields(amounts, 'decimal')}</div>
      <p class="ledger-note">${tr('净额 = 销售总额 − 退款 − 获客投入 − 其他支出（含手续费）。', 'Net = gross sales − refunds − acquisition spend − other costs, including fees.')}</p>
    </fieldset>
    <label class="field">${tr('渠道与数据来源（选填）', 'Channels and sources (optional)')}
      <textarea name="source" maxlength="300" rows="2" placeholder="${tr('如官网、应用商店、支付后台对账单', 'Website, app store or payment statements')}">${html(p?.source)}</textarea>
    </label>
    <div id="periodPreview" aria-live="polite"></div>
    <p class="formerror" role="alert"></p>
    <div class="actions"><button type="button" data-dismiss>${tr('取消', 'Cancel')}</button>
      <button type="submit" class="ledger-primary">${tr('保存记录', 'Save period')}</button></div>
  </form>`;
}

function validate(p, periods, index) {
  if (!p.start || !p.end || p.start > p.end)
    return tr('请填写完整日期，结束日不能早于开始日。', 'Enter both dates in chronological order.');
  if (periods.some((other, i) => index !== i && p.start <= other.end && other.start <= p.end))
    return tr(
      '日期与已有记录重叠，请调整起止日。',
      'This period overlaps an existing record. Adjust the dates.',
    );
  if (!/^[A-Z]{3}$/.test(p.currency))
    return tr('币种请填三位字母，例如 CNY。', 'Use a three-letter currency code such as USD.');
  if (users.some((k) => p[k] && count(p[k]) === null))
    return tr('人数请填非负整数，最多 12 位。', 'Use up to 12 digits for each user count, with no decimals.');
  if (amounts.some((k) => p[k] && cents(p[k]) === null))
    return tr(
      '金额请填非负数，最多 12 位整数和 2 位小数。',
      'Amounts allow 12 digits and up to two decimals. Use nonnegative values.',
    );
  if (![...users, ...amounts].some((k) => p[k]))
    return tr('至少填写一项人数或金额。', 'Enter at least one count or amount.');
}

export function bindLedger(root, { get, save, say, select }) {
  const dialog = document.createElement('dialog');
  dialog.id = 'periodDialog';
  dialog.setAttribute('aria-labelledby', 'periodTitle');
  document.body.append(dialog);
  let dirty = false;
  let saving = false;
  function dismiss() {
    if (!saving && (!dirty || confirm(tr('放弃尚未保存的记录？', 'Discard this unsaved record?'))))
      dialog.close();
  }
  dialog.oncancel = (event) => {
    event.preventDefault();
    dismiss();
  };
  dialog.onclick = (event) => {
    if (event.target.closest('[data-dismiss]')) dismiss();
  };
  window.addEventListener('beforeunload', (event) => {
    if (dialog.open && (dirty || saving)) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  function selectPeriod(selected, origin) {
    if (select?.(selected, origin)) return;
    root.querySelector('#ledger').outerHTML = ledger(get(), selected);
    root.querySelector('.ledger-history').open = true;
    root.querySelector('[data-edit-period]').focus({ preventScroll: true });
    root.querySelector('#ledger').scrollIntoView({ block: 'start' });
  }
  root.addEventListener('click', (event) => {
    const button = event.target.closest('[data-add-period],[data-edit-period],[data-show-period]');
    if (!button || dialog.open) return;
    const base = get();
    if (button.hasAttribute('data-show-period')) {
      selectPeriod(Number(button.dataset.showPeriod), button);
      return;
    }
    const index = button.hasAttribute('data-add-period') ? -1 : Number(button.dataset.editPeriod);
    dialog.innerHTML = editor(base.periods[index]);
    const form = dialog.querySelector('form');
    const error = form.querySelector('.formerror');
    const read = () => {
      const p = Object.fromEntries(Array.from(new FormData(form), ([key, value]) => [key, value.trim()]));
      p.currency = p.currency.toUpperCase();
      return p;
    };
    const preview = () => {
      const p = read();
      const r = results(p);
      form.querySelector('#periodPreview').innerHTML = `<span>${rateLabel}<strong>${r.paid}</strong></span>
        <span>${payerLabel}<strong>${r.spend}</strong></span><span>${netLabel}${r.net}</span>`;
    };
    dirty = false;
    form.oninput = () => {
      dirty = true;
      error.textContent = '';
      preview();
    };
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (saving) return;
      const p = read();
      const problem = validate(p, base.periods, index);
      if (problem) {
        error.textContent = problem;
        error.scrollIntoView({ block: 'nearest' });
        return;
      }
      const periods = [...base.periods];
      periods[index < 0 ? periods.length : index] = p;
      periods.sort((a, b) => b.start.localeCompare(a.start));
      saving = form.inert = true;
      try {
        await save({ ...base, periods });
        dirty = false;
        dialog.close();
        // The parent refreshes with the latest period. Keep backfilled entries visible.
        const selected = get().periods.findIndex((period) => period.start === p.start);
        if (selected > 0) selectPeriod(selected);
        else if (selected === 0) select?.(selected);
        say(tr('经营记录已保存', 'Period saved'));
      } catch (err) {
        error.textContent =
          err.data?.code === 'journey_conflict'
            ? tr(
                '其他窗口已更新记录。输入已保留，请核对新版再编辑。',
                'Records changed elsewhere. Your input is preserved. Review the latest version before editing.',
              )
            : err.message;
        error.scrollIntoView({ block: 'nearest' });
      } finally {
        saving = form.inert = false;
      }
    };
    preview();
    dialog.showModal();
    dialog.scrollTop = 0;
  });
}
