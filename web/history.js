import {html, icon} from './common.js';
import {tr, isEnglish} from './i18n.js';
import {projectArt} from './pathway.js';
import {metrics, providers} from './pulse.js';

const number = n => n.toLocaleString(isEnglish ? 'en' : 'zh');
const stamp = t => t?.slice(5,16).replace('T',' ') || '—';
const tracked = tr('实际计时','Tracked');
const inferred = tr('估算投入','Estimated');
const title = tr('项目历史','Project history');
const activity = tr('活动日','Active days');
const reports = tr('报表日期','Reporting days');
const days = n => n ? n + tr(' 天',' d') : '—';
const duration = n => n >= 3600 ? (n / 3600).toFixed(1) + ' h' :
  n >= 60 ? Math.round(n / 60) + tr(' 分钟',' min') : n ? n + ' s' : '—';
const dayBefore = (day, n) => new Date(Date.parse(day) - n * 86400000).toISOString().slice(0,10);
const missing = tr('无记录','No record');
export const sourceName = key => ({codex:'Codex', git:'Git'})[key] || providers[key] || html(key);
const method = tr('有计时的日期只计实际时长。其余日期按 Codex 活动估算，连续事件间隔最多计 5 分钟，未覆盖的 Git 提交每次最多计 10 分钟。同项目重叠时段只计一次。不同项目可同时运行，估算不等于人工工时。','Tracked days replace estimates. For other days we merge Codex activity with gaps capped at 5 minutes and allow up to 10 minutes per uncovered Git commit. Projects can overlap. Estimates do not measure human hours.');

export function accessNotices(rows) {
  if (!rows?.length) return '';
  return `<div class="hist-access"><b>${tr('需要授权','Access needed')}</b> ${rows.map(r =>
    html(r.project)+' · '+r.sources.map(sourceName).join(' / ')).join('　')}</div>`;
}

export function example() {
  return `<a class="hist-demo" target="_blank" rel="noopener noreferrer" href="/showcase.html?lang=${isEnglish?'en':'zh'}#analytics">
    <svg viewBox="0 0 88 46" aria-hidden="true"><g fill="currentColor">
      <path d="M2 6h37l-5 10H7z"/><path opacity=".72" d="M8 19h25l-5 9H13z"/><path opacity=".52" d="M14 31h13l-5 9h-3z"/>
      <rect x="49" y="6" width="7" height="34" rx="2"/><rect x="59" y="6" width="7" height="9" rx="2" fill="#ce4a40"/><rect x="69" y="15" width="7" height="7" rx="2" fill="#ce4a40"/><rect x="79" y="22" width="7" height="18" rx="2" fill="#7b842d"/>
    </g></svg>
    <span><b>${tr('山行画册 · 模拟项目','Trailbook · Simulation')}</b>
    <small>${tr('体验转化漏斗、盈利瀑布与资源推演。数据独立，退出即重置。','Explore the funnel, waterfall and resource planner with temporary sample data.')}</small></span>
    <strong>${tr('打开演示','Try demo')} ↗</strong></a>`;
}

const peakOf = (items,size) => Math.max(1,...items.flatMap(h=>h.days.filter(d=>d.date>=dayBefore(h.until,size-1)).map(d=>d.timed || d.estimate || 0)));
function strip(h, size, peak=peakOf([h],size)) {
  const data = new Map(h.days.map(d => [d.date,d]));
  return `<span class="hist-strip" aria-hidden="true">${Array.from({length:size},(_,i)=>{
    const date = dayBefore(h.until,size-i-1), day = data.get(date);
    const n = day?.timed || day?.estimate;
    const detail = !day ? missing : (day.timed ? tracked : inferred)+' '+duration(n);
    return `<i title="${date} · ${detail}" class="${day?.timed?'clock':day?'approx':''}" style="--h:${day?10+90*(n||0)/peak:7}%"></i>`;
  }).join('')}</span>`;
}

