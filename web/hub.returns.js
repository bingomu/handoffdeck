import { html } from './common.js';
import { tr, isEnglish } from './i18n.js';
import { projectArt } from './pathway.js';

const fmt = (v, digits = 2) => Number.isFinite(v)
  ? v.toLocaleString(isEnglish ? 'en' : 'zh', {maximumFractionDigits: digits}) : '—';
const money = (s) => s !== '' && s != null && Number.isFinite(+s);
const validCode = code => /^[A-Z]{3}$/.test(code);
const gross = tr('销售额', 'Gross sales');
const savings = tr('节省金额', 'Savings');
const hours = tr('累计投入', 'Hours');
const duration = n => n == null ? '—' : n && n < .01 ? Math.round(n * 3600) + tr(' 秒', ' sec') : fmt(n) + ' h';
const rank = p => p.investment?.score;
const storageKey = (id) => 'handoffdeck:actuals:1:' + id;
const extra = id => {
  try { return JSON.parse(localStorage.getItem(storageKey(id))) || {}; }
  catch { return {}; }
};
const choice = (values, current) => values.map(([k,v]) =>
  `<option value="${html(k)}" ${k === current ? 'selected' : ''}>${html(v)}</option>`).join('');
const name = r => `<span class="lab-name">${projectArt(r.p)}<b>${html(r.p.project)}</b></span>`;
const css = (attr,value) => `${attr}:${value}%`;
const performance = (p, effort, market, code, saved, read, basis) => {
  const local = read(p.instance);
  const timer = (effort[p.instance] || 0) / 3600;
  const supplement = money(local.hours) ? Number(local.hours) : 0;
  const estimate = !money(local.hours) && basis === 'all' ? (p.history?.estimate || 0) / 3600 : 0;
  const x = timer || estimate || money(local.hours) ? timer + supplement + estimate : null;
  const periods = p.journey?.periods || [];
  const rows = periods.filter(row => row.currency === code);
  const complete = rows.length && rows.every(row => money(row.gross));
  const sum = k => rows.reduce((t,row) => t + Math.round(row[k] * 100), 0) / 100;
  const y = saved ? money(local[code]) ? +local[code] : null : complete ? sum('gross') : null;
  const net = !saved && complete && rows.every(r => ['refunds','marketing','costs'].every(k => money(r[k])))
    ? Math.round((y - sum('refunds') - sum('marketing') - sum('costs')) * 100) / 100 : null;
  const range = rows.length ? `${rows[rows.length-1].start} – ${rows[0].end}` : '';
  const mixed = rows.length !== periods.length;
  const detail = saved ? (y == null ? '' : tr('本机补录', 'Local input')) : [
    range, rows.length ? tr(`${rows.length} 期`, `${rows.length} periods`) : '',
    rows.length && !complete ? tr('销售额缺漏', 'Incomplete sales') : '',
    mixed ? tr('另有其他币种', 'Other currency excluded') : ''].filter(Boolean).join(' · ');
  return {p, x, y, net, timer, supplement, estimate, detail, score: market?.score,
    color: net == null ? 'unknown' : net < 0 ? 'loss' : net > 0 ? 'gain' : 'flat'};
};
const axis = n => n >= 1000000 || (n && n < .01) ? n.toExponential(1) : fmt(n,3);
const breakdown = r => r.estimate ? tr('含估算 ','Est. ') + duration(r.estimate) : '';
function scatter(points, code, metric, selected) {
  if (!points.length) return '';
  const max = k => {
    const peak = Math.max(...points.map(p => p[k])) || 1;
    const magnitude = 10 ** Math.floor(Math.log10(peak));
    return Math.ceil(peak / magnitude * 1.1) * magnitude;
  };
  const xmax = max('x'), ymax = max('y');
  return `<div class="roi-chart"><strong>${metric} · ${code}</strong><div class="roi-plot">
    ${[0, 0.25, 0.5, 0.75, 1].map(v => `<span class="roi-y" style="bottom:${v*100}%"><i>${axis(v*ymax)}</i></span>
      <span class="roi-x" style="left:${v*100}%"><i>${axis(v*xmax)}</i></span>`).join('')}
    ${points.map((r,i) => {
      const title = `${html(r.p.project)} · ${duration(r.x)} ${breakdown(r)} · ${code} ${fmt(r.y)} · ${tr('商业潜力','Potential')} ${fmt(r.score,1)}`;
      const d = r.score == null ? 26 : Math.sqrt(22**2 + 21*r.score);
      return `<button type="button" aria-label="${title}" title="${title}" class="roi-dot ${r.color} ${r.score == null ? 'pending' : ''}"
        style="${css('left',r.x/xmax*100)};${css('bottom',r.y/ymax*100)};--size:${d}px"
        aria-pressed="${selected === r}" data-point="${html(r.p.instance)}">${i+1}</button>`;
    }).join('')}
    </div><small>${hours} (h) →</small></div>`;
}

