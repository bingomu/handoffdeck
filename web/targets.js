import { html } from './common.js';
import { tr } from './i18n.js';

const fields = {
  target: tr('营收目标', 'Revenue target'),
  current: tr('本期销售额', 'Sales to date'),
  price: tr('每单价格', 'Price per order'),
  conversion: tr('访客付费率', 'Visitor to buyer'),
  fee: tr('渠道费率', 'Channel fee'),
};
const count = n => n == null ? '—' : n.toLocaleString('en-US');
const ceil = (a, b) => (a + b - 1n) / b;
const validMoney = value => /^\d{1,12}(\.\d{1,2})?$/.test(value);
const cents = value => validMoney(value) ? BigInt(value.split('.')[0]) * 100n
  + BigInt((value.split('.')[1] || '').padEnd(2, '0')) : null;
const validRate = value => /^\d{1,3}(\.\d{1,4})?$/.test(value) && Number(value) <= 100;
const rate = value => validRate(value) ? BigInt(Math.round(Number(value) * 10000)) : null;
const whole = value => /^\d{1,12}$/.test(value);
const scale = 1000000n;
const hypotheticalRates = ['1','2','5'];

function formatter(currency) {
  const prefix = ({CNY:'¥',USD:'$',EUR:'€',GBP:'£'})[currency] || (currency ? html(currency)+' ' : '');
  return n => n == null ? '—' : prefix + count(n/100n) + (n%100n ? '.' + String(n%100n).padStart(2,'0') : '');
}

function proposals(review, currency) {
  const data = review?.scenarios;
  if (review?.stale || !currency || data?.currency !== currency || !Array.isArray(data.prices)) return null;
  const prices = new Map();
  for (const price of data.prices) {
    const amount = typeof price === 'string' && cents(price);
    if (amount && !prices.has(amount)) prices.set(amount, price);
  }
  return prices.size > 1 ? {prices: [...prices.values()], note: data.note} : null;
}

// Never infer sales to date from another period or a rolling window.
function samePeriod(period, {start, end}) {
  const key = period.replace(/\s/g, '');
  if ([start+'~'+end, start+'至'+end, start+'–'+end].includes(key)) return true;
  const month = key.match(/^(\d{4})[-年](\d{1,2})月?$/);
  return !!month && start === month[1]+'-'+month[2].padStart(2,'0')+'-01' &&
    new Date(Date.UTC(+month[1], +month[2], 0)).toISOString().slice(0,10) === end;
}

function defaults(project) {
  const plan = project.profile?.business || {};
  const currency = plan.currency || '';
  const period = plan.period || '';
  const records = (project.journey?.periods || []).filter(p => currency && p.currency === currency)
    .sort((a,b) => b.end.localeCompare(a.end));
  const history = records.find(p => whole(p.buyers) && whole(p.visitors) &&
    +p.visitors > 0 && +p.buyers <= +p.visitors);
  const matched = records.find(p => samePeriod(period, p) && validMoney(p.gross));
  const useRecord = !validMoney(plan.current) && !!matched;
  const proposal = proposals(project.canvasReview,currency);
  const scenario = proposal && project.canvasReview.scenarios;
  const testPrice = project.profile?.draft && scenario?.test_price;
  const values = {
    target: String(plan.target ?? ''),
    current: String(useRecord ? matched.gross : plan.current ?? ''),
    price: String(testPrice || plan.price || ''),
    conversion: history ? String(Number((history.buyers / history.visitors * 100).toFixed(4))) : '',
    fee: String(scenario?.fee ?? 15),
  };
  const demo = project.instance === 'sample-album';
  const profile = demo ? tr('示例计划', 'Demo plan') :
    project.profile?.draft ? tr('草案待确认', 'Draft for review') : tr('项目计划', 'Project plan');
  const record = demo ? tr('模拟记录','Demo record') : tr('经营记录','Period record');
  const sources = {
    target: testPrice ? tr('原草案对照','Original draft') : profile, current: useRecord || demo ? record : project.profile?.draft ? profile : tr('项目填报','Reported'),
    price: testPrice ? tr('复核试算', 'Review scenario') : profile,
    conversion: record, fee: tr('假设值','Example rate'),
  };
  return {currency, period, history, values, sources, demo,
    proposal, planning:Boolean(testPrice), money: formatter(currency)};
}

