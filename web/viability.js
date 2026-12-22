import {html,options} from './common.js';
import {tr} from './i18n.js';
import {money,periodValues} from './ledger.js';

const months = [0,1,2,3,4,5];
const number = n=>n.toLocaleString('en-US');
// Monetary results use integer cents. Missing amounts never carry forward as zeros.
const cents = raw=>/^-?\d{1,10}(\.\d{1,2})?$/.test(raw)?Math.round(Number(raw)*100):null;
const caption = text=>`<p class="vb-note">${text}</p>`;
const metric = (label,value,risk=false)=>`<div><span>${label}</span><strong class="${risk?'vb-risk':''}">${value}</strong></div>`;
const button = (key,label)=>`<button type="button" data-vb="${key}">${label}</button>`;
const submit = label=>`<button type="submit" class="primary">${label}</button>`;
const action = (root,key,handler)=>root.querySelector(`[data-vb="${key}"]`)?.addEventListener('click',handler);
const field = (key,label,value,attrs='')=>`<label><span>${label}</span><input name="${key}" value="${html(value)}" ${attrs}></label>`;
const numeric = (key,label,value,attrs='min="0" step="0.01" max="9999999999.99"') =>
  field(key,label,value,`type="number" inputmode="decimal" placeholder="—" ${attrs}`);
const statusNames = {pending:tr('待核对','Pending'), blocked:tr('受阻','Blocked'),pass:tr('已通过','Passed'),skip:tr('不适用','Not applicable')};

export function viabilitySamples(tool) {
  if (tool==='unit') return [{id:'fincase',currency:'CNY',price:'49',refund:'3.33',fee:'0',delivery:'5',acquire:'15',fixed:'360',volume:'180'}];
  if (tool==='cashflow') return [{id:'flowcase',currency:'CNY',start:'2026-12',opening:'3800',
    in0:'5000',in1:'4200',in2:'5800',in3:'7200',in4:'8500',in5:'9700',
    out0:'6100',out1:'7300',out2:'5000',out3:'4700',out4:'4800',out5:'5300'}];
  if (tool!=='readiness') return [];
  const defaults = new Map(releaseChecks({kind:'desktop'}));
  return [
    ['product','pass',tr('已用 120 张照片完成离线排版与打印导出。','120 photos laid out and exported for print offline.')],
    ['channel','blocked',tr('官网缺少高清样张，需补上可下载的示例。','Add a downloadable HD sample to the homepage.')],
    ['access','pass',tr('已走通测试订单、激活和退款。','Test order, activation and refund completed.')],
    ['rights','pass',tr('已核对样册照片授权与本地存储说明。','Checked photo permissions and local storage disclosure.')],
    ['support','pending',tr('待检查旧版本的画册能否恢复。','Verify recovery of albums from earlier versions.')],
  ].map(([slot,state,note],i)=>({id:'check'+(i+1),slot,title:defaults.get(slot),state,note}));
}

function bindWrite(form,{save,remove,say},build,id) {
  async function run(write) {
    if (form.getAttribute('aria-busy')==='true') return;
    const controls=form.querySelectorAll('button,input,select,textarea');
    form.setAttribute('aria-busy','true');
    controls.forEach(c=>c.disabled=true);
    try {await write();}
    catch (e) {
      const message=e?.message || tr('未保存，请重试。','Could not save. Please retry.');
      form.querySelector('[role=alert]').textContent=message;
      say?.(message);
    } finally {
      controls.forEach(c=>c.disabled=false);
      form.removeAttribute('aria-busy');
    }
  }
  form.onsubmit=event=>{
    event.preventDefault();
    const item=build(new FormData(form));
    if (id) item.id=id;
    run(()=>save(item));
  };
  action(form,'delete',()=>{
    if(confirm(tr('删除这条记录？','Delete this record?'))) run(()=>remove(id));
  });
}