const reference = r => {
  const days = r.p.pulse?.signals || [];
  const latest = days.slice().sort((a,b) => String(b.date).localeCompare(String(a.date)))[0];
  return latest ? tr('最近统计 ', 'Latest data ') + html(latest.date) : tr('暂无统计', 'No observations');
};
function returns(rows, state) {
  const {code, metric} = state;
  const title = metric === 'sales' ? gross : savings;
  const valid = rows.filter(r => r.x != null && r.y != null);
  const selected = valid.find(r => r.p.instance === state.point) || valid[0];
  const ordered = [...valid, ...rows.filter(r => r.x == null || r.y == null)];
  return `<div class="roi-head"><h2>${tr('工时与回报','Hours and returns')}</h2>
    ${rows.some(r=>r.p.history) ? `<select aria-label="${tr('投入口径','Hours basis')}" data-setting="basis">${choice([['all',tr('含估算','Include estimates')],['logged',tr('仅实记','Recorded only')]],state.basis)}</select>` : ''}
    <select aria-label="${tr('产出口径','Output metric')}" data-setting="metric">${choice([['sales',gross],['saved',savings]],metric)}</select></div>
    <p>${tr(`${rows.length} 个项目中，${valid.length} 个可对照。仅计当前币种，各项目记录跨度可能不同。`,
       `${valid.length} of ${rows.length} projects have both measures. One currency only. Reporting ranges may differ.`)}</p>
    ${selected ? `<div class="roi-wrap">${scatter(valid,code,title,selected)}
      <aside>${name(selected)}
        <strong>${code} ${fmt(selected.y)}</strong>
        <span>${hours} · ${duration(selected.x)} ${breakdown(selected)}</span>
        <span>${tr('商业潜力','Potential')} · ${fmt(selected.score,1)}</span>
        ${metric === 'sales' ? `<span>${tr('记录净额','Recorded net')} · ${fmt(selected.net)}</span>` : ''}
        <small>${html(selected.detail)}</small>
        <p>${tr('大小代表商业潜力，虚线为待评估。气泡重叠时可点下方项目。','Size shows potential. Dashed means unscored. For overlaps, select a project below.')}</p>
        ${metric === 'sales' ? `<div class="roi-key"><span class="gain">${tr('结余','Gain')}</span><span class="loss">${tr('亏损','Loss')}</span><span class="flat">${tr('持平','Even')}</span><span class="unknown">${tr('待核算','Unknown')}</span></div>` : ''}
      </aside></div>` : `<div class="roi-empty"><strong>${tr('等待第一组完整记录','Waiting for the first complete pair')}</strong>
        ${tr(`同一项目有投入和${title}时显示气泡。缺失数据保留为空。`, 'Projects need hours and output to plot. Missing values are unknown.')} ${state.preview ? '' : `<a class="hist-example" href="/showcase.html?lang=${isEnglish?'en':'zh'}#returns" target="_blank" rel="noopener noreferrer">${tr('体验模拟项目','Try demo')} ↗</a>`}</div>`}
    <div class="roi-list">${ordered.map((r,i) => {
      const plotted = i < valid.length;
      return `<div data-project="${html(r.p.instance)}" class="roi-row ${selected === r ? 'current' : ''}">
        <div>${plotted ? `<button data-point="${html(r.p.instance)}" aria-pressed="${selected === r}">${i+1}. ${name(r)}</button>` : name(r)}
          <small>${reference(r)}</small></div>
        <div><small>${hours}</small><b>${duration(r.x)}</b><small>${breakdown(r)}</small></div>
        <div><small>${title} · ${code}</small><b>${fmt(r.y)}</b><small>${html(r.detail)}</small></div>
        <div class="roi-edit"><button data-actual="${html(r.p.instance)}">${tr('工时与节省','Hours & savings')}</button>
        <button data-visit="analytics" data-ledger-target>${tr('经营记录','Sales log')} ↗</button></div></div>`;
    }).join('')}</div>
    <small>${tr('实记含计时与补录。估算只计近 366 天无计时日期，已补录累计工时的项目不叠加估算。销售额按经营记录汇总。','Recorded hours include all timers and additions. Estimates include only untracked days in the last 366 days and are excluded for projects with manual hours. Sales come from the ledger.')}</small>`;
}

