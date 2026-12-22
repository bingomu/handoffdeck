import { html } from './common.js';
import { tr } from './i18n.js';

export const providers = {
  play: tr('本机试玩统计', 'Local playtest'),
  github: tr('GitHub 仓库', 'GitHub repository'),
  github_release: tr('GitHub 发布包', 'GitHub release'),
  cloudflare: 'Cloudflare',
  search_console: 'Google Search Console',
  a7s: 'A7s',
  editorial: tr('内容生产', 'Editorial activity'),
  usage: tr('已核实外部汇总', 'Verified usage'),
  waitlist: tr('开放通知候补', 'Launch waitlist'),
  ga4: 'Google Analytics',
  umami: 'Umami',
  plausible: 'Plausible',
  posthog: 'PostHog',
  mixpanel: 'Mixpanel',
  clarity: 'Microsoft Clarity',
  firebase: 'Firebase',
  matomo: 'Matomo',
};
const domains = {
  github: 'github.com',
  github_release: 'github.com',
  cloudflare: 'dash.cloudflare.com',
  waitlist: 'dash.cloudflare.com',
  search_console: 'search.google.com',
  a7s: 'a7s.ai',
  ga4: 'analytics.google.com',
};
const states = {
  auth: tr('待授权', 'Needs access'),
  error: tr('暂时读取失败', 'Read failed temporarily'),
  ready: tr('已接入，待试玩', 'Connected, awaiting play'),
  pending: tr('待日报读取', 'Awaiting daily check'),
  synced: tr('已同步', 'Synced'),
  empty: tr('已检查，暂无可核实记录', 'Checked, no verified records'),
  candidate: tr('已检测到，未确认启用', 'Detected, use unconfirmed'),
};
export const metrics = {
  start: tr('开局次数', 'Starts'),
  finish: tr('结算次数', 'Finishes'),
  again: tr('同页再玩', 'Replays in tab'),
  visits: tr('访问次数', 'Visits'),
  views: tr('浏览量', 'Views'),
  visitors: tr('访客人数', 'Visitors'),
  clones: tr('克隆次数', 'Clones'),
  cloners: tr('克隆人数', 'Cloners'),
  package_downloads: tr('发布包累计下载次数', 'Cumulative package downloads'),
  impressions: tr('展示次数', 'Impressions'),
  clicks: tr('点击次数', 'Clicks'),
  waiting: tr('候补人数', 'People waiting'),
  players: tr('试玩人数', 'Players'),
  completions: tr('完成试玩人数', 'Players finishing'),
  replays: tr('复玩人数', 'Returning players'),
  wishlists: tr('新增愿望单', 'Wishlist adds'),
  downloads: tr('下载次数', 'Downloads'),
  activations: tr('激活人数', 'Activations'),
  returning: tr('回访人数', 'Returning users'),
  generations: tr('成功生成次数', 'Generations'),
  exports: tr('导出次数', 'Exports'),
  buyers: tr('付费人数', 'Buyers'),
  submitted: tr('非示例提交', 'Submissions'),
  approved: tr('系统过审稿', 'System approvals'),
  delivered: tr('交付定稿', 'Final drafts'),
  sample_submitted: tr('示例或未核实提交', 'Sample or unverified submissions'),
  sample_approved: tr('示例或未核实过审稿', 'Sample or unverified approvals'),
  visits_7d: tr('近 7 天访问次数', '7-day visits'),
  views_7d: tr('近 7 天浏览量', '7-day views'),
};
const number = (n) => n.toLocaleString('en-US');
const path = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const sparkle = path('M9 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9ZM19 2v7m-3.5-3.5h7M19 16v5m-2.5-2.5h5');
const rescan = path('M21 12a9 9 0 1 1-3-6.7L21 8m0-6v6h-6');
const down = path('m6 9 6 6 6-6');
const scanning = tr('正在检查本机项目和已授权接口…', 'Checking local projects and authorized APIs…');

function trustedLink(source) {
  if (source.state !== 'auth' || !source.link) return '';
  try {
    const url = new URL(source.link);
    if (
      url.protocol !== 'https:' ||
      url.username ||
      url.password ||
      url.port ||
      url.hostname !== domains[source.provider]
    )
      return '';
    return `<a target="_blank" rel="noopener noreferrer" href="${html(url.href)}">${tr('去授权', 'Grant access')} ${path('M7 17 18 6M8 6h10v10')}</a>`;
  } catch {
    return '';
  }
}

