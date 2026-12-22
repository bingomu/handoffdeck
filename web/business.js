import { html, icon } from './common.js';
import { tr, isEnglish } from './i18n.js';

const labels = {
  aliases: tr('别名或原名', 'Also known as'),
  channels: tr('发布渠道', 'Release channels'),
  price: tr('计划单价', 'Unit price'),
  period: tr('核算周期', 'Revenue period'),
  pricing: tr('定价与测算依据', 'Pricing and assumptions'),
  target: tr('营收目标', 'Revenue target'),
  current: tr('实际营收', 'Actual revenue'),
  cost: tr('预算上限', 'Budget cap'),
  currency: tr('币种', 'Currency'),
};
const edit = (target, label) =>
  `<button type="button" class="plain" data-profile="${target}" aria-label="${label}">${icon('pencil')}${tr('编辑', 'Edit')}</button>`;
const money = (plan, value) => {
  if (!value) return tr('未填写', 'Not set');
  const symbol = { CNY: '¥', USD: '$', EUR: '€', GBP: '£' }[plan.currency] || plan.currency + ' ';
  return html(
    symbol +
      Number(value).toLocaleString('en-US', {
        minimumFractionDigits: value.includes('.') ? 2 : 0,
        maximumFractionDigits: 2,
      }),
  );
};

// Round up the number of full-price sales using integer minor units.
function sales(plan) {
  const cents = (s) => BigInt(s.split('.')[0]) * 100n + BigInt((s.split('.')[1] || '').padEnd(2, '0'));
  if (![plan.target, plan.price].every((v) => /^\d{1,12}(\.\d{1,2})?$/.test(v) && Number(v) > 0)) return '';
  const price = cents(plan.price);
  const units = ((cents(plan.target) + price - 1n) / price).toLocaleString('en-US');
  return tr(
    `按计划单价需售出 ${units} 份，未扣费用和退款。`,
    `${units} sales at this price before fees and refunds.`,
  );
}

// Keep the complete text in the page, even when the first lines are enough.
export function excerpt(text, limit = 70) {
  let prefix = '';
  let boundary = 0;
  for (const c of text) {
    limit -= c === '\n' ? 22 : c.codePointAt(0) < 128 ? 0.55 : 1;
    if (limit < 0) break;
    prefix += c;
    if (/[。！？；，\s]/u.test(c)) boundary = prefix.length;
  }
  if (text.length - prefix.length < 8) return html(text);
  if (boundary > prefix.length / 2) prefix = prefix.slice(0, boundary);
  const rest = text.slice(prefix.length);
  return html(prefix) + `<span class="more-copy"><span>…</span><span hidden>${html(rest)}</span><button type="button" aria-expanded="false" data-expand>${tr('展开', 'More')}</button></span>`;
}

export function launchPlan(p) {
  const plan = p.business;
  return `<section class="paper release-plan">
   <div class="section-title"><h2>${icon('channel-launch')}${tr('发布计划', 'Release plan')}</h2>${edit('channels', tr('编辑发布计划', 'Edit release plan'))}</div>
   <dl><div><dt>${labels.channels}</dt><dd>${excerpt(plan.channels || tr('待定', 'To be decided'), 44)}</dd></div>
   ${plan.price ? `<div><dt>${labels.price}</dt><dd>${money(plan, plan.price)} <small>${html(plan.currency)}</small></dd></div>` : ''}</dl>
   ${plan.pricing ? `<details class="pricing-info"><summary>${labels.pricing}${icon('down')}</summary><p class="pricing-note">${html(plan.pricing)}</p></details>` : ''}
   ${
     plan.milestones.length
       ? `<ol class="release-timeline">${plan.milestones.map((m) => `<li><strong>${html(m.when)}</strong><p>${excerpt(m.goal, 32)}</p></li>`).join('')}</ol>`
       : `<button class="plain" data-profile="addStep">${icon('plus')}${tr('添加里程碑', 'Add milestone')}</button>`
   }
 </section>`;
}