function calculate(values, history) {
  const target = cents(values.target);
  const current = cents(values.current);
  const price = cents(values.price);
  const fee = rate(values.fee);
  const buyers = history ? BigInt(history.buyers) : rate(values.conversion);
  const visitors = history ? BigInt(history.visitors) : scale;
  const gap = !target || (values.current && current == null) ? null : current == null ? target : current >= target ? 0n : target - current;
  const orders = gap === 0n ? 0n : price && gap != null ? ceil(gap, price) : null;
  const visits = orders === 0n ? 0n : buyers && orders != null ? ceil(orders * visitors, buyers) : null;
  const gross = orders == null ? null : orders * (price ?? 0n);
  const charge = gross == null || fee == null ? null : (gross * fee + scale / 2n) / scale;
  return {gap, orders, visits, gross, charge, current, target, buyers};
}

function errorFor(key, value) {
  if (!value) return '';
  if (key === 'conversion' || key === 'fee') return validRate(value) ? '' :
    tr('填 0–100，最多 4 位小数','Use 0–100, up to 4 decimals');
  if (value.startsWith('-')) return tr('金额不能为负数', 'Use a non-negative amount');
  if (!validMoney(value)) return tr('最多 12 位整数、2 位小数','Use up to 12 digits and 2 decimals');
  return key !== 'current' && !cents(value) ? tr('需要大于 0','Must exceed 0') : '';
}

function projection(model, values, changed) {
  const {history} = model;
  const {gap, orders, visits, gross, charge, current, target, buyers} =
    calculate(values, changed.has('conversion') ? null : history);
  const progress = current != null && target ? Number(current) / Number(target) * 100 : null;
  const pct = progress == null ? '—' : progress > 999 ? '>999%' :
    (progress < 100 && progress >= 99.95 ? '<100' : Number(progress.toFixed(1)))+'%';
  const wholeGoal = current == null;
  const feePart = charge == null || !gross ? 0 : Number(charge) / Number(gross) * 100;
  const net = charge == null ? null : gross - charge;
  const note = values.current && current == null ? tr('请检查本期销售额。','Check sales to date.') :
    !target ? tr('填入营收目标开始试算。','Enter a revenue goal to start.') :
    !gap ? tr('已达标，无需新增成交。','Target reached. No further orders needed.') :
    orders == null ? tr('填入每单价格，算出订单数。','Enter a price to estimate orders.') :
    buyers === 0n ? tr('付费率为 0 时无法达标，请试一个正值。','Zero conversion cannot reach this target. Try a positive rate.') :
    !buyers && !history ? tr('可填入访客付费率，或选择下方假设估算流量。','Enter a conversion rate or try an assumption below.') :
    !buyers ? tr('填入访客付费率，估算所需流量。','Enter conversion to estimate traffic.') :
    wholeGoal ? tr('本期销售额未知，按完整目标试算。','Sales to date unknown. Showing the full target.') :
      tr('按每人购买 1 次估算，订单数和访客数向上取整。','Assumes one order per paying visitor. Orders and visitors round up.');
  return {gap, orders, visits, gross, charge, net, progress, pct, wholeGoal, feePart, note};
}

function results(model, values, changed) {
  const {money} = model;
  const {gap, orders, visits, gross, charge, net, progress, pct, wholeGoal, feePart, note} =
    projection(model, values, changed);
  return `<div class="tg-route${count(orders).length > 9 || count(visits).length > 9 ? ' tg-wide' : ''}">
    <div class="tg-start">
      <div class="tg-dial" role="img" aria-label="${tr('营收目标完成度','Revenue target reached')} ${pct}" style="--tg-pct:${Math.min(progress || 0,100)}%"><b>${pct}</b></div>
      <div><span>${wholeGoal ? tr('完整目标','Full target') : tr('销售额缺口','Sales gap')}</span><strong>${money(gap)}</strong></div>
    </div>
    <div><span>${wholeGoal ? tr('目标订单数','Total orders') : tr('还需订单','More orders')}</span><strong>${count(orders)}</strong></div>
    <div><span>${wholeGoal ? tr('目标访客数','Total visitors') : tr('还需访客','More visitors')}</span><strong>${count(visits)}</strong></div>
  </div>
  <p class="tg-note">${note}</p>
  <div class="tg-breakdown">
    <div><span>${wholeGoal ? tr('预计销售额','Projected sales') : tr('新增销售额','New sales')} <b>${money(gross)}</b></span>
    <span>${tr('渠道费','Channel fee')} <b>${money(charge)}</b></span>
    <span>${tr('扣费后到账','After fees')} <b>${money(net)}</b></span></div>
    <div class="tg-track" aria-hidden="true">${charge != null && gross ? `<i style="width:${100-feePart}%"></i>` : ''}</div>
  </div>`;
}