const usageTitle = tr('项目总消耗', 'Project usage');
const metricsUsed = {
  tokens: tr('总 Token', 'Tokens'),
  seconds: tr('累计用时', 'Total time'),
  threads: tr('对话数', 'Chats'),
  turns: tr('本人轮次', 'Your turns'),
};
const compact = new Intl.NumberFormat(isEnglish ? 'en' : 'zh', {notation:'compact', maximumFractionDigits:2});
const countOf = n => n == null ? '—' : number(n);
const amount = n => n == null ? '—' : n < 10000 ? number(n) : compact.format(n);
const timeUsed = n => n === 0 ? '0 s' : duration(n);
const partial = tr('部分记录', 'Partial');
const hasUsage = u => Object.keys(metricsUsed).some(k => u?.[k] != null);
const unknown = tr('暂无记录', 'No data');
const pending = tr('待同步', 'Pending sync');
const tokenNote = tr('Token 反映本机 Codex 用量，不代表费用或剩余额度。本人每次发起交互计一轮，同一对话只计一次。', 'Local Codex token counts do not show cost or remaining quota. Each of your prompts counts as a turn. Each chat counts once.');
const timeNote = tr('≈ 表示含估算，同一天优先取实际计时。— 表示缺少记录。', '≈ includes estimates. Tracked time takes precedence on the same day. — means no data.');
function metricValue(u, k) {
  if (u?.[k] == null) return '—';
  if (k === 'seconds') return (u.estimate && u.seconds ? '≈ ' : '') + timeUsed(u.seconds);
  return amount(u[k]);
}

// Keep the exact recorded numbers accessible even when the visual row is compact.
function metricTitle(u, k) {
  if (u?.[k] == null) return metricsUsed[k]+' · '+missing;
  const value = k === 'seconds' ? tracked+' '+timeUsed(u?.timed)+' · '+inferred+' '+timeUsed(u?.estimate) : countOf(u?.[k]);
  return metricsUsed[k]+' · '+value;
}

export function usageLine(p) {
  if (!p.history || p.demo) return '';
  const u = p.history.usage;
  const cells = [['tokens',tr('Token','tokens')],['seconds',''],['threads',tr('对话','chats')],['turns',tr('轮','turns')]];
  const values = cells.map(([k,unit]) => `<span title="${metricTitle(u,k)}"><b>${metricValue(u,k)}</b> ${unit}</span>`).join('');
  return `<button type="button" class="usage-line" data-visit="analytics">
    ${hasUsage(u) ? values : usageTitle+' · '+(u ? unknown : pending)}${u?.partial ? `<em>${partial}</em>` : ''}
    <span class="usage-go" aria-label="${tr('查看项目总消耗','Open project usage')}">→</span></button>`;
}

const firstSource = {
  codex:'Codex', git:'Git', timer:tr('计时','Timer'), mixed:tr('多来源','Mixed'),
};
function milestones(u) {
  if (!u.first) return '';
  const source = firstSource[u.firstSource];
  return `<div class="usage-span">
    <span>${source ? tr('最早记录 · ','First · ')+source : tr('最早记录','First record')} <b>${html(u.first)}</b></span>
    <span>${tr('最近活动','Latest activity')} <b>${html(u.last || '—')}</b></span>
    <span>${tr('至今','Elapsed')} <b>${days(u.elapsedDays)}</b></span>
    <span>${tr('活跃','Active')} <b>${days(u.active)}</b></span></div>`;
}

