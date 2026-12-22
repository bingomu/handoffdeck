// The tour reuses the product renderers without booting board.js, hub.js,
// analytics polling or any dispatch/edit API. All state lives in this page.
import { isEnglish, tr } from './i18n.js';
import {createTools} from './tools.js';
import { html } from './common.js';
import { createEconomics } from './economics.js';
import { decisionBrief, dependencyMap } from './hub.decisions.js';
import { createLab } from './hub.returns.js';
import { strategyMap } from './mind.js';
import { whiteboard } from './whiteboard.js';
import { sample, periods, projects, reports, effort, plan, states, owners, tasks, notes, architecture } from './showcase.data.js';

const $ = selector => document.querySelector(selector);
const pages = {
  analytics:[tr('数据分析','Analytics'),tr('试着切换经营周期，对比 9 月亏损与 11 月盈利。下方还可以试算新定价。','Compare a loss in September with a profit in November. Try a different price below.')],
  plan:[tr('今日重点与依赖','Focus & dependencies'),tr('11 月付费人数增加，付费占比却下降。点「确认高清试看的范围」，推演拍板后能推进哪些任务。','The buyer ratio fell in November. Select the HD preview decision and simulate acceptance.')],
  returns:[tr('投入产出','Returns'),tr('点击气泡，对比 9–11 月的投入与销售。另两个项目仅作模拟对照。','Select a bubble to compare hours with sales for Sep–Nov. Two other projects provide fictional benchmarks.')],
  scenario:[tr('资源推演','Resources'),tr('试试「集中投入」或拖动「手动权重」，看本周目标差多少。三个项目均为虚构。','Try Focus or adjust Weights to see the sales gap. All three projects are fictional.')],
  mind:[tr('战略导图','Strategy'),tr('点开「产品与目标」，看付费占比怎样影响下个版本。','Explore Product & OKRs to see how conversion guides the next version.')],
  notes:[tr('创意白板','Idea board'),tr('点开便签阅读，或点右上角的连线按钮，再选另一张便签。','Open a note or use its upper-right link control and pick another card.')],
  canvas:[tr('商业工具','Business tools'),tr('切换分类，试试获客、实验、现金流和发布检查。修改只在本页保留。','Explore acquisition, experiments, cash flow and release checks. Changes stay on this page.')],
  diagram:[tr('系统架构','Architecture'),tr('选择「高清试看」，看看它依赖哪些模块。这里展示的是虚构的源文件。','Select HD preview to inspect its dependencies. All source files here are fictional.')],
};
const sections = [
  [tr('经营决策','Business'), ['analytics','canvas','returns','scenario']],
  [tr('项目协作','Workspace'), ['plan','mind','notes','diagram']],
];
// Preserve the guided tour order independently of the navigation groups.
const keys = Object.keys(pages);
let page, toastTimer;
const language = isEnglish ? 'en' : 'zh';
document.documentElement.lang = isEnglish ? 'en' : 'zh-CN';
const themeDialog = $('#themeDialog');
window.handoffDeckAppearance(themeDialog, tr);
themeDialog.querySelector('legend').id = 'themeLabel';
themeDialog.querySelector('button').ariaLabel = tr('关闭', 'Close');
$('#demoTheme').ariaLabel = $('#demoTheme').title = tr('外观', 'Appearance');
$('#demoTheme').onclick = () => themeDialog.showModal();
$('#home').href = '/?lang=' + language;
$('#badge').textContent = tr('模拟项目','Demo project');
$('#notice').textContent = tr('全为虚构数据，不写入项目、不派工','Fictional data. No project changes or dispatch.');
$('#reset').textContent = tr('重置演示','Reset demo');
$('#reset').onclick = () => {
  history.replaceState(null,'','?lang=' + language + '#' + page);
  window.scrollTo(0,0);
  location.reload();
};
$('h1').textContent = sample.project;
$('#description').textContent = sample.profile.summary + tr('  买断价 ¥49，11 月销售目标 ¥10,000。','  ¥49 per license, ¥10,000 sales goal for November.');
$('nav').setAttribute('aria-label',tr('模拟项目导览','Demo navigation'));
$('nav').innerHTML = sections.map(([group,items])=>`<div><strong>${group}</strong>${items.map(k=>`<a href="#${k}" data-page="${k}">${pages[k][0]}</a>`).join('')}</div>`).join('');
$('.controls').prepend($('.return-top'));
$('#close').setAttribute('aria-label',tr('关闭','Close'));
const say = msg => {
  $('#toast').textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(()=>$('#toast').textContent = '',2500);
};
const reader = $('#reader');
function read(title,text,color) {
  if (color) {
    reader.classList.add('note-preview');
    reader.style.setProperty('--note-color',color);
    reader.addEventListener('close',()=>{
      reader.classList.remove('note-preview');
      reader.style.removeProperty('--note-color');
    },{once:true});
  }
  $('#modalTitle').textContent = title;
  reader.querySelector('p').textContent = text;
  reader.showModal();
}

