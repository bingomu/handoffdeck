import { html } from './common.js';
import { tr } from './i18n.js';

export const steps = {
  idea: [
    tr('用户问题', 'Problem'),
    tr(
      '谁在什么场景下遇到困难？他们现在怎么解决？',
      'Who has this problem, when, and how do they handle it today?',
    ),
  ],
  validate: [
    tr('需求验证', 'Demand'),
    tr(
      '有谁主动试用、留下联系方式，或为这个结果付出过时间或金钱？',
      'Who tried it, signed up or invested time or money for the outcome?',
    ),
  ],
  build: [
    tr('产品交付', 'Product'),
    tr(
      '用户能独立完成哪件事？用哪个版本、哪次验收来证明？',
      'What can a user complete independently? Record a build and its acceptance test.',
    ),
  ],
  launch: [
    tr('上线准备', 'Launch'),
    tr(
      '发布渠道、定价、审核、交付和售后还缺哪一项？',
      'What remains for distribution, pricing, approval, delivery and support?',
    ),
  ],
  attract: [
    tr('获客', 'Reach'),
    tr(
      '哪个渠道带来了目标用户？有多少人完成第一次关键操作？',
      'Which channel brought relevant users, and how many reached first value?',
    ),
  ],
  pay: [
    tr('付费', 'Sales'),
    tr(
      '有人真实付款并收到产品了吗？排除测试订单，记录退款。',
      'Has anyone paid and received the product? Exclude test orders and track refunds.',
    ),
  ],
  retain: [
    tr('留存', 'Return'),
    tr(
      '哪些用户再次使用、复购或续费？写明观察周期与原因。',
      'Who came back, bought again or renewed? Record the time window and why.',
    ),
  ],
  profit: [
    tr('盈利', 'Profit'),
    tr(
      '扣除退款、渠道、获客和履约成本后，还能持续盈利吗？',
      'After refunds, platform fees, acquisition and fulfillment, is the result sustainable?',
    ),
  ],
};
export const keys = Object.keys(steps);
export const stateText = {
  unknown: tr('待验证', 'Unverified'),
  active: tr('进行中', 'In progress'),
  proven: tr('已验证', 'Verified'),
  blocked: tr('受阻', 'Blocked'),
  skip: tr('不适用', 'N/A'),
};
export const owners = { ai: tr('AI 办理', 'AI'), human: tr('你办理', 'You') };
export const review = tr('待确认', 'Draft');
const glyphs = {
  proven: '<path d="m5 10 3.2 3.3L15 6.7"/>',
  blocked: '<path d="M10 4.8V11m0 4v.2"/>',
  active: '<circle cx="10" cy="10" r="4" stroke="none" fill="currentColor"/>',
  unknown: '<circle cx="10" cy="10" r="2" stroke="none" fill="currentColor"/>',
  skip: '<path d="M5.8 10h8.4"/>',
};
export function dot(state) {
  return `<span aria-hidden="true" class="signal is-${state}"><svg viewBox="0 0 20 20">${glyphs[state]}</svg></span>`;
}
export function today() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}
export const isOpen = (s) => s.state !== 'proven' && s.state !== 'skip';
export const late = (s) => isOpen(s) && s.due && s.due < today();
export function focusKey(j) {
  // Operational urgency is independent of how much code was delivered.
  return (
    keys.find((k) => late(j.steps[k])) ||
    keys.find((k) => j.steps[k].state === 'blocked') ||
    keys.find((k) => isOpen(j.steps[k])) ||
    keys.find((k) => j.steps[k].state === 'proven') ||
    keys[0]
  );
}
export function pathBar(j, selected = '') {
  return `<div class="path-bar">${keys
    .map((k) => {
      const { state } = j.steps[k];
      const label = steps[k][0];
      const tip = label + ' · ' + stateText[state];
      return `<button type="button" data-station="${k}" class="station" aria-pressed="${selected === k}" aria-label="${tip}" title="${tip}">${dot(state)}<span>${label}</span></button>`;
    })
    .join('')}</div>`;
}
export function compact(j) {
  const selected = focusKey(j),
    s = j.steps[selected];
  return `<div class="path-head"><h2>${tr('商业路径', 'Business journey')}</h2>
 ${j.draft ? `<span class="path-draft">${review}</span>` : ''}
 <button class="path-open" data-station="${selected}">${tr('查看依据与行动', 'Evidence and actions')} <span aria-hidden="true">↗</span></button></div>
 ${pathBar(j)}
 ${isOpen(s) && s.action ? `<button class="path-now" data-station="${selected}"><b>${steps[selected][0]}</b><span>${html(s.action)}</span></button>` : ''}`;
}

// All geometry and colors are local constants. Project data only selects the illustration.
export function projectArt(p) {
  const name = String(p.project || '').normalize('NFKC').replace(/[\s._-]/g, '').toLowerCase();
  let seed = 0;
  for (const ch of String(p.instance || name)) seed = (seed * 31 + ch.codePointAt(0)) >>> 0;
  const [paper, accent] = [
    ['#ffedd4', '#ff713e'],
    ['#ffe4db', '#fa5272'],
    ['#f5f0ce', '#a3ac45'],
    ['#ffefbd', '#ff9940'],
  ][seed % 4];
  const tile = (bg, art) =>
    `<svg class="project-art" width="36" height="36" viewBox="0 0 36 36" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
      <rect width="36" height="36" rx="10" stroke="none" fill="${bg}"/>
      <g fill="none" stroke="#612f20" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${art}</g>
    </svg>`;

  if (/接力板|handoffdeck/.test(name)) return tile('#ffe8d6', `
    <rect x="6.6" y="8" width="16" height="21" rx="3" transform="rotate(-14 14 18)" fill="#ff6e3c"/>
    <g transform="rotate(8 20 18)">
      <rect x="11" y="7" width="17.5" height="22" rx="3" fill="#fff9e9"/>
      <rect x="15.5" y="5" width="9" height="5" rx="2" fill="#ffc139"/>
      <path d="m15 15 1.3 1.3 2.6-3.1m2.5 1.8H25m-10 5h6m-6 4h4"/>
    </g>
    <circle cx="25.2" cy="24.8" r="6.1" fill="#ff6337"/>
    <path stroke="#fff7da" stroke-width="2" d="m22.4 24.8 1.8 1.8 3.5-4"/>
  `);
  return tile(paper, `
    <path fill="${accent}" d="M13 11a5 5 0 1 1 10 0 5 5 0 1 1 5 8.6 5 5 0 1 1-5.3 8.4 5 5 0 0 1-9.4 0A5 5 0 1 1 8 19.6 5 5 0 1 1 13 11Z"/>
    <circle cx="18" cy="18.5" r="5.7" fill="#ffd04a"/>
    <path d="M16 17.5v.7m4-.7v.7m-4 2q2 1.8 4 0"/>
  `);
}