function compareScenarios({proposal, history}, values) {
  const prices = (proposal?.prices || []).map(price => {
    const {orders, gross} = calculate({...values, price});
    return {price, orders, gross, active: cents(price) === cents(values.price)};
  });
  // A measured zero is distinct from an absent conversion rate.
  const traffic = history || !calculate(values).orders ? [] : hypotheticalRates.map(conversion => ({
    conversion, visits: calculate({...values, conversion}).visits,
  }));
  return {prices, traffic};
}

function comparisons(model, values) {
  const {money, proposal} = model;
  const {prices, traffic} = compareScenarios(model, values);
  const wholeGoal = !values.current;
  const total = wholeGoal ? tr('预计销售额','Projected sales') : tr('新增销售额','New sales');
  const ordersLabel = wholeGoal ? tr('目标订单','Total orders') : tr('还需订单','More orders');
  const quotes = proposal ? `<section class="tg-quotes">
    <h3>${tr('拟议单价对比','Proposed prices')}</h3>
    <div class="tg-options">${prices.map(({price, orders, gross, active})=>{
      const label = money(cents(price));
      const wide = [label,count(orders),money(gross)].some(item=>item.length > 10);
      return `<button type="button" class="${wide ? 'tg-wide' : ''}" data-tg-quote="${price}" aria-pressed="${active}">
        <span><strong>${label}</strong><span>${active ? tr('当前','Current') : tr('带入 ↑','Use ↑')}</span></span>
        <span>${ordersLabel}<b>${count(orders)}</b></span>
        <span>${total}<b>${money(gross)}</b></span>
      </button>`;
    }).join('')}</div>
    ${proposal.note ? `<p>${html(proposal.note)}</p>` : ''}
  </section>` : '';

  if (!traffic.length) return quotes;
  return quotes + `<section class="tg-traffic${count(traffic[0].visits).length > 10 ? ' tg-wide' : ''}">
    <h3>${tr('假设付费率','Assumed conversion')}<span>${wholeGoal ? tr('所需访客','Total visitors') : tr('还需访客','More visitors')}</span></h3>
    ${traffic.map(({conversion,visits})=>`<button type="button" data-tg-rate="${conversion}" aria-pressed="${rate(values.conversion) === rate(conversion)}">
      <span>${conversion}%</span>
      <span class="tg-meter" aria-hidden="true"><i style="width:${Number(visits)/Number(traffic[0].visits)*100}%"></i></span>
      <b>${count(visits)}</b>
    </button>`).join('')}
    <p>${tr('每位付费访客买一单。点击一行试算，实际付费率未知。','Assumes one order per buyer. Select a row to try it. Actual conversion is unknown.')}</p>
  </section>`;
}

function fieldSource(model, changed, key, raw) {
  if (!raw) return tr('未填写','Missing');
  if (changed.has(key)) return tr('试算值','Scenario');
  if (key === 'conversion' && model.history?.buyers > 0 && +raw === 0)
    return tr('记录低于 0.0001%', 'Record below 0.0001%');
  return model.sources[key];
}

function targetSnapshot(model, changed) {
  const {money, period, currency, demo, history, proposal} = model;
  const values = {};
  const inputs = Object.entries(fields).map(([key, label]) => {
    const raw = values[key] = (changed.get(key) ?? model.values[key]).trim();
    const error = errorFor(key, raw);
    const percent = key === 'conversion' || key === 'fee';
    const value = error || !raw ? '—' : percent ? raw+'%' : money(cents(raw));
    return {key, label, value, error, source: error || fieldSource(model, changed, key, raw)};
  });
  const result = projection(model, values, changed);
  const {prices, traffic} = compareScenarios(model, values);
  return {
    period, currency, demo, inputs, planning:model.planning && !changed.has('target'), wholeGoal: result.wholeGoal, progress: result.progress,
    pct: result.pct, gap: money(result.gap), orders: count(result.orders), visits: count(result.visits),
    gross: money(result.gross), charge: money(result.charge), net: money(result.net),
    netShare: result.charge != null && result.gross ? 1 - result.feePart / 100 : null,
    note: inputs.some(input => input.error) ? tr('部分输入无效，相关结果暂不可用。', 'Invalid inputs leave some results unavailable.') :
      !history && !values.conversion && traffic.length ? tr('实际付费率未知，访客需求按不同付费率分别试算。','Actual conversion is unknown. Visitor estimates use the rates shown.') : result.note,
    reference: history ? tr(
      `付费率参考 ${history.start} 至 ${history.end}，${count(+history.buyers)} 人付费 / ${count(+history.visitors)} 人访问。`,
      `Conversion reference ${history.start} – ${history.end} · ${count(+history.buyers)} buyers / ${count(+history.visitors)} visitors.`) : '',
    prices: prices.map(({price, orders, gross, active}) =>
      ({price: money(cents(price)), orders: count(orders), gross: money(gross), active})),
    priceNote: proposal?.note || '',
    traffic: traffic.map(({conversion, visits}) => ({rate: conversion+'%', visits: count(visits),
      share: Number(visits)/Number(traffic[0].visits), active: rate(values.conversion) === rate(conversion)})),
  };
}