function sourceRow({ project, source }, single) {
  const { state, provider, scope, last } = source;
  const status = Object.hasOwn(states, state) ? state : 'candidate';
  const target =
    provider === 'play'
      ? playScope[scope]
      : provider === 'editorial' && scope === 'editorial'
        ? tr('编辑日报', 'Editorial report')
        : provider === 'usage'
          ? {
              game: tr('游戏', 'Game'),
              desktop: tr('桌面应用', 'Desktop app'),
              ai: tr('AI 产品', 'AI product'),
            }[scope]
          : scope;
  const stamp =
    last && !isNaN(Date.parse(last))
      ? new Date(last).toLocaleString(tr('zh-CN', 'en-US'), { dateStyle: 'short', timeStyle: 'short' })
      : '';
  return `<div class="pulse-source">
    <div>${single ? '' : `<b>${html(project)}</b> · `}${html(providers[provider])}
      ${target ? `<small>${html(target)}</small>` : ''}
    </div>
    <div><span data-pulse-state="${status}">${states[status]}</span>
      ${stamp ? `<small>${tr('上次读取', 'Last read')} ${html(stamp)}</small>` : ''}
    </div>
    ${trustedLink(source)}
  </div>`;
}

function review(projects, single) {
  const checked = projects.filter((p) => p.pulse?.checked);
  const rows = projects.flatMap((p) =>
    (p.pulse?.sources || [])
      .filter((s) => Object.hasOwn(providers, s.provider))
      .map((source) => ({ project: p.project, source })),
  );
  const order = Object.keys(states);
  rows.sort((a, b) => order.indexOf(a.source.state) - order.indexOf(b.source.state));
  const count = (state) => rows.filter((r) => r.source.state === state).length;
  const needsAccess = rows.filter((r) => r.source.state === 'auth');
  const github = needsAccess.some((r) => ['github', 'github_release'].includes(r.source.provider));
  const browser = needsAccess.some((r) => r.source.mode === 'browser');
  const empty = checked.filter((p) => !p.pulse.sources?.length);
  const waiting = projects.filter((p) => !p.pulse?.checked && !p.pulse?.sources?.length);
  const names = (list) => (single ? '' : html(list.map((p) => p.project).join(tr('、', ', '))) + ' · ');
  return `<details class="pulse-review">
    <summary>
      <span>${tr('已查项目', 'Projects checked')} <b>${checked.length}/${projects.length}</b></span>
      <span>${tr('已同步来源', 'Sources synced')} <b>${count('synced')}</b></span>
      ${count('ready') ? `<span>${tr('待试玩', 'Ready to play')} <b>${count('ready')}</b></span>` : ''}
      <span ${count('auth') ? 'class="pulse-auth"' : ''}>${states.auth} <b>${count('auth')}</b></span>
      <strong>${tr('核对来源', 'Review sources')} ${down}</strong>
    </summary>
    ${github ? `<p>${tr('请在本机用有权查看仓库流量的账号登录 GitHub CLI，日报会自动复查。', 'Sign in to GitHub CLI on this computer with access to repository traffic. The daily report will check again.')}</p>` : ''}
    ${browser ? `<p>${tr('请在对应平台登录并确认权限，Codex 日报会自动复查。', 'Sign in and confirm access. The Codex daily report will check again.')}</p>` : ''}
    ${rows.map((row) => sourceRow(row, single)).join('')}
    ${empty.length ? `<p>${names(empty)}${tr('未检测到可接入的数据源，无需授权。', 'No supported source detected. No access needed.')}</p>` : ''}
    ${waiting.length ? `<p>${names(waiting)}${tr('尚未检查。', 'Not checked yet.')}</p>` : ''}
  </details>`;
}

// Keep each project's providers separate. Missing days are gaps, never zeroes.
function series(records, metric) {
  const values = new Map();
  for (const { date, metrics } of records) {
    const value = metrics?.[metric];
    if (Number.isFinite(value) && value >= 0) values.set(date, value);
  }
  if (!values.size) return null;
  const dates = [...values.keys()].sort();
  const end = dates.at(-1);
  const start = Math.max(Date.parse(dates[0]), Date.parse(end) - 13 * 86400000);
  const days = [];
  for (let t = start; t <= Date.parse(end); t += 86400000) {
    const date = new Date(t).toISOString().slice(0, 10);
    days.push({ date, value: values.get(date) });
  }
  return { metric, days, end, latest: values.get(end), values };
}

