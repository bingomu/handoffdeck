import { html } from './common.js';
import { tr } from './i18n.js';

const number = n => String(n).padStart(2, '0');
const time = n => `${number(Math.floor(n / 60))}:${number(n % 60)}`;
const impact = node => node.impact || { unlocks: 0, total: 0 };
const label = node => `${html(node.project)} · #${node.order}`;

export function dependencyMap(scoped, steps, successors, state, states, owners) {
  const candidates = scoped.filter(t => t.requires?.length || successors.has(t.id));
  if (!candidates.length) return '';
  const weight = n => (n.state === 'done' ? -1 : n.state === 'manual' ? 3 : n.state === 'ready' ? 2 : 1);
  const top = candidates.slice().sort((a, b) => weight(b) - weight(a)
    || impact(b).unlocks - impact(a).unlocks || impact(b).total - impact(a).total || b.score - a.score);
  const node = steps.get(state.id) || top[0];
  const before = (node.requires || []).map(p => steps.get(p.id)).filter(Boolean);
  const after = successors.get(node.id) || [];
  const missing = before.filter(d => d.state !== 'done').length;
  const { unlocks, total } = impact(node);
  const waiting = n => (n.requires || []).filter(d => d.id !== node.id && d.state !== 'done').length;
  const clears = n => node.state !== 'done' && ['scheduled','waiting'].includes(n.state) && !waiting(n);
  const simulated = node.state !== 'done' && state.simulate;
  const ai = after.filter(t => clears(t) && t.owner === 'ai').length;
  const next = node.state === 'done' ? tr(`已通过 · 还有 ${total} 项后续`, `Done · ${total} remaining`) : tr(`通过后解锁 ${unlocks} 项 · 共影响 ${total} 项`, `${unlocks} clear · ${total} downstream`);
  const branch = (n, child) => {
    const release = child && simulated && clears(n);
    const msg = release ? tr('可推进', 'Cleared') : child && simulated && waiting(n)
      ? tr(`还差 ${waiting(n)} 项`, `${waiting(n)} still needed`) : states[n.state];
    return `<li><button type="button" data-map-id="${html(n.id)}" class="${release || n.state === 'done' ? 'leaf-clear' : ''}">
      <small>#${n.order} · ${owners[n.owner]} · ${msg}</small>${html(n.title)}</button></li>`;
  };
  const column = (arr, child) => `<div class="dm-branch"><strong>${child ? tr('直接后续', 'Next steps') : tr('前置条件', 'Prerequisites')}
    · ${child || !arr.length ? arr.length : `${arr.length - missing}/${arr.length}`}</strong>
    ${arr.length ? `<ul>${arr.map(t => branch(t, child)).join('')}</ul>` : `<p>${child ? tr('已到末项','Last step') : tr('无前置','No prerequisites')}</p>`}</div>`;
  return `<details class="dm" ${state.open ? 'open' : ''}>
    <summary><strong>${tr('决策地图', 'Decision map')}</strong><span>${label(node)} · ${next}</span></summary>
    <div class="dm-inner">
      <label>${tr('聚焦任务', 'Focus on')}<select data-map-pick>${(candidates.includes(node) ? candidates : [node, ...candidates]).map(t =>
        `<option value="${html(t.id)}" ${t === node ? 'selected' : ''}>${label(t)} · ${html(t.title)}</option>`).join('')}</select></label>
      <div class="dm-graph">${column(before, false)}
        <div class="dm-center">
          <small>${owners[node.owner]} · ${states[node.state]}${node.outdated ? tr(' · 待复评', ' · Needs review') : ''}</small>
          <h3>${html(node.title)}</h3>
          <div class="dm-impact"><div><b>${node.state === 'done' ? '✓' : unlocks}</b>${node.state === 'done' ? states.done : tr('通过后解锁', 'Cleared after')}</div><div><b>${total}</b>${tr('后续总数', 'Total')}</div></div>
          ${node.state !== 'done' ? `<button type="button" aria-pressed="${simulated}" data-simulate>${simulated ? tr('回到现状', 'Reset preview') : tr('推演通过后', 'Preview acceptance')}</button>` : ''}
          <button type="button" data-related="${html(node.id)}">${tr('定位清单', 'Find task')}</button>
        </div>${column(after, true)}
      </div>
      <p role="status">${simulated ? tr(`假设前置与本项均通过，直接后续中 AI 可推进 ${ai} 项，你需参与 ${unlocks - ai} 项。仅推演，不会勾选或派工。`,
        `Assuming prerequisites and this step pass, ${ai} AI and ${unlocks - ai} owner steps clear. No selection or dispatch.`)
        : (missing ? tr(`先完成 ${missing} 项前置。`, `Complete ${missing} prerequisites first. `) : '')
        + tr('点击节点逐层查看。后续总数含所有未完成分支，汇合处只算一次。', 'Select a node to explore. Unfinished downstream steps count once, even across branches.')}</p>
    </div></details>`;
}

