import { html, icon } from './common.js';
import { tr } from './i18n.js';

export const labels = {
  priority: tr('投入优先级', 'Priority'),
  market: tr('商业潜力', 'Potential'),
  trust: tr('调研可信度', 'Research quality'),
  proof: tr('验证程度', 'Validation'),
};
export const kinds = {
  game: tr('游戏', 'Game'),
  desktop: tr('桌面应用', 'Desktop app'),
  ai: tr('AI 产品', 'AI product'),
  internal: tr('内部工具', 'Internal tool'),
  open_source: tr('开源项目', 'Open source'),
  general: tr('通用商业项目', 'General business'),
};
export const stagesOfProof = {
  idea: tr('想法', 'Idea'),
  product: tr('产品', 'Product'),
  usage: tr('使用', 'Use'),
  demand: tr('需求', 'Demand'),
  return: tr('回报', 'Returns'),
  economics: tr('投入产出', 'Economics'),
};
export const coverageLabel = tr('数据完整度', 'Data coverage');
export function coverageRing(percent) {
  if (!Number.isFinite(percent)) return '';
  return `<span aria-hidden="true" class="proof-ring" style="--filled:${percent}%"></span>`;
}
export function coverageLine(r) {
  if (!Number.isFinite(r.coverage)) return '';
  return `<span class="proof-coverage">${coverageRing(r.coverage)}<b>${coverageLabel} ${r.coverage}%</b><span>${kinds[r.kind] || kinds.general}</span></span>`;
}
const parts = {
  market: labels.market,
  fit: tr('资源匹配', 'Resource fit'),
  payoff: tr('近期变现或节省', 'Near-term sales or savings'),
  ease: tr('验证便利度', 'Ease of testing'),
};
export const zones = {
  test: tr('低成本验证', 'Test cheaply'),
  invest: tr('集中投入', 'Invest'),
  watch: tr('暂缓观察', 'Watch'),
  maintain: tr('控制投入', 'Maintain'),
};
const paused = tr('已暂缓', 'Paused');
export function axisScore(r, key) {
  if (key === 'market') return r?.market?.score;
  if (key === 'proof') return r?.verification;
  if (key === 'priority') return r?.investment?.score;
  return r?.investment?.reliability;
}

export function priorityOrder(a, b) {
  return (
    Number(a.stage === 'paused') - Number(b.stage === 'paused') ||
    (b.investment?.score ?? -1) - (a.investment?.score ?? -1)
  );
}
export function priorityTag(p) {
  const score = p.investment?.score;
  if (!Number.isFinite(score) && p.stage !== 'paused')
    return p.investment ? `<span class="allocation-badge">${tr('待评估', 'Pending')}</span>` : '';
  return `<span class="allocation-badge">${p.stage === 'paused' ? paused : tr('优先级 ', 'Priority ') + score}</span>`;
}
export function scoreGuide(weights) {
  return `<h3>${labels.priority} · ${tr('下一步值得把时间花在哪里？', 'What should I work on next?')}</h3>
    <div class="op-weights">${Object.entries(parts)
      .map(([key, label]) => `<span>${label}<b>${weights[key]}%</b></span>`)
      .join('')}</div>
    <p>${tr('AI 结合现有资源、回款或节时目标、下一次试验的成本独立判断，按上方权重折算、取整。分数越高，越值得先做下一步。暂缓期间为 0。今日重点优先安排已逾期、今天到期或紧急的任务。', 'AI assesses your resources, proximity to sales or savings, and effort to run the next test. Weighted and rounded to 100. Paused projects get zero. Urgent work and deadlines still come first today.')}</p>
    <p>${tr('点击项目内的画布分析后，按已核实的经营结果、试验条件或障碍，在基础分上最多增减 5 分。复核过期后恢复基础分。','On-demand canvas reviews can adjust the base score by up to five points for outcomes, test readiness or blockers. Stale reviews have no effect.')}</p>
    <p>${tr('四象限用商业潜力判断机会大小，用验证程度判断已有多少本项目证据。跨过验证分界线时，仍要核实真实付费或节省，再决定投入多少。', 'The quadrants compare market potential with your own evidence. Check actual sales or savings before increasing investment, even above the validation cutoff.')}</p>
    <h3>${labels.trust} · ${tr('公开资料有多直接？', 'How direct is the research?')}</h3>
    <p>${tr('市场各项证据同权，每项从 0 到 4 分，合计乘 5。按缺失、推算、间接信号、直接来源、多方直接印证分级。它反映判断的把握程度，不能当作成功概率。', 'Each market factor earns 0–4 for absent, estimated, indirect, direct or independently confirmed evidence. Sum × 5. This measures support for the assessment, not a probability of success.')}</p>`;
}

function factorLine(title, amount, max, extra = '') {
  return `<div class="ruler"><b>${title}</b>${extra}<span class="value-meter" aria-hidden="true"><i style="width:${(100 * amount) / max}%"></i></span><strong>${amount}<small> / ${max}</small></strong></div>`;
}

