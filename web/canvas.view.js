import {tr} from './i18n.js';
import {exportAnalysis} from './canvas.export.js';

const icon=path=>`<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${path}"/></svg>`;
const expand=icon('M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5');
const collapse=icon('M9 4v5H4m16 0h-5V4M4 15h5v5m6 0v-5h5');
const photo=icon('M4 4h16v16H4zM4 16l5-5 4 4 3-3 4 4M16 8h.1');
const file=icon('M14 3H5v18h14V8l-5-5v5h5M9 12h6m-6 4h4');

export function canvasActions(full=false) {
  return `<div class="cv-actions">
    ${full?'':`<button type="button" data-cv-expand>${expand}${tr('全屏','Full screen')}</button>`}
    <button type="button" data-cv-export="png" title="${tr('导出 3840 像素宽的高清图片','Export a 3840 px wide image')}">${photo}${tr('高清 PNG','PNG')}</button>
    <button type="button" data-cv-export="pdf" title="${tr('导出 A4 横向单页 PDF','Export a single landscape A4 page')}">${file}PDF</button>
    <button type="button" data-cv-report title="${tr('一键导出摘要和全部五项分析的 PDF','Export the summary and all five analyses as a PDF')}">${icon('M8 3h13v14H8zM3 7v14h13M11 13v-2m3 2V7m3 6V9')}<span>${tr('完整报告','Full report')}</span> PDF</button>
    ${full?`<button type="button" data-cv-collapse autofocus>${collapse}${tr('退出全屏','Exit full screen')}</button>`:''}
  </div>`;
}

// Fit the contents, not a scaled screenshot. Normal cards keep their CSS sizes.
// Measure all cards together so resizing only takes a handful of layouts.
function fit(grid) {
  const copies=[...grid.querySelectorAll('.cv-copy,.cv-check')];
  for (const el of copies) {
    el.style.removeProperty('font-size');
    el.style.removeProperty('white-space');
  }
  const over=el=>el.parentElement.scrollHeight>el.parentElement.clientHeight ||
    el.scrollWidth>el.clientWidth;
  const long=copies.filter(over).map(el=>({el,lo:1,hi:parseFloat(getComputedStyle(el).fontSize)}));
  if (!long.length) return;
  for (const {el} of long) el.style.whiteSpace='normal';
  for (let i=0;i<7;i++) {
    for (const row of long) {
      row.size=(row.lo+row.hi)/2;
      row.el.style.fontSize=row.size+'px';
    }
    for (const row of long) row[over(row.el)?'hi':'lo']=row.size;
  }
  for (const {el,lo} of long) el.style.fontSize=lo+'px';
}

// Resolve the same CSS palette even when the active tab contains no cards.
function resolvePalette(body, cards) {
  const palette=document.createElement('div');
  palette.hidden=true;
  for (const card of cards) {
    const el=document.createElement('span');
    el.className='cv-cell cv-'+(card.layout || card.key);
    el.dataset.cvStatus=card.state || '';
    palette.append(el);
  }
  body.append(palette);
  try {
    cards.forEach((card,i)=>{
      const style=getComputedStyle(palette.children[i]);
      card.fill=style.getPropertyValue('--fill').trim();
      card.shade=style.getPropertyValue('--shade').trim();
      card.dot=style.getPropertyValue('--cv-dot').trim() || '#967452';
    });
  } finally {palette.remove();}
}