// Largest remainders keep integer minutes, percentage points and cents within budget.
export function allocate(amount, weights) {
  const sum = weights.reduce((s,w) => s+w,0);
  if (!sum) return weights.map(() => 0);
  const shares = weights.map(w => amount * w / sum);
  const parts = shares.map(Math.floor);
  const order = parts.map((v,i) => ({i, fraction: shares[i]-v})).sort((a,b)=>b.fraction-a.fraction);
  const remainder = amount - parts.reduce((s,w) => s+w,0);
  for (const {i} of order.slice(0,remainder)) parts[i]++;
  return parts;
}
const param = (k,t,v,max=100000000,step=1) => `<label>${t}<input type="number" required min="0" max="${max}" step="${step}" inputmode="decimal" data-plan="${k}" value="${v}"></label>`;
const sliders = (items,s) => {
  const values = items.map(({p}) => s.mode === 'custom' ? s.weights.get(p.instance) ?? rank(p) ?? 50
    : s.mode === 'equal' ? 1 : s.mode === 'one' ? +(p.instance === s.lead) : rank(p) ?? 50);
  const minutes = allocate(Math.round(s.hours * 60), values), funds = allocate(Math.round(s.funds*100), values);
  const quota = allocate(s.quota,values), targets = allocate(Math.round(s.target*100), values);
  const sum = values.reduce((t,v) => t+v,0);
  return {values, minutes, funds, quota, targets, sum};
};
const allocationText = (i,a) => {
  const share = a.sum ? a.values[i]/a.sum*100 : 0;
  const h = a.minutes[i];
  return `<div class="plan-bar"><i style="width:${share}%"></i></div>
    <div class="plan-stats">
      <b>${fmt(share,1)}%</b><span>${Math.floor(h/60)} h ${h%60} min</span>
      <span>Codex ${a.quota[i]}%</span>
      <span>${tr('预算','Budget')} ${fmt(a.funds[i]/100)}</span>
      <span>${tr('目标','Goal')} ${fmt(a.targets[i]/100)}</span>
    </div>`;
};
function projection(items,s) {
  const a = sliders(items,s);
  const output = a.minutes.reduce((t,m,i) => t + m/60 * (s.rates.get(items[i].p.instance) || 0),0);
  const known = a.minutes.every((m,i) => !m || s.rates.has(items[i].p.instance));
  const rate = s.hours ? s.target/s.hours : null;
  const gap = Math.round((s.target-output)*100)/100;
  const note = !a.sum ? tr('给至少一个项目分配权重。','Give at least one project a weight.')
    : !s.hours ? tr('尚未分配时间。','No time assigned.')
    : known ? tr(`按假设可得 ${fmt(output)}，${gap > 0 ? '距目标还差' : '超过目标'} ${fmt(Math.abs(gap))}。`,
      `Scenario sales ${fmt(output)} · ${gap > 0 ? 'short by' : 'above goal by'} ${fmt(Math.abs(gap))}.`)
    : tr('填写有工时项目的假设时产，可测算与目标的差距。', 'Add assumed sales per hour for funded hours to compare against the goal.');
  return `<strong>${tr('达到目标需每小时','Needed per hour')} ${s.code} ${fmt(rate)}</strong><span>${note}</span>`;
}
function scenario(items,s) {
  if (!items.length) return `<p>${tr('暂无可分配的项目。','No active projects.')}</p>`;
  if (!items.some(r => r.p.instance === s.lead)) s.lead = items[0].p.instance;
  const a = sliders(items,s);
  return `<h2>${tr('这周，精力分给谁？','Where should this week go?')}</h2>
  <p>${tr('仅推演筛选内未暂停的项目。初值是示例，Codex 按每周总额度的百分比分配，不读取余额、不派工。','Active matches only. Initial values are illustrative. Codex uses percentage points of weekly capacity. No balance query or dispatch.')}</p>
  <div class="plan-params">${param('hours',tr('可用小时','Hours'),s.hours,168,.25)}
    ${param('quota',tr('可用 Codex %','Codex available %'),s.quota,100)}
    ${param('funds',tr('预算','Budget'),s.funds,100000000,.01)}
    ${param('target',tr('销售目标','Sales goal'),s.target,100000000,.01)}</div>
  <div class="plan-modes">${[['rank',tr('按优先级','By priority')],['one',tr('集中投入','Focus')],['equal',tr('平均分配','Equal')],['custom',tr('手动权重','Weights')]].map(([key,title]) =>
    `<button data-mode-plan="${key}" aria-pressed="${s.mode === key}">${title}</button>`).join('')}
    ${s.mode === 'one' ? `<select data-setting="lead" aria-label="${tr('集中项目','Focus on')}">${choice(items.map(({p}) => [p.instance,p.project]),s.lead)}</select>` : ''}
  </div><div class="plan-output" aria-live="polite">${projection(items,s)}</div>
  <small>${tr('时间、额度、预算与目标按同一权重拆分。未评分暂按 50 分。时产指每小时带来的销售额。','Time, quota, budget and goal share one weighting. Missing scores use 50. Rates are assumed sales per hour.')}</small>
  <div class="plan-grid">${items.map((r,i) => `<div class="plan-row">
    <div>${name(r)}<small>${tr('优先级','Priority')} ${fmt(rank(r.p))}</small></div>
    <div>${s.mode === 'custom' ? `<input type="range" min="0" max="100" aria-label="${html(r.p.project)} · ${tr('权重','Weight')}" data-weight="${html(r.p.instance)}" value="${a.values[i]}">` : ''}
      <div data-plan-result>${allocationText(i,a)}</div></div>
    <label>${tr('假设时产','Sales / h')}<input type="number" inputmode="decimal" min="0" max="100000000" step=".01" data-rate="${html(r.p.instance)}" value="${s.rates.get(r.p.instance) ?? ''}" placeholder="${s.code}"></label>
  </div>`).join('')}</div>`;
}