export function trustDetails(r, factors) {
  const a = r.investment;
  if (!a?.coverage)
    return `<p class="op-warning">${tr('等待 AI 核对公开来源。', 'Waiting for an agent to check sources.')}</p>`;
  const levels = [
    tr('缺失', 'Absent'),
    tr('估算', 'Estimate'),
    tr('间接', 'Indirect'),
    tr('直接', 'Direct'),
    tr('多方印证', 'Corroborated'),
  ];
  return `<section class="op-study trust-report">
    <div class="op-overview"><strong>${tr('证据与缺口', 'Evidence and gaps')}</strong><p>${html(a.limits)}</p><p>${html(a.reviewed)} · ${tr('5 项证据分相加 × 5', 'Five evidence ratings × 5')}</p></div>
    ${Object.entries(factors)
      .map(([k, name]) => {
        const level = a.coverage[k];
        const links = r.market.report.factors[k].refs.map((n) => {
          const s = r.market.report.sources[n - 1];
          return `<a href="${html(s.url)}" target="_blank" rel="noopener noreferrer">${html(s.title)} ↗</a>`;
        });
        return `<div class="allocation-factor">${factorLine(name, level, 4, `<small>${levels[level]}</small>`)}
          <div class="trust-links">${links.join('') || tr('按试做范围估算，尚无实测。', 'Estimated from pilot scope.')}</div>
        </div>`;
      })
      .join('')}
  </section>`;
}

export function priorityDetails(r, weights) {
  const a = r.investment;
  if (!a) return '';
  const waiting = {
    pending: tr(
      '市场调研已完成，等待 AI 评估资源和目标。',
      'Market research is ready. Personal review is pending.',
    ),
    research: tr('请先补全想法或等待市场调研。', 'A project brief and a current market study are needed.'),
    changed: tr(
      '资源或目标有更新。已排队复评，旧优先级停止参与排序。',
      'Context changed. The previous priority is excluded until the next review.',
    ),
  };
  return `<section class="op-study allocation-review">
    ${a.canvas ? `<div class="op-overview"><strong>${tr('画布复核','Canvas review')} · ${a.base_score} ${a.canvas.delta>=0 ? '+' : '−'} ${Math.abs(a.canvas.delta)} → ${a.score}</strong>
      <p>${html(a.canvas.reason)}</p><p>${html(a.canvas.focus)}</p>
      <button type="button" data-visit="canvas">${tr('查看画布依据','Review evidence')} ↗</button></div>`:''}
    ${
      a.parts
        ? `<div class="op-overview"><div><strong>${a.paused ? paused : zones[r.quadrant] || tr('下一步', 'Next step')}</strong><small>${tr('AI 评估', 'AI review')} · ${html(a.reviewed)}</small></div>
      <p>${html(a.move)}</p><p>${html(a.risk)}</p></div>
      <div class="op-test"><h3>${tr('手上的资源', 'Your resources')}</h3><p>${html(a.resources)}</p>
        <h3>${tr('变现目标', 'Sales or savings')}</h3><p>${html(a.goal)}</p></div>
      <div class="allocation-factor">
        ${Object.entries(parts)
          .map(([k, label]) => factorLine(label, a.parts[k], 100, `<small>${weights[k]}%</small>`))
          .join('')}
      </div>
      <p>${a.paused ? tr('项目暂缓，保留原始判断，当前投入优先级为 0。', 'Paused. Current priority is zero regardless of the factor ratings.') : tr('各项按比例加权取整。分数衡量下一步投入顺序，投入规模还要看验证程度与调研可信度。', 'Rounded weighted score for ordering the next test. Use validation and research quality to decide how much to commit.')}</p>`
        : `<p class="op-warning">${a.paused ? paused + ' · ' : ''}${waiting[a.status]}</p>`
    }
    <details class="allocation-editor" ${a.note ? 'open' : ''}><summary>${tr('补充我的资源和目标', 'Add resources and goals')}</summary>
      <form data-allocation-form>
        <label>${tr('仅保存在本机总览，供下次 AI 复评使用。请勿填写密钥。', 'Stored locally for the next review. Do not include credentials.')}
          <textarea name="note" rows="3" maxlength="600" placeholder="${tr('例如，每周有 5 小时，想优先验证第一笔回款。', 'For example, 5 hours a week and a focus on the first sale.')}">${html(a.note)}</textarea>
        </label>
        <div class="actions"><button type="submit" class="primary">${tr('保存并排队复评', 'Save and queue review')}</button></div><small role="status"></small>
      </form>
    </details>
    <div class="op-handoff"><div class="actions"><button data-research-copy>${tr('复制复评请求给 AI', 'Copy review request')}</button><button data-visit="home">${tr('项目首页', 'Project home')} ${icon('arrow')}</button></div><small role="status"></small></div>
  </section>`;
}
