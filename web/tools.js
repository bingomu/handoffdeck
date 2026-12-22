import {tr} from './i18n.js';
import {html} from './common.js';
import {createCanvas} from './canvas.js';
import {renderGrowth,growthSamples} from './growth.js';
import {renderStrategy,strategySample} from './strategy.js';
import {renderViability,viabilitySamples} from './viability.js';

const groups = [
  [tr('商业分析','Analysis'), ['model','lean','swot','market','targets']],
  [tr('营销增长','Marketing'), ['marketing','calendar','flywheel']],
  [tr('用户与验证','Discovery'), ['experiments','personas','positioning']],
  [tr('财务测算','Financials'), ['unit','cashflow']],
  [tr('发布与复盘','Release & review'), ['readiness','retrospective']],
];
const catalog = {
  marketing:[tr('营销与获客策略','Acquisition strategy'),renderGrowth,growthSamples],
  calendar:[tr('社媒内容日历','Social calendar'),renderGrowth,growthSamples],
  flywheel:[tr('增长飞轮','Growth loop'),renderGrowth,growthSamples],
  experiments:[tr('商业实验看板','Experiment board'),renderStrategy,strategySample],
  personas:[tr('用户画像与 JTBD','Personas & JTBD'),renderStrategy,strategySample],
  positioning:[tr('产品定位地图','Positioning map'),renderStrategy,strategySample],
  unit:[tr('单位经济模型','Unit economics'),renderViability,viabilitySamples],
  cashflow:[tr('现金流预测','Cash forecast'),renderViability,viabilitySamples],
  readiness:[tr('发布准备度','Launch readiness'),renderViability,viabilitySamples],
  retrospective:[tr('项目复盘','Retrospective'),renderStrategy,strategySample],
};
function groupOf(key) {
  return Math.max(0,groups.findIndex(([,items])=>items.includes(key)));
}

