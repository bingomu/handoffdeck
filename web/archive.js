import {html,creationHistory} from './common.js';
import {tr,isEnglish} from './i18n.js';

const fields = [
  ['title',tr('决定或作品','Decision or work'),100,tr('例如：导出时保留可复制文字','e.g. Preserve selectable text in exports')],
  ['human',tr('我做了哪些具体选择或修改','My specific choices and edits'),2400,tr('写明原方案、取舍理由、亲手修改的细节。','Describe alternatives, reasons, and what you personally changed.')],
  ['ai',tr('AI 的协助范围','AI assistance'),1600,tr('生成、修改、测试了什么？未参与或不确定也请写明。','Include drafting, edits or tests. State if none or unknown.')],
  ['review',tr('我的核对与最终取舍','My review and decision'),1600,tr('哪些保留、退回或尚未验收？依据是什么？','What did you accept, return or defer, and why?')],
  ['artifact',tr('对应成果','Artifact'),320,tr('版本、文件名或具体界面等，避免私密路径','Version, file name or screen. Avoid private paths.')],
];
const limitation=tr('人工自述及本机记录只供佐证。保存渠道不能核验作者身份，摘要不能替代可信时间戳或权属证明。','Statements and local history provide context only. Input channels cannot authenticate authors. Checksums are neither trusted timestamps nor proof of ownership.');
const stamp=s=>new Date(s).toLocaleString(isEnglish?'en-US':'zh-CN',{hour12:false});
const name=tr('创作档案','Creation log');
const statusLabels={pending:tr('待核对','To review'),confirmed:tr('已确认','Confirmed'),excluded:tr('已排除','Excluded')};
const kinds={'创意':tr('创意','Idea'),'需求':tr('需求','Requirement'),'修改意见':tr('修改意见','Feedback'),
  '决策':tr('决策','Decision'),'待归属':tr('待归属','Unattributed')};
const labels={user:tr('用户原话','User'),assistant:tr('AI 回复','AI response'),git:tr('Git 提交','Git commit'),note:tr('项目笔记','Project note')};