export function createTargets(root) {
  const scenarios = new Map();
  let model, changed;
  const value = key => changed.get(key) ?? model.values[key];
  function refresh() {
    const values = {};
    for (const key of Object.keys(fields)) {
      const input = root.querySelector(`[data-tg="${key}"]`);
      const field = input.parentElement;
      values[key] = value(key).trim();
      const error = errorFor(key, values[key]);
      input.setAttribute('aria-invalid', String(!!error));
      field.querySelector('small').textContent = error || fieldSource(model, changed, key, values[key]);
    }
    root.querySelector('.tg-output').innerHTML = results(model, values, changed);
    root.querySelector('.tg-comparisons').innerHTML = comparisons(model, values);
  }
  function draw() {
    const {period, currency, history, demo} = model;
    root.innerHTML = `<div class="tg-panel">
      <div class="tg-heading"><p>${demo ? tr('模拟项目 · ','Demo · ') : ''}${html(period) || tr('周期未定','Period unset')} · ${html(currency) || tr('币种未定','Currency unset')}</p>
      <button type="button" data-tg-reset>${tr('重置试算','Reset scenario')}</button></div>
      <div class="tg-output" aria-live="polite" aria-atomic="true"></div>
      <div class="tg-fields">${Object.entries(fields).map(([key,label]) => `<label>
        <span>${label}${['conversion','fee'].includes(key) ? ' (%)' : ''}</span>
        <input type="text" inputmode="decimal" autocomplete="off" aria-label="${label}" data-tg="${key}" value="${html(value(key))}" placeholder="—">
        <small></small></label>`).join('')}</div>
      <p class="tg-help">${history ? html(tr(
        `付费率参考 ${history.start} 至 ${history.end}，${count(+history.buyers)} 人付费 / ${count(+history.visitors)} 人访问。`,
        `Conversion reference ${history.start} – ${history.end} · ${count(+history.buyers)} buyers / ${count(+history.visitors)} visitors. `)) : ''}
        ${tr('按扣费前销售额达标，到账未扣退款、税费和成本。价格和费率仅供试算，不修改项目。','Target uses gross sales. Payout excludes refunds, taxes and costs. Prices and fees are estimates. Changes stay on this page.')}</p>
      <div class="tg-comparisons"></div>
    </div>`;
    refresh();
  }
  root.addEventListener('input', ({target}) => {
    if (!target.dataset.tg) return;
    changed.set(target.dataset.tg, target.value);
    refresh();
  });
  root.addEventListener('click', ({target}) => {
    const option = target.closest('[data-tg-quote],[data-tg-rate]');
    if (option) {
      const quote = option.hasAttribute('data-tg-quote');
      const field = quote ? 'price' : 'conversion';
      const attr = quote ? 'data-tg-quote' : 'data-tg-rate';
      const selected = option.getAttribute(attr);
      changed.set(field, selected);
      root.querySelector(`[data-tg="${field}"]`).value = selected;
      refresh();
      root.querySelector(`[${attr}="${selected}"]`)?.focus({preventScroll:true});
      return;
    }
    if (!target.closest('[data-tg-reset]')) return;
    changed.clear();
    draw();
    root.querySelector('[data-tg-reset]').focus({preventScroll:true});
  });
  function scenario(project) {
    const base = defaults(project);
    const key = JSON.stringify([project.instance || project.project, base.currency, base.period]);
    return {key, base, edits: scenarios.get(key) || new Map()};
  }
  function render(project) {
    const {key, base, edits} = scenario(project);
    model = base;
    changed = edits;
    scenarios.set(key, edits);
    draw();
  }
  render.snapshot = project => {
    const {base, edits} = scenario(project);
    return targetSnapshot(base, edits);
  };
  return render;
}
