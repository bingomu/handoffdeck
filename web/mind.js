import { html, icon } from './common.js';
import { tr } from './i18n.js';
import { steps, stateText } from './pathway.js';

// No generated text or external requests. Explicit labels take precedence
// over the small local vocabulary shared by the map and the idea board.
export function topicOf(note) {
  if (note.tags?.length) return '#' + note.tags[0];
  const topics = [
    [/定价|收费|付款|购买|营收|成本|利润|pricing|price|payment|revenue|cost/i, tr('变现', 'Revenue')],
    [/渠道|获客|推广|商店|广告|营销|market|campaign|launch|store/i, tr('获客', 'Acquisition')],
    [/故障|错误|崩溃|报错|bug|crash|error/i, tr('修复', 'Fixes')],
    [/用户|体验|引导|界面|交互|设计|user|design|onboard/i, tr('体验', 'Experience')],
  ];
  return topics.find(([pattern]) => pattern.test(note.body))?.[1] ||
    ({idea: tr('功能想法', 'Features'), improvement: tr('改进点', 'Improvements'), thought: tr('思考', 'Reflections')})[note.kind];
}

function branches({ profile: p, journey, market, notes, tasks, states }) {
  const b = p.business, report = market?.report;
  const item = (name, value) => value ? `<li><b>${html(name)}</b><span>${html(value)}</span></li>` : '';
  const action = (attr, id, text) => `<button class="plain" data-${attr}="${html(id)}">${html(text)} ↗</button>`;
  const edit = (target) => action('profile', target, tr('编辑资料', 'Edit profile'));
  const goal = (m) => [m.name || m.title, m.current || m.target ? `${m.current || '—'} / ${m.target || '—'} ${m.unit}` : ''].filter(Boolean).join(' · ');
  const labels = {
    size: tr('市场规模', 'Market'), edge: tr('竞品与差异', 'Competition'), demand: tr('需求', 'Demand'),
    money: tr('变现空间', 'Monetization'), cost: tr('投入成本', 'Cost'),
  };
  const issues = Object.entries(journey?.steps || {}).filter(([key, s]) => steps[key] && s.state === 'blocked');
  const open = tasks.filter(t => t.status !== 'done');
  const groups = new Map();
  for (const note of notes) {
    const key = topicOf(note);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(note);
  }
  const notSet = tr('待补充', 'Not set');
  const currency = v => v && [b.currency, v].join(' ');
  return [
    {
      key:'vision', name:tr('使命与愿景', 'Purpose'), brief:p.vision || p.mission || p.summary || notSet, link:edit('summary'),
      content: () => item(tr('项目简介', 'Overview'), p.summary) + item(tr('使命', 'Mission'), p.mission) + item(tr('愿景', 'Vision'), p.vision),
    },
    {
      key:'goals', name:tr('产品与目标', 'Product & OKRs'), brief:p.metric.name || p.okrs[0]?.objective || notSet, link:edit('okrFields'),
      content: () => item(tr('北极星 · 当前 / 目标', 'North Star · actual / target'), goal(p.metric)) +
        item(tr('交付依据', 'Product evidence'), journey?.steps?.build?.evidence) +
        p.okrs.map((o,i) => item('O' + (i+1),o.objective) +
          o.results.map((r,j) => item(`KR${i+1}.${j+1}`, goal(r))).join('')).join(''),
    },
    {
      key:'market', name:tr('竞品与商机', 'Market & rivals'), brief:report?.audience || journey?.steps?.idea?.evidence || tr('待调研', 'No study yet'),
      content: () => {
        const evidence = item(tr('用户问题','Problem'), journey?.steps?.idea?.evidence) +
          item(tr('需求验证','Validation'), journey?.steps?.validate?.evidence);
        if (!report) return evidence + item(tr('市场调研','Market study'),tr('暂无匹配报告，可在全局「商业价值」查看进度。','No matching report. Check Business value in the hub.'));
        const status = market.status === 'ready' ? tr('调研日期','Study date') : tr('旧报告 · 待复核','Prior study · review due');
        return item(status,market.reviewed) + item(tr('目标用户','Audience'),report.audience) + item(tr('机会判断','Opportunity'),report.thesis) +
          Object.entries(labels).map(([key,label])=>{
            const factor = report.factors?.[key];
            if (!factor) return '';
            const refs = (factor.refs || []).map(i=>`[${i}]`).join(' ');
            return item(`${label} · ${factor.rating}/10`, [factor.why,refs].filter(Boolean).join(' '));
          }).join('') +
          item(tr('下一步验证','Next test'),report.test) + item(tr('停止条件','Stop if'),report.stop) + evidence +
          (report.sources || []).map((s,i)=>/^https:\/\//i.test(s.url) ?
            `<li><a href="${html(s.url)}" rel="noopener noreferrer" target="_blank">[${i+1}] ${html(s.title)} ↗</a><span>${html(s.fact)}</span></li>` : '').join('');
      },
    },
    {
      key:'income', name:tr('渠道与营收', 'Sales & launch'), brief:b.channels || currency(b.target) || notSet, link:edit('channels'),
      content: () => item(tr('发布渠道', 'Channels'),b.channels) + item(tr('计划单价','Unit price'),currency(b.price)) +
        item(tr('定价依据','Pricing rationale'),b.pricing) + item(tr('核算周期','Period'),b.period) +
        item(tr('营收目标','Target'),currency(b.target)) + item(tr('实际营收','Actual'),currency(b.current)) +
        item(tr('预算上限','Budget cap'),currency(b.cost)) + b.milestones.map(m => item(m.when,m.goal)).join(''),
    },
    {
      key:'work', name:tr('卡点与待办', 'Blocks & tasks'),
      brief: tr(`${issues.length} 个环节受阻 · ${open.length} 项未完成`, `${issues.length} blocked steps · ${open.length} unfinished`),
      link:action('view','board',tr('全局看板','Board')),
      content: () => issues.map(([key,s])=>`<li>
        <button class="plain" data-view="journey" data-mind-step="${html(key)}">${steps[key][0]} · ${stateText[s.state]} ↗</button>
        <span>${html([s.evidence,s.action].filter(Boolean).join('\n'))}</span></li>`).join('')+
        open.map(t=>`<li><b>${html(states[t.status])}</b>${action('open',t.id,t.title)}</li>`).join('') ||
        item(tr('进度','Progress'),tr('暂无卡点与未完成的待办。','No blocks or unfinished tasks.')),
    },
    {
      key:'notes', name:tr('笔记与灵感', 'Notes & ideas'),
      brief:tr(`${notes.length} 条笔记 · ${groups.size} 个主题`,`${notes.length} notes · ${groups.size} topics`),
      link:action('view','notes',tr('全部笔记','All notes')),
      content: () => groups.size ? `<li class="mind-groups">${tr('按首个标签、关键词或分类整理','Organized by first tag, keyword or category')}</li>` +
        [...groups].map(([name,rows])=>`<li class="mind-groups"><details open><summary>${html(name)} · ${rows.length}</summary>
        ${rows.map(n=>action('read-note',n.id,n.body.length>120 ? Array.from(n.body).slice(0,110).join('')+'…' : n.body)).join('')}</details></li>`).join('')
        : item(tr('灵感','Ideas'),tr('还没有未归档的笔记。','No open notes.')),
    },
  ];
}