export function canvasView(body, {info, snapshot, targets, select, open, say}) {
  const panel=document.createElement('dialog');
  panel.className='cv-screen';
  panel.setAttribute('aria-labelledby','cv-screen-title');
  document.body.append(panel);
  let native=false, expanding=false, exporting=false;
  const anchor=document.createComment('target calculator');
  const resize=new ResizeObserver(()=>{
    const grid=panel.querySelector('.cv-grid');
    if (panel.open && grid) fit(grid);
  });
  function update() {
    if (!panel.open) return;
    const {name,tool,preview,stale,titles}=info();
    const title=panel.querySelector('strong');
    title.textContent=name;
    title.title=name;
    panel.querySelector('.cv-screen-name span').textContent=[
      titles[tool],preview && tr('模拟项目','Demo'),stale && tr('待重新复核','Review due'),
    ].filter(Boolean).join(' · ');
    const stage=panel.querySelector('.cv-screen-stage');
    if (tool==='targets') {
      // Keep the original inputs, event listeners and active scenario intact.
      if (!anchor.isConnected) {
        targets.replaceWith(anchor);
        stage.replaceChildren(targets);
      }
      return;
    }
    const active=panel.querySelector(':focus')?.dataset;
    const copy=body.querySelector('.cv-grid,.cv-market,.cv-empty').cloneNode(true);
    stage.replaceChildren(copy);
    if (copy.matches('.cv-grid')) fit(copy);
    if (active?.cvKey) copy.querySelector(`[data-cv-key="${active.cvKey}"]`)?.focus({preventScroll:true});
    if (active?.cvFactor) copy.querySelector(`[data-cv-factor="${active.cvFactor}"]`)?.focus({preventScroll:true});
  }
  async function present() {
    if (expanding || panel.open) return;
    expanding=true;
    // Some embedded browsers deny native fullscreen. A modal still fills their viewport.
    if (!document.fullscreenElement && document.fullscreenEnabled) {
      try {
        await document.documentElement.requestFullscreen();
        native=true;
      } catch { /* use the full-window layout */ }
    }
    expanding=false;
    if (!body.querySelector('[data-cv-expand]')?.getClientRects().length) {
      exitNative();
      return;
    }
    panel.innerHTML=`<div class="cv-screen-bar">
      <div class="cv-screen-name"><strong id="cv-screen-title"></strong><span></span></div>
      ${canvasActions(true)}
    </div><div class="cv-screen-stage"></div><div class="cv-file-message" role="status"></div>`;
    panel.showModal();
    update();
    resize.observe(panel);
  }
  function exitNative() {
    if (native && document.fullscreenElement===document.documentElement) document.exitFullscreen().catch(()=>{});
    native=false;
  }
  function close() {
    if (anchor.isConnected) anchor.replaceWith(targets);
    if (panel.open) panel.close();
  }
  panel.addEventListener('close',()=>{
    if (panel.open) return;
    if (anchor.isConnected) anchor.replaceWith(targets);
    resize.disconnect();
    exitNative();
    panel.replaceChildren();
    body.querySelector('[data-cv-expand]')?.focus({preventScroll:true});
  });
  document.addEventListener('fullscreenchange',()=>{
    if (native && !document.fullscreenElement) {
      native=false;
      if (!document.querySelector('dialog[open]:not(.cv-screen)')) close();
    }
  });
  async function download(button) {
    if (exporting) return;
    exporting=true;
    const all=button.hasAttribute('data-cv-report');
    const format=button.dataset.cvExport || 'pdf';
    const buttons=button.closest('.cv-actions').querySelectorAll('[data-cv-export],[data-cv-report]');
    buttons.forEach(el=>el.disabled=true);
    button.setAttribute('aria-busy','true');
    const label=button.querySelector('span'), original=label?.textContent;
    if (label) label.textContent=tr('正在生成','Preparing');
    const notice=panel.querySelector('.cv-file-message');
    if (notice) notice.textContent='';
    try {
      const data=snapshot(all);
      resolvePalette(body,[...data.model,...data.lean,...data.swot]);
      await exportAnalysis({...info(),...data},format,all);
    } catch {
      const msg=tr('未能导出，请重试或换用另一种格式。','Export failed. Try again or choose the other format.');
      if (notice?.isConnected) notice.textContent=msg;
      else say(msg);
    } finally {
      exporting=false;
      buttons.forEach(el=>el.disabled=false);
      if (label) label.textContent=original;
      button.removeAttribute('aria-busy');
    }
  }
  function action(event) {
    const button=event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-cv-expand')) present();
    else if (button.hasAttribute('data-cv-collapse')) close();
    else if (button.dataset.cvExport || button.hasAttribute('data-cv-report')) download(button);
    else if (panel.open && button.dataset.cvFactor) select(button.dataset.cvFactor);
    else if (panel.open && button.dataset.cvKey) open(button.dataset.cvKey);
  }
  body.addEventListener('click',action);
  panel.addEventListener('click',action);
  return {update,close,scope:()=>panel.open?panel:body};
}