export function decisionBrief(plan, open) {
  const rows = plan.brief || [];
  if (!rows.length) return '';
  const decisions = rows.filter(p => p.decision).sort((a,b) => impact(b.decision).unlocks - impact(a.decision).unlocks);
  const risks = rows.filter(p => p.alert || p.blocked);
  const seen = new Set();
  const work = plan.items.filter(t => !t.done && t.owner !== 'ai');
  const pending = work.filter(t => !seen.has(t.instance) && seen.add(t.instance));
  const spans = [];
  let elapsed = 0;
  const schedule = [];
  for (const item of pending) {
    if (elapsed >= 120) break;
    const start = elapsed;
    const minutes = Math.max(1, Math.round(item.hours * 60));
    elapsed = Math.min(120, elapsed + minutes);
    spans.push(elapsed - start);
    schedule.push(`<div><time>${time(start)}–${time(elapsed)}</time>
      <b>${html(item.project)}</b>
      <span>${html(item.title)}${elapsed - start < minutes ? tr('（先做一部分）', ' (partial)') : ''}</span></div>`);
  }
  const pct = n => (n * 100 / 120).toFixed(2) + '%';
  const top = rows.filter(p => p.score != null).slice(0,3);
  return `<details class="dm brief-viz" ${open ? 'open' : ''}><summary>
    <strong>${tr('决策简报', 'Decision brief')}</strong><span>${tr(`未来 2 小时 · ${decisions.length} 个项目等你解锁 · ${risks.length} 个项目有提醒`,
      `Next 2 hours · ${decisions.length} to unblock · ${risks.length} with alerts`)}</span></summary>
    <div class="brief-columns">
      <section><h3>${tr('我的两小时', 'My next two hours')}</h3>
        <div class="brief-track" aria-hidden="true">${schedule.map((_,i) => `<i style="width:${pct(spans[i])}"></i>`).join('')}</div>
        <div class="brief-orders">${schedule.join('')}</div>
        <small>${elapsed < 120 ? tr(`余 ${120-elapsed} 分钟。`, `${120-elapsed} min free. `) : ''}${tr('只排需要你的事项，每个项目一件。','Your actions only, one per project.')}</small>
      </section>
      <section><h3>${tr('投入优先级', 'Investment priority')}</h3>
        ${top.map(p => `<div class="brief-priority">${html(p.project)} <b>${p.score}</b><progress value="${p.score}" max="100" aria-label="${html(p.project)}"></progress></div>`).join('') || tr('待评估','Pending')}
        <button data-lens="scenario">${tr('推演资源分配','Plan resources')} →</button>
      </section>
      <section><h3>${tr('先解哪一个卡点', 'Unblock first')}</h3>
        ${decisions.map(p => `<button data-project="${html(p.instance)}" data-roadmap="${html(p.decision.id)}">
          <b>${html(p.project)} · ${tr('解锁','Clear')} ${impact(p.decision).unlocks}</b> ${html(p.decision.title)}</button>`).join('')}
        ${!decisions.length ? tr('暂无通过后可以直接解锁下一项的决定。','No decision immediately clears a next step.') : ''}
      </section>
      ${risks.length ? `<div class="brief-alerts"><strong>${tr('经营与进度提醒', 'Signals & blockers')}</strong>
        <div>${risks.map(p => `<button data-project="${html(p.instance)}" data-visit="${p.alert ? 'analytics' : 'journey'}" ${p.alert?.provider && p.alert.metric ? `data-entry="pulse_${html(p.alert.provider)}_${html(p.alert.metric)}"` : ''}><b>${html(p.project)}</b> ${p.alert ? html(p.alert.title + ' · ' + p.alert.reason) : tr(`${p.blocked} 个商业环节受阻`, `${p.blocked} blocked steps`)}</button>`).join('')}</div></div>` : ''}
    </div></details>`;
}