// Exercise the same change/input events as typing in the real calculators.
function setAmount(selector,value) {
  const input = $(selector);
  input.value = value;
  input.dispatchEvent(new Event('input',{bubbles:true}));
}
const recommendations = [
  tr('11 月付费人数与首次生成画册人数的比值从 8% 降到 6%。可以先提供高清试看，观察付费变化。','6 buyers per 100 first album creators in November, down from 8 in October. Test an HD preview.'),
  tr('10 月首次生成画册的人数比 9 月翻倍，检查哪些引导值得保留。','First album creators doubled in October. Check which onboarding changes to retain.'),
  tr('9 月扣除退款和获客投入后仅余 448 元，未覆盖其他支出。先缩小投放范围。','In September, ¥448 remained after refunds and acquisition, below other costs. Narrow the campaign.'),
];
const economics = createEconomics($('#sampleAnalytics'),showPeriod);
function showPeriod(i) {
  $('#sampleAnalytics').innerHTML = economics(sample, periods, i)
    + `<div class="insight-next"><span>${recommendations[i]}</span></div>`;
  $('.eco-model').open = true;
}
showPeriod(0);
for (const [key,n] of Object.entries({quantity:200,cost:7,fixed:3900})) setAmount(`[data-eco-field="${key}"]`,n);

const steps = new Map(tasks.map(t=>[t.id,t]));
const successors = new Map();
for (const task of tasks) for (const dependency of task.requires) {
  if (!successors.has(dependency.id)) successors.set(dependency.id,[]);
  successors.get(dependency.id).push(task);
}
const current = {id:tasks[1].id,open:true,simulate:false};
function pickTask(id,simulate=false) {
  Object.assign(current,{id,simulate});
  $('#map').innerHTML = dependencyMap(tasks,steps,successors,current,states,owners);
  $('#tasks').innerHTML = tasks.map(t=>`<li><button data-map-id="${t.id}" aria-pressed="${id===t.id}"><b>#${t.order} · ${html(t.title)}</b><span>${owners[t.owner]} · ${states[t.state]}</span></button></li>`).join('');
}
$('#todayFocus').innerHTML = decisionBrief(plan,true);
pickTask(current.id);
$('#map').onchange = e => {
  if (!e.target.matches('[data-map-pick]')) return;
  pickTask(e.target.value);
  $('[data-map-pick]').focus({preventScroll:true});
};

const lab = $('#decisionLab');
const renderLab = createLab(lab,reader,null,say,refreshLab,true);
let simulated = false;
function refreshLab() {
  if (!['returns','scenario'].includes(page)) return;
  renderLab(page,projects,reports,effort);
  if (page==='scenario' && !simulated) {
    simulated = true;
    setAmount('[data-plan=funds]',600);
    projects.forEach((p,i)=>setAmount(`[data-rate="${p.instance}"]`,[68,42,15][i]));
  }
}
let map, wall;
const noteMap = new Map(notes.map(n=>[n.id,n]));
function listNotes() {
  wall.show(sample,noteMap,notes);
}
function showNotes() {
  if (wall) return;
  wall = whiteboard($('#noteWall'),document.createElement('button'),{
    say,ink:n=>n.color,records:steps,states,listNotes,
    preview:{edges:[['note0','note2'],['note2','note3'],['note3','note5']]},
  });
  listNotes();
}
function showMind() {
  if (map) return;
  map = strategyMap($('#homeView'));
  map.show(sample);
  const button = $('[data-mind]');
  if (button.ariaExpanded!=='true') button.click();
}

