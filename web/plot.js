import { html, icon } from './common.js';
import { tr } from './i18n.js';
import { projectArt } from './pathway.js';
import {
  labels,
  zones,
  axisScore,
  priorityOrder,
  coverageLabel,
  coverageRing,
  coverageLine,
} from './investment.js';

let expanded = true;
let zoomed = false;
export function toggleZoom() {
  zoomed = !zoomed;
}

function scale(values, zoom) {
  const min = zoom ? Math.max(0, Math.floor((Math.min(...values) - 4) / 10) * 10) : 0;
  let max = zoom ? Math.min(100, Math.ceil((Math.max(...values) + 4) / 10) * 10) : 100;
  max = Math.min(100, Math.max(max, min + 20));
  const start = Math.min(min, max - 20);
  const range = max - start;
  const step = range <= 20 ? 5 : range <= 50 || range % 20 ? 10 : 20;
  const ticks = Array.from({ length: range / step + 1 }, (_, i) => start + i * step);
  return { ticks, percent: (v) => ((v - start) * 100) / range, grid: (step * 100) / range };
}
export function toggleMap() {
  expanded = !expanded;
}

export function projectMark(p) {
  if (p.logo?.startsWith('/api/logo/'))
    return `<img class="project-art" src="${html(p.logo)}" alt="" draggable="false">`;
  if (/^(接力板|HandoffDeck)(\s|$)/i.test(p.project))
    return `<span class="brandmark project-art" aria-hidden="true">${icon('handoff-mark')}</span>`;
  return projectArt(p);
}