export function strategyMap(home) {
  const caption = tr('战略导图','Strategy map');
  const initial = new URL(location.href).searchParams.get('mind');
  let expanded = !!initial, selected = initial || 'vision', snapshot;
  function render() {
    const host = home.querySelector('.strategy');
    home.classList.toggle('mind-active', expanded);
    const parts = expanded ? branches(snapshot) : [];
    const current = parts.find(b => b.key === selected) || (selected === 'all' ? null : parts[0]);
    const node = (b) => `<button type="button" data-branch="${b.key}" aria-expanded="${current === b}">
      <strong>${b.name}${icon('down')}</strong><span>${html(b.brief)}</span></button>`;
    host.innerHTML = `<button type="button" data-mind aria-expanded="${expanded}">
      ${icon('channel-map')}${caption}${icon('down')}</button>${expanded ? `
      <div class="mind-diagram">
        <div class="mind-center"><strong>${html(snapshot.project)}</strong>${snapshot.profile.draft || snapshot.journey?.draft ? `<small>${tr('资料待确认','Draft for review')}</small>` : ''}</div>
        <div class="mind-limb">${parts.slice(0,3).map(node).join('')}</div>
        <div class="mind-limb">${parts.slice(3).map(node).join('')}</div>
      </div>
      ${current ? `<section class="mind-detail" aria-live="polite"><div class="section-title"><h3>${current.name}</h3>${current.link || ''}</div>
        <ul>${current.content() || `<li>${tr('从「编辑资料」补充这部分内容。','Use Edit profile to add this information.')}</li>`}</ul></section>` : ''}` : ''}`;
  }
  home.addEventListener('click', e => {
    const button = e.target.closest('button');
    if (!button) return;
    const url = new URL(location.href);
    if (button.dataset.mindStep) {
      url.searchParams.set('step',button.dataset.mindStep);
      history.replaceState(history.state, '', url);
      return;
    }
    let focus;
    if (button.hasAttribute('data-mind')) {
      expanded = !expanded;
      focus = '[data-mind]';
    } else if (button.dataset.branch) {
      selected = button.getAttribute('aria-expanded') === 'true' ? 'all' : button.dataset.branch;
      focus = '[data-branch="' + button.dataset.branch + '"]';
    } else return;
    if (expanded) url.searchParams.set('mind', selected);
    else url.searchParams.delete('mind');
    history.replaceState(history.state, '', url);
    render();
    home.querySelector(focus).focus({preventScroll:true});
    if (expanded && home.querySelector('.mind-detail')?.getBoundingClientRect().top > innerHeight - 70)
      home.querySelector('.mind-detail').scrollIntoView({block:'nearest'});
  });
  return { show(data) {
    snapshot = data;
    home.insertAdjacentHTML('afterbegin', '<div class="strategy"></div>');
    render();
  }};
}
