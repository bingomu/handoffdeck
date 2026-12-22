import {tr} from './i18n.js';
import {html} from './common.js';
import {createTargets} from './targets.js';
import {canvasActions, canvasView} from './canvas.view.js';
import {leanCells, leanLayout, leanSource} from './lean.js';

const tools = {
  model: tr('商业模式','Business model'), lean: tr('精益画布','Lean canvas'), swot: tr('SWOT 分析','SWOT'),
  market: tr('市场与竞品','Market & competitors'), targets: tr('目标倒推','Target calculator'),
};
const titles = {...tools, model:tr('商业模式画布','Business model canvas')};
const dimensions = {
  size: tr('市场空间','Market size'), demand: tr('需求强度','Demand'),
  edge: tr('竞争优势','Competitive edge'), money: tr('变现潜力','Monetization'),
  cost: tr('成本可控性','Cost efficiency'),
};
// Each cell has one research lens and a specific falsifiable question.
const cells = {
  value: [tr('价值主张','Value proposition'), 'edge', tr('让用户用原来的办法和本产品各完成一次任务，哪一步更好？','Compare the same task with the current alternative. Which step improves?'), 'M2 9l5-6h10l5 6-10 12L2 9h20M7 3l5 18 5-18'],
  customers: [tr('客户细分','Customer segments'), 'demand', tr('谁最近为解决这个问题花过钱或时间？记录一次具体经历。','Who recently spent time or money solving this? Document a real example.'), 'M15 21v-2a6 6 0 0 0-12 0v2M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0m4-3a4 4 0 0 1 0 7m0 3a6 6 0 0 1 4 6'],
  channels: [tr('渠道通路','Channels'), 'size', tr('追踪一次从首次触达到完成核心操作的路径，用户在哪一步流失？','Trace discovery to first use. Where do people drop out?'), 'M4 8h5l11-5v16L9 14H4zM9 8v6m-3 0 2 7h4l-2-6'],
  relationships: [tr('客户关系','Customer relationships'), 'demand', tr('找出一次真实回访或转介绍，什么让用户愿意再来？','Find a repeat visit or referral. What prompted it?'), 'M12 21 3 12C-2 5 7 0 12 6c5-6 14-1 9 6z'],
  activities: [tr('关键活动','Key activities'), 'edge', tr('缩小到一次交付，去掉哪个步骤会让客户无法得到承诺的结果？','Which step is indispensable to delivering the promised outcome?'), 'M14 2 4 14h7l-1 8 10-12h-7z'],
  resources: [tr('核心资源','Key resources'), 'cost', tr('拿现有资源完成一次交付，还缺什么，替代需要多少时间？','Deliver once with current resources. What is missing and how long would replacement take?'), 'M12 3 2 8l10 5 10-5zM2 12l10 5 10-5M2 16l10 5 10-5'],
  partners: [tr('重要伙伴','Key partners'), 'edge', tr('为一次最小合作确认对方能提供什么、需要什么，以及失败后的替代方案。','Confirm the exchange for a small partnership and identify a fallback.'), 'M10 14a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2M14 10a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2'],
  costs: [tr('成本结构','Cost structure'), 'cost', tr('用一笔实际交付核对工时、渠道扣费与可变成本，每多一单还剩多少？','Check time, fees and variable costs on one delivery. What remains per extra sale?'), 'M4 8h16v13H4zM4 8V5l13-3v6m3 5h-6v4h6'],
  revenue: [tr('收入来源','Revenue streams'), 'money', tr('用一次真实报价记录购买或拒绝的理由，核对实际成交价。','Record acceptance or rejection of a real offer and verify the price paid.'), 'M3 20h18M5 16v-4m7 4V9m7 7V5M4 8l6-5h4'],
  strengths: [tr('优势','Strengths'), 'edge', tr('哪项优势能在一次同场对比中被用户直接感知？','Which advantage do users notice in a side-by-side trial?'), 'M4 19 20 3M6 3h14v14'],
  weaknesses: [tr('劣势','Weaknesses'), 'cost', tr('复盘一次中途放弃，最值得先修复的障碍是什么？','Review a failed attempt. Which obstacle is worth fixing first?'), 'M4 5l16 14M6 19h14V5'],
  opportunities: [tr('机会','Opportunities'), 'size', tr('用现有产品测试一个新场景，谁愿意为它尝试或付费？','Test one new use case. Who will try it or pay for it?'), 'M12 2q1 9 10 10-9 1-10 10Q11 13 2 12 11 11 12 2Z'],
  threats: [tr('威胁','Threats'), 'edge', tr('用户转向哪个替代方案时会放弃购买？找出触发条件。','Which alternative would prevent a purchase, and why?'), 'M12 2 2 21h20zM12 9v5m0 3v.2'],
};
const model = Object.keys(cells).slice(0,9), swot = Object.keys(cells).slice(9);
const lean = Object.keys(leanLayout);
Object.assign(cells,leanCells(cells));
const symbol = k => `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${cells[k][3]}"/></svg>`;
const edit = `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="m16 4 4 4-12 12H4v-4zM14 6l4 4"/></svg>`;