export function projectUsage(history, home = true) {
  if (!history?.until) return '';
  const u = history.usage;
  const title = home ? `<div class="section-title"><h2>${icon('channel-gantt')}${usageTitle}</h2>
    <button type="button" class="plain" data-usage-detail>${tr('消耗明细','Usage details')} →</button></div>` :
    `<div class="hist-head"><h2>${usageTitle}</h2><small>${tr('本机同步','Local sync')} · ${html(stamp(u?.checked || history.checked))}</small></div>`;
  if (!hasUsage(u) && !u?.first) {
    const message = u ? tr('还没有可关联的本机活动记录。','No linked local activity yet.') :
      tr('总消耗待同步。可在全局数据分析中点击「更新历史」。','Usage pending sync. Select Refresh history in the hub’s Analytics view.');
    return `<section class="usage-summary ${home ? 'paper' : 'hist-card'}">
      ${title}<small class="usage-empty">${message}</small></section>`;
  }
  return `<section class="usage-summary ${home ? 'paper' : 'hist-card'}">${title}
    <div class="usage-stats">${Object.entries(metricsUsed).map(([k,label]) =>
      `<div title="${metricTitle(u,k)}"><small>${label}</small><strong>${metricValue(u,k)}</strong></div>`).join('')}</div>
    ${milestones(u)}
    <div class="usage-meta">${u.partial ? `<em>${partial}</em>` : ''}
      ${u.timed ? `<span class="usage-timed">${tracked} ${timeUsed(u.timed)}</span>` : ''}
      ${u.estimate ? `<span class="usage-estimate">${inferred} ${timeUsed(u.estimate)}</span>` : ''}
      ${u.tokens == null ? `<span>${tr('暂无 Token 记录','No token records')}</span>` : ''}
      ${u.turns != null ? `<span>${tr('有用量记录','Metered turns')} ${countOf(u.measured)} / ${countOf(u.turns)} ${tr('轮','')}</span>` : ''}
      ${u.commits != null ? `<span>Git ${countOf(u.commits)} ${tr('次提交','commits')}</span>` : ''}
    </div>
    ${home ? '' : usageDetails(u)}
  </section>`;
}

function usageDetails(u) {
  const detail = [['input', tr('输入','Input')], ['cached', tr('其中缓存','Cached input')],
    ['output', tr('输出','Output')], ['reasoning', tr('其中推理','Reasoning')]];
  if (u.agentTokens != null) detail.push(['agentTokens', tr('子代理','Subagents')]);
  if (u.automationTokens != null) detail.push(['automationTokens', tr('自动任务','Automations')]);
  const breakdown = u.tokens == null ? '' : `<div class="usage-breakdown">
    <b>${countOf(u.tokens)} ${tr('Token','tokens')}</b>
    ${detail.map(([k,label]) => `<span>${label} <b>${countOf(u[k])}</b></span>`).join('')}</div>`;
  const included = tr('缓存、推理、子代理和自动任务用量已含在总数中。','Cached input, reasoning, subagents and automations are included in the total.');
  const elapsed = tr('历时从最早可查记录算至今天，含首尾两天。导入的 Git 历史可能早于立项。','Elapsed days include the first recorded day and today. Imported Git history can predate kickoff.');
  const scope = tr('仅统计与项目明确匹配或手动绑定的对话。','Only chats directly matched or manually linked to this project are counted.');
  return `${breakdown}<small>${scope} ${tokenNote} ${breakdown ? included : ''}</small>
    <small>${timeNote} ${elapsed}</small>`;
}

function usageComparison(projects, sort) {
  const {key, ascending} = sort;
  const list = projects.filter(p=>!p.demo);
  const get = p => p.history?.usage?.[key];
  list.sort((a,b) => {
    const x = get(a), y = get(b);
    if (x == null || y == null) return (x == null) - (y == null);
    return ascending ? x-y : y-x;
  });
  const peak = Math.max(1, ...list.map(p=>get(p) ?? 0));
  return `<div class="usage-compare">
    <div class="usage-options" role="group" aria-label="${tr('按消耗排序','Sort by usage')}">
      <b>${usageTitle}</b>${Object.entries(metricsUsed).map(([k,label]) =>
        `<button type="button" data-usage-sort="${k}" aria-pressed="${key===k}">${label}${k===key ? ascending?' ↑':' ↓' : ''}</button>`).join('')}
    </div>
    ${list.map(p => {
      const u = p.history?.usage;
      return `<button class="usage-row" data-project="${html(p.instance)}" data-visit="analytics">
        <span class="usage-name">${projectArt(p)}<span><b>${html(p.project)}</b>
          <small>${u?.first ? tr('最早 ','Since ')+html(u.first)+' · '+days(u.active)+tr('活跃',' active') : hasUsage(u) ? '—' : u ? unknown : pending}
            ${u?.partial ? `<em>${partial}</em>` : ''}</small></span></span>
        ${Object.entries(metricsUsed).map(([k,label]) =>
          `<span title="${metricTitle(u,k)}" ${key===k?'class="usage-selected"':''}>
            <small>${label}</small><b>${metricValue(u,k)}</b>${key===k && get(p)!=null ?
              `<i aria-hidden="true" style="--share:${100*get(p)/peak}%"></i>` : ''}
          </span>`).join('')}</button>`;
    }).join('')}
    <small>${tr('按全部可关联的历史记录统计。','All linked history.')} ${timeNote}</small>
  </div>`;
}

