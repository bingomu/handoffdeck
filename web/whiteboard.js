import { html, icon } from './common.js';
import { tr } from './i18n.js';
import { topicOf } from './mind.js';

const width = 216, height = 160, gap = 32;
const valid = (x) => Number.isFinite(x) && Math.abs(x) < 1e8;
const point = (p) => Array.isArray(p) && p.length === 2 && p.every(valid);
const scale = z => Math.max(.08, Math.min(2, z));

function restore(key, notes, preview) {
  let saved = preview;
  if (!preview) {
    try { saved = JSON.parse(localStorage.getItem(key)); } catch { /* private browser */ }
  }
  const pos = {}, groups = {};
  for (const id of notes.keys()) {
    const xy = saved?.pos?.[id], group = saved?.groups?.[id];
    if (point(xy)) pos[id] = xy;
    if (typeof group === 'string' && group.length <= 48) groups[id] = group;
  }
  const edges = Array.isArray(saved?.edges) ? saved.edges.filter(e =>
    Array.isArray(e) && e.length === 2 && e[0] !== e[1] && e.every(id => notes.has(id))) : [];
  const camera = saved?.camera;
  return { pos, groups, edges, viewport: saved?.viewport, camera: valid(camera?.x) && valid(camera.y) && valid(camera.z) ?
    { x: camera.x, y: camera.y, z: scale(camera.z) } : null };
}

