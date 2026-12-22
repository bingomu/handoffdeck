import {html, icon, options} from './common.js';
import {tr} from './i18n.js';

const kinds = {
  package: tr('安装与打包', 'Packages'), document: tr('文档', 'Documents'),
  design: tr('设计', 'Design'), media: tr('影音', 'Media'), web: tr('网页', 'Web pages'),
};
const stages = {
  local: tr('本地版本', 'Local'), candidate: tr('发布候选', 'Candidate'),
  released: tr('已发布', 'Released'),
};
const paths = {
  package: 'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  document: 'M5 3h9l5 5v13H5z M14 3v5h5 M9 12h6 M9 16h6',
  design: 'M3 5h18v14H3z M3 17l5-5 4 4 4-6 5 7 M9 9h.1',
  media: 'M3 5h18v14H3z M10 9l5 3-5 3z',
  web: 'M3 4h18v16H3z M3 9h18 M7 6.5h.1 M10 6.5h.1 M13 6.5h.1',
};
const symbol = kind => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[kind]}"/></svg>`;
const select = (label, key, choices, value) => `<span class="select-shell">
  <select name="${key}" aria-label="${label}">${options(choices, value)}</select>${icon('down')}</span>`;
const search = (label, value, placeholder=label) => `<label class="lib-search">${icon('search-icon')}
  <input type="search" aria-label="${label}" placeholder="${placeholder}" value="${html(value)}"></label>`;

function bytes(value) {
  if (!Number.isFinite(value)) return '';
  const i = Math.min(4, Math.floor(Math.log(Math.max(1,value))/Math.log(1024)));
  return `${+(value/1024**i).toFixed(1)} ${['B','KB','MB','GB','TB'][i]}`;
}
function dateToday() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset()*60000).toISOString().slice(0,10);
}
function paginate(state, rows, limit, format) {
  const pages = Math.ceil(rows.length / limit);
  state.page = Math.max(0, Math.min(pages-1, state.page));
  const start = state.page * limit;
  const items = rows.slice(start,start+limit).map(format).join('');
  if (pages <= 1) return items;
  return items + `<div class="lib-pager">
    <button type="button" data-page="-1" ${start?'':'disabled'}>${tr('上一页','Previous')}</button>
    <span>${state.page+1} / ${pages}</span>
    <button type="button" data-page="1" ${state.page+1===pages?'disabled':''}>${tr('下一页','Next')}</button>
    </div>`;
}
function filters() {
  return {term:'',kind:'',page:0};
}


const categories = {
  added:tr('新增','Added'), improved:tr('优化','Improved'),
  fixed:tr('修复','Fixed'), other:tr('其他','Other'),
};
const reasons = {
  name:tr('文件名包含版本号','Version in filename'),
  folder:tr('位于版本目录','Version folder'),
  git:tr('来自版本提交','Version commit'),
  chat:tr('Codex 交付记录','Codex delivery'),
  bundle:tr('包内版本匹配','Package version'),
  confirmed:tr('已核对','Confirmed'),
  manual:tr('手动关联','Manually linked'),
  document:tr('版本文档','Version documentation'),
  ambiguous:tr('可能属于多个版本','Multiple possible versions'),
  changed:tr('文件有变动，请核对当前版本','File changed. Check this version.'),
};
const sourceLabel = source => {
  if(source==='本机交付物')return tr(source,'Local files');
  if(source==='手动记录')return tr(source,'Manual record');
  return source;
};
const versionName = v => v.name==='未编号交付'?tr('未编号交付','Unversioned delivery'):v.name;
const needsReview = tr('待核对','To review');
const linkedTitle = tr('关联交付物','Linked files');
const noMatch = tr('暂无匹配的版本。','No matching versions.');

function notesByKind(v) {
  if(!v.changes.length)return `<p class="lib-blank">${tr('现有记录没有可核实的改动说明。','No changes could be verified from the available records.')}</p>`;
  return Object.entries(categories).map(([key,label])=>{
    const changes=v.changes.filter(c=>c.kind===key);
    if(!changes.length)return '';
    const items=rows=>`<ul>${rows.map(c=>`<li>${html(c.text)}${c.source?`<small>${html(sourceLabel(c.source))}</small>`:''}</li>`).join('')}</ul>`;
    return `<section class="lib-changes"><h3 data-change="${key}">${label}</h3>
      <div>${items(changes.slice(0,3))}
      ${changes.length>3?`<details><summary>${tr(`再看 ${changes.length-3} 条`,`Show ${changes.length-3} more`)}</summary>
        ${items(changes.slice(3))}</details>`:''}</div></section>`;
  }).join('');
}