// Feed only the fixed, bundled model to the same renderer as the live diagram.
// A sandboxed frame can report its size but cannot inspect the parent.
window.addEventListener('message',({source,data})=>{
  const frame = $('#sampleDiagram iframe');
  if (frame && source===frame.contentWindow && data?.type==='hd-arch-height' &&
      Number.isFinite(data.height) && data.height>0 && data.height<5000) frame.style.height = (data.height+3)+'px';
});
async function showDiagram() {
  const container = $('#sampleDiagram');
  if (container.querySelector('iframe') || container.ariaBusy==='true') return;
  container.ariaBusy = 'true';
  container.textContent = tr('正在加载架构图…','Loading architecture…');
  try {
    const response = await fetch('./showcase.diagram.html',{credentials:'omit'});
    if (!response.ok) throw new Error();
    const template = await response.text();
    if (!template.includes('@@MODEL@@')) throw new Error();
    const frame = document.createElement('iframe');
    frame.title = pages.diagram[0];
    frame.sandbox = 'allow-scripts';
    frame.srcdoc = template.replaceAll('@@LANG@@',language).replaceAll('@@TITLE@@',sample.project)
      .replaceAll('@@PROGRESS@@',$('#badge').textContent).replace('@@MODEL@@',JSON.stringify(architecture));
    container.replaceChildren(frame);
  } catch {
    container.innerHTML = `<button data-retry>${tr('架构图加载失败，点击重试','Unable to load diagram. Retry')}</button>`;
  } finally {
    container.ariaBusy = 'false';
  }
}

$('main').addEventListener('click',event=>{
  const btn = event.target.closest('button');
  if (!btn) return;
  const d = btn.dataset;
  if (d.mapId || d.roadmap || d.open || d.view==='board' || d.mindStep) {
    pickTask(d.mapId || d.roadmap || d.open || tasks[1].id);
    if (page!=='plan') location.hash = 'plan';
    requestAnimationFrame(()=>{
      $('[data-map-pick]').focus({preventScroll:true});
      $('#map').scrollIntoView({block:'start'});
    });
  } else if ('simulate' in d) {
    pickTask(current.id,!current.simulate);
    $('[data-simulate]').focus({preventScroll:true});
  } else if (d.related) {
    const target = $(`#tasks [data-map-id="${current.id}"]`);
    target.focus();
    target.scrollIntoView({block:'center'});
  } else if (d.readNote) {
    const note = noteMap.get(d.readNote);
    read('#'+note.tags[0],note.body,note.color);
  } else if (d.visit==='analytics') {
    showPeriod(0);
    location.hash = 'analytics';
  } else if ('retry' in d) showDiagram();
  else if (d.lens || d.visit || d.view) location.hash = d.lens || d.visit || d.view;
});
const tour=createTools($('#sampleCanvas'),{preview:true, say, task:read});
tour.sync(sample);
function show() {
  const requested = location.hash.slice(1);
  page = keys.includes(requested) ? requested : keys[0];
  const next = keys[(keys.indexOf(page)+1)%keys.length];
  for (const link of document.querySelectorAll('[data-page]')) {
    if (link.dataset.page===page) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  $('#next').href = '#'+next;
  $('#next').textContent = pages[next][0]+' →';
  $('#guide').textContent = pages[page][1];
  document.title = pages[page][0]+' · '+sample.project+' · '+$('#badge').textContent+' · HandoffDeck';
  const target = {
    analytics:'sampleAnalytics', plan:'samplePlan', diagram:'sampleDiagram', canvas:'sampleCanvas',
    mind:'homeView', notes:'noteWall', returns:'decisionLab', scenario:'decisionLab',
  }[page];
  for (const el of document.querySelectorAll('main > section')) el.hidden = el.id!==target;
  tour.show(page==='canvas');
  if (page==='mind') showMind();
  if (page==='notes') showNotes();
  if (page==='diagram') showDiagram();
  refreshLab();
  window.scrollTo(0,0);
}
window.addEventListener('hashchange',show);
show();