export function portfolioHistory(projects, state, expanded, sort = {key:'tokens'}) {
  const value = state.enabled;
  const usage = value && projects.some(p=>!p.demo && p.history?.usage);
  const list = projects.filter(p => !p.demo && p.history)
    .sort((a,b)=> (b.history.timed+b.history.estimate)-(a.history.timed+a.history.estimate));
  const count = list.length, peak = peakOf(list.map(p=>p.history),28);
  const button = (k, label, disabled=false) => `<button type="button" data-history-action="${k}" ${disabled?'disabled':''}>${label}</button>`;
  const message = state.busy ? tr('正在同步本机记录…','Checking local records…') :
    state.failed ? tr('部分记录未更新，已保留上次结果','Some updates failed. Previous data retained.') :
    value ? tr('每日自动同步','Daily updates') + ' · ' + stamp(state.checked) :
    tr('开启后在本机汇总 Codex 用量与活动、Git 提交时间和已接入的报表。','Enable local access to Codex usage and activity, Git timestamps and connected reports.');
  return `<section class="hist-card">
    <div class="hist-head"><div><h2>${title}</h2><small role="status">${message}</small></div>
    <div>${value ? button('refresh',tr('更新历史','Refresh history'),state.busy)+button('pause',tr('暂停','Pause')) : button('enable',tr('开启自动补齐','Enable history'))}</div></div>
    ${accessNotices(list.filter(p=>p.history.alerts.length).map(p=>({...p,sources:p.history.alerts})))}
    ${usage ? usageComparison(projects, sort) + `<details class="recent-history"><summary>${tr('近 366 天活动与报表','Activity and reports · Last 366 days')}</summary>` : ''}
    ${!count ? '' : `<div class="hist-columns"><span>${tr('项目','Project')}</span><span>${tr('近 28 天活动','Last 28 days')}</span>
    <span>${activity}</span><span>${reports}</span><span>${tracked}</span><span>${inferred}</span></div>
    ${list.slice(0,expanded?count:5).map(p=>{
      const h=p.history;
      const values=[[activity,days(h.active)],[reports,days(h.observed)],[tracked,duration(h.timed)],[inferred,duration(h.estimate)]];
      return `<button class="hist-row" data-project="${html(p.instance)}" data-visit="analytics">
        <span>${projectArt(p)}<b>${html(p.project)}</b></span>${strip(h,28,peak)}
        ${values.map(([label,v])=>`<span><small>${label}</small>${v}</span>`).join('')}
      </button>`;
    }).join('')}
    <div class="hist-footer"><small>${tr('近 366 天','Last 366 days')} · <i></i> ${tracked}　<i></i> ${inferred}</small>
    ${count>5 ? button('expand',expanded?tr('收起','Show less'):tr(`查看全部 ${count} 个项目`,`Show all ${count} projects`)) : ''}</div>
    ${usage ? '</details>' : ''}
    <details><summary>${tr('估算依据与隐私','Estimates and privacy')}</summary>
      ${usage ? `<p>${tokenNote}</p>` : ''}<p>${method}</p><p>${tr('仅缓存匿名时间段和汇总数，聊天原文不进看板。暂停后隐藏历史、停止更新，已接入平台的常规同步仍保留。','Only anonymous time intervals and totals are cached. Pausing hides history and stops backfills. Regular report sync continues.')}</p>
    </details>`}</section>`;
}