function trend({ metric, days, end, latest }, selected, provider) {
  const high = Math.max(1, ...days.map((d) => d.value ?? 0));
  const zone = provider === 'github' ? ' UTC' : '';
  const label = (date, value) => `${date}${zone} · ${metrics[metric]} ${number(value)}`;
  const bars = days
    .map(({ date, value }) => {
      if (value === undefined) return '<i aria-hidden="true"></i>';
      const title = label(date, value);
      return `<button type="button" title="${title}" aria-label="${title}" data-pulse-day aria-pressed="${date === end}"
        style="--height:${(value / high) * 100}%"><i></i></button>`;
    })
    .join('');
  return `<div data-pulse-plot="${metric}" ${!selected ? 'hidden' : ''}>
    <output>${provider === 'editorial' ? label(end, latest) : (days.length === 1 ? tr('最近记录', 'Latest record') : tr('最近更新至', 'Latest data through')) + ' ' + end + zone}</output>
    ${
      days.length > 1
        ? `<div class="pulse-bars">${bars}</div>
      <div class="pulse-range"><span>${days[0].date.slice(5)}</span><span>${end.slice(5)}</span></div>`
        : ''
    }
  </div>`;
}

function metricButton(item, current, provider) {
  // Only editorial activity counts additive events. Visitors, players and waitlist snapshots must stay daily.
  const amount =
    provider === 'editorial' ? [...item.values.values()].reduce((sum, n) => sum + n, 0) : item.latest;
  return `<button type="button" data-pulse-metric="${item.metric}" aria-pressed="${item === current}">${metrics[item.metric]} <b>${number(amount)}</b></button>`;
}

function sourceNote({ provider, data, version }) {
  if (provider === 'github_release')
    return `${html(version)} · ${tr('仅统计此版本的下载次数，安装和活跃情况待验证。', 'Downloads of this version only. Installs and active use are unverified.')}`;
  if (provider === 'waitlist')
    return tr('当日候补人数快照，不代表已购买。', 'A snapshot of people waiting, separate from purchases.');
  if (provider === 'usage')
    return tr('各项为最近一个有记录日的外部数据。', 'Latest observed day for each external metric.');
  if (provider === 'editorial') {
    const dates = data.flatMap((item) => [...item.values.keys()]).sort();
    return `${dates[0]} – ${dates.at(-1)} · ${tr('有记录日合计，过审和定稿均指文稿。', 'Recorded days only. Approvals and final drafts refer to scripts.')}`;
  }
  return '';
}

function providerData(provider, records) {
  let version;
  if (provider === 'github_release') {
    // A release starts a new counter, so never plot a version change as a drop in traffic.
    version = records.reduce((last, row) => (row.date > last.date ? row : last)).version;
    records = records.filter((row) => version && row.version === version);
  }
  const data = Object.keys(metrics)
    .map((k) => series(records, k))
    .filter(Boolean)
    .sort((a, b) => b.end.localeCompare(a.end));
  return { provider, version, data };
}

// Repainting the board should not reset a metric chosen in the daily report.
const selections = new Map();

function charts(project, single) {
  const groups = new Map();
  for (const record of project.pulse?.signals || []) {
    if (
      !Object.hasOwn(providers, record.provider) ||
      !/^\d{4}-\d\d-\d\d$/.test(record.date) ||
      isNaN(Date.parse(record.date))
    )
      continue;
    if (!groups.has(record.provider)) groups.set(record.provider, []);
    groups.get(record.provider).push(record);
  }
  const sources = [...groups]
    .map(([provider, records]) => providerData(provider, records))
    .filter((s) => s.data.length)
    .sort((a, b) => b.data[0].end.localeCompare(a.data[0].end));
  if (!sources.length) return '';
  const entry = single ? new URLSearchParams(location.search).get('entry') : '';
  const selected = selections.get(project.instance);
  const fromEntry = sources.find(({ provider, data }) =>
    data.some(({ metric }) => entry === `pulse_${provider}_${metric}`),
  );
  const active = fromEntry || sources.find((s) => s.provider === selected?.provider) || sources[0];
  const choice =
    active.data.find(({ metric }) =>
      fromEntry ? entry === `pulse_${active.provider}_${metric}` : metric === selected?.metric,
    ) || active.data[0];
  if (fromEntry) selections.set(project.instance, { provider: active.provider, metric: choice.metric });
  const select =
    sources.length > 1
      ? `<select aria-label="${tr('切换数据源', 'Switch data source')}" data-pulse-provider>
    ${sources.map((s) => `<option value="${s.provider}" ${s === active ? 'selected' : ''}>${providers[s.provider]}</option>`).join('')}</select>`
      : `<span>${providers[sources[0].provider]}</span>`;
  return `<div class="pulse-chart" data-pulse-project="${html(project.instance)}">
    <div class="pulse-heading"><b>${single ? tr('运营趋势', 'Trends') : html(project.project)}</b>${select}</div>
    ${sources
      .map((s) => {
        const current = s === active ? choice : s.data[0];
        const status = project.pulse.sources?.find((source) => source.provider === s.provider)?.state;
        const historic = status && status !== 'synced';
        const note = sourceNote(s);
        return `<div data-pulse-source="${s.provider}" ${s === active ? '' : 'hidden'}>
      ${historic ? `<p class="pulse-note">${states[status]} · ${tr('仅显示历史记录，暂不参与验证评分。', 'Historical data only. Excluded from validation until synced.')}</p>` : ''}
      ${note ? `<p class="pulse-note">${note}</p>` : ''}
      <div class="pulse-metrics">
        ${s.data.map((item) => metricButton(item, current, s.provider)).join('')}
      </div>
      ${s.data.map((item) => trend(item, item === current, s.provider)).join('')}
    </div>`;
      })
      .join('')}
  </div>`;
}

