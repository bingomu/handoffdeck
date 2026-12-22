import { html, options } from './common.js';
import { tr, isEnglish } from './i18n.js';

const language = isEnglish ? 'en-US' : 'zh-CN';
const pad = n => String(n).padStart(2, '0');
const dayKey = d => `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
const stages = {
  draft: tr('草稿','Draft'),
  ready: tr('待发布','Ready'),
  published: tr('已发布','Published'),
};
const names = {
  marketing: tr('获客策略','campaign'),
  calendar: tr('内容','post'),
  flywheel: tr('增长飞轮','growth loop'),
};
const titles = {
  marketing: [tr('目标用户','Audience'), tr('获客渠道','Channel'), tr('核心卖点','Promise'), tr('期待的行动','Call to action')],
  flywheel: [tr('首次体验','First use'), tr('获得价值','Value delivered'), tr('主动传播','Sharing'), tr('带来新用户','New activations')],
};
const selection = new Map();

export function growthSamples(tool) {
  if (tool === 'marketing') return [{
    id:'hike', title:tr('从路线攻略到第一本画册','From trail guide to first album'),
    step1:tr('周末徒步、拍了上百张照片的 Mac 用户','Mac users with hundreds of hiking photos'),
    step2:tr('小红书路线攻略，附可翻阅的样册','Trail guides on RedNote featuring a sample album'),
    step3:tr('沿途照片自动分章，当晚就能分享','Group photos into chapters and share that evening'),
    step4:tr('到官网下载，导入照片生成第一本画册','Download from the website and create a first album'),
    reach:320, converted:72, aim:25, source:tr('11 月 · 路线攻略专属链接，按访客去重（模拟）','November · unique visitors via the guide link (demo)'),
    next:tr('用可直接翻页的样册替代静态封面，再比较首次成册率。','Replace the cover image with a browsable album, then compare first-album rates.'),
  }];
  if (tool === 'flywheel') return [{
    id:'trail', title:tr('同行好友也来做一本','Bring a friend onto the trail'),
    step1:tr('导入本次徒步的照片','Import photos from a hike'),
    step2:tr('预览按路线分章的画册','Preview an album in route order'),
    step3:tr('把样册发给同行的朋友','Share the album with fellow hikers'),
    step4:tr('好友用相同模板导入自己的照片','Friends import photos using that template'),
    n1:200, n2:160, n3:40, n4:18,
    source:tr('11 月 · 徒步俱乐部邀请链接，7 天内去重（模拟）','November · hiking club invites, seven-day window (demo)'),
    next:tr('给预览页增加分享入口，观察下一批用户的分享率。','Add sharing to the preview and compare the next cohort.'),
  }];
  const d = new Date();
  return [
    [1,'published',tr('小红书','RedNote'),tr('一条山路的 100 张照片','100 photos from one trail'),tr('相机里有 100 张照片，先看这本按海拔分章的样册。','100 photos on your camera? Browse this album arranged by elevation.'), tr('模拟 · 样册被打开 68 次','Demo · 68 sample views')],
    [14,'ready',tr('视频号','Channels'),tr('实拍导入到成册','From photos to pages'),tr('在 Mac 上导入照片，看路线如何变成目录。','Watch a route become a table of contents on Mac.')],
    [24,'draft',tr('社群','Community'),tr('邀请队友共创','Invite your hiking group'),tr('上周的徒步，你最想把哪一张放在封面？','Which photo from last week deserves the cover?')],
  ].map(([day,status,channel,title,body,result=''])=>({
    id:'post'+day,date:dayKey(new Date(d.getFullYear(),d.getMonth(),day)),status,channel,title,body,result,
  }));
}

function seed(project, tool) {
  const field = key => project.canvas?.entries?.[key]?.text ||
    (!project.canvasReview?.stale && project.canvasReview?.entries?.[key]?.text) ||
    project.canvasDraft?.entries?.[key] || '';
  const profile = project.profile || {};
  if (tool === 'calendar') return {status:'draft', body:field('value') || profile.summary || ''};
  if (tool === 'flywheel') return {
    step1:field('activities'), step2:field('value') || profile.summary || '', step3:'', step4:'',
  };
  return {
    step1:field('customers') || project.market?.report?.audience || '',
    step2:field('channels') || profile.business?.channels || '',
    step3:field('value') || profile.summary || '', step4:profile.metric?.name || '',
  };
}

const filled = value => value != null && value !== '' && Number.isFinite(Number(value));
const format = n => Number(n).toLocaleString(language, {maximumFractionDigits:2});
const ratio = (a,b) => filled(a) && Number(a)>0 && filled(b) ? Number(b)/Number(a) : null;
const percent = value => value == null ? '—' : format(value*100)+'%';

function conversionSummary(item) {
  const rate = ratio(item.reach,item.converted);
  const target = filled(item.aim) ? Number(item.aim) : null;
  const label = target == null ? '' : tr('目标 ','Goal ')+format(target)+'%';
  // Compare against a whole-person target to avoid rounding a near miss into a win.
  const gap = target==null || rate==null ? null :
    Math.ceil(Number(item.reach)*Math.round(target*100)/10000) - Number(item.converted);
  const progress = gap==null ? '' : gap<=0 ? tr('已达到','met') :
    tr(`还差 ${format(gap)} 人`,`${format(gap)} more needed`);
  const numbers = [item.reach,item.converted].map(n => filled(n) ? format(n) : '—');
  return `<div class="gr-score">
    <div><strong>${percent(rate)}</strong> ${tr('转化率','conversion')}</div>
    <div><div class="gr-band"><i style="width:${Math.min(100,100*rate)}%"></i>${target == null?'':`<b style="left:${target}%"></b>`}</div>
    ${tr('触达 ','Reached ')}${numbers[0]} → ${tr('转化 ','Converted ')}${numbers[1]}</div>
    <b>${label} ${progress}</b>
  </div>`;
}

function flow(item, tool) {
  const loop = tool==='flywheel';
  const numbers = [item.n1,item.n2,item.n3,item.n4];
  const nodes = titles[tool].map((label,k)=>{
    const n = numbers[k];
    const rate = ratio(numbers[k-1],n);
    const detail = rate==null ? '' : ' · '+(k===3 ? format(rate)+'×' : percent(rate));
    const stat = !loop ? '' : `<b>${filled(n) ? format(n)+tr(' 人',' people') : '—'}${detail}</b>`;
    return `<div class="gr-step"><span>0${k+1}　${label}</span><p>${html(item['step'+(k+1)]) || tr('待补充','Open')}</p>${stat}</div>`;
  }).join('');
  const factor = ratio(item.n1,item.n4);
  return `<div class="gr-flow ${loop?'gr-loop':''}">${nodes}
    ${loop ? `<div class="gr-center"><b>${factor==null?'—':format(factor)+'×'}</b>${tr('新增 / 首次体验','New / first use')}</div>` : ''}
  </div>${loop ? '' : conversionSummary(item)}
  ${item.source?`<div class="gr-source">${html(item.source)}</div>`:''}
  ${item.next?`<div class="gr-next"><b>${tr('下一步','Next step')}</b> ${html(item.next)}</div>`:''}`;
}

function fields(tool, item) {
  function field(key,label,type='text',required=false) {
    const value = html(item[key] ?? '');
    const attrs = `name="${key}" ${required?'required':''}`;
    const wide = ['title','body','result','source','next'].includes(key);
    const control = type==='textarea' ? `<textarea ${attrs} rows="${key==='body'?5:2}" maxlength="3000">${value}</textarea>` :
      type==='select' ? `<select ${attrs}>${options(stages,item[key])}</select>` :
      `<input ${attrs} type="${type}" value="${value}" ${type==='number' ? `min="0" max="${key==='aim'?100:9999999999}" step="${key==='aim'?'0.01':1}"` : 'maxlength="3000"'}>`;
    return `<label ${wide?'class="gr-full"':''}>${label}${required?' *':''}${control}</label>`;
  }
  const title = field('title',tr('标题','Title'),'text',true);
  if (tool==='calendar') return title +
    field('date',tr('计划日期','Date'),'date',true) + field('status',tr('状态','Status'),'select') +
    field('channel',tr('发布平台','Platform')) + field('action',tr('希望读者做什么','Reader action')) +
    field('body',tr('内容草稿','Copy'),'textarea') + field('result',tr('发布后效果与复盘','Results and insights'),'textarea');
  const loop = tool==='flywheel';
  return title + titles[tool].map((name,i)=>
    field('step'+(i+1),`0${i+1}　${name}`,'textarea') +
    (loop ? field('n'+(i+1),name+tr('人数',' · users'),'number') : '')
  ).join('') + (loop ? '' :
    field('reach',tr('触达人数','People reached'),'number')+
    field('converted',tr('转化人数','Converted'),'number')+
    field('aim',tr('目标转化率 (%)','Target rate (%)'),'number')) +
    field('source',tr('数据周期与来源','Period and source')) + field('next',tr('下一步','Next step'),'textarea');
}

function editor(root, ctx, item) {
  const {tool,save,remove,project} = ctx;
  const dialog = document.createElement('dialog');
  dialog.className='gr-dialog';
  const editing = item.id != null;
  dialog.innerHTML=`<form>
    <h3>${editing?tr('编辑','Edit '):tr('新增','New ')}${names[tool]}</h3>
    <p>${tool==='calendar' ? tr('仅记录排期与文案，不会代发。','Planning only. Nothing will be posted.') :
      tool==='flywheel' ? tr('人数可留空。前 3 步跟踪同一批用户，第 4 步填他们带来的新用户。','Counts are optional. Track one cohort through steps 1–3. Count new users it brings in step 4.') :
      tr('按同一周期统计去重人数。未知数据留空。','Count unique people over the same period. Leave unknowns blank.')}</p>
    <div class="gr-fields">${fields(tool,item)}</div>
    <div class="gr-actions"><div class="gr-error" role="alert"></div>
    <div class="gr-row">${editing?`<button type="button" data-trash>${tr('删除','Delete')}</button>`:''}
      <button type="button" data-exit>${tr('取消','Cancel')}</button>
      <button type="submit" class="gr-add">${tr('保存','Save')}</button></div></div>
  </form>`;
  root.append(dialog);
  const form = dialog.querySelector('form'), error = form.querySelector('.gr-error');
  dialog.setAttribute('aria-label',form.querySelector('h3').textContent);
  let busy=false;
  dialog.oncancel = e => {if (busy) e.preventDefault()};
  dialog.onclose = () => dialog.remove();
  form.querySelector('[data-exit]').onclick=()=>dialog.close();
  async function persist(fn) {
    if (busy) return;
    busy=true;
    error.textContent='';
    const inputs=Array.from(form.elements);
    inputs.forEach(input=>input.disabled=true);
    try {
      await fn();
      dialog.close();
    } catch (e) {
      inputs.forEach(input=>input.disabled=false);
      error.textContent=e?.message || tr('未保存，请重试。','Could not save. Try again.');
    } finally {
      busy=false;
    }
  }
  if (editing) form.querySelector('[data-trash]').onclick=()=>{
    if (confirm(tr('确定删除这条记录？','Delete this record?'))) persist(()=>remove(item.id));
  };
  form.onsubmit = event => {
    event.preventDefault();
    const value = Object.fromEntries([...new FormData(form)].map(([k,v])=>[k,v.trim()]));
    if (editing) value.id=item.id;
    if (!value.title) {
      error.textContent=tr('请填写标题。','Enter a title.');
      form.elements.title.focus();
      return;
    }
    const keys=tool==='marketing'?['reach','converted']:tool==='flywheel'?['n1','n2','n3']:[];
    const nums=keys.map(k=>value[k]).filter(filled).map(Number);
    if (nums.some((n,i)=>i>0 && n>nums[i-1]) || (tool==='flywheel' && nums.includes(0) && Number(value.n4)>0)) {
      error.textContent=tr('同一批用户的后续人数不能多于上一步。','A later step cannot have more users from the same cohort.');
      return;
    }
    if (tool==='calendar' && !/^[1-9]\d{3}-\d\d-\d\d$/.test(value.date)) {
      error.textContent=tr('请检查年份。','Check the year.');
      return;
    }
    const previous = selection.get(project.instance);
    if (tool==='calendar') selection.set(project.instance, value.date);
    persist(async()=>{
      try { await save(value) }
      catch (e) {
        if (tool==='calendar') selection.set(project.instance,previous);
        throw e;
      }
    });
  };
  dialog.showModal();
}


function calendar(panel, ctx, add) {
  const {records,project}=ctx;
  const today=dayKey(new Date());
  const selected=selection.get(project.instance) || today.slice(0,7);
  const month=selected.slice(0,7);
  const [year,index]=month.split('-').map(Number);
  const first = new Date(year,index-1,1);
  const months = [...new Set([month,...records.map(p=>String(p.date).slice(0,7))])]
    .filter(key=>/^[1-9]\d{3}-(0[1-9]|1[0-2])$/.test(key)).sort();
  const monthLabel = key => {
    const [year,m]=key.split('-').map(Number);
    return new Date(year,m-1,1).toLocaleDateString(language,{year:'numeric',month:'long'});
  };
  const picker = months.length<2 ? `<h3>${monthLabel(month)}</h3>` :
    `<select aria-label="${tr('跳至有安排的月份','Jump to a month with posts')}" class="gr-month">
    ${options(Object.fromEntries(months.map(key=>[key,monthLabel(key)])),month)}</select>`;
  const items = records.filter(p=>String(p.date).slice(0,7)===month)
    .sort((a,b)=>String(a.date).localeCompare(String(b.date)));
  const agenda=items.filter(p=>String(p.date).startsWith(selected));
  const byDate=new Map();
  for (const post of items) {
    if (!byDate.has(post.date)) byDate.set(post.date,[]);
    byDate.get(post.date).push(post);
  }
  const dayName = tr(['一','二','三','四','五','六','日'],['Mon','Tue','Wed','Thu','Fri','Sat','Sun']);
  const buttons=Array.from({length:new Date(year,index,0).getDate()},(_,i)=>{
    const date=month+'-'+pad(i+1);
    const posts=byDate.get(date) || [];
    const markers = posts.slice(0,3).map(p=>`<i class="gr-dot gr-${html(p.status)}"></i>`).join('');
    return `<button type="button" data-day="${date}" aria-label="${date} · ${posts.length} ${tr('条','posts')}"
      aria-pressed="${selected===date}" ${date===today?'aria-current="date"':''}
      ${i===0?`style="grid-column-start:${(first.getDay()+6)%7+1}"`:''}>${i+1}<span>${markers}</span></button>`;
  }).join('');
  const counts=Object.entries(stages).map(([key,label])=>
    `<span><i class="gr-dot gr-${key}"></i> ${label} ${items.filter(p=>p.status===key).length}</span>`).join('');
  const posts=agenda.map((p,i)=>`<article class="gr-post">
    <div class="gr-row"><b>${html(String(p.date).slice(5))} · ${html(p.channel)||tr('平台待定','Platform open')}</b>
      <span><i class="gr-dot gr-${html(p.status)}"></i> ${html(stages[p.status])}</span>
      ${p.body ? `<button type="button" data-clip="${i}">${tr('复制文案','Copy')}</button>` : ''}
      <button type="button" data-index="${i}">${tr('编辑','Edit')}</button></div>
    <h3>${html(p.title)}</h3>
    ${p.body?`<p>${html(p.body)}</p>`:''}
    ${p.action?`<p>${tr('期待的行动','Reader action')} · ${html(p.action)}</p>`:''}
    ${p.result?`<div class="gr-next">${html(p.result)}</div>`:''}
  </article>`).join('');
  panel.innerHTML=`<div class="gr-calendar">
    <div>
      <div class="gr-row">${picker}
        <button type="button" data-shift="-1" aria-label="${tr('上个月','Previous month')}" ${month==='1000-01'?'disabled':''}>‹</button>
        <button type="button" data-now>${tr('今天','Today')}</button>
        <button type="button" data-shift="1" aria-label="${tr('下个月','Next month')}" ${month==='9999-12'?'disabled':''}>›</button></div>
      <div class="gr-grid">${dayName.map(n=>`<span>${n}</span>`).join('')}${buttons}</div>
      <div class="gr-legend">${counts}</div>
    </div>
    <div>
      <div class="gr-row"><h3>${selected===month?tr('本月内容','Monthly plan'):html(selected)}</h3>
        ${selected===month?'':`<button type="button" data-month>${tr('整月','All days')}</button>`}
        <button type="button" class="gr-add" data-new>＋ ${tr('新增内容','Add post')}</button></div>
      <p class="gr-hint">${tr('仅在本地排期，发布后可手动记录效果。','Plan locally and record results after publishing.')}</p>
      ${posts || `<p class="gr-empty">${tr('还没有安排内容','No posts planned')}</p>`}
    </div></div>`;
  const go=key=>{
    selection.set(project.instance,key);
    calendar(panel,ctx,add);
  };
  panel.querySelectorAll('[data-shift]').forEach(b=>b.onclick=()=>go(dayKey(new Date(year,index-1+Number(b.dataset.shift),1)).slice(0,7)));
  const jump=panel.querySelector('.gr-month');
  if (jump) jump.onchange=()=>go(jump.value);
  panel.querySelector('[data-now]').onclick=()=>go(today);
  const reset=panel.querySelector('[data-month]');
  if (reset) reset.onclick=()=>go(month);
  panel.querySelectorAll('[data-day]').forEach(b=>b.onclick=()=>{
    go(selected===b.dataset.day ? month : b.dataset.day);
    panel.querySelector(`[data-day="${b.dataset.day}"]`).focus({preventScroll:true});
  });
  panel.querySelectorAll('[data-index]').forEach(b=>b.onclick=()=>editor(panel,ctx,agenda[b.dataset.index]));
  panel.querySelectorAll('[data-clip]').forEach(b=>b.onclick=async()=>{
    try {
      await navigator.clipboard.writeText(agenda[b.dataset.clip].body);
      b.textContent=tr('已复制','Copied');
      setTimeout(()=>{ b.textContent=tr('复制文案','Copy') },1600);
    } catch {
      b.textContent=tr('请手动复制','Select and copy');
    }
  });
  panel.querySelector('[data-new]').onclick=()=>add(selected!==month?selected:(today.startsWith(month)?today:month+'-01'));
}

export function renderGrowth(root,ctx) {
  const {tool,project,records}=ctx;
  root.innerHTML='<div class="gr-tools"></div>';
  const panel=root.firstElementChild;
  const initial=seed(project,tool);
  const add=date=>editor(panel,ctx,date?{...initial,date}:initial);
  if (tool==='calendar') return calendar(panel,ctx,add);
  const draft=!records.length;
  const prefilled=Object.values(initial).some(Boolean);
  const heading=draft ? (prefilled ? tr('根据项目资料预填，保存后才会记入。','Prefilled from project details. Save to keep it.') :
      tr('从第一个想验证的想法开始。','Start with an idea to test.')) :
    tool==='marketing' ? tr('每个获客渠道单独记录，按同一周期比较转化率。','Track channels separately and compare rates over the same period.') :
    tr('第 4 步显示每位分享者带来的平均新增人数。新用户从第 1 步开始下一轮。','Step 4 shows new users per sharer. Each new user starts the next cycle.');
  panel.innerHTML=`<div class="gr-row"><p>${heading}</p>
    <button type="button" class="gr-add" data-new>＋ ${tr('新增','New ')}${names[tool]}</button></div>
    ${(draft?[initial]:records).map((p,i)=>`<article class="gr-card">
      ${draft?'':`<div class="gr-row"><h3>${html(p.title)}</h3><button type="button" data-index="${i}">${tr('编辑','Edit')}</button></div>`}
      ${flow(p,tool)}
    </article>`).join('')}`;
  panel.querySelector('[data-new]').onclick=()=>add();
  panel.querySelectorAll('[data-index]').forEach(b=>b.onclick=()=>editor(panel,ctx,records[b.dataset.index]));
}