export function whiteboard(host, toggle, { ink, say, records, states, listNotes, preview }) {
  let active = !!preview || new URL(location.href).searchParams.get('wall') === '1';
  let key, layout, rows, stage, world, camera, drag, linking, undo, suppressClick, groupId, failed;
  let cards = new Map();
  const topic = n => layout.groups[n.id] || topicOf(n);
  const button = (action, label, content) =>
    `<button type="button" data-wall="${action}" title="${html(label)}" aria-label="${html(label)}">${content}</button>`;
  function save() {
    // Layout only. Never duplicate note text, task content or generated topics.
    layout.camera = camera;
    layout.viewport = stage.clientWidth;
    if (preview) return;
    try { localStorage.setItem(key, JSON.stringify(layout)); }
    catch {
      if (!failed) say(tr('浏览器未能保存白板布局。','Your browser could not save this layout.'));
      failed = true;
    }
  }

  function arrange() {
    const groups = new Map();
    for (const note of rows) {
      const name = topic(note);
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(note.id);
    }
    const columns = Math.max(1, Math.floor(stage.clientWidth / (width + gap)));
    // Each topic gets its own column. Wrap after the longest column in each row.
    // Keep unchecked/filtered notes out of the rearranged rectangle.
    let x = 0, y = 0;
    for (const [id, [,top]] of Object.entries(layout.pos)) {
      if (!cards.has(id)) y = Math.max(y, top + height + gap);
    }
    let bottom = y;
    for (const ids of groups.values()) {
      ids.forEach((id,i) => { layout.pos[id] = [x, y + i * (height + gap)]; });
      bottom = Math.max(bottom, y + ids.length * (height + gap));
      x += width + gap;
      if (x >= columns * (width + gap)) { x = 0; y = bottom + 12; }
    }
  }
  function center(ids = rows.map(n=>n.id), limit = 1) {
    let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    for (const id of ids) {
      const [x,y] = layout.pos[id];
      left = Math.min(left,x); right = Math.max(right,x+width);
      top = Math.min(top,y); bottom = Math.max(bottom,y+height);
    }
    const w = stage.clientWidth, h = stage.clientHeight;
    const z = scale(Math.min(limit, (w-40)/(right-left), (h-40)/(bottom-top)));
    camera = { x:(w-(right+left)*z)/2, y:(h-(bottom+top)*z)/2, z };
  }
  function overview() {
    center();
    // At phone widths start on the first readable card rather than a miniature.
    if (camera.z < .78) {
      const [x,y] = layout.pos[rows[0].id];
      camera = { x: Math.min(24,(stage.clientWidth-width)/2)-x, y:24-y, z:1 };
    }
  }
  const observer = new ResizeObserver(entries => {
    if (!active || !stage?.clientWidth || !entries.some(e=>e.target===stage)) return;
    const next = stage.clientWidth;
    if (stage.dataset.width && Math.abs(next - Number(stage.dataset.width)) > 25 && !drag) {
      overview();
      paint();
    }
    stage.dataset.width = String(next);
  });
  function paint() {
    const { x, y, z } = camera;
    world.style.transform = `translate(${x}px,${y}px) scale(${z})`;
    stage.style.backgroundPosition = `${x}px ${y}px`;
    stage.style.backgroundSize = `${Math.max(10,20*z)}px ${Math.max(10,20*z)}px`;
    host.querySelector('[data-wall=reset]').textContent = Math.round(z * 100) + '%';
  }
  function zoom(z, x = stage.clientWidth/2, y = stage.clientHeight/2) {
    const ratio = scale(z)/camera.z;
    camera = { x:x-(x-camera.x)*ratio, y:y-(y-camera.y)*ratio, z:scale(z) };
    paint();
    save();
  }
  function draw() {
    for (const [id, el] of cards) {
      const [x,y] = layout.pos[id];
      el.style.transform = `translate(${x}px,${y}px)`;
    }
    world.querySelector('svg').innerHTML = layout.edges
      .filter(([a,b]) => cards.has(a) && cards.has(b)).map(([a,b]) => {
        const [x,y] = layout.pos[a], [u,v] = layout.pos[b];
        const h = width/2, k = height/2;
        // In a topic column, route past intervening notes along the gutter.
        // An outside elbow also leaves the association visible on overlapping notes.
        const dx = Math.abs(u-x), dy = Math.abs(v-y);
        if (dx < width && (dy < height || dy > height + gap + 16)) {
          return `<path d="M${x+h} ${y+k} H${Math.min(x,u)-14} V${v+k} H${u+h}"/>`;
        }
        if (dy < height && dx > width + gap + 16) {
          return `<path d="M${x+h} ${y+k} V${Math.min(y,v)-14} H${u+h} V${v+k}"/>`;
        }
        const bend = Math.abs(u-x) > Math.abs(v-y)
          ? `${(x+u)/2+h} ${y+k} ${(x+u)/2+h} ${v+k}`
          : `${x+h} ${(y+v)/2+k} ${u+h} ${(y+v)/2+k}`;
        return `<path d="M${x+h} ${y+k} C${bend} ${u+h} ${v+k}"/>`;
      }).join('');
  }
  function link(id = '') {
    linking = id;
    const peers = new Map();
    for (const [a,b] of layout.edges) {
      if (!cards.has(a) || !cards.has(b)) continue;
      for (const [from,to] of [[a,b],[b,a]]) {
        if (!peers.has(from)) peers.set(from, []);
        peers.get(from).push(to);
      }
    }
    for (const [k, el] of cards) {
      const control = el.querySelector('[data-wall=link]');
      const count = peers.get(k)?.length || 0;
      control.setAttribute('aria-pressed', String(id === k));
      control.setAttribute('aria-label', tr(`连线或断开，已连接 ${count} 张`,`Link or unlink, ${count} linked`));
      control.innerHTML = icon('channel-workflow') + (count || '');
      el.classList.toggle('wall-origin', k === id);
      el.classList.toggle('wall-peer', !!id && !!peers.get(k)?.includes(id));
    }
    host.querySelector('.wall-status').textContent = id ?
      tr('点另一张便签来连线或断开，再点起点取消。','Pick another note to link or unlink. Pick the first again to cancel.') :
      preview ? tr('拖动便签或空白处，方向键微调。演示布局仅在此页有效。','Drag cards or the canvas. Arrow keys nudge. Layout lasts only on this page.') :
      tr('拖动便签或空白处，方向键微调。布局保存在本浏览器。','Drag notes or the canvas. Arrow keys nudge. Layout saved in this browser.');
  }
  function card(n) {
    const id = html(n.id), task = records.get(n.task_id);
    return `<article data-paper="${id}" style="--note-color:${ink(n)}">
      <div class="wall-head"><button type="button" data-wall="group" title="${tr('修改分组','Change group')}">
        ${html(topic(n))}</button>${button('link',tr('连线或断开','Link or unlink'),icon('channel-workflow'))}</div>
      <button class="wall-body" data-read-note="${id}" aria-haspopup="dialog"><span>${html(n.body.slice(0,240))}</span></button>
      <div class="wall-foot">${task ? `<button data-open="${html(task.id)}" title="${html(task.title)}">${html(states[task.status])} ↗</button>` :
        n.archived || n.task_id ? '' : `<button data-convert="${id}">${tr('转为待办','Create task')}</button>`}
        <button data-note="${id}" aria-label="${tr('编辑笔记','Edit note')}">${icon('pencil')}</button></div>
    </article>`;
  }
  function show(context, notes, shown, message) {
    observer.disconnect();
    toggle.innerHTML = active ? icon('channel-notes') + tr('返回便签','Cards') : icon('channel-map') + tr('创意白板','Idea board');
    toggle.setAttribute('aria-pressed', String(active));
    host.hidden = !active;
    host.replaceChildren();
    if (!active) {
      stage = world = null;
      cards.clear();
      return false;
    }
    const storageKey = 'handoffdeck:wall:v1:' + context.instance;
    if (key !== storageKey) {
      key = storageKey;
      layout = restore(key, notes, preview);
      camera = layout.camera;
      undo = null;
    }
    if (!shown.length) {
      host.innerHTML = `<div class="empty">${html(message)}</div>`;
      return true;
    }
    const previous = cards;
    rows = shown;
    host.innerHTML = `<div class="wall-tools">
      <span class="select-shell"><select aria-label="${tr('定位便签','Locate note')}"><option value="">${tr('定位便签','Find')} · ${rows.length}</option>
        ${rows.map(n=>`<option value="${html(n.id)}">${html(n.body.slice(0,48))}</option>`).join('')}</select>${icon('down')}</span>
      <button data-wall="arrange" title="${tr('按自定义分组、标签或关键词排列当前便签','Arrange visible notes by group, tag or keyword')}">${tr('按主题整理','Group by topic')}</button>
      <button data-wall="undo" ${undo?'':'hidden'}>${tr('撤销整理','Undo grouping')}</button>
      <div>${button('out',tr('缩小','Zoom out'),'−')}${button('reset',tr('原始大小','Actual size'),'100%')}${button('in',tr('放大','Zoom in'),'+')}
      <button data-wall="fit">${tr('看全图','Fit all')}</button></div>
    </div>
    <div class="wall-stage" tabindex="0" role="region" aria-label="${html(context.project)} · ${tr('创意白板','Idea board')}">
      <div class="wall-world" style="--card-w:${width}px;--card-h:${height}px"><svg aria-hidden="true" class="wall-lines"></svg>
        ${rows.map(card).join('')}</div>
    </div>
    <div role="status" class="wall-status"></div>
    <dialog class="wall-group" aria-label="${tr('白板分组','Board group')}"><form method="dialog">
      <label>${tr('白板分组','Board group')}<input list="wallTopics" maxlength="48" autocomplete="off" autofocus></label>
      <datalist id="wallTopics">${[...new Set(rows.map(topic))].map(t=>`<option value="${html(t)}"></option>`).join('')}</datalist>
      <small>${tr('留空会恢复自动分组，不会改变原笔记标签。','Clear to use the automatic group. Note tags stay unchanged.')}</small>
      <div><button value="cancel" type="button" data-wall="cancel">${tr('取消','Cancel')}</button><button class="primary">${tr('保存','Save')}</button></div>
    </form></dialog>`;
    stage = host.querySelector('.wall-stage');
    world = host.querySelector('.wall-world');
    cards = new Map(Array.from(world.querySelectorAll('article'), el=>[el.dataset.paper, el]));
    const fresh = rows.filter(n=>!layout.pos[n.id]);
    if (fresh.length === rows.length) arrange();
    else if (fresh.length) {
      let y = 0;
      for (const [,top] of Object.values(layout.pos)) y = Math.max(y, top + height + gap);
      fresh.forEach((n,i) => { layout.pos[n.id] = [i*(width+gap),y]; });
    }
    const filtered = previous.size && (previous.size !== rows.length || rows.some(n=>!previous.has(n.id)));
    if (!camera || fresh.length || filtered || (!previous.size && layout.viewport !== stage.clientWidth)) overview();
    draw();
    paint();
    link();
    if (fresh.length || !layout.camera) save();
    observer.observe(stage);
    return true;
  }
  toggle.addEventListener('click', () => {
    active = !active;
    const url = new URL(location.href);
    if (active) url.searchParams.set('wall','1');
    else url.searchParams.delete('wall');
    history.replaceState(history.state,'',url);
    listNotes();
  });
  host.addEventListener('change', e => {
    if (!e.target.matches('select') || !e.target.value) return;
    const id = e.target.value;
    center([id]); paint(); save();
    cards.get(id).querySelector('.wall-body').focus({preventScroll:true});
    e.target.value = '';
  });
  host.addEventListener('submit', e => {
    e.preventDefault();
    const label = e.target.querySelector('input').value.trim();
    if (label) layout.groups[groupId] = label;
    else delete layout.groups[groupId];
    e.target.closest('dialog').close();
    save();
    listNotes();
    cards.get(groupId)?.querySelector('[data-wall=group]').focus({preventScroll:true});
  });
  host.addEventListener('click', e => {
    const id = e.target.closest('article')?.dataset.paper;
    const action = e.target.closest('[data-wall]')?.dataset.wall;
    if (suppressClick && e.detail) {
      e.preventDefault(); e.stopPropagation(); suppressClick = false; return;
    }
    if (linking && id) {
      e.preventDefault(); e.stopPropagation();
      if (id !== linking) {
        const index = layout.edges.findIndex(pair=>pair.includes(linking) && pair.includes(id));
        if (index >= 0) layout.edges.splice(index,1);
        else layout.edges.push([linking,id]);
        draw(); save();
        say(index >= 0 ? tr('已断开','Unlinked') : tr('已连线','Linked'));
      }
      link();
      return;
    }
    if (action === 'link') link(id);
    if (action === 'group') {
      groupId = id;
      const dialog = host.querySelector('dialog'), input = dialog.querySelector('input');
      input.value = layout.groups[id] || '';
      input.placeholder = topic(rows.find(n=>n.id===id));
      dialog.showModal();
    }
    if (action === 'cancel') host.querySelector('dialog').close();
    if (action === 'out') zoom(camera.z / 1.25);
    if (action === 'in') zoom(camera.z * 1.25);
    if (action === 'reset') zoom(1);
    if (action === 'arrange' || action === 'fit' || action === 'undo') {
      if (action === 'undo') {
        Object.assign(layout.pos,undo);
        undo = null;
      } else if (action === 'arrange') {
        undo = Object.fromEntries(rows.map(n=>[n.id,layout.pos[n.id]]));
        arrange();
      }
      host.querySelector('[data-wall=undo]').hidden = !undo;
      if (action === 'fit') center();
      else overview();
      draw(); paint(); save();
    }
  });
  host.addEventListener('wheel', e => {
    if (!e.target.closest('.wall-stage') || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    const box = stage.getBoundingClientRect();
    zoom(camera.z * Math.exp(-e.deltaY*.01),e.clientX-box.left,e.clientY-box.top);
  }, {passive:false});
  host.addEventListener('pointerdown', e => {
    suppressClick = false;
    if (!e.isPrimary || e.button !== 0 || !e.target.closest('.wall-stage')) return;
    const button = e.target.closest('button');
    if (button && !button.matches('.wall-body')) return;
    const id = e.target.closest('article')?.dataset.paper;
    const [x,y] = id ? layout.pos[id] : [camera.x,camera.y];
    drag = { pointer:e.pointerId, id, x,y, startX:e.clientX, startY:e.clientY };
    (button || stage).setPointerCapture(e.pointerId);
  });
  host.addEventListener('pointermove', e => {
    if (!drag || e.pointerId !== drag.pointer) return;
    const dx = e.clientX-drag.startX, dy = e.clientY-drag.startY;
    if (!suppressClick && Math.hypot(dx,dy) < 5) return;
    suppressClick = true;
    if (drag.id) {
      layout.pos[drag.id] = [drag.x+dx/camera.z,drag.y+dy/camera.z];
      draw();
    } else {
      camera.x = drag.x+dx; camera.y = drag.y+dy;
      paint();
    }
  });
  function end(e) {
    if (drag?.pointer !== e.pointerId) return;
    drag = null;
    if (suppressClick) save();
  }
  for (const event of ['pointerup','pointercancel','lostpointercapture']) host.addEventListener(event,end);
  host.addEventListener('focusin', e => {
    const el = e.target.closest('article');
    if (!el || drag) return;
    const box = el.getBoundingClientRect(), view = stage.getBoundingClientRect();
    if (box.left < view.left || box.top < view.top || box.right > view.right || box.bottom > view.bottom) {
      center([el.dataset.paper],camera.z); paint();
    }
  });
  host.addEventListener('keydown', e => {
    if (e.key === 'Escape' && linking) link();
    if (!e.target.closest('.wall-stage')) return;
    const arrow = {ArrowDown:[0,1],ArrowUp:[0,-1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
    if (!arrow) return;
    e.preventDefault();
    const id = e.target.closest('article')?.dataset.paper;
    const [dx,dy] = arrow.map(v=>v * (e.shiftKey ? 40 : 10));
    if (id) {
      const [x,y] = layout.pos[id];
      layout.pos[id] = [x+dx,y+dy];
      draw();
    } else {
      camera.x -= dx; camera.y -= dy; paint();
    }
    save();
  });
  return { show, busy: () => !!drag };
}
