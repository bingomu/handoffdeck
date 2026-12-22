import {tr} from './i18n.js';

// The columns and colors match the business model, while edits live separately.
export const leanLayout = {
  leanProblem:'partners', leanSolution:'activities', leanMetrics:'resources',
  leanValue:'value', leanAdvantage:'relationships', leanChannels:'channels',
  leanCustomers:'customers', leanCosts:'costs', leanRevenue:'revenue',
};

export function leanCells(model) {
  return {
    leanProblem:[tr('核心问题','Problem'), 'demand',
      tr('最近一次遇到这个问题时，用户怎么解决？为此花了多少时间或钱？',
        'What did the customer do last time? How much time or money did that cost?'),
      'M10 3a7 7 0 1 0 .01 14A7 7 0 0 0 10 3m5 12 6 6M10 7v3m0 3v.1'],
    leanSolution:[tr('解决方案','Solution'), 'edge',
      tr('只保留一个关键步骤，用户能独立解决这个问题吗？',
        'Could a customer solve the problem independently with just the core step?'),
      'M9 18c0-4-4-4-4-9a7 7 0 0 1 14 0c0 5-4 5-4 9H9Zm1 3h4M9 9l3 3 3-3m-3 3v6'],
    leanMetrics:[tr('关键指标','Key metrics'), 'demand',
      tr('先确定统计周期和分母。达到什么数值才值得继续投入？',
        'Define the measurement window and denominator. What result would justify more investment?'),
      'M2 13h5l4-10 4 18 3-8h4'],
    leanValue:[tr('独特价值主张','Unique value'), ...model.value.slice(1)],
    leanAdvantage:[tr('竞争壁垒','Unfair advantage'), 'edge',
      tr('明天竞品就能复制功能，客户仍会因为什么留下？用一次真实选择来检验。',
        'If a competitor copied the features tomorrow, what would keep a customer? Check a real choice.'),
      'M12 2 4 5v6c0 5 3 8 8 11 5-3 8-6 8-11V5l-8-3ZM9 11l2 2 4-4'],
    leanChannels:model.channels, leanCustomers:model.customers,
    leanCosts:model.costs, leanRevenue:model.revenue,
  };
}

function metricLine(metric) {
  const label=metric?.name || metric?.title;
  if (!label) return '';
  const value=n=>n==null || n==='' ? tr('未记录','Unknown') : n.toLocaleString('en-US')+(metric.unit || '');
  const goal=metric.target!=null && metric.target!==''
    ? ' · '+tr('目标 ','Target ')+value(metric.target) : '';
  return label+'\n'+tr('当前 ','Current ')+value(metric.current)+goal;
}

// Reuse evidence only for identical statements. A proven feature does not
// establish either product-market fit or a durable advantage.
export function leanSource(key,project,entry) {
  const market=project.market?.report;
  const steps=project.journey?.steps;
  let text, label, source;
  switch (key) {
    case 'leanProblem':
      text=(project.instance==='sample-album' && steps?.idea?.evidence) ||
        entry('weaknesses').text || market?.factors?.demand?.why || steps?.idea?.evidence;
      source=entry('threats').text;
      label=tr('问题假设','Hypothesis');
      break;
    case 'leanSolution':
      text=entry('resources').text || project.profile?.summary;
      source=entry('activities').text;
      label=tr('方案假设','Hypothesis');
      break;
    case 'leanMetrics': {
      const profile=project.profile;
      const metric=metricLine(profile?.metric);
      const result=metricLine(profile?.okrs?.find(o=>o.results?.length)?.results[0]);
      text=metric || result;
      source=metric && result;
      label=profile?.draft ? tr('指标草案','Draft metric') : tr('项目指标','Project metric');
      break;
    }
    case 'leanAdvantage':
      text=entry('strengths').text || market?.factors?.edge?.why;
      source=market?.factors?.edge?.why;
      label=tr('壁垒待验证','Unproven moat');
      break;
    default: {
      const linked=entry(leanLayout[key]);
      // A model override is the source, never a removable lean override.
      return {text:linked.text,status:linked.status,source:linked.text,
        result:linked.manual ? null : linked.result,
        label:linked.manual ? tr('商业模式','Model')+' · '+
          (linked.verified ? tr('已验证','Verified') : tr('待验证','Unconfirmed')) : linked.label};
    }
  }
  return {text:text || '',label:text ? label : tr('待梳理','Open'),source};
}