function point({ project: p, report: r, duplicate }, xs, ys) {
  const id = html(p.instance);
  const name = html(p.project) + (duplicate ? ' · ' + html(p.instance.slice(0, 8)) : '');
  const title = name + (p.stage === 'paused' ? tr(' · 暂缓', ' · Paused') : '');
  const a = r.investment;
  const x = r.verification,
    y = r.market.score;
  const scores = Object.entries(labels).map(([key, label]) => ({
    key,
    label,
    value: axisScore(r, key) ?? '—',
  }));
  const summary = scores.map(({ label, value }) => label + ' ' + value).join(' · ');
  const advice =
    p.stage === 'paused'
      ? a?.move || tr('保持暂缓，不追加投入。', 'On hold. No further investment.')
      : a?.move ||
        (a?.status === 'changed'
          ? tr('资源或目标有更新，等待复评。', 'Context changed. New assessment pending.')
          : r.market.report.test);
  return `<div class="quad-point" data-x="${x}" data-y="${y}" data-priority="${a?.score ?? ''}" style="--x:${xs.percent(x)}%;--y:${100 - ys.percent(y)}%">
    <span class="quad-anchor" data-point-for="${id}" aria-hidden="true"></span>
    <span class="quad-leader" aria-hidden="true"></span>
    <button type="button" class="quad-bubble${p.stage === 'paused' ? ' paused' : ''}" data-zone-project="${id}" aria-label="${title} · ${summary} · ${coverageLabel} ${r.coverage}%">
      ${projectMark(p)}${coverageRing(r.coverage)}
    </button>
    <span class="quad-name" aria-hidden="true">${name}</span>
    <template>
      <div class="tip-title"><b>${title}</b><span>${zones[r.quadrant]}</span></div>
      <dl>${scores.map(({ label, value, key }) => `<div class="${key}"><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>
      ${coverageLine(r)}
      <p><b>${tr('AI 建议', 'AI suggestion')}</b> ${html(advice)}</p>
    </template>
  </div>`;
}

export function quadrants(list, cut) {
  const known = list.filter((e) => e.report?.quadrant).sort((a, b) => priorityOrder(a.project, b.project));
  if (!cut) return '';
  // A new idea can have market research but no measured validation coordinate.
  const awaiting = list.filter(
    ({ report: r }) => Number.isFinite(r?.market?.score) && !Number.isFinite(r.verification),
  );
  const pending = awaiting.length
    ? `<div class="quad-pending">
    <b>${tr('待验证 · 暂未入图', 'Pending validation · off chart')}</b>
    ${awaiting.map(({ project: p, duplicate }) => `<button type="button" data-await-proof="${html(p.instance)}">${html(p.project)}${duplicate ? ' · ' + html(p.instance.slice(0, 8)) : ''} ${icon('arrow')}</button>`).join('')}
  </div>`
    : '';
  if (!known.length) return pending;
  const missing = list.length - known.length;
  const xValues = known.map((e) => e.report.verification),
    yValues = known.map((e) => e.report.market.score);
  const canZoom =
    known.length > 1 && [xValues, yValues].some((values) => Math.max(...values) - Math.min(...values) < 65);
  const zoom = canZoom && zoomed;
  const xs = scale(xValues, zoom),
    ys = scale(yValues, zoom);
  const clamp = (v) => Math.min(100, Math.max(0, v));
  const cx = clamp(xs.percent(cut.proof)),
    cy = clamp(100 - ys.percent(cut.market));
  return `<section class="quadrants">
    <div class="quad-controls"><button class="quad-toggle" data-quad-toggle aria-expanded="${expanded}" aria-controls="investmentGrid">
      <b>${tr('投资四象限', 'Investment quadrants')}</b>
      <small>${tr(`分界线 · 潜力 ${cut.market} 分 / 验证 ${cut.proof} 分`, `Cutoffs · Potential ${cut.market} / Validation ${cut.proof}`)}${missing ? tr(` · ${missing} 项未入图`, ` · ${missing} excluded`) : ''}</small>
      ${icon('arrow')}
    </button>
    ${
      canZoom && expanded
        ? `<button class="quad-zoom" data-quad-zoom aria-pressed="${zoom}" aria-controls="investmentGrid">
     <svg aria-hidden="true" viewBox="0 0 20 20"><circle cx="8" cy="8" r="5.7"/><path d="M12.3 12.3 18 18M5.5 8h5${zoom ? '' : 'M8 5.5v5'}"/></svg>
     ${zoom ? tr('恢复全图', 'Full scale') : tr('放大项目区', 'Zoom to projects')}</button>`
        : ''
    }</div>
    <div id="investmentGrid" ${expanded ? '' : 'hidden'}>
      <div class="quad-legend"><b>${labels.market} ↑</b>
        <span><i aria-hidden="true"></i>${tr('气泡越大，投入优先级越高', 'Larger bubbles have higher priority')}</span>
        <span>${coverageRing(67)}${tr('外圈表示数据完整度', 'Outer ring shows data coverage')}</span>
      </div>
      <div class="quad-plot" role="group" aria-label="${tr('横轴为已验证的最低分，纵轴为商业潜力，气泡大小为投入优先级，外圈为数据完整度。', 'Validation lower bound on X, market potential on Y. Size shows priority and the ring shows data coverage.')}" style="--cut-x:${cx}%;--cut-y:${cy}%;--gx:${xs.grid}%;--gy:${ys.grid}%">
        ${xs.ticks.map((t) => `<span aria-hidden="true" class="quad-tick horizontal" style="left:${xs.percent(t)}%">${t}</span>`).join('')}
        ${ys.ticks.map((t) => `<span aria-hidden="true" class="quad-tick vertical" style="bottom:${ys.percent(t)}%">${t}</span>`).join('')}
        <div class="quad-grid${cx === 0 || cx === 100 ? ' no-x' : ''}${cy === 0 || cy === 100 ? ' no-y' : ''}" aria-hidden="true"></div>
        ${Object.entries(zones)
          .map(([key, label]) => {
            const group = known.filter((e) => e.report.quadrant === key);
            const wide = key === 'test' || key === 'watch' ? cx : 100 - cx;
            const tall = key === 'test' || key === 'invest' ? cy : 100 - cy;
            if (!group.length && (wide < 18 || tall < 12)) return '';
            return `<div class="quad-area ${key}">
            <h3>${label}<small>${group.length}</small></h3>
            ${group.map((entry) => point(entry, xs, ys)).join('')}
          </div>`;
          })
          .join('')}
        <div class="quad-cross" aria-hidden="true" hidden><span></span><span></span></div>
      </div>
      <div class="quad-caption"><div><span class="quad-key">${tr('圆点标出原坐标', 'Dots mark exact scores')}</span>
         <span>${tr('悬停看建议，点击看详情', 'Hover for advice, click for details')}</span>
         <span>${tr('轻触查看建议', 'Tap for advice')}</span></div><b>${labels.proof}${tr('下限', ' (lower bound)')} →</b></div>
      ${pending}
    </div>
  </section>`;
}

function intersects(a, b) {
  return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
}
const box = (x, y, r) => ({ x: x - r, y: y - r, w: 2 * r, h: 2 * r });
const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

// An offset only changes the logo. The original data point and its axis guides never move.
function place(p, all, placed, headings, width, height, cutX, cutY) {
  const { origin, r } = p;
  const clear = (q) =>
    placed.every((o) => distance(o, q) >= Math.max(o.r, 16) + Math.max(r, 16) + 4) &&
    headings.every((rect) => !intersects(rect, box(q.x, q.y, r + 2)));
  if (p.isolated && clear(origin)) return origin;
  let best,
    cost = Infinity;
  const step = Math.max(5, Math.round(r / 3));
  // Search outwards, preferring short leaders, the correct quadrant and visible anchors.
  for (let d = r + 8; d < Math.min(cost, Math.hypot(width, height) + step); d += step) {
    const count = 8 * Math.ceil(d / 22);
    for (let i = 0; i < count; i++) {
      const angle = (i * 2 * Math.PI) / count;
      const q = { x: origin.x + Math.cos(angle) * d, y: origin.y + Math.sin(angle) * d };
      if (q.x < 0 || q.y < 0 || q.x > width || q.y > height || !clear(q)) continue;
      const clipped = Math.max(0, r - q.x, q.x + r - width, r - q.y, q.y + r - height);
      const outside = Math.max(0, p.left - q.x, q.x - p.right, p.top - q.y, q.y - p.bottom);
      const hides = all.some((o) => distance(o.origin, q) < r + 6);
      const onGrid = Math.abs(cutX - q.x) < r || Math.abs(cutY - q.y) < r ? 9 : 0;
      const score =
        d +
        Math.abs(q.y - origin.y) * 0.6 +
        (outside ? height + outside : 0) +
        (hides ? height : 0) +
        clipped * 0.8 +
        onGrid;
      if (score < cost) {
        cost = score;
        best = q;
      }
    }
  }
  return best || origin;
}

function positionLabel(p, obstacles, width, height) {
  const label = p.el.querySelector('.quad-name');
  label.hidden = false;
  const w = label.offsetWidth,
    h = label.offsetHeight;
  const gap = p.r + 4;
  const options = [
    [gap, -h / 2],
    [-w / 2, gap],
    [-w / 2, -gap - h],
    [-gap - w, -h / 2],
  ];
  for (const [dx, dy] of options) {
    const x = p.x + dx,
      y = p.y + dy;
    if (x < 0 || y < 0 || x + w > width || y + h > height) continue;
    const rect = { x: x - 2, y: y - 2, w: w + 4, h: h + 4 };
    if (obstacles.some((b) => intersects(rect, b))) continue;
    label.style.left = x + 'px';
    label.style.top = y + 'px';
    obstacles.push(rect);
    return;
  }
  label.hidden = true;
}

function layout(plot) {
  const { width, height, left, top } = plot.getBoundingClientRect();
  if (!width || !height) return;
  const cutX = (width * parseFloat(plot.style.getPropertyValue('--cut-x'))) / 100;
  const cutY = (height * parseFloat(plot.style.getPropertyValue('--cut-y'))) / 100;
  const headings = [...plot.querySelectorAll('h3')].map((h) => {
    const rect = h.getBoundingClientRect();
    return { x: rect.x - left, y: rect.y - top, w: rect.width, h: rect.height };
  });
  const nodes = [...plot.querySelectorAll('.quad-point')];
  const max = width < 380 ? 40 : width < 660 ? 48 : 58;
  const points = nodes.map((el) => {
    const x = (parseFloat(el.style.getPropertyValue('--x')) * width) / 100;
    const y = (parseFloat(el.style.getPropertyValue('--y')) * height) / 100;
    const score = Number(el.dataset.priority);
    // Linear area above a logo-sized minimum; zero and missing scores remain inspectable.
    const r = Math.sqrt(26 ** 2 + ((max ** 2 - 26 ** 2) * score) / 100) / 2;
    return {
      el,
      origin: { x, y },
      r,
      left: x < cutX ? 0 : cutX,
      right: x < cutX ? cutX : width,
      top: y <= cutY ? 0 : cutY,
      bottom: y <= cutY ? cutY : height,
    };
  });
  // Keep isolated logos at their measured position before distributing any clusters.
  for (const p of points)
    p.isolated = points.every(
      (o) => o === p || distance(o.origin, p.origin) >= Math.max(o.r, 16) + Math.max(p.r, 16) + 4,
    );
  points.sort(
    (a, b) => Number(b.isolated) - Number(a.isolated) || a.origin.x - b.origin.x || a.origin.y - b.origin.y,
  );
  const placed = [];
  for (const p of points) {
    Object.assign(p, place(p, points, placed, headings, width, height, cutX, cutY));
    placed.push(p);
    const { el, origin, x, y, r } = p;
    el.style.setProperty('--dot-x', x + 'px');
    el.style.setProperty('--dot-y', y + 'px');
    el.style.setProperty('--diameter', 2 * r + 'px');
    el.classList.toggle('offset', distance(p, origin) > 1);
    const line = el.querySelector('.quad-leader');
    line.style.width = distance(p, origin) + 'px';
    line.style.transform = `rotate(${Math.atan2(y - origin.y, x - origin.x)}rad)`;
  }
  const obstacles = headings.concat(
    [
      { x: 0, y: cutY - 2, w: width, h: 4 },
      { x: cutX - 2, y: 0, w: 4, h: height },
    ],
    placed.map((p) => box(p.x, p.y, p.r + 1)),
    placed.map((p) => box(p.origin.x, p.origin.y, 5)),
  );
  for (const p of placed) positionLabel(p, obstacles, width, height);
  plot.parentElement.classList.toggle(
    'has-offsets',
    placed.some((p) => p.x !== p.origin.x || p.y !== p.origin.y),
  );
}

export function bindPlot(panel) {
  let plot, active;
  const tip = document.createElement('div');
  tip.id = 'investmentTip';
  tip.setAttribute('role', 'tooltip');
  tip.hidden = true;
  document.body.append(tip);
  const hide = () => {
    if (!active) return;
    active.removeAttribute('aria-describedby');
    active.parentElement?.classList.remove('highlight');
    plot.querySelector('.quad-cross').hidden = true;
    for (const tick of plot.querySelectorAll('.obscured')) tick.classList.remove('obscured');
    tip.hidden = true;
    active = null;
  };
  function show(button) {
    if (active === button) return;
    hide();
    const node = button.parentElement;
    active = button;
    node.classList.add('highlight');
    const cross = plot.querySelector('.quad-cross');
    cross.style.setProperty('--x', node.style.getPropertyValue('--x'));
    cross.style.setProperty('--y', node.style.getPropertyValue('--y'));
    cross.hidden = false;
    for (const tick of plot.querySelectorAll('.quad-tick')) {
      const xTick = tick.classList.contains('horizontal');
      const v = xTick ? parseFloat(tick.style.left) : 100 - parseFloat(tick.style.bottom);
      const offset =
        (parseFloat(node.style.getPropertyValue(xTick ? '--x' : '--y')) *
          (xTick ? plot.clientWidth : plot.clientHeight)) /
        100;
      const extent = xTick ? plot.clientWidth : plot.clientHeight;
      tick.classList.toggle('obscured', Math.abs((v * extent) / 100 - offset) < (xTick ? 25 : 19));
    }
    cross.firstElementChild.textContent = node.dataset.x;
    cross.lastElementChild.textContent = node.dataset.y;
    tip.replaceChildren(node.querySelector('template').content.cloneNode(true));
    tip.hidden = false;
    button.setAttribute('aria-describedby', tip.id);
    const rect = button.getBoundingClientRect();
    const { offsetWidth: w, offsetHeight: h } = tip;
    const vw = document.documentElement.clientWidth,
      vh = window.innerHeight;
    const chart = plot.getBoundingClientRect();
    // When space allows, leave nearby logos exposed for quick comparisons.
    let x = rect.right + 14,
      y = rect.top + (rect.height - h) / 2;
    if (chart.width > w + 235 && rect.right < chart.left + chart.width * 0.4)
      x = Math.max(x, Math.min(chart.right - w, chart.left + chart.width * 0.4 + 12));
    if (x + w > vw - 10) {
      x = rect.left - 14 - w;
      if (x < 10) {
        x = rect.left + (rect.width - w) / 2;
        y = rect.bottom + 12 + h <= vh ? rect.bottom + 12 : rect.top - h - 12;
      }
    }
    tip.style.left = Math.max(10, Math.min(vw - w - 10, x)) + 'px';
    tip.style.top = Math.max(10, Math.min(vh - h - 10, y)) + 'px';
  }
  const find = (e) => e.target.closest('[data-zone-project]');
  panel.addEventListener('pointerover', (e) => {
    const button = find(e);
    if (button && e.pointerType !== 'touch') show(button);
  });
  panel.addEventListener('pointerout', (e) => {
    if (active && find(e) === active && !active.contains(e.relatedTarget)) hide();
  });
  panel.addEventListener('focusin', (e) => {
    const button = find(e);
    if (button) show(button);
  });
  panel.addEventListener('focusout', (e) => {
    if (find(e) === active) hide();
  });
  panel.addEventListener('click', hide);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') hide();
  });
  window.addEventListener('scroll', hide, { passive: true });
  window.addEventListener('resize', hide);
  const observer = new ResizeObserver(() => {
    if (plot) {
      layout(plot);
    }
  });
  return (next) => {
    hide();
    observer.disconnect();
    plot = next;
    if (plot && !plot.closest('[hidden]')) {
      layout(plot);
      observer.observe(plot);
    }
  };
}