function autoControls(a, mode) {
  if(!a)return '';
  const engine=a.engine==='qwen'?tr('本机 Qwen 辅助分类','Local Qwen assisted with classification'):
    a.engine==='rules'?tr('本机规则分类','Classified by local rules'):'';
  const stamp=html(a.checked?.slice(0,16).replace('T',' '));
  const review=a.pending?`<button data-auto-pending aria-pressed="${mode==='review'}">${needsReview} · ${a.pending}</button>`:'';
  const status=a.busy?tr('本机整理中…','Syncing locally…'):a.enabled?tr('本机每日整理','Daily local sync'):
    a.checked?tr('每日整理已暂停','Daily sync paused'):tr('整理方式','How sync works');
  const sync=a.enabled?tr('立即整理','Sync now'):tr('整理并开启每日更新','Sync now & daily');
  const warning=a.error?tr('整理未完成，请稍后重试。','Sync failed. Try again later.'):
    a.partial?tr('部分来源暂时无法读取。','Some sources are unavailable.'):'';
  return `<div class="lib-auto-tools">
    ${a.versions.length?`<div class="lib-modes" role="group" aria-label="${tr('查看方式','View')}">
      <button data-library-mode="notes" aria-pressed="${mode!=='records'}">${tr('版本说明','Changes')} · ${a.versions.length}</button>
      <button data-library-mode="records" aria-pressed="${mode==='records'}">${tr('全部文件与记录','Files & records')}</button>
    </div>`:''}
    ${review}
    <div class="lib-updates">
      <details><summary ${engine?`title="${engine}"`:''}>${status}</summary>
        <p>${tr('在本机比对项目的 Codex 对话、Git 提交、版本文档和输出文件。发布状态按手动记录显示。','Matches Codex chats, Git commits, version notes and files locally. Release status comes from manual records.')}</p>
        ${engine?`<p>${engine}</p>`:''}
        ${stamp?`<p>${tr('上次整理','Last sync')} · ${stamp}</p>`:''}
        ${a.enabled?`<button data-auto-pause ${a.busy?'disabled':''}>${tr('暂停每日整理','Pause daily sync')}</button>`:''}
      </details>
      <button class="primary" data-auto-sync ${a.busy?'disabled':''}>${icon('spark-note')} ${a.busy?tr('整理中…','Syncing…'):sync}</button>
    </div></div>
    ${warning?`<p class="lib-warning" role="status">${warning}</p>`:''}
    ${!a.versions.length && !a.busy && !a.error?`<p class="lib-intro">${a.checked?
      tr('暂无能核实的版本说明，已保留原始记录。','No version notes could be verified. Original records remain available.'):
      tr('可在本机根据 Codex 对话、Git 记录和输出文件整理版本说明，自动关联交付物。','Use local Codex chats, Git history and output files to compile version notes and link deliveries.')}</p>`:''}`;
}