export function createTools(root,options) {
  const {preview,request,say}=options;
  const samples=new Map();
  let project,active=false,tool,serial=0,saving=false;
  const selected=()=>new URL(location.href).searchParams.get('tool')||'model';
  root.innerHTML=`<div class="tool-sections" role="group" aria-label="${tr('工具分类','Categories')}">${
    groups.map(([name,keys],i)=>`<button type="button" data-tool-group="${i}">${name}<span>${keys.length}</span></button>`).join('')
  }</div><div class="tool-analysis"></div><div class="tool-planning" hidden>
    <div class="tool-list" role="group"></div><div class="tool-detail"></div></div>`;
  const categories=root.querySelector('.tool-sections');
  const analysis=createCanvas(root.querySelector('.tool-analysis'),options);
  const planning=root.querySelector('.tool-planning');
  const list=root.querySelector('.tool-list');
  const detail=root.querySelector('.tool-detail');

  function draw(key,state,n,proposal=null,feedback='') {
    if(n!==serial || !active)return;
    const panel=document.createElement('div');
    const finance=key==='unit'||key==='cashflow';
    const saved=state.records;
    const eligible=row=>!saved.some(r=>key==='readiness' && row.slot && row.slot===r.slot ||
      Object.keys(row).every(k=>r[k]===row[k]));
    const candidates=proposal?.records.filter(eligible)||[];
    const draft=candidates.length>0;
    const noFigures=draft&&finance&&!Object.entries(candidates[0]).some(([k,v])=>
      !['currency','start'].includes(k)&&v!=='');
    const source={rules:tr('本地规则','Local rules'),codex:'Codex',qwen:tr('本地规则 + Qwen 建议','Local rules + Qwen')};
    let records=saved;
    let basis=proposal?.basis;
    if(draft && finance) {
      const merged={...candidates[0]}, current=saved[0]||{};
      const mismatch=['currency','start'].some(k=>current[k]&&merged[k]&&current[k]!==merged[k]);
      if(mismatch) {
        basis=tr('已有试算的币种或起始月不同，保留原值，不合并。','Different currency or start month. Existing projection retained.');
      }else{
        for(const [k,v] of Object.entries(current))if(v!=='')merged[k]=v;
        records=[merged];
      }
    }else if(draft){
      records=candidates.map((r,i)=>({...r,id:'suggest-'+i}));
    }
    if(noFigures)basis+=' '+tr('暂不能估算，接入对应经营数据后再点整理。','Insufficient amounts. Refresh after connecting operating data.');
    const bar=document.createElement('section');
    bar.className='tool-assist';
    const label=preview?tr('示例草案 · 仅在本页调整','Sample plan · session only'):
      proposal?source[proposal.source]+' · '+html(proposal.date)+' · '+tr('待核对','Review draft'):
      tr('按当前项目生成草案','Use current project details');
    const hint=preview?tr('正式项目可按项目资料重新整理。','Rebuild from project details in a connected project.'):
      proposal?(draft?html(basis):tr('相同记录已保存，没有需要新增的内容。','These entries are already saved.')):
      tr('仅在点击时读取本项目。保留已保存内容，不会派工或发布。','On demand. Saved entries stay intact. No tasks or posts are sent.');
    bar.innerHTML=`<div class="tool-assist-line"><div class="tool-assist-text"><strong>${label}</strong>
      <p>${hint}</p></div>
      <div class="tool-assist-actions">
      ${state.draft && proposal!==state.draft? `<button type="button" data-original>${tr('看 Codex 草案','Codex draft')}</button>`:''}
      ${proposal?`<button type="button" data-back>${tr('返回记录','Back to entries')}</button>`:''}
      ${!preview?`<button type="button" data-suggest ${!draft?'class="tool-apply"':''}>${draft?tr('重新整理','Refresh draft'):tr('AI 整理','AI draft')}</button>`:''}
      ${draft&&!noFigures?`<button type="button" class="tool-apply" data-accept>${finance?tr('保存试算','Save projection'):tr('采纳草案','Use draft')+' · '+candidates.length}</button>`:''}
      </div></div>
      ${!preview&&!finance?`<details ${feedback?'open':''}><summary>${tr('提建议（可选）','Give guidance (optional)')}</summary>
        <textarea rows="2" maxlength="400" aria-label="${tr('整理建议','Guidance')}" placeholder="${tr('例如，优先让老用户体验新版。写好后点上方整理。','E.g. focus on existing users. Then generate above.')}">${html(feedback)}</textarea></details>`:''}
      <div role="status" aria-live="polite"></div>`;
    detail.replaceChildren(bar,panel);
    const status=bar.querySelector('[role=status]');
    let edited=false;
    panel.addEventListener('input',()=>{if(finance)edited=true});
    const canReplace=()=>!(edited||key==='readiness'&&panel.querySelector('form'))||confirm(tr('离开将丢失未保存的修改，继续吗？','Discard unsaved changes?'));
    const retry=async fn=>{
      if(saving || n!==serial)return;
      try{await fn()}catch(e){status.textContent=e.message;}
    };
    const back=bar.querySelector('[data-back]');
    if(back)back.onclick=()=>{if(canReplace())draw(key,state,n)};
    const original=bar.querySelector('[data-original]');
    if(original)original.onclick=()=>{if(canReplace())draw(key,state,n,state.draft)};
    const ask=bar.querySelector('[data-suggest]');
    if(ask)ask.onclick=()=>retry(async()=>{
      if(!canReplace())return;
      const input=bar.querySelector('textarea')?.value.trim()||'';
      status.textContent=tr('正在核对项目资料…','Reading project details…');
      bar.setAttribute('aria-busy','true');
      panel.inert=true;
      bar.querySelectorAll('button,textarea').forEach(b=>b.disabled=true);
      try{
        const result=await request({tool:key,action:'suggest',feedback:input,lang:tr('zh','en')});
        if(detail.contains(bar))draw(key,state,n,result,input);
      } finally {
        panel.inert=false;
        bar.removeAttribute('aria-busy');
        bar.querySelectorAll('button,textarea').forEach(b=>b.disabled=false);
      }
    });
    const accept=bar.querySelector('[data-accept]');
    if(accept)accept.onclick=()=>retry(async()=>{
      if(finance){panel.querySelector('form').requestSubmit();return;}
      if(panel.querySelector('form')&&!panel.querySelector('dialog')) {
        status.textContent=tr('请先保存或取消正在编辑的核对项。','Finish editing the check first.');
        return;
      }
      await write({add:candidates});
    });
    async function write(change,remaining=null) {
      if(n!==serial || saving)throw Error(tr('请重新打开工具。','Reopen this tool.'));
      saving=true;
      try {
        let updated;
        if(preview){
          const records=state.records.filter(r=>r.id!==change.remove);
          if(change.item){
            const item=change.item;
            if(item.id)records[records.findIndex(r=>r.id===item.id)]=item;
            else records.unshift({...item,id:crypto.randomUUID()});
          }
          updated={records,version:state.version+1};
          samples.set(key,updated);
        } else {
          updated=await request({tool:key,version:state.version,...change});
          if(state.draft)updated.draft=state.draft;
        }
        draw(key,updated,n,remaining);
        say(preview?tr('模拟修改仅在本页保留','Demo change saved on this page only'):
          change.remove?tr('记录已删除','Record deleted'):tr('已保存到本项目','Saved in this project'));
      } finally {saving=false;}
    }
    function excluding(id) {
      const rest=candidates.filter((r,i)=>records[i].id!==id);
      return rest.length?{...proposal,records:rest}:null;
    }
    catalog[key][1](panel,{tool:key,project,preview:!!preview,records,say,
      save:item=>{
        if(!draft||finance)return write({item});
        const {id,...entry}=item;
        return write({item:entry},excluding(id));
      },
      remove:id=>{
        if(!draft||finance)return write({remove:id});
        draw(key,state,n,excluding(id));
      }});
    if(draft && key==='calendar'){
      const month=panel.querySelector('.gr-month');
      if(month && !records.some(r=>r.date.startsWith(month.value))){
        month.value=records[0].date.slice(0,7);
        month.dispatchEvent(new Event('change'));
      }else if(panel.querySelector('.gr-empty')){
        panel.querySelector('[data-month]')?.click();
      }
    }
    if(noFigures&&!saved.length){
      const more=document.createElement('details');
      more.className='tool-scenario';
      more.innerHTML=`<summary>${tr('查看试算条件或自行调整','View assumptions or adjust manually')}</summary>`;
      panel.before(more);
      more.append(panel);
    }
    if(proposal)bar.querySelector('[data-accept],[data-back]')?.focus({preventScroll:true});
  }
  async function display(key,updateURL=false) {
    tool=key;
    const group=groupOf(key),n=++serial;
    if(updateURL && location.protocol!=='file:') {
      const url=new URL(location.href);
      if(key==='model')url.searchParams.delete('tool');
      else url.searchParams.set('tool',key);
      history.replaceState(history.state,'',url);
    }
    for(const b of categories.children)b.setAttribute('aria-pressed',Number(b.dataset.toolGroup)===group);
    planning.hidden=!group;
    analysis.show(!group);
    if(!group)return;
    const [title,items]=groups[group];
    list.setAttribute('aria-label',title);
    list.innerHTML=items.map(k=>`<button type="button" data-business-tool="${k}" aria-pressed="${k===key}">${catalog[k][0]}</button>`).join('');
    detail.textContent=tr('正在读取…','Loading…');
    try {
      if(preview && !samples.has(key))samples.set(key,{records:catalog[key][2](key),version:0});
      const state=preview?samples.get(key):await request({tool:key});
      draw(key,state,n,!state.records.length?state.draft:null);
    } catch(e){
      if(n!==serial)return;
      detail.innerHTML=`<p role="alert">${html(e.message)}</p><button>${tr('重试','Retry')}</button>`;
      detail.querySelector('button').onclick=()=>display(key);
    }
  }
  categories.onclick=e=>{
    const b=e.target.closest('button');
    if(!b || b.getAttribute('aria-pressed')==='true' || saving || analysis.busy())return;
    const lastPreview=preview && b.dataset.toolGroup==='0' && root.querySelector('[data-cv-tool][aria-pressed=true]');
    display(lastPreview?.dataset?.cvTool || groups[b.dataset.toolGroup][1][0],true);
  };
  list.onclick=e=>{
    const key=e.target.closest('button')?.dataset.businessTool;
    if(!key || key===tool || saving)return;
    display(key,true);
    list.querySelector('[aria-pressed=true]').focus({preventScroll:true});
  };
  return {
    sync(next){project=next;return analysis.sync(next);},
    show(on){
      root.hidden=!on;
      if(!on){if(active){analysis.show(false);active=false;serial++;}return;}
      if(!project)return;
      if(!active){
        active=true;
        display(preview && tool?tool:selected());
      }else if(!groupOf(tool))analysis.show(true);
    },
    busy:()=>saving||analysis.busy(),
  };
}