function sourceInfo(item){
  const details=[[tr('记录编号','Record'),item.id],[tr('原始时间','Timestamp'),item.at],
    [tr('对话','Thread'),item.thread],[tr('分段','Segment'),item.segment],[tr('行号','Line'),item.line],
    [tr('版本','Revision'),item.version],['SHA-256',item.hash]];
  return details.filter(([,v])=>v!=null && v!=='').map(([k,v])=>`${k} · ${html(v)}`).join('<br>');
}
function evidenceList(items){
  if (!items?.length) return '';
  return `<details class="arc-evidence"><summary>${tr('查看原文摘录与来源','Excerpts & sources')} · ${items.length}</summary>
    ${items.map(e=>`<div><b>${labels[e.type]}</b> <time>${stamp(e.at)}</time>
      <blockquote>${html(e.text)}</blockquote>
      <details><summary>${tr('来源定位','Source details')}</summary><p>${sourceInfo(e)}</p></details></div>`).join('')}
    </details>`;
}
function draftCard(d,expanded=false){
  const rows=[['human',tr('人类贡献','Human input')],['ai',tr('AI 辅助','AI assistance')],
    ['artifact',tr('对应成果','Output')],['review',tr('核对要点','Check')]];
  const pending=d.status==='pending';
  return `<div class="arc-row">${pending?`<label class="arc-tick">
      <input type="checkbox" data-select="${html(d.id)}" aria-label="${tr('勾选','Select')} ${html(d.title)}"></label>`:''}
    <details class="arc-draft" data-entry="${html(d.id)}" ${expanded?'open':''}>
    <summary><time>${html(d.date)}</time><span>${kinds[d.kind]||html(d.kind)}</span>
      <strong>${html(d.title)}</strong><small>${pending&&d.unseen?`<b class="arc-unseen">${tr('新增','New')}</b>`:statusLabels[d.status]}</small></summary>
    <div class="arc-body">
      <dl>${rows.map(([k,label])=>`<dt>${label}</dt><dd>${html(d[k]||tr('暂无证据','No evidence yet'))}</dd>`).join('')}</dl>
      ${evidenceList(d.evidence)}
      <div class="arc-actions">${d.status==='pending'?
        `<button class="primary" data-arc="verify">${tr('核对并确认','Review & confirm')}</button>
         <button data-arc="exclude">${tr('排除','Exclude')}</button>`:d.status==='excluded'?
        `<button data-arc="restore">${tr('恢复到待核对','Restore to review')}</button>`:''}</div>
    </div></details></div>`;
}
function coverageInfo(review){
  if (!review?.generated) return '';
  const c=review.coverage||{};
  const engine=({codex:tr('Codex 精读','Codex review'),mixed:tr('Codex 精读与本机整理','Codex & local review'),
    qwen:tr('本机模型与规则','Local model & rules'),rules:tr('本机规则整理','Local extraction')})[review.engine]||'';
  const values=[[c.threads,tr('对话','Chats')],[c.users,tr('用户发言','User messages')],
    [c.assistants,tr('AI 回复','AI replies')],[c.notes,tr('笔记','Notes')],[c.commits,tr('Git 提交','Git commits')]];
  const limits=[[c.errors,tr('未能读取','Read errors')],[c.skipped,tr('已省略','Skipped')],[c.truncated,tr('已截断','Truncated')]];
  return `<div class="arc-coverage">
    <span>${engine} · ${stamp(review.generated)}</span>
    <span>${values.map(([n,k])=>`${k} ${Number(n)||0}`).join('　')}</span>
    ${limits.some(([n])=>n)?`<strong>${limits.filter(([n])=>n).map(([n,k])=>`${k} ${n}`).join('　')}</strong>`:''}
    </div>`;
}
function card(row,corrected,share=false,draft) {
  const r=row.ref;
  return `<article class="arc-card">
    <small>#${row.seq}　${stamp(row.saved)} · ${tr('自述','Self-report')}${row.corrects?tr(' · 更正 #',' · Corrects #')+row.corrects:''}${corrected?tr(' · 已有更正',' · Superseded'):''}</small>
    <h3>${html(row.title)}</h3>
    <dl>${fields.slice(1).map(([k,label])=>`<dt>${label}</dt><dd>${html(row[k])}</dd>`).join('')}</dl>
    ${draft?evidenceList(draft.evidence):''}
    ${share ? '<div>' : `<details><summary>${tr('核对关联与摘要','References & checksums')}</summary>`}
    <p>${tr('保存渠道','Save channel')} · ${row.channel==='web' ? tr('网页保存','Editor') : html(row.channel)}<br>${tr('保存时的 Git HEAD','Git HEAD at save')} · ${html(row.head||'—')}</p>
    ${r?`<p>${tr('关联修订','Linked revision')} #${r.seq} · ${html(r.id)} · v${r.version}<br>SHA-256 · ${html(r.checksum)}</p>
    <p>${tr('提交中明确引用该编号','Commits referencing this ID')} · ${html(row.commits.join(' / ')||tr('未查到','None found'))}</p>`:''}
    ${(row.links||[]).map(link=>`<p><b>${labels[link.type]}</b><br>${sourceInfo(link)}</p>`).join('')}
    <p>${tr('自述记录摘要','Statement digest')} · SHA-256 · ${html(row.checksum)}</p>
    ${share?'</div>':`</details>${corrected?'':`<button type="button" data-correct="${row.seq}">${tr('追加更正','Add correction')}</button>`}`}
  </article>`;
}
function saveFile(text,type,ext) {
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([text],{type:type+';charset=utf-8'}));
  a.download='HandoffDeck-'+name+'-'+new Date().toISOString().slice(0,10)+'.'+ext;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function download(data,asJson) {
  const exported=new Date().toISOString();
  const superseded=new Set(data.statements.map(r=>r.corrects));
  if (asJson) return saveFile(JSON.stringify({format:'handoffdeck-creation-1',exported,limitation,...data},null,2),'application/json','json');
  const title=(data.demo?tr('虚构示例 · ','Fictional example · '):'')+html(data.project)+' · '+name;
  saveFile(`<!doctype html><html lang="${isEnglish?'en':'zh-CN'}"><meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1"><title>${title}</title>
  <style>
  @page{size:A4;margin:17mm}
  body{max-width:780px;margin:4vw auto;padding:0 5%;font:16px/1.75 system-ui;color:#512b17;overflow-wrap:anywhere;background:#fffcf6}
  header{border-left:5px solid #a74014;padding-inline:20px;margin:0 0 36px}
  h1,h3{font:700 clamp(25px,3.4vw,34px)/1.4 ui-serif,serif;margin:.3em 0 .6em}
  header b{letter-spacing:.14em;font-size:12px;color:#a74014}h3{font-size:24px}
  article{border-top:1px solid #ce9e7c;margin:28px 0;padding:22px 0}
  dl{display:grid;grid-template-columns:26% 1fr;gap:16px;margin-bottom:24px}
  dt{font-weight:600;color:#9a421b}dd{margin:0;white-space:pre-wrap}
  small,p{font-size:13px;color:#77553d;line-height:1.6;margin:5px 0}
  article>div,footer{border-radius:12px;background:#f8f2e7;padding:12px 18px}
  article>div p,footer p{font:12px/1.65 ui-monospace,monospace}h3,dt{break-after:avoid}
  @media(max-width:540px){dl{display:block}dd{margin:0 0 1em}}
  @media print{body{margin:0;padding:0;background:white;font-size:11pt}article{break-inside:avoid;margin:8mm 0;padding:7mm 0}
  header{margin-bottom:4mm}h1{font-size:19pt}h3{font-size:15pt}footer,article>div{padding:10px 14px;break-inside:avoid}dl{gap:16px}article>div p,footer p{font-size:9pt;line-height:1.8}}
  </style>
  <header><b>HANDOFFDECK　/　${data.statements.length} ${tr('条记录','ENTRIES')}</b><h1>${title}</h1><p>${limitation}</p>
  <p>${tr('导出时间','Exported')} · ${stamp(exported)} · ${html(Intl.DateTimeFormat().resolvedOptions().timeZone)}</p></header>
  ${data.statements.map(r=>card(r,superseded.has(r.seq),true)).join('')}
  <footer><p>${tr('项目编号','Project ID')} · ${html(data.instance)}<br>${tr('本机记录末项摘要','Local journal tip')} · ${html(data.checksum||'—')}</p></footer></html>`,'text/html','html');
}