const playScope = {
  match: tr('快速赛或整届杯赛计一局', 'One quick match or full cup per run'),
  night: tr('从开市到当晚结算计一局', 'One market night per run'),
  campaign: tr('从起兵到战役结算计一局', 'One complete campaign per run'),
  round: tr('从开始到结算计一局', 'One round per run'),
};
function playLaunches(projects, single) {
  const games = projects.flatMap((p) => {
    const s = p.pulse?.sources?.find((s) => s.provider === 'play');
    return s && Object.hasOwn(playScope, s.scope) ? [{ p, s }] : [];
  });
  const waiting = projects.filter((p) => p.pulse?.recommend);
  if (!games.length && !waiting.length) return '';
  return `<section class="play-sources">
    <div class="play-header"><h3>${tr('AI 推荐接入', 'Recommended setup')}</h3>
    ${games.length ? `<span>${tr('接力板 · 本机试玩统计', 'HandoffDeck · Local playtests')}</span>` : ''}</div>
    ${
      games.length
        ? `<p>${tr('适合离线原型。从这里启动，记录开局、结算和同页再玩次数，原安装包与存档不变。', 'For offline prototypes. Start here to count starts, finishes and same-tab replays. Installed games and saves stay unchanged.')}</p>
    <div class="play-list">${games
      .map(
        ({ p, s }) => `<div class="play-choice">
      <div><b>${html(p.project)}</b> <small>v${html(s.version)}</small><span>${playScope[s.scope]}</span></div>
      <button type="button" data-play-launch="${html(p.instance)}" ${s.state === 'error' ? 'disabled' : ''} aria-label="${html(p.project)} · ${tr('开始试玩', 'Playtest')}">${path('M6 4v16l13-8Z')}${s.state === 'error' ? tr('待修复', 'Unavailable') : tr('开始试玩', 'Playtest')}</button>
    </div>`,
      )
      .join('')}</div>
    <details class="play-cloud"><summary>${tr('什么时候需要 GameAnalytics？', 'When would I need GameAnalytics?')}</summary>
      <p>${tr('邀请其他设备上的玩家测试时，可按游戏分析关卡开始、失败和完成情况。届时需要注册或登录，并授权发送事件。当前仅本机计数，无法计算独立玩家或跨日留存。', 'For external playtests, measure level starts, failures and completions by game. Account access and permission to send events are needed then. Local counts cannot identify players or measure retention across days.')}
        <a href="https://docs.gameanalytics.com/events-metrics-and-filtering/event-types/event-types-introduction/" target="_blank" rel="noreferrer noopener">${tr('平台说明', 'Event guide')}</a>
      </p>
    </details>`
        : ''
    }
    ${waiting.map((p) => `<div class="play-plan"><b>${html(p.project)}</b><span>${plans[p.pulse.recommend] || plans.unknown}</span></div>`).join('')}
  </section>`;
}

const plans = {
  game: tr(
    '推荐本机试玩统计。AI 需先核对可试玩版本和结算条件，再接入。',
    'Local playtests. Verify the playable build and completion rules before connecting.',
  ),
  web: tr(
    '推荐 A7s。先核对正式域名和访问权限，再按页面查看访客和浏览量。',
    'A7s. Verify the production site and account access to track page views and visitors.',
  ),
  app: tr(
    '推荐 PostHog。先确认产品的核心操作和数据发送权限，再分析激活与回访。',
    'PostHog. Verify activation events and permission to share data before tracking return use.',
  ),
  unknown: tr(
    '先明确产品要验证的核心行为。可从本机经营记录开始，暂不申请第三方账号。',
    'Start with local operating records while identifying which user action to measure.',
  ),
};