export function createLab(root, dialog, modal, say, render, preview = false) {
  const memory = new Map();
  const read = id => preview ? memory.get(id) || {} : extra(id);
  const s = {preview,basis:'all',code:'CNY',metric:'sales',mode:'rank',hours:20,quota:100,funds:0,target:1000,rates:new Map(),weights:new Map()};
  const panes = [['priority',tr('投资四象限','Investment matrix')],['returns',tr('投入产出','Time & returns')],['scenario',tr('资源推演','Resource planner')]];
  let liveRows = [], active = [], deferred = false;
  root.addEventListener('focusout', () => {
    if (deferred) setTimeout(() => {
      if (deferred && !root.hidden && !dialog.open && !root.contains(document.activeElement)) render();
    }, 100);
  });
  function repick(selector) {
    render();
    root.querySelector(selector)?.focus({preventScroll:true});
  }
  function edit(r) {
    if (!r) return;
    const key = storageKey(r.p.instance), local = read(r.p.instance), prior = JSON.stringify(local);
    const code = s.code;
    modal(`<form class="roi-form">${name(r)}
      <p>${tr(`已自动计时 ${fmt(r.timer,3)} 小时。填写额外累计工时后，本项目将只采用计时与补录。清空即可恢复估算。`,
          `${fmt(r.timer,3)} hours already tracked. Entering manual hours replaces estimates. Clear to restore estimates.`)}</p>
      <label>${tr('额外累计工时','Additional hours')}<input name="hours" min="0" step="0.01" max="1000000" type="number" inputmode="decimal" value="${html(local.hours ?? '')}"></label>
      <label>${savings} · ${code}<input name="saved" min="0" step="0.01" max="1000000000" type="number" inputmode="decimal" value="${html(local[code] ?? '')}"></label>
      <small>${tr('按项目保存在此浏览器。留空并保存可清除补录。','Saved per project in this browser. Clear a field and save to remove it.')}</small>
      <p role="alert"></p><button class="primary">${tr('保存','Save')}</button></form>`,tr('补录实际投入与回报','Add actuals'));
    const form = dialog.querySelector('form');
    form.onsubmit = e => {
      e.preventDefault();
      const msg = form.querySelector('[role=alert]');
      if (prior !== JSON.stringify(read(r.p.instance))) {
        msg.textContent = tr('其他窗口已修改，请关闭后重新打开。','Changed elsewhere. Reopen to refresh.'); return;
      }
      const data = new FormData(form);
      try {
        const values = {...local,hours:data.get('hours'),[code]:data.get('saved')};
        if (preview) memory.set(r.p.instance, values);
        else localStorage.setItem(key, JSON.stringify(values));
      }
      catch { msg.textContent = tr('当前浏览器无法保存补录。','Storage unavailable.'); return; }
      dialog.close();
      repick(`[data-actual="${CSS.escape(r.p.instance)}"]`);
      say(tr('已保存补录','Saved locally'));
    };
  }
  root.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.actual) edit(liveRows.find(r=>r.p.instance === b.dataset.actual));
    if (b.dataset.modePlan) {
      s.mode = b.dataset.modePlan;
      repick('[data-mode-plan][aria-pressed=true]');
    }
    if (b.dataset.point) {
      s.point = b.dataset.point;
      root.querySelectorAll('[data-point]').forEach(el => {
        const current = el.dataset.point === s.point;
        el.setAttribute('aria-pressed',current);
        el.closest('.roi-row')?.classList.toggle('current',current);
      });
      const side = root.querySelector('.roi-wrap aside');
      const tmp = document.createElement('template');
      tmp.innerHTML = returns(liveRows,s);
      side.replaceWith(tmp.content.querySelector('aside'));
      if (b.closest('.roi-row')) root.querySelector('.roi-wrap').scrollIntoView({block:'nearest'});
    }
  });
  root.addEventListener('change', e => {
    const k = e.target.dataset.setting;
    if (!k) return;
    if (k === 'code') { s.rates.clear(); s.funds = s.target = 0; }
    s[k] = e.target.value;
    repick(`[data-setting="${k}"]`);
  });
  root.addEventListener('input', e => {
    const el = e.target;
    if (el.tagName !== 'INPUT') return;
    const {rate,plan,weight} = el.dataset;
    if (!el.validity.valid || (plan && el.value === '')) {
      if (rate) s.rates.delete(rate);
      root.querySelector('.plan-output').textContent = el.validationMessage || tr('请填写资源上限。','Enter a capacity.');
      return;
    }
    if (plan) s[plan] = +el.value;
    else if (rate) el.value === '' ? s.rates.delete(rate) : s.rates.set(rate,+el.value);
    else if (weight) s.weights.set(weight,+el.value);
    if (root.querySelector('input:invalid')) return;
    const a = sliders(active,s);
    root.querySelectorAll('[data-plan-result]').forEach((row,i) => { row.innerHTML = allocationText(i,a); });
    root.querySelector('.plan-output').innerHTML = projection(active,s);
  });
  if (!preview) window.addEventListener('storage', e => {
    if (!root.hidden && !dialog.open && e.key?.startsWith(storageKey(''))) render();
  });
  return (lens, projects, reports, effort) => {
    root.hidden = !lens;
    if (!lens) return;
    const focus = document.activeElement;
    deferred = root.contains(focus) && focus.matches('input');
    if (deferred) return;
    const currencies = new Set([s.code,'CNY','USD','EUR','HKD','JPY']);
    const market = new Map(reports.map(r=>[r.instance,r.market]));
    liveRows = projects.filter(p => p.available && !p.demo).map(p => {
      [p.profile?.business?.currency,...(p.journey?.periods || []).map(r => r.currency)].filter(validCode).forEach(c => currencies.add(c));
      return performance(p,effort,market.get(p.instance),s.code,s.metric === 'saved',read,s.basis);
    }).sort((a,b) => (rank(b.p) ?? -1) - (rank(a.p) ?? -1));
    active = liveRows.filter(r => r.p.stage !== 'paused');
    root.innerHTML = `<div class="lab-tabs">${panes.map(([id,t]) => `<button data-lens="${id}" aria-pressed="${id===lens}">${t}</button>`).join('')}
      ${lens !== 'priority' ? `<select aria-label="${tr('币种','Currency')}" data-setting="code">${choice([...currencies].map(c=>[c,c]),s.code)}</select>` : ''}</div>
      ${lens === 'priority' ? '' : `<div class="lab-body">${lens === 'returns' ? returns(liveRows,s) : scenario(active,s)}</div>`}`;
  };
}