export function finance(p) {
  const b = p.business;
  const hasData = b.target || b.current || b.cost || b.period;
  return `<section class="paper finance">
   <div class="section-title"><h2><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 20V5M3 20h18M7 14l5-5 3 3 6-8M16 4h5v5"/></svg>${tr('营收目标', 'Revenue goals')}</h2>${edit('target', tr('编辑营收目标', 'Edit revenue goals'))}</div>
   ${
     hasData
       ? `
   ${b.period ? `<p class="term">${html(b.period)}</p>` : ''}
   <div class="amounts${Math.max(b.target.length, b.current.length) > 7 ? ' full-amounts' : ''}">
     <div><small>${tr('目标', 'Target')}</small><strong>${money(b, b.target)}</strong></div>
     <div><small>${tr('实际', 'Actual')}</small>${b.current ? `<strong>${money(b, b.current)}</strong>` : `<button class="plain" data-profile="current">${tr('待录入', 'Add actual')}</button>`}</div>
   </div>
   ${b.current && +b.target > 0 ? `<progress value="${Math.min(+b.current, +b.target)}" max="${html(b.target)}" aria-label="${tr('营收进度', 'Revenue progress')}"></progress>` : ''}
   ${b.cost ? `<p>${labels.cost}　${money(b, b.cost)}</p>` : ''}
   ${sales(b) ? `<p class="estimate">${sales(b)}</p>` : ''}`
       : `<button class="plain set-goal" data-profile="target">${tr('暂未设定 · 添加目标', 'No target yet · Add goal')} →</button>`
   }
 </section>`;
}

export function stepFields(step = {}) {
  return `<div class="step-fields">
    <label class="field">${tr('时间或阶段', 'When')}<input name="when" required maxlength="80" value="${html(step.when)}" placeholder="${tr('第 1 周', 'Week 1')}"></label>
    <label class="field">${tr('要完成的事', 'Milestone')}<textarea name="goal" rows="3" required maxlength="500">${html(step.goal)}</textarea></label>
    <button type="button" class="iconbtn" data-remove aria-label="${tr('删除里程碑', 'Remove milestone')}">${icon('close')}</button>
  </div>`;
}

export function businessFields(b) {
  function field(key, hint = '', max = 240) {
    return `<label class="field">${labels[key]}<input id="${key}" type="text" maxlength="${max}" placeholder="${html(hint)}" value="${html(b[key])}"></label>`;
  }
  const amount = (key) =>
    `<label class="field">${labels[key]}<input id="${key}" inputmode="decimal" maxlength="15" pattern="[0-9]{1,12}([.][0-9]{1,2})?" placeholder="${tr('选填', 'Optional')}" value="${html(b[key])}"></label>`;
  return `<div id="businessFields" hidden>
   ${field('channels', tr('例如 Steam、官网、App Store', 'e.g. Steam, website, App Store'))}
   <div class="plan-inputs">
   <label class="field">${labels.currency}<input id="currency" list="currencyList" maxlength="3" pattern="[a-zA-Z]{3}" value="${html(b.currency)}" placeholder="${isEnglish ? 'USD' : 'CNY'}">
     <datalist id="currencyList">${['CNY', 'USD', 'EUR', 'HKD', 'JPY', 'GBP', 'CAD', 'TWD'].map((code) => `<option value="${code}"></option>`).join('')}</datalist></label>
   ${amount('price')}</div>
   <label class="field">${labels.pricing}<textarea id="pricing" rows="3" maxlength="600">${html(b.pricing)}</textarea></label>
   <h3>${tr('营收与预算', 'Revenue and budget')}</h3>
   ${field('period', tr('例如，正式发售后首 7 天', 'e.g. First 7 days on sale'), 80)}
   <div class="plan-inputs amounts-input">${amount('target')}${amount('current')}${amount('cost')}</div>
   <p class="estimate" id="estimate" aria-live="polite"></p>
   <p class="field-help">${tr('实际营收未知时请留空，0 表示已确认没有营收。', 'Leave unknown revenue blank. Enter 0 only for confirmed zero revenue.')}</p>
   <h3>${tr('里程碑', 'Milestones')}</h3>
   <div id="stepFields">${b.milestones.map(stepFields).join('')}</div>
   <button type="button" id="addStep" class="plain">${icon('plus')}${tr('添加里程碑', 'Add milestone')}</button>
 </div>`;
}

export function readBusiness(form) {
  const data = Object.fromEntries(
    Object.keys(labels).map((key) => [key, form.querySelector('#' + key).value.trim()]),
  );
  data.currency = data.currency.toUpperCase();
  data.milestones = Array.from(form.querySelectorAll('.step-fields'), (row) => ({
    when: row.querySelector('[name=when]').value.trim(),
    goal: row.querySelector('[name=goal]').value.trim(),
  }));
  return data;
}

export function updateEstimate(form) {
  const b = readBusiness(form);
  form.querySelector('#currency').required = !!(b.price || b.target || b.current || b.cost);
  form.querySelector('#estimate').textContent = sales(b);
}

export function switchSection(form, section) {
  for (const button of form.querySelectorAll('[data-section]'))
    button.setAttribute('aria-pressed', String(button.dataset.section === section));
  form.querySelector('#businessFields').hidden = section !== 'business';
  form.querySelector('#profileFields').hidden = section === 'business';
  form.closest('dialog').scrollTop = 0;
}