async function openPlaytest(button, play, say) {
  if (button.disabled) return;
  const tab = window.open('about:blank', '_blank');
  if (tab) tab.opener = null;
  button.disabled = true;
  try {
    const { url } = await play(button.dataset.playLaunch);
    const address = new URL(url);
    if (
      address.protocol !== 'http:' ||
      address.hostname !== '127.0.0.1' ||
      !address.port ||
      address.username ||
      address.password
    )
      throw Error();
    if (tab) tab.location.replace(address.href);
    else location.assign(address.href);
  } catch {
    tab?.close();
    say(tr('暂时无法打开试玩，请重新检查来源。', 'Cannot open this build. Check sources again.'));
  } finally {
    button.disabled = false;
  }
}

export function pulse(projects, { single = false, coverage = '' } = {}) {
  const active = projects.filter((p) => p.available !== false && !p.demo);
  if (!active.length) return '';
  const recorded = active.some((p) => p.pulse?.checked);
  const cards = active.map((p) => charts(p, single)).join('');
  return `<section class="pulse-panel">
    <div class="pulse-intro">
      <div>
        <h2>${tr('自动接入运营数据', 'Connect operating data')}</h2>
        <p>${tr('现在检查项目和已授权接口。已绑定的网页报表由 Codex 日报读取。', 'Scan local projects and refresh authorized APIs. The Codex daily report reads browser data.')}</p>
      </div>
      <button class="primary" type="button" data-pulse-run ${recorded ? `title="${tr('重新检查来源', 'Check sources again')}"` : ''}>${recorded ? rescan : sparkle}<span>${tr('AI 帮我接入', 'Connect with AI')}</span></button>
    </div>
    <p class="pulse-status" role="status"></p>
    ${review(active, single)}
    ${coverage}
    ${playLaunches(active, single)}
    ${cards ? `<div class="pulse-charts">${cards}</div>` : ''}
  </section>`;
}

export function bindPulse(root, { run, say, play }) {
  let busy = false;
  function remember(group) {
    const id = group.closest('.pulse-chart').dataset.pulseProject;
    const metric = group.querySelector('[data-pulse-metric][aria-pressed="true"]').dataset.pulseMetric;
    selections.set(id, { provider: group.dataset.pulseSource, metric });
  }
  root.addEventListener('change', (e) => {
    if (!e.target.matches('[data-pulse-provider]')) return;
    for (const row of e.target.closest('.pulse-chart').querySelectorAll('[data-pulse-source]')) {
      row.hidden = row.dataset.pulseSource !== e.target.value;
      if (!row.hidden) remember(row);
    }
  });
  root.addEventListener('click', async (e) => {
    const launch = e.target.closest('[data-play-launch]');
    if (launch) return openPlaytest(launch, play, say);
    const point = e.target.closest('[data-pulse-day]');
    if (point) {
      const plot = point.closest('[data-pulse-plot]');
      plot.querySelector('output').textContent = point.title;
      for (const bar of plot.querySelectorAll('[data-pulse-day]'))
        bar.setAttribute('aria-pressed', String(bar === point));
      return;
    }
    const metric = e.target.closest('[data-pulse-metric]');
    if (metric) {
      const group = metric.closest('[data-pulse-source]');
      for (const button of group.querySelectorAll('[data-pulse-metric]'))
        button.setAttribute('aria-pressed', String(button === metric));
      for (const plot of group.querySelectorAll('[data-pulse-plot]'))
        plot.hidden = plot.dataset.pulsePlot !== metric.dataset.pulseMetric;
      remember(group);
      return;
    }
    const button = e.target.closest('[data-pulse-run]');
    if (!button || busy) return;
    busy = true;
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    root.querySelector('.pulse-status').textContent = scanning;
    let error = '';
    try {
      await run();
    } catch {
      error = tr('检查未完成，请稍后重试。', 'Check incomplete. Please try again.');
    } finally {
      busy = false;
      // run() can repaint the panel, or the user may have left this view.
      const current = root.querySelector('[data-pulse-run]');
      if (current) {
        current.disabled = false;
        current.removeAttribute('aria-busy');
        root.querySelector('.pulse-status').textContent = error;
        if (!root.hidden && root.isConnected) {
          if (error) say(error);
          else root.querySelector('.pulse-review').open = true;
        }
      }
    }
  });
}