function reference(project,currency,unit) {
  const today=new Date();
  const day=new Date(today-today.getTimezoneOffset()*60000).toISOString().slice(0,10);
  const p=(project.journey?.periods || []).filter(r=>r.currency===currency && r.end<=day).sort((a,b)=>b.end.localeCompare(a.end))[0];
  if(!p) return {markup:''};
  const {gross,buyers,refunds,marketing,costs}=periodValues(p);
  const values={};
  if(buyers && marketing!=null) values.acquire=String(Math.round(marketing/buyers)/100);
  if(gross && refunds!=null && refunds<=gross) values.refund=String(Math.round(refunds/gross*10000)/100);
  const list=[[gross,tr('销售','Sales')],[marketing,tr('获客投入','Acquisition')],[costs,tr('其他支出','Other costs')]]
    .filter(([v])=>v!=null).map(([v,k])=>k+' '+money(v));
  if(!list.length) return {markup:''};
  const use=unit && Object.keys(values).length;
  const description=use ? [
    values.acquire && tr('每位付费用户获客支出 ','Spend per paying user ')+values.acquire,
    values.refund && tr('退款占比 ','Refund share ')+values.refund+'%',
  ].filter(Boolean).join(' · ') : '';
  return {values,markup:`<div class="vb-ref">
    <div>${tr('经营记录','Operating record')} · ${html(p.start)} – ${html(p.end)} · ${html(currency)}
    ${caption(list.join(' · '))}${description?caption(description):''}</div>
    ${use ? button('use',tr('按每人一件试算','Apply as one unit per buyer')) : ''}
    ${unit ? '' : caption(tr('销售与到账可能跨月，请按预计到账日填写。','Enter cash in the month you expect to receive it.'))}</div>`};
}

const unitLabels={
  price:tr('售价 / 件','Price per unit'),refund:tr('退款占销售额 %','Refunds % of sales'),
  fee:tr('渠道费占销售额 %','Fees % of sales'),delivery:tr('交付成本 / 件','Fulfillment per unit'),
  acquire:tr('获客支出 / 件','Acquisition per unit'),volume:tr('月销量（件）','Units per month'),
  fixed:tr('月固定成本','Fixed costs per month'),
};
function unitsForm(record) {
  return `<div class="vb-fields">${Object.entries(unitLabels).map(([key,label])=>{
    const attrs=key==='volume' ? 'min="0" step="1" max="99999999"' :
      ['refund','fee'].includes(key) ? 'min="0" max="100" step="0.01"' : undefined;
    return numeric(key,label,record[key],attrs);
  }).join('')}</div>`;
}

function unitResult(data) {
  const [price,refund,fee,delivery,acquire,fixed]=['price','refund','fee','delivery','acquire','fixed'].map(k=>cents(data.get(k)));
  const volume=/^\d{1,8}$/.test(data.get('volume')) ? Number(data.get('volume')) : null;
  const missing=[price,refund,fee,delivery,acquire].includes(null);
  const deductions=missing ? null : Math.round(price*(fee+refund)/10000);
  const margin=missing ? null : price-deductions-delivery-acquire;
  const monthly=[margin,volume,fixed].includes(null)?null:margin*volume-fixed;
  const breakeven=margin==null || fixed==null ? '—' : margin>0 ? number(Math.ceil(fixed/margin)) :
    margin===0 && fixed===0 ? '0' : tr('无法回本','Unreachable');
  const parts=[[tr('退款与渠道费','Refunds & fees'),deductions,'fee'],[tr('交付','Delivery'),delivery,'delivery'],
    [tr('获客','Acquisition'),acquire,'acquire'],[tr('单件贡献','Contribution'),margin,'pass']];
  const base=price-Math.min(0,margin);
  const chart=missing?'':`<div class="vb-strip" aria-hidden="true">${parts.map(([,v,key])=>v>0 ?
    `<i class="vb-${key}" style="width:${100*v/base}%"></i>`:'').join('')}</div>
    <div class="vb-legend">${parts.map(([name,v,key])=>`<span><i class="vb-${key}"></i>${name} ${money(v)}</span>`).join('')}</div>`;
  let advice=tr('先填写单件售价、退款、渠道费、交付和获客成本。','Enter price, refunds, fees, fulfillment and acquisition.');
  if (!missing) {
    if (margin<=0) advice=tr('每件无正贡献。增加销量无法改善结果，请调整价格或成本。','Each sale adds zero or less. Review price or costs.');
    else if (fixed==null || volume==null) advice=tr('补充月销量与固定成本即可估算月结余。','Add monthly volume and fixed costs for a monthly estimate.');
    else if (monthly<0) advice=tr('距覆盖固定成本还差 ','Additional sales to break even · ')+number(Math.ceil(-monthly/margin))+tr(' 件。',' units.');
    else advice=tr('预计可以覆盖当月固定成本。','Projected contribution covers monthly fixed costs.');
  }
  return `<div class="vb-stats">
    ${metric(tr('单件贡献','Contribution / unit'),money(margin),margin<0)}
    ${metric(tr('贡献率','Margin'),price && margin!=null ? (100*margin/price).toFixed(1)+'%' : '—')}
    ${metric(tr('月保本销量','Break-even units / mo'),breakeven)}
    ${metric(tr('预计月结余','Monthly surplus'),Number.isSafeInteger(monthly)||monthly==null ? money(monthly) : tr('超出范围','Out of range'),monthly<0)}
    </div>${chart}<p class="vb-advice">${advice}</p>`;
}