function reportLine(row) {
  const badge = row.kind === 'rolling7' ? tr('滚动 7 天','Rolling 7d') :
    row.kind === 'snapshot' ? tr('累计快照','Snapshot') : tr('日报','Daily');
  return `<li><time>${row.date}</time><span>${sourceName(row.provider)} · ${badge} ${html(row.version||'')}
    ${row.stale?tr(' · 历史',' · Historical'):''}</span><div>${Object.entries(row.metrics)
      .map(([k,v])=>`<span>${metrics[k] || html(k)} <b>${number(v)}</b></span>`).join('')}</div></li>`;
}
function timeLine(row) {
  return `<li><time>${row.date}</time><span>${row.timed ? tracked : inferred} <b>${duration(row.timed || row.estimate)}</b></span>
    <div>${row.events ? `<span>${tr('Codex 活动','Codex events')} <b>${number(row.events)}</b></span>` : ''}
      ${row.commits ? `<span>${tr('Git 提交','Git commits')} <b>${number(row.commits)}</b></span>` : ''}</div></li>`;
}

export function projectHistory(p, state) {
  const h = p?.history;
  if (!h) return '';
  const rows = state.time ? h.days : h.observations;
  const start = Math.min(state.start, Math.floor(Math.max(0, rows.length-1)/8)*8);
  const stats = [[activity,days(h.active)],[tracked,duration(h.timed)],[inferred,duration(h.estimate)],
    [tr('自动经营周期','Auto periods'),h.count || '—']];
  const unavailable = ['codex','git'].filter(k=>h[k] !== 'ok' && h[k] !== 'denied');
  return `<section class="hist-card hist-project"><div class="hist-head"><div><h2>${title}${h.usage ? tr(' · 近 366 天',' · Last 366 days') : ''}</h2>
      <small>${tr('本机同步','Local sync')} · ${stamp(h.checked)}</small></div>
      <small>${h.first? tr('活动日期 ','Activity ')+h.first+' – '+h.last : ''}</small></div>
      ${h.alerts.length ? accessNotices([{project:p.project,sources:h.alerts}]) : ''}
      <div class="hist-stats">${stats.map(([label,n])=>`<div><small>${label}</small><b>${n}</b></div>`).join('')}</div>
      ${strip(h,56)}<div class="hist-footer"><small>${dayBefore(h.until,55)}</small><small><i></i> ${tracked}　<i></i> ${inferred}</small><small>${h.until}</small></div>
      <div class="hist-footer"><small>${tr('近 366 天','Last 366 days')} · Codex ${h.events?number(h.events):'—'} ${tr('次活动','events')} · Git ${h.commits?number(h.commits):'—'} ${tr('次提交','commits')}</small>
      <button type="button" data-hist="${state.open?'close':h.observations.length?'ops':'time'}">${state.open ? tr('收起','Hide history') : tr('查看每日记录','Daily records')}</button></div>
      ${state.open ? `<div class="hist-daily"><div>
        <button type="button" data-hist="ops" aria-pressed="${!state.time}">${tr('平台记录','Reports')} · ${h.observations.length}</button>
        <button type="button" data-hist="time" aria-pressed="${state.time}">${tr('投入明细','Time')} · ${h.active}</button></div>
        <ul>${rows.slice(start,start+8).map(state.time?timeLine:reportLine).join('') || `<li>${tr('暂无对应记录','No observations yet')}</li>`}</ul>
        ${rows.length>8 ? `<div><button data-hist="prev" ${start?'':'disabled'}>${tr('上页','Prev')}</button>
          ${start/8+1} / ${Math.ceil(rows.length/8)} <button data-hist="next" ${start+8<rows.length?'':'disabled'}>${tr('下页','Next')}</button></div>` : ''}
      </div>` : ''}
      <details><summary>${tr('数据说明','About these records')}</summary><p>${method}</p>
      <p>${tr('经营周期只取同一来源当日可核实的人数。滚动窗口与累计快照单独保留，空缺项显示为 —。','Daily periods use verified people counts from one provider. Rolling windows and snapshots are separate. Dashes mean unknown.')}</p>
      ${unavailable.length ? `<p>${unavailable.map(k=>sourceName(k)+' · '+(h[k]==='missing'?missing:tr('部分记录不可读','Some records unavailable'))).join('　')}</p>` : ''}</details>
    </section>`;
}
