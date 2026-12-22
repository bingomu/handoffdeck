import {family, paragraph} from './canvas.draw.js';
import {tr} from './i18n.js';

const ink = '#4b3024', muted = '#795846', accent = '#ad4218', orange = '#df692e', sage = '#417055';

export function drawTargetsPage(ctx, snapshot) {
  const s = snapshot;
  const sales = s.wholeGoal ? tr('预计销售额','Projected sales') : tr('新增销售额','New sales');
  const orders = s.wholeGoal ? tr('目标订单数','Total orders') : tr('还需订单','More orders');
  const visits = s.wholeGoal ? tr('目标访客数','Total visitors') : tr('还需访客','More visitors');
  ctx.save();
  function box(x, y, w, h, color, r=18) {
    if (w <= 0) return;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
    ctx.fill();
  }
  function line(text, x, y, w, size=20, color=ink, weight=600, align='left') {
    ctx.textAlign = align;
    ctx.fillStyle = color;
    ctx.font = `${weight} ${size}px ${family}`;
    const width = ctx.measureText(text).width;
    if (width > w) ctx.font = `${weight} ${Math.max(15, Math.floor(size*w/width))}px ${family}`;
    ctx.fillText(text, x, y, w);
  }
  function copy(text, x, y, w, h, size=20, color=muted) {
    ctx.textAlign = 'left';
    ctx.fillStyle = color;
    paragraph(ctx, text, x, y, w, h, size, 500, true);
  }

  // Progress and volume requirements use the same unrounded counts as the calculator.
  box(40, 114, 1456, 226, '#fff1e4');
  function arc(fraction, color) {
    ctx.beginPath();
    ctx.lineWidth = 13;
    ctx.strokeStyle = color;
    ctx.arc(159, 226, 81, -Math.PI / 2, Math.PI * (2 * fraction - .5));
    ctx.stroke();
  }
  arc(1, '#efd9c6');
  if (s.progress > 0) arc(Math.min(s.progress/100, 1), orange);
  line(s.pct, 159, 215, 132, 34, accent, 750, 'center');
  line(tr('完成度','Progress'), 159, 251, 125, 18, muted, 550, 'center');
  const metrics = [
    [s.wholeGoal ? tr('完整目标','Full target') : tr('销售额缺口','Sales gap'), s.gap],
    [orders, s.orders], [visits, s.visits],
  ];
  metrics.forEach(([label, amount], i) => {
    const x = 292 + i * 398;
    line(label, x, 166, 372, 22, muted);
    line(amount, x, 223, 372, 46, i ? ink : accent, 750);
  });
  copy(s.note, 292, 267, 1174, 53, 20, s.inputs.some(input => input.error) ? accent : muted);

  line(tr('试算依据','Scenario inputs'), 40, 383, 280, 26, ink, 700);
  const period = s.period || tr('周期未定','Period unset');
  const currency = s.currency || tr('币种未定','Currency unset');
  line((s.demo ? tr('模拟项目 · ','Demo · ') : '') + period + ' · ' + currency, 1496, 383, 1156, 20, muted, 550, 'right');
  s.inputs.forEach(({label, value, source, error}, i) => {
    const x = 40 + i * 294;
    box(x, 412, 280, 132, error ? '#ffebe6' : '#f9f5ef', 13);
    line(label, x+20, 442, 240, 19, muted);
    line(value, x+20, 480, 240, 30, ink, 700);
    line(source, x+20, 518, 240, 17, error ? accent : muted, 500);
  });

  const split = s.traffic.length && s.prices.length;
  const trafficOnRight = s.traffic.length && !s.prices.length;
  const wide = !s.prices.length && !trafficOnRight;
  const payoutWidth = wide ? 1456 : 610;
  const left = 68, right = payoutWidth+12;
  box(40, 570, payoutWidth, split ? 216 : 280, '#eff5e9');
  const step = split ? 45 : 60;
  const y0 = split ? 606 : 616;
  [[sales,s.gross], [tr('渠道费','Channel fee'),s.charge], [tr('扣费后到账','After fees'),s.net]]
    .forEach(([label, amount], i) => {
      if (wide) {
        const x = left + 476*i;
        line(label, x, 642, 448, 22, i===2 ? sage : muted);
        line(amount, x, 710, 448, 42, i===2 ? sage : ink, 700);
      } else {
        const y = y0 + step*i;
        line(label, left, y, 191, 21, i===2 ? sage : muted);
        line(amount, right, y, payoutWidth-265, i===2 ? 32 : 24, i===2 ? sage : ink, 700, 'right');
      }
    });
  const barY = y0 + step*2 + (split ? 38 : 50);
  box(left, barY, right-left, 14, s.netShare == null ? '#dce4d8' : '#f2b58b', 7);
  if (s.netShare != null) box(left, barY, (right-left)*s.netShare, 14, '#67916b', 7);
  if (!split) copy(s.reference || tr('尚无可参考的访客付费记录。','No comparable visitor conversion records yet.'),
    left, 858, right-left, 75, 18);

  if (s.prices.length) {
    line(tr('拟议单价对比','Proposed prices'), 682, 591, 792, 25, ink, 700);
    const col = [702, 1175, 1476];
    [tr('单价','Price'), orders, sales].forEach((label, i) =>
      line(label, col[i], 638, 231, 18, muted, 550, i ? 'right' : 'left'));
    const row = Math.min(58, 195 / s.prices.length);
    s.prices.forEach(({price, orders, gross, active}, i) => {
      const y = 660 + row*(i+.5);
      if (active) box(680, y-row/2, 816, row-2, '#ffebd9', 10);
      const color = active ? accent : ink;
      line(price, col[0], y, 211, 22, color, 700);
      if (active) line(tr('当前','Current'), 924, y, 74, 17, accent);
      line(orders, col[1], y, 172, 21, color, 650, 'right');
      line(gross, col[2], y, 279, 21, color, 650, 'right');
    });
    const foot = 668 + row*s.prices.length;
    if (s.priceNote) copy(tr('原分析 · ','Original review · ') + s.priceNote, 682, foot, 814, 936-foot, 18);
  }
  if (s.traffic.length) {
    const x = trafficOnRight ? 684 : 40;
    const y = trafficOnRight ? 592 : 814;
    const w = trafficOnRight ? 812 : 610;
    line(tr('假设付费率','Assumed conversion'), x, y, 315, trafficOnRight ? 25 : 19);
    line(visits, x+w, y, 235, 18, muted, 550, 'right');
    s.traffic.forEach(({rate, visits, share, active}, i) => {
      const row = y + (i+1)*(trafficOnRight ? 78 : 35);
      const width = (w-80-235)*share;
      line(rate, x, row, 64, 20, active ? accent : muted);
      box(x+75, row-6, width, 12, active ? orange : '#efbd81', 6);
      line(visits, x+w, row, 230, 20, active ? accent : ink, 650, 'right');
    });
    if (trafficOnRight) copy(tr('各档付费率仅为假设，实际付费率未知。','All rates shown are hypothetical. Actual conversion is unknown.'), x, 858, w, 75, 18);
  }
  box(40, 946, 1456, 1, '#eadfd3', 0);
  copy(tr('按扣费前销售额达标。到账金额仅扣除渠道费，未计入退款、税费和成本。',
    'The goal uses gross sales. Payout deducts channel fees only, before refunds, taxes and costs.'), 40, 950, 1456, 50, 18);
  ctx.restore();
}