function cashForm(record) {
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}`;
  return `<div class="vb-fields">
    ${field('start',tr('起始月','Start month'),record.start||today,'type="month" required min="1900-01" max="9999-07" pattern="[0-9]{4}-(0[1-9]|1[0-2])"')}
    ${numeric('opening',tr('期初现金','Opening cash'),record.opening,'step="0.01" min="-9999999999.99" max="9999999999.99"')}
    <div>${button('copy',tr('用首月收支补齐空白','Fill gaps from month one'))}</div>
    </div>
    <div class="vb-cash">${months.map(i=>`<div class="vb-month">
      <b data-month></b>
      ${numeric('in'+i,tr('到账','Inflow'),record['in'+i])}
      ${numeric('out'+i,tr('支出','Outflow'),record['out'+i])}
      <div><span>${tr('月末现金','Closing cash')}</span><strong data-close></strong></div>
    </div>`).join('')}</div>`;
}

function cashResult(form,data) {
  const [year,month] = data.get('start').split('-').map(Number);
  const names = months.map(i=>{
    const m = month-1+i;
    return year && month ? `${year+Math.floor(m/12)}-${String(m%12+1).padStart(2,'0')}` : '—';
  });
  const initial = cents(data.get('opening'));
  let balance = initial;
  const closing = months.map(i=>{
    const income = cents(data.get('in'+i)), expense = cents(data.get('out'+i));
    balance = [balance,income,expense].includes(null) ? null : balance+income-expense;
    return balance;
  });
  form.querySelectorAll('.vb-month').forEach((row,i)=>{
    row.querySelector('b').textContent = names[i];
    row.querySelectorAll('input').forEach(input => input.setAttribute('aria-label', names[i]+' '+input.labels[0].textContent));
    const output = row.querySelector('[data-close]');
    output.textContent = money(closing[i]);
    output.classList.toggle('vb-risk',closing[i]<0);
  });
  const balances = [initial,...closing].filter(v=>v!=null);
  const high = Math.max(0,...balances), low = Math.min(0,...balances);
  const range = high-low || 1;
  const firstGap = closing.findIndex(v=>v<0);
  const firstBlank = closing.indexOf(null);
  const gap = initial<0 ? tr('期初','Opening') : firstGap>=0 ? names[firstGap] : firstBlank>=0 ? '—' : tr('无','None');
  const tips = firstBlank>=0 ? tr('补齐期初现金和缺失月份的收支后，才能推算后续月份。','Complete opening cash and missing flows to project later months.') :
    low<0 ? tr('检查回款时间和大额支出，优先填补现金缺口。','Review collection dates and large payments to cover the gap.') :
      tr('预计月末现金均不为负，请留意月内付款时间。','All projected closing balances are nonnegative. Check payment timing within the month.');
  const graph = balances.length ? `<div class="vb-graph" aria-hidden="true">
    ${[initial,...closing].map((v,i)=>`<div>
      <div class="vb-axis" style="--zero:${-low/range*100}%">
      ${v ? `<i class="vb-${v<0?'blocked':'pass'}" style="bottom:${(Math.min(v,0)-low)*100/range}%;height:${Math.abs(v)*100/range}%"></i>`:v===null?'—':''}
      </div>${i ? names[i-1].slice(5)+tr('月','') : tr('期初','Start')}</div>`).join('')}
    </div>` : '';
  return `<div class="vb-stats">
    ${metric(tr('第 6 个月末现金','Month 6 balance'),money(closing[5]),closing[5]<0)}
    ${metric(tr('首次现金不足','First shortfall'),gap,low<0)}
    ${metric(tr('已填期间最大缺口','Peak known gap'),money(balances.length?-low || 0:null),low<0)}
    </div>${graph}<p class="vb-advice">${tips}</p>`;
}

function projection(root,ctx) {
  const {tool,records,project} = ctx;
  const plan = project.profile?.business || {};
  const unit = tool==='unit';
  const saved = records[0];
  const currency = saved?.currency || plan.currency || project.journey?.periods?.[0]?.currency || '';
  const currencyField = currency ? '' : field('currency', tr('币种代码','Currency code'), '',
    'maxlength="3" required pattern="[a-zA-Z]{3}" placeholder="CNY / USD"');
  const record = saved || {price:cents(plan.price)>0 ? plan.price : ''};
  const source = currency ? reference(project,currency,unit) : {markup:''};
  const origin = unit && !saved && record.price ? caption(tr('售价来自项目计划，可直接调整。','Price starts from the project plan.')) : '';
  root.innerHTML = `<form class="vb-form">
    <div class="vb-summary">
      <div class="vb-head"><h3>${unit ? tr('每卖一件能留下多少？','What does each sale contribute?') : tr('未来六个月现金够用吗？','Will cash cover the next six months?')}</h3>
      <span>${currency ? html(currency)+' · ' : ''}${tr('试算，不计入实收','Projection only')}</span></div>
      <div data-result aria-live="polite"></div>
    </div>
    <div class="vb-body">
      ${source.markup}${origin}
      ${currencyField ? '<div class="vb-fields">'+currencyField+'</div>' : ''}
      ${unit ? unitsForm(record) : cashForm(record)}
      ${caption(tr('空白表示未知，无支出请填 0。','Leave unknowns blank. Enter 0 for no cost.')+' '+(unit ? tr('退款和渠道费按售价合计扣减，月结余仅扣已列成本。','Refunds and fees apply to the full price. Surplus includes listed costs only.') : ''))}
      <div class="vb-actions">${submit(tr('保存试算','Save projection'))}${button('revert',tr('撤销修改','Revert edits'))}
        ${saved?.id ? button('delete',tr('删除试算','Delete projection')) : ''}<span role="alert"></span></div>
    </div></form>`;
  const form = root.querySelector('form');
  const refresh = ()=>{
    const data = new FormData(form);
    const invalid = [...form.querySelectorAll('input:not([name="currency"])')].some(input => {
      if (input.type==='number' && input.value && input.validity.valid) {
        data.set(input.name,String(input.valueAsNumber));
      }
      return !input.validity.valid;
    });
    if (invalid && !unit) form.querySelectorAll('[data-close]').forEach(node=>node.textContent='—');
    form.querySelector('[data-result]').innerHTML = invalid ? caption(tr('请检查输入的范围与小数位。','Check ranges and decimal places.')) :
      (unit ? unitResult(data) : cashResult(form,data));
  };
  form.oninput = refresh;
  action(form,'revert',()=>{form.reset(); refresh();});
  action(form,'use',()=>{
    for (const [key,value] of Object.entries(source.values)) form.elements[key].value=value;
    refresh();
  });
  action(form,'copy',()=>{
    for (const key of ['in','out']) for (let i=1;i<months.length;i++) {
      const el = form.elements[key+i];
      if (!el.value && el.validity.valid) el.value = form.elements[key+0].value;
    }
    refresh();
  });
  bindWrite(form,ctx,data=>{
    for (const input of form.querySelectorAll('input[type="number"]')) {
      if (input.value) data.set(input.name,String(input.valueAsNumber));
    }
    return {...Object.fromEntries(data),currency:currency || data.get('currency').toUpperCase()};
  },saved?.id);
  refresh();
}

function releaseChecks(project) {
  const free = ['open_source','internal'].includes(project.kind);
  return [
    ['product',project.kind==='game' ? tr('安装、开局、存档与读档可用','Install, start, save and resume work') : tr('新用户可独立完成一次核心操作','First-time users can finish the core task')],
    ['channel',tr('发布渠道、介绍与下载入口已核对','Listing, release channel and download verified')],
    ['access',free ? tr('访问权限与使用许可已确认','Access and licensing confirmed') : tr('定价、支付、交付与退款已验证','Pricing, checkout, delivery and refunds verified')],
    ['rights',tr('素材授权与数据使用说明已核对','Asset rights and data disclosures checked')],
    ['support',tr('故障反馈入口、备份与回退方案可用','Support, backups and rollback ready')],
  ];
}

function readiness(root,ctx) {
  const {project,records} = ctx;
  const checks = releaseChecks(project).map(([slot,title])=>{
    const row = records.find(rec=>rec.slot===slot);
    return {slot,state:'pending',...row,title:row?.title || title};
  });
  checks.push(...records.filter(row=>!checks.some(c=>c.slot===row.slot)));
  const count = key=>checks.filter(item=>item.state===key).length;
  const active = checks.length-count('skip');
  const ratio = active ? Math.floor(count('pass')*100/active)+'%' : '—';
  const next = checks.find(item=>item.state==='blocked') || checks.find(item=>item.state==='pending');
  const blocked = Object.values(project.journey?.steps || {}).filter(step=>step?.state==='blocked');
  const channels = project.profile?.business?.channels;
  const lead = next ? tr('优先核对 · ','Check next · ')+html(next.title) : active ?
    tr('检查已完成，发布仍需你决定。','Checks complete. Release is your decision.') :
    tr('尚无适用检查项。','No applicable checks yet.');
  root.innerHTML = `<div class="vb-summary">
    <div class="vb-head"><h3>${tr('发布准备度','Launch readiness')} · ${ratio}</h3>
      <span>${count('pass')} / ${active} ${tr('项通过，不含不适用项','applicable checks passed')}</span></div>
    <div class="vb-strip vb-progress" aria-hidden="true">${checks.map(item=>`<i class="vb-${html(item.state)}"></i>`).join('')}</div>
    <div class="vb-legend">${['pass','blocked','pending','skip'].map(k=>`<span><i class="vb-${k}"></i>${statusNames[k]} ${count(k)}</span>`).join('')}</div>
    <p class="vb-advice">${lead}</p></div>
    <div class="vb-body">
    <div class="vb-head"><h3>${tr('发布检查项','Release checklist')}</h3>${button('add',tr('新增检查项','Add check'))}</div>
    ${channels ? caption(tr('计划渠道 · ','Planned channels · ')+html(channels)) : ''}
    ${blocked.map(item=>caption(tr('商业路径受阻 · ','Journey blocker · ')+html(item.action || item.evidence || tr('待核对','Pending')))).join('')}
    <div data-new></div>
    <div class="vb-checklist">${checks.map((item,i)=>`<div class="vb-check">
      <div><span class="vb-state vb-${html(item.state)}">${statusNames[item.state] || statusNames.pending}</span>
      <div><b>${html(item.title)}</b>${item.note?caption(html(item.note)):''}</div>
      ${button('edit'+i,item.id ? tr('编辑','Edit') : tr('核对','Review'))}</div>
      <div data-editor></div></div>`).join('')}</div></div>`;
  function edit(item,host,trigger) {
    if (root.querySelector('form')) {
      const existing = root.querySelector('form');
      existing.querySelector('[role=alert]').textContent = tr('请先保存或取消本次编辑。','Save or cancel this edit first.');
      existing.querySelector('input').focus();
      return;
    }
    host.innerHTML = `<form class="vb-editor">
      ${field('title',tr('检查项','Check'),item.title,'maxlength="180" required pattern=".*\\S.*"')}
      <label>${tr('状态','Status')}<select name="state">${options(statusNames,item.state)}</select></label>
      <label class="vb-wide">${tr('验收依据、阻碍或跳过原因（待核对时选填）','Evidence, blocker or reason to skip (optional when pending)')}
      <textarea rows="2" name="note" maxlength="1500">${html(item.note)}</textarea></label>
      <div class="vb-actions vb-wide">${submit(tr('保存','Save'))}${button('cancel',tr('取消','Cancel'))}
      ${item.id && !item.slot ? button('delete',tr('删除','Delete')) : ''}<span role="alert"></span></div></form>`;
    const form = host.querySelector('form');
    form.elements.title.focus();
    const validate = ()=>{
      const note = form.elements.note;
      note.required = form.elements.state.value!=='pending';
      note.setCustomValidity(note.required && !note.value.trim() ? tr('请记录核对依据或原因。','Enter evidence or a reason.') : '');
    };
    validate();
    form.oninput = validate;
    action(form,'cancel',()=>{host.replaceChildren();trigger.focus();});
    bindWrite(form,ctx,data=>({slot:item.slot || '',title:data.get('title').trim(),note:data.get('note').trim(),state:data.get('state')}),item.id);
  }
  action(root,'add',event=>edit({state:'pending'},root.querySelector('[data-new]'),event.currentTarget));
  root.querySelectorAll('[data-editor]').forEach((host,i)=>action(root,'edit'+i,event=>edit(checks[i],host,event.currentTarget)));
}

export function renderViability(root, ctx) {
  root.innerHTML = `<div class="vb-tools"></div>`;
  const panel = root.firstElementChild;
  if (ctx.tool==='readiness') readiness(panel,ctx);
  else projection(panel,ctx);
}