export function createArchive(root,request,say) {
  let project,shown=false,serial=0,data;
  const dialog=document.createElement('dialog');
  dialog.className='arc-edit';
  dialog.setAttribute('aria-labelledby','arc-edit-title');
  document.body.append(dialog);
  const refs=()=>[...project.notes,...project.items];
  function recentChanges() {
    const sources={typed:tr('网页输入','Typed'),paste:tr('含粘贴','Pasted'),web:tr('网页保存','Editor'),
      cli:tr('命令行','CLI'),api:tr('接口','API'),codex:tr('Codex 辅助','Codex-assisted'),
      draft_model:tr('采用 AI 整理稿','AI draft used'),draft_template:tr('采用模板','Template used'),
      conversion:tr('笔记转任务','Converted note'),automation:tr('程序写入','Automation')};
    const index=new Map(refs().map(r=>[r.id,r]));
    const rows=data.recent.map(entry=>{
      const item=index.get(entry.id);
      if(!item || item.version!==entry.revision)return '';
      return `<div><div><small>${html(sources[entry.source]||entry.source)} · ${stamp(entry.saved)} · v${entry.revision}${entry.head?' · HEAD '+html(entry.head.slice(0,9)):''}</small>
        <b>${html((item.title||item.body).slice(0,90))}</b></div>
        <button type="button" data-attach="${html(item.id)}">${tr('关联决策','Add decision')}</button></div>`;
    }).join('');
    return rows ? `<div class="arc-recent"><h3>${tr('最近保存的任务与笔记','Recently saved tasks & notes')}</h3>${rows}</div>`:'';
  }
  const filters={pending:statusLabels.pending,new:tr('新增','New'),confirmed:statusLabels.confirmed,excluded:statusLabels.excluded};
  let status=new URLSearchParams(location.search).get('new')==='1'?'new':'',kind='',busy=false;
  let visible=[];
  const reviewing=new Set();
  const drafts=()=>data.review?.drafts||[];
  const isNew=d=>d.status==='pending' && d.unseen;
  const selectable=()=>status==='pending'||status==='new';
  function draw(nextId){
    const s=data.statements;
    const total=Object.values(data.counts).reduce((n,x)=>n+x,0);
    const counts={pending:0,new:drafts().filter(isNew).length,confirmed:s.length,excluded:0};
    for (const d of drafts()) if (d.status!=='confirmed') counts[d.status]++;
    if (!status) status=!counts.pending && counts.confirmed?'confirmed':'pending';
    const aux=root.querySelector('.arc-manual')?.open;
    root.innerHTML=`<div class="arc-top arc-start"><div>
      <h2>${tr('从项目历史还原创作过程','Trace decisions through project history')}</h2>
      <p>${tr('本机整理 Codex 对话、笔记和 Git 提交，不上传，不占 Codex 额度。','Codex chats, notes and Git commits are processed locally without uploads or Codex usage.')}</p>
      <p>${tr('展开新增记录即可消除提醒，核对确认后才归档。','Open a new entry to clear its reminder. Only confirmed entries are filed.')}</p></div>
      <div class="arc-actions"><button class="primary" data-arc="organize">${tr('AI 整理历史','Organize with AI')}</button>
      <button data-arc="copy-agent">${tr('复制精读指令','Copy prompt for Codex')}</button></div></div>
      ${coverageInfo(data.review)}
      <div class="arc-toolbar">
        <div class="arc-filters" role="group" aria-label="${tr('核对状态','Review status')}">
        ${Object.entries(filters).map(([key,label])=>`<button data-filter="${key}" aria-pressed="${key===status}">${label} <b>${counts[key]}</b></button>`).join('')}
        </div>
        <div class="arc-actions"><div class="arc-kind-slot"></div>
          <button data-arc="refresh">${tr('刷新','Refresh')}</button>
          ${s.length?`<button data-arc="export">${tr('已确认 · 其他格式','Confirmed · More formats')}</button>`:''}
        </div>
      </div>
      <div class="arc-bulk"></div><div class="arc-list"></div>
      <details class="arc-manual" ${aux?'open':''}>
        <summary>${tr('手动补录与历史记录','Manual entry & edit history')}</summary>
        <div class="arc-toolbar"><span>${total?tr('本机记录校验通过 · 始于 ','Local chain checked · Since ')+stamp(data.first):tr('尚未留存本机记录','No local records yet')}</span>
        <button data-arc="new">${tr('＋ 记录一次决策','＋ Record decision')}</button></div>
        ${recentChanges()}
        <div class="arc-lookup"><label>${tr('查看笔记或任务的修改来源','Inspect a note or task history')}<select>${choices()}</select></label><div></div></div>
      </details>
      <p class="arc-limit">${limitation}</p>`;
    root.querySelector('.arc-lookup select').onchange=e=>{
      const el=root.querySelector('.arc-lookup > div');
      el.replaceChildren();
      if(e.target.value) {
        creationHistory(el,e.target.value,request);
        el.querySelector('details').open=true;
      }
    };
    drawList(nextId);
  }
  function drawList(nextId){
    const list=root.querySelector('.arc-list');
    const url=new URL(location.href);
    if(status==='new')url.searchParams.set('new','1');
    else url.searchParams.delete('new');
    if(url.href!==location.href)history.replaceState(history.state,'',url);
    root.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===status)));
    const rows=drafts().filter(d=>status==='new'?isNew(d):d.status===status);
    const options=Object.keys(kinds).filter(k=>rows.some(d=>d.kind===k));
    if (!options.includes(kind)) kind='';
    const filtered=kind?rows.filter(d=>d.kind===kind):rows;
    // A new item must be opened intentionally. A filter change never dismisses it.
    const selected=filtered.find(d=>d.id===nextId)||filtered[0];
    const slot=root.querySelector('.arc-kind-slot');
    slot.replaceChildren();
    let body;
    if (status==='confirmed'){
      const superseded=new Set(data.statements.map(r=>r.corrects));
      const sources=new Map(rows.map(d=>[d.seq,d]));
      body=data.statements.map(r=>card(r,superseded.has(r.seq),false,sources.get(r.seq))).join('');
    } else {
      const selector=options.length>1 ? `<label class="arc-kind">${tr('类型','Type')}
        <select><option value="">${tr('全部类型','All types')}</option>
        ${options.map(k=>`<option value="${k}" ${k===kind?'selected':''}>${kinds[k]}</option>`).join('')}</select></label>` : '';
      slot.innerHTML=selector;
      body=filtered.map(d=>draftCard(d,d===selected&&!isNew(d))).join('');
    }
    const empty={
      new:tr('暂无新提醒。已查看的草稿仍可在「待核对」中找到。','No unread entries. Opened drafts are still in To review.'),
      pending:data.review?.generated?tr('暂无待核对的记录。有新进展时，可再次整理历史。','Nothing to review. Run again when the project changes.'):
        tr('第一次整理后，你会在这里看到创意、需求、修改意见和决策，以及对应的原文。','Run the first review to see ideas, requirements, feedback and decisions with their sources.'),
      confirmed:tr('还没有已确认的记录。请先核对候选内容。','No confirmed entries yet. Review a draft first.'),
      excluded:tr('暂无已排除的记录。排除后可以在这里恢复。','Nothing excluded. You can restore excluded drafts here.')
    };
    list.innerHTML=body || `<div class="arc-empty"><p>${empty[status]}</p></div>`;
    visible=status==='confirmed'?data.statements:filtered;
    drawBulk();
    const select=slot.querySelector('.arc-kind select');
    if (select) select.onchange=()=>{
      kind=select.value;
      drawList();
      slot.querySelector('.arc-kind select')?.focus({preventScroll:true});
    };
  }
  function checkedRows(){
    const ids=new Set([...root.querySelectorAll('[data-select]:checked')].map(el=>el.dataset.select));
    return visible.filter(d=>ids.has(d.id));
  }
  function drawBulk(){
    const bar=root.querySelector('.arc-bulk');
    bar.replaceChildren();
    if(!visible.length||status==='excluded')return;
    bar.innerHTML=`${selectable()?`<div class="arc-actions">
      <label class="arc-all"><input type="checkbox" data-all>${tr('全选','Select all')} · ${visible.length}</label>
      <button data-arc="clear" disabled>${tr('取消','Clear')}</button>
      <button data-arc="batch" class="primary" disabled></button></div>`:''}
      <div class="arc-export"><small id="arc-export-scope" aria-live="polite"></small>
        <button data-arc="pdf" aria-describedby="arc-export-scope">${tr('导出 PDF','Export PDF')}</button></div>`;
    const all=bar.querySelector('[data-all]');
    const boxes=root.querySelectorAll('[data-select]');
    const clear=bar.querySelector('[data-arc=clear]');
    const refreshBar=()=>{
      const count=checkedRows().length;
      if(all){
        all.checked=count===visible.length;
        all.indeterminate=count>0&&!all.checked;
        clear.disabled=!count;
        const confirm=bar.querySelector('[data-arc=batch]');
        confirm.textContent=tr(`批量确认 · ${count}`,`Confirm · ${count}`);
        confirm.disabled=!count;
      }
      const scope=count?tr('已勾选','Selected'):status==='confirmed'?tr('已确认含更正','Confirmed, incl. corrections'):tr('当前筛选','Current filter');
      const privacy=status==='confirmed'?tr('仅附来源定位','Source references only'):tr('含原文摘录','Includes excerpts');
      bar.querySelector('small').textContent=`${scope} ${count||visible.length} · ${privacy}`;
    };
    if(all)all.onchange=()=>{
      boxes.forEach(box=>box.checked=all.checked);
      refreshBar();
    };
    if(clear)clear.onclick=()=>{
      boxes.forEach(box=>box.checked=false);
      refreshBar();
      all.focus({preventScroll:true});
    };
    boxes.forEach(box=>box.onchange=refreshBar);
    refreshBar();
  }
  function confirmBatch(){
    const rows=checkedRows();
    if(!selectable()||!rows.length)return;
    open(tr(`确认归档 ${rows.length} 条记录`,`Confirm ${rows.length} entries`),`<form class="arc-batch">
      <p>${tr('所选草稿将按当前文字逐条留存，之后修改会追加更正记录。','Each selected draft will be saved as written. Later changes are recorded as corrections.')}</p>
      <details><summary>${tr('查看所选记录','Review selection')}</summary>
        <ol>${rows.map(d=>`<li><time>${html(d.date)}</time> ${html(d.title)}</li>`).join('')}</ol>
      </details>
      <label class="arc-check"><input type="checkbox" required>${tr('我已逐条核对所选记录，确认如实记录了我的贡献与 AI 的协助。','I checked each selected entry and confirm it accurately reflects my contribution and AI assistance.')}</label>
      <p role="alert"></p><button class="primary" type="submit" disabled>${tr('确认并留存','Confirm and record')}</button></form>`);
    const form=dialog.querySelector('form');
    const check=form.querySelector('input');
    const btn=form.querySelector('[type=submit]');
    const close=dialog.querySelector('[data-close]');
    check.onchange=()=>btn.disabled=!check.checked;
    form.onsubmit=async event=>{
      event.preventDefault();
      if(btn.disabled||!check.checked)return;
      check.disabled=close.disabled=btn.disabled=true;
      dialog.oncancel=e=>e.preventDefault();
      try {
        const {saved}=await request('/api/creation/batch',{ids:rows.map(d=>d.id),confirmed:true});
        if(saved===drafts().filter(d=>d.status==='pending').length)status='confirmed';
        await refresh();
        dialog.close();
        say(tr(`已确认并留存 ${saved} 条记录。`,`${saved} entries confirmed and recorded.`));
      } catch(err){
        form.querySelector('[role=alert]').textContent=err.message;
      } finally {
        check.disabled=close.disabled=btn.disabled=false;
        dialog.oncancel=null;
      }
    };
  }
  async function markSeen(entry){
    const id=entry.dataset.entry;
    const row=visible.find(d=>d.id===id);
    if(!row||!isNew(row)||reviewing.has(id))return;
    reviewing.add(id);
    try {
      await request('/api/creation/seen',{ids:[id]});
      // Keep the reviewed row in place until the user refreshes or filters again.
      const current=drafts().find(d=>d.id===id);
      if(current)current.unseen=false;
      const marker=root.querySelector(`[data-entry="${CSS.escape(id)}"] .arc-unseen`);
      if(marker)marker.parentNode.textContent=statusLabels.pending;
      const count=root.querySelector('[data-filter=new] b');
      if(count)count.textContent=drafts().filter(isNew).length;
    } catch(err){
      say(err.message);
    } finally {
      reviewing.delete(id);
    }
  }
  async function pdf(button){
    if(button.disabled||!visible.length||status==='excluded')return;
    const selected=checkedRows();
    const rows=selected.length?selected:visible;
    const title=(data.demo?tr('虚构示例 · ','Fictional example · '):'')+data.project;
    const options={project:title,instance:data.instance,rows,confirmed:status==='confirmed',english:isEnglish};
    const label=button.textContent;
    button.disabled=true;
    button.textContent=tr('正在导出…','Exporting…');
    try {
      const {archivePDF}=await import('./archive-pdf.js');
      await archivePDF(options);
    } catch(err){
      say(tr('PDF 导出失败。','PDF export failed. ')+err.message);
    } finally {
      button.disabled=false;
      button.textContent=label;
    }
  }
  function choices(selected=''){
    return `<option value="">${tr('选择笔记或任务（可选）','Select a note or task (optional)')}</option>`+
      refs().map(r=>`<option value="${html(r.id)}" ${selected===r.id?'selected':''}>${r.title?tr('任务','Task'):tr('笔记','Note')} · ${html((r.title||r.body).slice(0,72))} · v${r.version}</option>`).join('');
  }
  function open(title,content){
    dialog.innerHTML=`<div class="arc-top"><h2 id="arc-edit-title">${title}</h2><button type="button" aria-label="${tr('关闭','Close')}" data-close>×</button></div>${content}`;
    dialog.querySelector('[data-close]').onclick=()=>dialog.close();
    dialog.showModal();
  }
  function edit(old,ref,draft) {
    const values=draft||old;
    const snapshot=refs();
    open(draft?tr('核对创作记录','Review contribution'):old?tr('更正 #','Correct #')+old.seq:tr('记录一次决策','Record decision'),`<form>
      <p>${draft?tr('请对照原文，核对或修改预填内容。保留在自述中的文字会随档案导出。','Check the draft against its sources. Text you keep in the statement will be exported.'):tr('仅保存在本项目。原文会留存，更正另记。请勿填入密钥、隐私或整段对话。','Saved locally. Corrections preserve the original. Exclude secrets, private details and chat transcripts.')}</p>
      ${draft?evidenceList(draft.evidence):''}
      ${fields.map(([key,label,max,hint])=>`<label>${label}${max>320?
        `<textarea required name="${key}" maxlength="${max}" rows="2" placeholder="${hint}">${html(values?.[key])}</textarea>`:
        `<input required name="${key}" maxlength="${max}" placeholder="${hint}" value="${html(values?.[key])}">`}</label>`).join('')}
      <label ${draft?'hidden':''}>${tr('关联当前修订','Link current revision')}<select name="ref">${choices(old?.ref?.id||ref)}</select></label>
      <label class="arc-check"><input type="checkbox" required>${tr('我已核对以上自述，确认如实记录。','I checked the statement and confirm its accuracy.')}</label>
      <p role="alert"></p><button class="primary" type="submit">${tr('确认并留存','Confirm and record')}</button></form>`);
    const form=dialog.querySelector('form');
    if (draft) {
      for (const area of form.querySelectorAll('textarea')) area.style.height=Math.min(area.scrollHeight+2,260)+'px';
    }
    form.onsubmit=async event=>{
      event.preventDefault();
      const btn=form.querySelector('[type=submit]');
      if(btn.disabled) return;
      const body=Object.fromEntries(new FormData(form));
      const item=snapshot.find(r=>r.id===body.ref);
      body.ref=item?{id:item.id,version:item.version}:{};
      if (draft?.id) body.draft=draft.id;
      btn.disabled=dialog.querySelector('[data-close]').disabled=true;
      dialog.oncancel=e=>e.preventDefault();
      try {
        await request('/api/creation/statement',{...body,confirmed:true,corrects:old?.seq||0});
        dialog.close();say(tr('已留存，原记录保持不变。','Entry saved. Earlier records retained.'));
        refresh(draft?.id);
      } catch(err) {
        form.querySelector('[role=alert]').textContent=err.message;
      } finally {
        btn.disabled=dialog.querySelector('[data-close]').disabled=false;
        dialog.oncancel=null;
      }
    };
  }
  async function run(button,draft) {
    if (busy) return;
    busy=true;
    const organize=button.dataset.arc==='organize';
    const label=button.textContent;
    const controls=[...root.querySelectorAll('button:not(:disabled),select:not(:disabled),input:not(:disabled)')];
    controls.forEach(b=>b.disabled=true);
    button.textContent=organize?tr('正在整理…','Organizing…'):tr('保存中…','Saving…');
    try{
      if (organize) {
        const {added}=await request('/api/creation/organize',{lang:isEnglish?'en':'zh'});
        status='pending';kind='';
        say(added?tr(`新增 ${added} 条候选，请逐条核对。`,`${added} drafts added for review.`):tr('已整理，未发现新的候选。','No new drafts found.'));
      } else {
        const restore=button.dataset.arc==='restore';
        await request('/api/creation/draft',{id:draft.id,status:restore?'pending':'excluded'});
        say(restore?tr('已恢复到待核对。','Restored for review.'):tr('已排除，可在「已排除」里恢复。','Excluded. Restore it from Excluded.'));
      }
      await refresh(draft?.id);
    } catch(err){
      say(err.message);
    } finally {
      busy=false;
      controls.forEach(b=>b.disabled=false);
      button.textContent=label;
    }
  }
  async function refresh(previous){
    const seq=++serial;
    const cards=[...root.querySelectorAll('[data-entry]')];
    const index=cards.findIndex(el=>el.dataset.entry===previous);
    const target=cards[index+1]||cards[index-1];
    const keep=cards.find(el=>el.open);
    const nextId=previous?target?.dataset.entry:keep?.dataset.entry;
    const top=cards[index]?.getBoundingClientRect().top;
    if(!data) root.textContent=tr('正在核对本机记录…','Checking local journal…');
    try {
      const next=await request('/api/creation/archive',{});
      if(seq===serial && shown) {
        data=next;
        draw(nextId);
        if(previous){
          const current=root.querySelector('.arc-draft[open] > summary')||root.querySelector('[data-filter][aria-pressed="true"]');
          current.focus({preventScroll:true});
          if(top!=null) current.scrollIntoView({block:'nearest'});
        }
      }
    } catch {
      if(seq===serial)root.innerHTML=`<p role="alert">${tr('未能读取或校验记录，已暂停导出。','Could not read or check the journal. Export paused.')}</p><button data-arc="refresh">${tr('重试','Retry')}</button>`;
    }
  }
  root.onclick=e=>{
    const entry=e.target.closest('[data-entry]');
    const summary=e.target.closest('summary');
    if(entry&&summary&&!summary.parentNode.open&&!busy)markSeen(entry);
    const b=e.target.closest('button');
    if(!b||busy)return;
    if(b.dataset.filter){
      status=b.dataset.filter;
      kind='';
      drawList();
      return;
    }
    if(b.dataset.arc==='organize')return run(b);
    if(b.dataset.arc==='batch')return confirmBatch();
    if(b.dataset.arc==='pdf')return pdf(b);
    if(b.dataset.arc==='copy-agent'){
      const message = tr(
        `请用接力板整理当前项目的历史创作档案。先核对项目实例 ${data.instance}，按 HandoffDeck SKILL.md 的 creation_review.install_curated 流程精读本项目本机 Codex 对话、笔记和 Git 记录。区分我原创、采纳、修订或暂缓的内容与 AI 协助，摘录原话并关联出处，无法归属的单列。只保存待核稿，不替我确认，不开发、派工或上传。`,
        `Review local Codex chats, notes and Git history for HandoffDeck project ${data.instance}. Verify the instance first. Follow SKILL.md and creation_review.install_curated. Separate my proposals, adoption, edits and deferrals from AI help. Link original excerpts, mark uncertain attribution, save pending drafts only. No confirmations, coding, dispatch or uploads.`);
      return Promise.resolve().then(()=>navigator.clipboard.writeText(message))
        .then(()=>say(tr('已复制，粘贴到对应项目的 Codex 对话即可。','Copied. Paste in this project’s Codex conversation.')))
        .catch(()=>open(tr('复制到项目对话','Copy to project chat'),`<p>${html(message)}</p>`));
    }
    const id=b.closest('[data-entry]')?.dataset.entry;
    if (id){
      const draft=drafts().find(d=>d.id===id);
      if (!draft) return;
      if (b.dataset.arc==='verify') {
        markSeen(entry);
        return edit(null,null,draft);
      }
      if (['exclude','restore'].includes(b.dataset.arc)) return run(b,draft);
    }
    if(b.dataset.arc==='refresh')return refresh();
    if(b.dataset.attach)return edit(null,b.dataset.attach);
    if(b.dataset.arc==='new')return edit(null,root.querySelector('.arc-lookup select').value);
    if(b.dataset.correct)return edit(data.statements.find(r=>r.seq===Number(b.dataset.correct)));
    if(b.dataset.arc==='export'){
      const {recent,review,...copy}=data;
      open(tr('核对导出范围','Check export scope'),`<p>${tr('包含项目名、项目编号、所有自述及更正、来源定位、版本与校验摘要。不会附上候选或原始证据，但自述中保留的引文也会导出。分享前请检查隐私。','Includes the project name and ID, all statements and corrections, references, versions and digests. Drafts and source documents are excluded. Quotes you retained in statements will be exported. Check for private details before sharing.')}</p>
      <p>${tr('共 ','Total ')}${copy.statements.length} ${tr('条，含更正前的原文。','entries, including originals.')}</p>
      <div class="arc-toolbar"><button class="primary">${tr('可打印 HTML','Printable HTML')}</button><button>JSON</button></div>`);
      dialog.querySelectorAll('.arc-toolbar button').forEach((btn,i)=>btn.onclick=()=>{download(copy,i===1);dialog.close();});
    }
  };
  return {
    sync(next) {project=next;},
    show(active) {
      root.hidden=!active;
      if(active && !shown){shown=true;refresh();}
      else if(!active)shown=false;
    },
  };
}