function inputs(project) {
  const profile = project.profile || {}, biz = profile.business || {}, steps = project.journey?.steps || {};
  const report = project.market?.report || {}, f = report.factors || {};
  const blocked = Object.values(steps).find(step => step.state === 'blocked');
  return {
    value: profile.summary || report.thesis || steps.idea?.evidence, customers: report.audience,
    channels: biz.channels || steps.attract?.evidence, relationships: steps.retain?.evidence,
    activities: steps.build?.action, resources: steps.build?.evidence,
    revenue: biz.pricing || steps.pay?.evidence, costs: f.cost?.why,
    strengths: report.thesis, weaknesses: blocked?.evidence || blocked?.action,
    opportunities: f.demand?.why, threats: f.edge?.why,
  };
}
function references(report, key) {
  const f = report.factors?.[key];
  if (!f) return '';
  return `<p>${html(f.why)}</p>${f.refs.map(n => {
    const s = report.sources[n-1];
    if (!s) return '';
    const url = /^https:\/\//i.test(s.url) ? s.url : '';
    return `<div class="cv-ref"><strong>${url ? `<a href="${html(url)}" target="_blank" rel="noopener noreferrer">${html(s.title)} ↗</a>` : html(s.title)}</strong><span>${html(s.fact)}</span></div>`;
  }).join('')}`;
}
const findings = {
  verified:tr('已验证','Verified'), partial:tr('部分支持','Partial evidence'),
  unknown:tr('待验证','Unconfirmed'), contradicted:tr('已推翻','Refuted'),
};
export function createCanvas(root, {save, task, say, review, request, refresh, preview=false}) {
  let running=false, feedback='', originalDecision='';
  const report = () => project?.canvasReview;
  const experiment = () => (report() && !report().stale ? report() : project.market?.report);
  let project, data, stamp, visible=false, dirty=true, factor='edge';
  const start = new URL(location.href).searchParams.get('tool');
  let tool = Object.hasOwn(tools,start) ? start : 'model';
  root.classList.add('cv');
  root.innerHTML = `<div class="cv-bar-row"><div class="cv-tools" role="group" aria-label="${tr('商业分析','Business analysis')}">${
    Object.entries(tools).map(([key,label])=>`<button type="button" data-cv-tool="${key}">${label}</button>`).join('')
  }</div></div><div class="cv-review"></div><div class="cv-body"></div><div class="cv-targets" hidden></div>`;
  const bar=root.querySelector('.cv-bar-row');
  const body=root.querySelector('.cv-body'), targets=root.querySelector('.cv-targets');
  const drawTargets = createTargets(targets);
  const presentation=canvasView(body,{
    info:()=>({name:project.project,preview:preview || project.demo,stale:report()?.stale,tool,titles}),
    targets, snapshot,
    select:key=>{factor=key;dirty=true;show(visible);},
    open:key=>{if (!running) open(key);},say,
  });
  const dialog = document.createElement('dialog');
  dialog.className='cv-dialog';
  dialog.setAttribute('aria-labelledby','cv-title');
  document.body.append(dialog);
  let saving = false;
  dialog.addEventListener('cancel', e => {if (saving) e.preventDefault();});
  function sync(next) {
    const {instance,project:name,profile,market,journey,canvasDraft,canvas,pulse,history,canvasReview,canvasToken} = next;
    const fingerprint = JSON.stringify([instance,name,profile,market,journey,canvasDraft,canvas,pulse,history,canvasReview,canvasToken]);
    if (stamp === fingerprint) return false;
    stamp=fingerprint;
    if (project?.canvasToken !== canvasToken && !running) feedback='';
    if (preview) originalDecision=canvasReview?.confirm || '';
    project={...next};
    data=canvas || {version:0,entries:{}};
    dirty=true;
    return true;
  }
  function automatic(k) {
    if (leanLayout[k]) return leanSource(k,project,entry);
    const seed = project.canvasDraft?.entries[k];
    const result=report()?.entries[k];
    const source=inputs(project)[k];
    const text = result?.text || seed || source;
    const label = result ? findings[result.status]
      : !text ? tr('待梳理','Open') : seed ? tr('AI 初稿','AI draft') : tr('项目资料','Project brief');
    return {text:text || '',label,status:result?.status,result,source};
  }
  function entry(k) {
    const manual=data.entries[k], base=automatic(k);
    const status=manual ? (manual.status==='verified'?'verified':'unknown') : base.status;
    const label=manual ? tr('手动','Manual')+' · '+findings[status] : base.label;
    return {...base,manual,label,status,verified:status==='verified',text:manual?.text || base.text,
      evidence:manual?.evidence || ''};
  }
  function planLine() {
    const biz=project.profile?.business;
    if (!biz?.currency || !biz.price || !biz.target) return '';
    const scenario=report()?.scenarios;
    const suggested=project.profile.draft && !report()?.stale && scenario?.currency===biz.currency && scenario.test_price;
    const amount = n => html(biz.currency)+' '+Number(n).toLocaleString('en-US',{minimumFractionDigits:String(n).includes('.')?2:0,maximumFractionDigits:2});
    return `<button type="button" class="cv-plan" data-cv-plan>
      <span>${suggested ? tr('建议试算价','Test price') : project.profile.draft ? tr('草案单价','Draft price') : tr('计划单价','Unit price')} <b>${amount(suggested || biz.price)}</b></span>
      <span>${suggested ? tr('原草案目标','Draft goal') : tr('销售目标','Sales goal')} <b>${amount(biz.target)}</b> ↗</span></button>`;
  }
  function renderReview() {
    const pane=root.querySelector('.cv-review'), r=report();
    const enabled=preview || project.canvasToken || request;
    const source = r && ({agent:tr('AI 项目经理','AI project manager'), demo:tr('模拟复核','Demo review'),
      local_ai:tr('本地 AI 复核','Local AI review'),local:tr('本地证据复核','Local evidence review')})[r.engine];
    const delta = r && (r.delta>0?'+'+r.delta:String(r.delta));
    const text = running ? tr('正在核对资料…','Reviewing…') : preview ? tr('重看模拟复核','Replay review') :
      r ? tr('AI 重新整理','Refresh AI draft') : tr('AI 整理','AI draft');
    const changes={
      tasks:tr('任务有更新','Tasks changed'), canvas:tr('画布已编辑','Canvas edited'),
      profile:tr('项目简介或计划已更新','Project details changed'), journey:tr('进展或经营周期已更新','Progress or periods changed'),
      evidence:tr('验证记录有更新','Evidence changed'), analytics:tr('统计来源或数据已更新','Analytics changed'),
      stage:tr('项目阶段记录已更新','Stage record changed'), age:tr('复核已超过有效期','Review expired'),
      data:tr('项目资料有更新','Project inputs changed'),
    };
    const last = r?.stale ? (r.staleReasons || ['data']).map(k=>changes[k]).join(' · ')+
      tr('。重新分析后再用于排序。','. Refresh before using this review for prioritization.') : '';
    pane.innerHTML=`<div class="cv-verdict">
      <div>
        ${r?`<div class="cv-stamp">${source} · ${html(r.reviewed)} ${last ? `<b>${last}</b>` : ''}</div>
        <strong>${html(r.summary)}</strong>
        <details><summary>${r.stale ? tr('上次建议','Previous advice') : tr('投入优先级调整','Priority adjustment')+' '+delta} · ${tr('查看原因','Why')}</summary>
          <p>${html(r.reason)}</p><p>${tr('建议先做','First action')} · ${html(r.focus)}</p>
          <small>${tr('在已有投入评分上最多增减 5 分。没有基础评分时先保留建议。','Up to ±5 on a current priority score. Advice only if unscored.')}</small>
        </details>
        ${(r.briefing?.chapters || []).map(c=>`<details class="cv-reading"><summary>${html(c.title)}</summary>
          <p><b>${html(c.headline)}</b></p>
          <dl>${c.stats.map(([key,value,note])=>`<div><dt>${html(key)}</dt><dd>${html(value)}</dd><dt>${html(note)}</dt></div>`).join('')}</dl>
          ${c.rows.map(([key,value])=>`<p><b>${html(key)}</b>　${html(value)}</p>`).join('')}
          <small>${html(c.source)}</small></details>`).join('')}` : `<strong>${tr('哪些判断已有证据？','Which assumptions have evidence?')}</strong><p>${enabled?tr('根据交付记录、已接入的经营数据和现有市场调研逐格核对，保留手动内容。','Review delivery, operating data and existing research. Manual entries are preserved.'):tr('请先在项目总览接入这个项目。','Connect the project in the hub to review it.')}</p>`}
      </div>
      ${enabled?`<div class="cv-execute"><button type="button" data-cv-analyze ${running?'disabled':''}>${text}</button>
        <small>${preview ? tr('虚构案例 · 不写入项目','Fictional data · no writes') : project.canvasToken?tr('本地按需整理 · 不占 Codex 额度','On demand · no Codex usage'):tr('独立项目 · 仅本页预览','Standalone · preview only')}</small></div>`:''}</div>
      ${r?.confirm && !r.stale ? `<div class="cv-ask"><b>${tr('请你拍板','Your decision')}</b><span>${html(r.confirm)}</span><button type="button" data-cv-dismiss ${running?'disabled':''} title="${tr('仅关闭这条提醒，不代表批准执行','Hide this reminder without approving anything')}">${tr('不再提醒','Dismiss')}</button></div>`:''}
      <div class="cv-feedback" role="status">${html(feedback)}</div>`;
  }
  async function run(action) {
    if (running) return;
    running=true;
    feedback='';
    renderReview();
    try {
      if (preview) {
        project.canvasReview = action==='dismiss' ? {...report(),confirm:''} : {...project.canvasReview,confirm:originalDecision};
        feedback=tr('模拟复核已展示。试算和手动内容只在本页保留。','Demo only. Changes remain on this page.');
      } else if (!project.canvasToken) {
        const canvasReview=action==='dismiss'?{...report(),confirm:''}:
          await request({tool:'analysis',action:'suggest',lang:tr('zh','en')});
        project={...project,canvasReview};
        feedback=tr('本页展示本地整理结果，保留人工修改。接入总览后可保存复核结果。','Local preview only. Saved edits are preserved. Connect to the hub to store reviews.');
      } else {
        const result=await review(project.canvasToken,action);
        project={...project,canvasReview:result.canvasReview,canvasToken:result.canvasToken};
        stamp=null;
        feedback=action==='dismiss'? tr('已关闭这条提醒，未授权执行。','Dismissed. No work approved.') :
          result.reused?tr('核对完成，今天的证据没有变化，沿用上次结果。','No new evidence since today’s review. Reused the result.') :
          tr('已复核 13 项。总览会在下次刷新时读取结果。','13 items reviewed. The hub updates on its next refresh.');
      }
    } catch(e) {
      feedback=e.data?.code==='canvas_review_conflict' ? tr('资料刚刚更新，请再点一次分析。','Sources changed. Review again.') : e.message;
    } finally {
      running=false;
      dirty=true;
      show(visible);
      root.querySelector('[data-cv-analyze]')?.focus({preventScroll:true});
    }
  }
  // Snapshot the current scenario and all statements without visiting
  // other tabs. Manual evidence, confirmations and private task notes stay here.
  function snapshot(all) {
    const cards = keys => keys.map(key=>{
      const c=entry(key);
      return {key,layout:leanLayout[key] || key,heading:cells[key][0],path:cells[key][3],status:c.label,state:c.status,
        text:c.text || tr('待梳理','Open'),next:c.result?.next || cells[key][2]};
    });
    const r=report(), m=experiment();
    return {
      model:all || tool==='model' ? cards(model) : [],
      lean:all || tool==='lean' ? cards(lean) : [],
      swot:all || tool==='swot' ? cards(swot) : [],
      market:project.market, dimensions,
      targets:all || tool==='targets' ? drawTargets.snapshot(project) : null,
      profile:project.profile, briefing:r?.briefing, reviewed:r?.reviewed, summary:r?.summary, focus:r?.focus,
      test:m?.test, stop:m?.stop,
    };
  }
  function grid() {
    const keys = {model,lean,swot}[tool];
    const entries=keys.map(entry);
    const done = entries.filter(c=>c.verified).length;
    const allDraft = !report() && keys.every((k,i)=>project.canvasDraft?.entries[k] && !entries[i].manual);
    const origin = allDraft ? `<b>${preview ? tr('模拟初稿','Sample') : tr('AI 初稿','AI draft')}${project.canvasDraft.updated?' · '+html(project.canvasDraft.updated):''}</b> ` : '';
    const internal = tr('内部','Internal'), external = tr('外部','External');
    const parts=entries.filter(c=>c.status==='partial').length;
    const tally=report() || done ? `${report()?.stale?tr('上次','Last')+' ':''}${tr('已验证','Verified')} <b>${done} / ${keys.length}</b>${parts?' · '+tr('部分支持 ','Partial ')+parts:''}` : tr('尚未复核','Not reviewed');
    const hint=tool==='lean' ? tr('根据项目资料和已有判断整理。修改仅保存在精益画布。','Based on project data. Edits stay on the lean canvas.')
      : report() ? tr('点开任一格查看证据和下一步。','Open any cell for evidence and next steps.')
      : tool==='model' ? tr('点击任一格，补充判断、记录证据或转为待办。','Select a cell to edit, add evidence or draft a task.')
      : tr('从内部能力和外部环境中，找出最值得验证的假设。','Check internal capabilities against external conditions.');
    return `<div class="cv-intro"><span>${origin}${hint}</span>
      <span class="cv-count">${tally}</span>${canvasActions()}</div>
      <div class="cv-grid cv-${tool}">${keys.map((k,i)=>{
        const c=entries[i], letter='SWOT'[i];
        return `<button class="cv-cell cv-${leanLayout[k] || k}" type="button" data-cv-key="${k}" data-cv-status="${c.status||''}" ${running?'disabled':''}>
          <span class="cv-head">${tool==='swot' ? `<b>${letter}</b>` : symbol(k)} ${cells[k][0]} ${edit}</span>
          <span class="cv-copy">${html(c.text || cells[k][2])}</span>
          ${tool==='swot' ? `<span class="cv-check">${html(c.result?.next || cells[k][2])}</span>` : ''}
          ${allDraft && tool==='model' ? '' : `<span class="cv-status">${tool==='swot' ? (i<2 ? internal : external)+' · ' : ''}${allDraft ? dimensions[cells[k][1]] : c.label}</span>`}</button>`;
      }).join('')}</div>`;
  }
  function decision() {
    const m = experiment();
    if (!m?.test) return '';
    return `<div class="cv-decision">
      <div><strong>${tr('下一步验证','Next experiment')}</strong><p>${html(m.test)}</p></div>
      <div><strong>${tr('何时调整','When to reconsider')}</strong><p>${html(m.stop)}</p></div>
      <button type="button" data-cv-test>${preview ? tr('预览待办','Preview task') : tr('转为待办','Draft task')} ↗</button></div>`;
  }
  function market() {
    const study=project.market, m=study?.report;
    if (!m?.factors) return `<div class="cv-empty"><h2>${tr('暂无可用的市场调研','No current market study')}</h2>
      <p>${tr('完成商业全景中的市场调研后，这里会自动展示竞品、评分和来源。','A current study from the portfolio will populate the competitive analysis and sources here.')}</p></div>`;
    return `<section class="cv-market">
      <div><span class="cv-sub">${html(m.audience)}</span><h2>${html(m.thesis)}</h2>
      <p class="cv-sub">${html(study.reviewed)} · ${study.status==='queued' ? tr('等待更新','Update requested') : tr('调研判断，分数越高越有利','Research estimates, higher is better')}</p>
      <div class="cv-scores">${Object.entries(dimensions).map(([k,name])=>{
        const score=m.factors[k].rating;
        return `<button type="button" data-cv-factor="${k}" aria-pressed="${k===factor}">
          <span>${name}</span><span class="cv-bar"><i style="width:${score*10}%"></i></span><b>${score} / 10</b></button>`;
      }).join('')}</div></div>
      <div aria-live="polite"><h3>${dimensions[factor]}</h3>${references(m,factor)}</div>
      </section>`;
  }
  function show(active) {
    if (active && !visible && !preview) {
      const selected=new URL(location.href).searchParams.get('tool');
      const next=Object.hasOwn(tools,selected) ? selected : 'model';
      if (tool!==next) dirty=true;
      tool=next;
    }
    if (!active) presentation.close();
    root.hidden = !active;
    visible = active;
    if (!active || !project || !dirty) return;
    dirty=false;
    for (const b of root.querySelectorAll('[data-cv-tool]')) b.setAttribute('aria-pressed', b.dataset.cvTool===tool);
    bar.querySelector('.cv-plan')?.remove();
    if (tool==='model') bar.insertAdjacentHTML('beforeend',planLine());
    renderReview();
    targets.hidden = tool!=='targets';
    if (tool==='market' || tool==='targets') {
      const hint=tool==='market'
        ? tr('点选维度查看依据。导出包含全部维度。','Select a rating for sources. Exports include all dimensions.')
        : tr('导出采用当前试算，不会改写项目计划。','Exports use the current scenario. The plan stays unchanged.');
      body.innerHTML=`<div class="cv-intro"><span>${hint}</span>${canvasActions()}</div>`;
      if (tool==='targets') drawTargets(project);
      else body.insertAdjacentHTML('beforeend',market()+decision());
    } else body.innerHTML=grid()+decision();
    presentation.update();
  }
  root.addEventListener('click',e=>{
    const b=e.target.closest('button');
    if (!b || !project) return;
    const d=b.dataset;
    if ('cvAnalyze' in d) return run('analyze');
    if ('cvDismiss' in d) return run('dismiss');
    if (d.cvTool || 'cvPlan' in d) {
      if (tool===d.cvTool) return;
      presentation.close();
      tool=d.cvTool || 'targets';
      const url=new URL(location.href);
      if (tool==='model') url.searchParams.delete('tool');
      else url.searchParams.set('tool',tool);
      if (!preview || url.protocol!=='file:') history.replaceState(history.state,'',url);
    } else if (d.cvFactor) factor=d.cvFactor;
    else if (d.cvKey && !running) return open(d.cvKey);
    else if ('cvTest' in d) {
      const m=experiment();
      return task(m.test,[m.summary || m.thesis,m.test,m.stop].join('\n'));
    } else return;
    dirty=true;
    show(visible);
    if ('cvPlan' in d) root.querySelector('[data-cv-tool=targets]').focus({preventScroll:true});
    if (d.cvFactor) body.querySelector(`[data-cv-factor="${factor}"]`).focus({preventScroll:true});
  });
  function open(k) {
    const [label,lens,prompt] = cells[k], c=entry(k), m=project.market;
    const q=c.result?.next || prompt;
    const insight=c.result;
    const proposed=project.canvasDraft?.entries?.[k];
    const source = c.source;
    const refs = m?.report ? references(m.report,lens) : '';
    const latest = () => presentation.scope().querySelector(`[data-cv-key="${k}"]`)?.focus({preventScroll:true});
    dialog.innerHTML = `<form>
      <div class="cv-heading cv-${leanLayout[k] || k}"><h2 id="cv-title">${symbol(k)} ${label}</h2>
        <button type="button" class="cv-x" aria-label="${tr('关闭','Close')}">×</button></div>
      <div class="cv-fields">
        ${insight?`<div class="cv-basis"><b>${report().stale?tr('上次依据','Previous review'):tr('复核依据','Evidence')} · ${findings[insight.status]}</b>
          ${c.manual && c.text!==insight.text && insight.text ? `<p>${html(insight.text)}</p>`:''}
          <p>${html(insight.evidence)}</p>
          ${insight.related ? `<p>${tr('相关记录','Related')} · ${html(insight.related)}</p>`:''}
          ${proposed && proposed!==insight.text?`<details><summary>${tr('查看原假设','Original hypothesis')}</summary><p>${html(proposed)}</p></details>`:''}</div>`:''}
        <p class="cv-question">${html(q)}</p>
        <label>${tr('当前判断','Working assumption')} · ${c.label}
          <textarea name="claim" rows="3" maxlength="1200" required>${html(c.text)}</textarea></label>
        <label>${insight ? tr('补充证据（选填）','Additional evidence (optional)') : tr('验证依据','Your evidence')}
          <textarea name="proof" rows="2" maxlength="500" placeholder="${tr('可选，例如一次成交、访谈或测试结果','Optional, e.g. a sale, interview or test result')}">${html(c.evidence)}</textarea></label>
        <label class="cv-tick"><input type="checkbox" name="verified" ${c.manual && c.verified?'checked':''}>${tr('用我的证据标为已验证','Mark as verified with my own evidence')}</label>
        ${refs || source ? `<details><summary>${tr('参考资料','Context')} · ${refs?dimensions[lens]+' · '+html(m.reviewed):tr('项目档案','Project brief')}</summary>
          ${source && source!==m?.report?.factors?.[lens]?.why ? `<p>${html(source)}</p>` : ''}${refs}</details>` : ''}
        <p role="alert"></p>
      </div><div class="cv-end">
        <button type="button" class="cv-auto" ${c.manual?'':'hidden'}>${tr('恢复自动','Use auto')}</button>
        <button type="button" class="cv-task">${preview?tr('预览待办','Preview task'):tr('转为待办','Draft task')} ↗</button>
        <button type="submit" class="cv-save">${preview?tr('模拟保存','Try save'):tr('保存','Save')}</button></div>
      </form>`;
    const form=dialog.querySelector('form'), alert=form.querySelector('[role=alert]');
    const {claim,proof,verified}=form.elements;
    const reset=form.querySelector('.cv-auto');
    const check=()=>{
      proof.required=verified.checked;
      proof.placeholder=verified.checked?tr('请填写可以核对的依据','Enter supporting evidence'):tr('可选，例如一次成交、访谈或测试结果','Optional, e.g. a sale, interview or test result');
    };
    verified.onchange=check;
    check();
    form.querySelector('.cv-x').onclick=()=>dialog.close();
    form.querySelector('.cv-task').onclick=()=>{
      const text=[label,claim.value.trim(),insight?.evidence,proof.value.trim(),q].filter(Boolean).join('\n');
      const modified = resetting || claim.value!==c.text || proof.value!==c.evidence || verified.checked!==Boolean(c.manual && c.verified);
      if (!modified) dialog.close();
      task(q,text);
    };
    let resetting=false;
    reset.onclick=()=>{
      if (resetting) return;
      claim.value=automatic(k).text;
      proof.value='';
      verified.checked=false;
      check();
      resetting=true;
      claim.required=false;
      alert.textContent=tr('保存后将移除这格的手动判断和证据，跟随项目资料更新。','Save to remove this manual entry and evidence and follow project data.');
    };
    form.oninput=()=>{
      if (!resetting) return;
      resetting=false;
      claim.required=true;
      alert.textContent='';
    };
    form.onsubmit=async e=>{
      e.preventDefault();
      e.stopPropagation();
      if (saving) return;
      const next={version:data.version,entries:{...data.entries}};
      if (resetting) delete next.entries[k];
      else {
        if (!claim.value.trim() || (verified.checked && !proof.value.trim())) {
          alert.textContent=tr('请填入判断，标为已验证时需补充依据。','Add a claim and include evidence for verified claims.');
          return;
        }
        next.entries[k]={text:claim.value.trim(),status:verified.checked?'verified':'hypothesis',evidence:proof.value.trim()};
      }
      const lock = busy=>{
        saving=busy;
        for (const el of form.elements) el.disabled=busy;
      };
      lock(true);
      try {
        if (!resetting && !c.manual && (c.result || leanLayout[k]) && next.entries[k].text===c.text && !proof.value.trim() && !verified.checked) {
          dialog.close();
          return;
        }
        data=preview ? {...next,version:next.version+1} : await save(next);
        stamp=null;
        dirty=true;
        dialog.close();
        show(visible);
        latest();
        if (!preview) refresh();
        say(preview ? tr('模拟修改仅在本页保留','Demo changes stay on this page') : tr('已更新商业画布','Canvas saved'));
      } catch(err) {
        if (err.data?.code==='canvas_conflict') {
          data=err.data.canvas;
          stamp=null;
          dirty=true;
          show(visible);
          const now=entry(k);
          reset.hidden=!now.manual;
          alert.textContent=[tr('另一处已更新。你的输入已保留，再次保存将采用你的版本。','Changed elsewhere. Your input is intact. Saving again applies your version.'),
            tr('最新内容','Latest')+' · '+now.label,now.text,now.evidence].filter(Boolean).join('\n');
        } else alert.textContent=err.message;
        alert.scrollIntoView({block:'nearest'});
      } finally {lock(false);}
    };
    dialog.showModal();
    form.querySelector('.cv-fields').scrollTop=0;
    form.querySelector('.cv-x').focus({preventScroll:true});
  }
  return {sync,show,busy:()=>running};
}