export function createLibrary(root, request, say) {
  root.classList.add('lib');
  let shown=false, pending=false, saving=false, serial=0, uid, data;
  let timeline, files, selected, byId, dialog;
  let mode, notes, linked, activeId, pollTimer;

  function render() {
    const a=data.auto;
    byId = new Map(data.files.map(f=>[f.id,f]));
    if(mode==='review' && !a?.pending){
      mode='notes';
      notes=filters();
    }
    root.innerHTML=autoControls(a,mode);
    if(a?.versions.length && mode!=='records')showNotes();
    else renderRecords();
    root.querySelectorAll('[data-library-mode],[data-auto-pending]').forEach(button=>{
      button.onclick=()=>{
        if(button.hasAttribute('data-auto-pending')){
          mode=mode==='review'?'notes':'review';
          activeId=null;
          notes=filters();
        }else mode=button.dataset.libraryMode;
        render();
        root.querySelector('[data-library-mode][aria-pressed=true]')?.focus({preventScroll:true});
      };
    });
    const sync=root.querySelector('[data-auto-sync]');
    if(sync)sync.onclick=()=>load({action:'sync'});
    const pause=root.querySelector('[data-auto-pause]');
    if(pause)pause.onclick=()=>load({action:'pause'});
  }

  function showNotes() {
    const versions=data.auto.versions.filter(v=>mode!=='review'||v.suggestions.length);
    if(versions.length===1){
      const v=versions[0];
      if(activeId!==v.id)linked=filters();
      activeId=v.id;
      root.insertAdjacentHTML('beforeend','<div class="lib-grid lib-notes lib-single"><section class="lib-version"></section></div>');
      drawNotes(root.querySelector('.lib-version'),v);
      return;
    }
    const available={};
    if(versions.some(v=>v.files.length))available.linked=tr('有文件','Has files');
    for(const [kind,label] of Object.entries(categories)){
      if(versions.some(v=>v.changes.some(c=>c.kind===kind)))available[kind]=label;
    }
    if(!Object.hasOwn(available,notes.kind))notes.kind='';
    root.insertAdjacentHTML('beforeend',`<div class="lib-grid lib-notes">
      <section class="lib-index-panel">
        <div class="lib-top"><h2>${mode==='review'?needsReview:tr('版本历史','History')}</h2>
          ${Object.keys(available).length?select(tr('筛选改动','Filter changes'),'kind',
            {'':tr('全部','All'),...available},notes.kind):''}
        </div>
        ${search(tr('搜索版本、改动或文件','Find version, change or file'),notes.term,tr('搜索版本记录','Search'))}
        <div class="lib-version-list"></div>
        <div class="lib-mobile-versions"></div>
      </section>
      <section class="lib-version"></section>
    </div>`);
    const box=root.querySelector('.lib-index-panel');
    const input=box.querySelector('input');
    input.oninput=()=>{notes.term=input.value;choose()};
    const selectBox=box.querySelector('select');
    if(selectBox)selectBox.onchange=()=>{notes.kind=selectBox.value;choose()};
    const list=box.querySelector('.lib-version-list');
    const mobile=box.querySelector('.lib-mobile-versions');
    const panel=root.querySelector('.lib-version');
    const limit=7;
    function choose(id,focus=false) {
      const term=notes.term.trim().toLowerCase();
      const rows=versions.filter(v=>{
        if(notes.kind && (notes.kind==='linked'?!v.files.length:!v.changes.some(c=>c.kind===notes.kind)))return false;
        return !term||[v.name,versionName(v),v.brief,v.date,v.commit,...v.sources,...v.changes.map(c=>c.text),
          ...v.files.map(f=>f.path),...v.suggestions.map(f=>f.path)].join(' ').toLowerCase().includes(term);
      });
      const index=Math.max(0,rows.findIndex(v=>v.id===id));
      const v=rows[index];
      notes.page=Math.floor(index/limit);
      if(activeId!==v?.id)linked=filters();
      activeId=v?.id;
      panel.hidden=!v;
      if(!v){
        list.innerHTML=mobile.innerHTML='';
        panel.replaceChildren();
        box.querySelector('.lib-no-match')?.remove();
        box.insertAdjacentHTML('beforeend',`<p class="lib-no-match" role="status">${noMatch}</p>`);
        return;
      }
      box.querySelector('.lib-no-match')?.remove();
      list.innerHTML=paginate(notes,rows,limit,(item,i)=>`<button data-auto-entry="${i+notes.page*limit}"
        aria-pressed="${v.id===item.id}">
        <strong>${html(versionName(item))}</strong>
        ${item.suggestions.length?`<b>${needsReview} · ${item.suggestions.length}</b>`:''}
        <small>${html([item.date,tr(`${item.changes.length} 项改动`,`${item.changes.length} changes`),
             tr(`${item.files.length} 个文件`,`${item.files.length} files`)].filter(Boolean).join(' · '))}</small>
      </button>`);
      list.onclick=e=>{
        const button=e.target.closest('button');
        if(!button)return;
        const page=button.dataset.page;
        const target=page?(notes.page+Number(page))*limit:Number(button.dataset.autoEntry);
        choose(rows[target].id,true);
        if(page)topOf(box);
      };
      // On compact screens the version picker replaces the list, keeping the notes within reach.
      const choices=Object.fromEntries(rows.map((r,i)=>[i,versionName(r)+(r.date?' · '+r.date:'')]));
      mobile.innerHTML=`<button data-step="-1" ${index?'':'disabled'} aria-label="${tr('上一个版本','Previous version')}">‹</button>
        ${select(tr('选择版本','Select version'),'version',choices,String(index))}
        <button data-step="1" ${index===rows.length-1?'disabled':''} aria-label="${tr('下一个版本','Next version')}">›</button>`;
      mobile.querySelector('select').onchange=e=>choose(rows[e.target.value].id,true);
      mobile.onclick=e=>{
        const step=e.target.closest('button')?.dataset.step;
        if(step)choose(rows[index+Number(step)].id,true);
      };
      drawNotes(panel,v);
      if(focus)(list.offsetWidth?list.querySelector('[aria-pressed=true]'):mobile.querySelector('select')).focus({preventScroll:true});
    }
    choose(activeId);
  }

  function drawNotes(panel,v) {
    const refs=[...v.sources];
    if(v.commit && !refs.some(s=>s.includes(v.commit.slice(0,7))))refs.unshift('Git · '+v.commit.slice(0,9));
    const suggestions=v.suggestions.length;
    const reviewHint=file=>{
      if(!byId.has(file.id))return tr('文件已变动，请重新整理。','File changed. Sync again.');
      if(file.reason==='ambiguous'){
        const other=data.auto.versions.filter(m=>m.id!==v.id && m.suggestions.some(s=>s.id===file.id));
        if(other.length)return tr('也可能属于 ','Also matches ')+other.map(versionName).join(' / ');
      }
      return reasons[file.reason]||file.reason;
    };
    panel.innerHTML=`<div class="lib-version-top">
        <h2>${html(versionName(v))}</h2>
        ${v.date?`<time>${html(v.date)}</time>`:''}
        ${v.archived?`<small>${tr('历史快照 · 当前来源未找到此版本','Archived · no longer in current sources')}</small>`:''}
        ${v.files.length?`<button data-auto-files>${linkedTitle} · ${v.files.length} ↓</button>`:''}
      </div>
      ${v.brief?`<p class="lib-brief"><b>${tr('Codex 整理','Codex summary')}</b> ${html(v.brief)}</p>`:''}
      ${refs.length?`<details class="lib-sources"><summary>${tr('整理依据','Sources')} · ${refs.length}</summary>
        <div>${refs.map(s=>`<span>${html(sourceLabel(s))}</span>`).join('')}</div></details>`:''}
      ${suggestions?`<section class="lib-review">
        <h3>${tr('这些文件属于此版本吗？','Do these files belong to this version?')}</h3>
        ${v.suggestions.map((s,i)=>`<div class="lib-choice">
          <div><strong>${html(s.path)}</strong><small>${html(reviewHint(s))}</small></div>
          <div>${data.reveal && byId.has(s.id)?`<button data-reveal="${html(s.id)}">${tr('定位','Locate')}</button>`:''}
            <button data-auto-review="reject" data-index="${i}" ${data.auto.busy?'disabled':''}>${tr('排除','Exclude')}</button>
            <button data-auto-review="accept" data-index="${i}" ${data.auto.busy||!byId.has(s.id)?'disabled':''}>${tr('确认关联','Link')}</button></div>
        </div>`).join('')}
      </section>`:''}
      <div class="lib-log">${notesByKind(v)}</div>
      <section class="lib-linked"><h2>${linkedTitle}</h2><div></div></section>`;
    panel.querySelectorAll('[data-auto-review]').forEach(b=>b.onclick=()=>{
      const item=v.suggestions[b.dataset.index];
      load({action:'review',revision:data.auto.revision,id:v.id,file:item.id,accept:b.dataset.autoReview==='accept'});
    });
    const target=panel.querySelector('.lib-linked');
    const find=panel.querySelector('[data-auto-files]');
    if(find)find.onclick=()=>topOf(target);
    if(v.files.length)fileBrowser(target.querySelector('div'),v.files.map(file=>({
      ...(byId.get(file.id)||{missing:true,path:file.path,name:file.path.split('/').pop()}),
      reason:reasons[file.reason]||file.reason,
    })),linked);
    else target.querySelector('div').textContent=tr('暂无可核实的交付物。','No verified files yet.');
  }

  function renderRecords() {
    const current = data.manifests[0];
    const docs = data.changelog || [];
    const primary = docs[0];
    const together = primary && current && data.manifests.length===1 &&
      !current.path.includes('/') && primary.name.replace(/^v/i,'')===current.name.replace(/^v/i,'');
    const separate = primary && current && !together;
    if(!primary && timeline.kind==='docs')timeline=filters();
    const release = data.milestones.find(m=>m.stage==='released');
    if (selected && !data.milestones.some(m=>keyOf(m)===selected)) selected=null;
    const git = [data.head && 'Git · '+data.head.slice(0,9),
      data.firstCommit && tr('首次提交 ','First commit ')+data.firstCommit].filter(Boolean).join('　');
    root.insertAdjacentHTML('beforeend',`<div class="lib-head ${separate?'lib-three':''}">
      ${primary?`<section><span>${together?tr('文档与清单','Docs and manifest'):tr('文档标注','Documented version')}</span>
        <h2>${html(primary.name)}</h2>
        <p>${html(primary.path)} · L${html(primary.line)}</p>
        ${together?`<p>${html(current.path)}</p>`:''}
        ${docs.length>1?`<button class="lib-index" data-docs>${tr('文档索引','Document index')} · ${docs.length} ↓</button>`:''}
      </section>`:''}
      ${!primary||separate?`<section><span>${current?.path.includes('/') && current.path!=='scripts/versions.py'?
          tr('组件清单','Component manifest'):tr('本地清单','Local manifest')}</span>
        <h2>${html(current?.name || tr('未声明','Undeclared'))}</h2>
        ${current?`<p>${html(current.path)}</p>`:''}
        ${data.manifests.length>1?`<details><summary>${tr('其他来源','More sources')} · ${data.manifests.length-1}</summary>
          ${data.manifests.slice(1).map(m=>`<p>${html(m.path)} · <b>${html(m.name)}</b></p>`).join('')}</details>`:''}
      </section>`:''}
      <section><span>${tr('最近发布记录','Last recorded release')}</span>
        <h2>${html(release?.name || tr('暂无记录','None recorded'))}</h2>
        <p>${html(release?.date || tr('Git 标签不代表已发布。','Git tags do not confirm release.'))}</p>
      </section>
      <div class="lib-actions"><button data-record>${icon('plus')} ${tr('手动记录','Record manually')}</button>
        <button data-jump>${tr('交付物','Files')} · ${data.files.length} ↓</button>
        <button data-refresh>${tr('刷新','Refresh')}</button>
      </div></div>
      ${data.partial?`<p class="lib-warning">${tr('仅显示本次可读取的部分记录，缺失的文件可稍后刷新。','Some records may be unavailable. Refresh to retry.')}</p>`:''}
      <div class="lib-grid">
        <section class="lib-history"><div class="lib-top"><h2>${tr('版本时间线','Version timeline')}</h2>
          ${select(tr('筛选版本','Filter versions'),'scope',{
            '':tr('时间线','Timeline'), ...(primary?{docs:tr('文档索引','Docs index')}:{}),
            manual:tr('手动记录','Recorded'), released:stages.released,
            git:`Git ${tr('标签','tags')} · ${data.tagCount}`
          }, timeline.kind)}</div>
          ${git?`<p class="lib-git">${html(git)}</p>`:''}
          ${Math.max(docs.length,data.tags.length+data.milestones.length)>8 || timeline.term?search(tr('搜索版本','Search versions'),timeline.term):''}
          <div class="lib-events"></div></section>
        <section class="lib-catalog"><div class="lib-top"><h2>${tr('交付物','Deliverables')}</h2>
          ${data.reveal?`<button data-reveal="root">${tr('定位项目目录','Show project folder')}</button>`:''}</div>
          <div class="lib-files"></div></section>
      </div>`);
    const history=root.querySelector('.lib-history');
    history.querySelector('select').onchange=e=>{
      timeline.kind=e.target.value;
      timeline.page=0;
      drawEvents();
    };
    const input=history.querySelector('input');
    if(input)input.oninput=()=>{
      timeline.term=input.value;
      timeline.page=0;
      drawEvents();
    };
    root.querySelector('[data-refresh]').onclick=()=>load();
    root.querySelector('[data-jump]').onclick=()=>topOf(root.querySelector('.lib-catalog'));
    root.querySelector('[data-record]').onclick=()=>record(primary?.name || current?.name || '');
    const index=root.querySelector('[data-docs]');
    if(index)index.onclick=()=>{
      timeline={...filters(),kind:'docs'};
      history.querySelector('select').value='docs';
      if(input)input.value='';
      drawEvents();
      topOf(history);
    };
    drawEvents();
    drawFiles();
  }

  const keyOf=m=>JSON.stringify([m.name,m.stage,m.date,m.summary,m.files.map(f=>f.id)]);
  function drawEvents() {
    const events=root.querySelector('.lib-events');
    // Documents have heading order only. Never assign them a date or release status.
    const docs=timeline.kind==='docs';
    const source=docs?data.changelog:
      [...data.milestones,...data.tags.map(t=>({...t,stage:'git'}))]
        .filter(m=>!timeline.kind || (timeline.kind==='manual'?m.stage!=='git':timeline.kind===m.stage))
        .sort((a,b)=>b.date.localeCompare(a.date));
    const term=timeline.term.trim().toLowerCase();
    const rows=source.filter(m=>[m.name,m.date,m.commit,m.summary,m.path].join(' ').toLowerCase().includes(term));
    root.querySelector('.lib-history h2').textContent=docs?tr('文档标注','Versions in docs'):tr('版本时间线','Version timeline');
    events.innerHTML=paginate(timeline,rows,8,(m,index)=>{
      const tag=m.stage==='git';
      const action=docs||tag?`<button data-from="${index}">${tr('记录此版本','Record version')}</button>`:
        m.files.length?`<button data-links="${index}" aria-pressed="${keyOf(m)===selected}">
        ${tr('关联交付物','Linked files')} · ${m.files.length}</button>`:'';
      return `<article class="lib-event ${docs||tag?'lib-tag':m.stage==='released'?'lib-released':''}">
        <div><strong>${html(m.name)}</strong><span>${docs?tr('文档','Docs'):tag?tr('Git 标签','Git tag'):html(stages[m.stage])}</span></div>
        <small>${html(docs?m.path+' · L'+m.line:[m.date,m.commit?.slice(0,9)].filter(Boolean).join(' · '))}</small>
        ${m.summary?`<p>${html(m.summary)}</p>`:''}${action}</article>`;
    })||`<p class="lib-blank">${tr('暂无匹配的版本。','No matching versions.')}</p>`;
    events.onclick=e=>{
      const b=e.target.closest('button');
      if(!b)return;
      if(b.dataset.page){
        timeline.page+=Number(b.dataset.page);
        drawEvents();
        return topOf(root.querySelector('.lib-history'));
      }
      const row=index=>rows[timeline.page*8+Number(index)];
      if(b.hasAttribute('data-from')){
        const version=row(b.dataset.from);
        return record(version.name,version.date);
      }
      const key=keyOf(row(b.dataset.links));
      selected=selected===key ? null : key;
      files=filters();
      drawEvents();
      drawFiles();
      topOf(root.querySelector('.lib-catalog'));
    };
  }

  function topOf(section) {
    const heading=section.querySelector('h2');
    heading.tabIndex=-1;
    heading.focus({preventScroll:true});
    if(section.getBoundingClientRect().top<76 || section.getBoundingClientRect().top>innerHeight/2)
      section.scrollIntoView({block:'start'});
  }

  function drawFiles() {
    const panel=root.querySelector('.lib-files');
    const event=selected && data.milestones.find(m=>keyOf(m)===selected);
    const list=event?event.files.map(f=>byId.get(f.id)||{path:f.path,name:f.path.split('/').pop(),missing:true}):data.files;
    panel.innerHTML=`${event?`<button class="lib-scope" data-clear>${html(event.name)} · ${tr('查看全部','Show all')} ×</button>`:''}
      <div></div>`;
    if(event)panel.querySelector('[data-clear]').onclick=()=>{
      selected=null;
      files=filters();
      drawEvents();
      drawFiles();
      topOf(root.querySelector('.lib-catalog'));
    };
    fileBrowser(panel.querySelector('div'), list, files);
  }


  function fileBrowser(panel, list, state, chosen) {
    const picking=!!chosen;
    const compact=panel.closest('.lib-linked') && list.length<=5 && !state.kind && !state.term;
    panel.innerHTML=`<div class="lib-tools" ${compact?'hidden':''}>
        ${search(tr('搜索文件或路径','Find a file or path'),state.term)}
        ${select(tr('文件类型','File type'),'kind',{'':tr('全部类型','All types'),...kinds},state.kind)}
      </div>
      <div class="lib-count" ${compact?'hidden':''}><span role="status"></span>
        ${picking?`<label><input type="checkbox" data-only>${tr('只看已选','Selected only')}</label>`:''}
      </div>
      <div class="lib-rows"></div>`;
    const result=panel.querySelector('.lib-rows');
    const only=panel.querySelector('[data-only]');
    const draw=()=>{
      const hits=list.filter(f=>(!state.kind||f.kind===state.kind) &&
        f.path.toLowerCase().includes(state.term.trim().toLowerCase()) && (!only?.checked || chosen.has(f.id)));
      panel.querySelector('[role=status]').textContent=tr(`${hits.length} 个文件`,`${hits.length} files`);
      result.innerHTML=paginate(state,hits,picking?4:10,f=>{
        const meta=[f.reason,kinds[f.kind],bytes(f.size),f.date].filter(Boolean);
        const text=`<span class="lib-filename"><b>${html(f.name)}</b>
          ${f.path!==f.name?`<small>${html(f.path)}</small>`:''}
          <small>${f.missing?tr('已更改或本次未找到','Changed or not found'):html(meta.join(' · '))}</small></span>`;
        if (picking) return `<label class="lib-file"><input type="checkbox" data-choose="${html(f.id)}"
          ${chosen.has(f.id)?'checked':''}>${text}</label>`;
        return `<div class="lib-file">
          <span class="lib-type" data-kind="${html(f.kind)}">${symbol(f.kind||'document')}</span>${text}
          ${data.reveal && !f.missing?`<button data-reveal="${html(f.id)}" aria-label="${tr('定位 ','Locate ')}${html(f.name)}">
            ${tr('定位','Locate')}</button>`:''}</div>`;
      }) || `<p class="lib-blank">${list.length ? tr('未找到匹配文件。','No matching files.') :
        tr('暂未发现交付物。保存到项目后可刷新查看。','No files found. Refresh after saving deliverables in your project.')}</p>`;
    };
    panel.querySelector('input[type=search]').oninput=e=>{state.page=0;state.term=e.target.value;draw()};
    panel.querySelector('select').onchange=e=>{state.page=0;state.kind=e.target.value;draw()};
    if(only)only.onchange=()=>{state.page=0;draw()};
    result.onclick=e=>{
      const b=e.target.closest('button[data-page]');
      if(!b)return;
      state.page+=Number(b.dataset.page);
      draw();
      const target=panel.querySelector('input[type=search]');
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'nearest'});
    };
    if(picking)result.onchange=e=>{
      const id=e.target.dataset.choose;
      if(e.target.checked && chosen.size===100){
        e.target.checked=false;
        dialog.querySelector('[role=alert]').textContent=tr('最多关联 100 个文件。','Link up to 100 files.');
        return;
      }
      if(e.target.checked)chosen.add(id);
      else chosen.delete(id);
      dialog.querySelector('[data-count]').textContent=chosen.size;
      if(only.checked)draw();
    };
    draw();
  }

  function record(name, tagDate) {
    if(pending || saving || dialog?.open)return;
    const chosen=new Set();
    const today=dateToday();
    const fromTag=tagDate && tagDate<=today;
    const editor=document.createElement('dialog');
    dialog=editor;
    editor.className='lib-dialog';
    editor.setAttribute('aria-labelledby','lib-title');
    editor.innerHTML=`<form>
      <div class="lib-top"><h2 id="lib-title">${tr('记录版本','Record version')}</h2>
        <button type="button" data-close aria-label="${tr('关闭','Close')}">${icon('close')}</button>
      </div>
      <p>${tr('只保存本机记录，不会发布或修改文件。','Saves a local record only. Files are never published or changed.')}</p>
      <div class="lib-form">
        <label>${tr('版本名称','Version name')}
          <input name="release" type="text" maxlength="80" required autofocus placeholder="v1.0.0" value="${html(name)}"></label>
        <label>${tr('状态','Status')}${select(tr('版本状态','Version status'),'stage',stages,'local')}</label>
        <label>${tr('日期','Date')}<input name="date" type="date" required value="${fromTag?html(tagDate):today}" max="${today}"></label>
      </div>
      ${fromTag?`<p class="lib-date-hint">${tr('本地日期取自 Git 标签。切换状态后，请填写实际日期。','The local date comes from the tag. Enter the actual date for another status.')}</p>`:''}
      <label>${tr('版本说明（可选）','Notes (optional)')}<textarea rows="2" name="summary" maxlength="800"></textarea></label>
      ${data.files.length?`<h3>${tr('关联交付物','Link deliverables')} · <span data-count>0</span></h3><div class="lib-picker"></div>`:''}
      <div class="lib-submit"><p role="alert"></p>
        <button type="button" data-cancel>${tr('取消','Cancel')}</button>
        <button class="primary">${tr('保存版本','Save version')}</button>
      </div>
    </form>`;
    const form=editor.querySelector('form');
    const error=editor.querySelector('[role=alert]');
    if(fromTag){
      let dateEdited=false;
      form.elements.date.oninput=()=>{dateEdited=true};
      form.elements.stage.onchange=()=>{
        if(!dateEdited)form.elements.date.value=form.elements.stage.value==='local'?tagDate:'';
      };
    }
    const picker=editor.querySelector('.lib-picker');
    if(picker)fileBrowser(picker,data.files,filters(),chosen);
    editor.oncancel=e=>{if(saving)e.preventDefault()};
    let reloaded=false;
    editor.onclose=()=>{
      editor.remove();
      if(dialog===editor){
        dialog=null;
        if(reloaded && shown && uid===data?.instance)render();
      }
    };
    editor.querySelectorAll('[data-close],[data-cancel]').forEach(b=>b.onclick=()=>editor.close());
    form.onkeydown=e=>{
      if(e.key==='Enter' && e.target.type==='search')e.preventDefault();
    };
    form.onsubmit=async e=>{
      e.preventDefault();
      if(saving)return;
      const values=new FormData(form);
      const versionName=values.get('release').trim();
      if(!versionName || versionName.length>80){
        error.textContent=tr('请填写 80 字以内的版本名称。','Enter a version name up to 80 characters.');
        form.elements.release.focus();
        return;
      }
      const token=serial;
      saving=true;
      form.inert=true;
      error.textContent=tr('正在保存…','Saving…');
      try {
        const next=await request({action:'add',version:data.version,name:versionName,stage:values.get('stage'),
          date:values.get('date'),summary:values.get('summary').trim(),files:[...chosen]});
        if(token!==serial)return;
        if(next.instance!==uid)throw Error(tr('项目已切换，请刷新。','Project changed. Refresh the page.'));
        data=next;
        timeline=filters();
        selected=null;
        mode='records';
        reloaded=false;
        editor.close();
        render();
        say(tr('版本已记录。','Version recorded.'));
      } catch(err){
        error.textContent=err.message;
        if(['library_conflict','file_changed'].includes(err.data?.code)){
          // Never retry a write on behalf of the user. Keep the form and re-check file identities.
          try{
            const latest=await request({});
            if(token!==serial || latest.instance!==uid)return;
            data=latest;
            reloaded=true;
            const ids=new Set(data.files.map(f=>f.id));
            for(const id of chosen)if(!ids.has(id))chosen.delete(id);
            if(picker){
              editor.querySelector('[data-count]').textContent=chosen.size;
              fileBrowser(picker,data.files,filters(),chosen);
            }
            error.textContent=tr('记录已刷新，请核对版本和所选文件后再保存。','Records refreshed. Review the version and file selection before saving.');
          }catch(refreshError){error.textContent=refreshError.message}
        }
      } finally{
        saving=false;
        form.inert=false;
        if(token===serial)schedule();
      }
    };
    root.append(editor);
    editor.showModal();
  }

  root.addEventListener('click',async e=>{
    const b=e.target.closest('[data-reveal]');
    if(!b || b.disabled)return;
    b.disabled=true;
    try {
      await request({action:'reveal',id:b.dataset.reveal});
    } catch(err){say(err.message)}
    finally{b.disabled=false}
  });


  function schedule() {
    clearTimeout(pollTimer);
    if(!shown || !data?.auto?.busy)return;
    pollTimer=setTimeout(()=>{
      if(dialog?.open || saving || pending || document.hidden)return schedule();
      load({},true);
    },1800);
  }

  async function load(params={}, polling=false) {
    if(pending || saving || dialog?.open)return;
    clearTimeout(pollTimer);
    const token=++serial;
    pending=true;
    root.setAttribute('aria-busy','true');
    if(!data)root.innerHTML=`<p class="lib-blank">${tr('正在读取项目…','Reading project…')}</p>`;
    else if(!polling)root.querySelectorAll('[data-record],[data-refresh],[data-from],[data-auto-sync],[data-auto-pause],[data-auto-review]').forEach(b=>b.disabled=true);
    try{
      const next=await request(params);
      if(token!==serial)return;
      if(next.instance!==uid)throw Error(tr('项目已切换，请刷新。','Project changed. Refresh the page.'));
      if(polling && next.auto?.busy)return;
      if(!data){
        if(next.changelog?.length && !next.milestones.length && !next.tags.length)timeline.kind='docs';
        if(new URL(location.href).searchParams.get('review')==='versions' && next.auto?.pending)mode='review';
      }
      if(params.action==='sync' && !data?.auto?.versions.length)mode='notes';
      data=next;
      render();
      if(params.action==='review'){
        say(params.accept?tr('已关联交付物。','File linked.'):tr('已排除此关联。','Link excluded.'));
        const focus=root.querySelector('[data-auto-review]') || root.querySelector('[data-library-mode=notes]');
        focus?.focus({preventScroll:true});
      }
    } catch(err){
      if(token!==serial)return;
      if(polling){
        data.auto.busy=false;
        data.auto.error=true;
      }
      if(data){
        if(['library_conflict','file_changed'].includes(err.data?.code)){
          // A stale decision must never be retried against a modified file.
          try{
            const current=await request({});
            if(token!==serial || current.instance!==uid)return;
            data=current;
          }catch(refreshError){say(refreshError.message)}
        }
        render();
        say(err.message);
      }else{
        root.innerHTML=`<p role="alert">${html(err.message)}</p><button>${tr('重新读取','Retry')}</button>`;
        root.querySelector('button').onclick=()=>load();
      }
    } finally {
      if(token===serial){
        root.removeAttribute('aria-busy');
        pending=false;
        schedule();
      }
    }
  }


  return {
    show(on, instance) {
      root.hidden=!on;
      if(!on){
        if(shown){
          clearTimeout(pollTimer);
          serial++;
          pending=false;
          dialog?.close();
        }
        shown=false;
        return;
      }
      if(shown && instance===uid)return;
      if(instance!==uid){
        dialog?.close();
        uid=instance;
        data=selected=activeId=null;
        mode='notes';
        notes=filters();
        linked=filters();
        timeline=filters();
        files=filters();
      }
      shown=true;
      return load();
    },
    busy:()=>pending || saving || !!dialog?.open,
  };
}
