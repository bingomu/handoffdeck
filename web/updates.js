import { html, send } from './common.js';
import { tr, isEnglish } from './i18n.js';

const sources = {
  handoffdeck: { name: tr('接力板', 'HandoffDeck'), repo: 'bingomu/handoffdeck' },
  archify: { name: 'Archify', repo: 'tt-a1i/archify' },
};
const states = {
  missing: tr('未找到本机安装', 'Installation not found'),
  unknown: tr('未能确认最新版本', 'Latest version unverified'),
  current: tr('已是最新稳定版', 'Up to date'),
  ahead: tr('本机版本领先', 'Local version ahead'),
  update: tr('有新版本', 'Update available'),
};
const panel = document.createElement('section');
panel.id = 'versions';
panel.setAttribute('aria-label', tr('版本与更新', 'Versions and updates'));
panel.innerHTML = `<div class="releases" aria-live="polite"></div>
  <div class="version-bar">
    <button class="version-toggle" aria-expanded="false" aria-controls="versionDetails"></button>
    <button class="refresh-versions"></button>
  </div>
  <div id="versionDetails" hidden></div>
  <div class="copy-result" role="status"></div>`;
document.querySelector('footer').before(panel);
const toggle = panel.querySelector('.version-toggle');
const refresh = panel.querySelector('.refresh-versions');
const details = panel.querySelector('#versionDetails');
const notices = panel.querySelector('.releases');
const feedback = panel.querySelector('.copy-result');
const keys = Object.keys(sources);
let last = 0,
  busy = false,
  versions,
  session;

const release = (key) => 'https://github.com/' + sources[key].repo + '/releases';
const number = (v) => (typeof v === 'string' && /^\d{1,9}\.\d{1,9}\.\d{1,9}$/.test(v) ? 'v' + v : '');
const local = (key) =>
  sources[key].name + ' ' + (number(versions[key].installed) || tr('未安装', 'not installed'));
function prompt(key) {
  const entry = versions[key];
  const target = entry.status === 'update' ? number(entry.latest) : '';
  const info = local(key) + (target ? ' → ' + target : '');
  const verify =
    key === 'archify'
      ? tr(
          '核对 .agents 和 .codex 中的 Archify，保留本机文字编辑及其他定制。重新生成并实测接力板流程图，检查交互与 HTML 导出。核对已接入项目中仍在维护的 Archify 图，按现有源稿同步生成，保留跨图链接及历史快照。',
          'Check Archify in .agents and .codex and preserve local text editing and other customizations. Regenerate and test the HandoffDeck workflow, interactions and HTML export. Check maintained Archify diagrams in connected projects, rebuild them from their sources and preserve cross-links and historical snapshots.',
        )
      : tr(
          '核对接力板项目经理、各项目的接力板和本地源码，保留任务、笔记、项目资料和本机改动。逐个验证项目绑定、总览和两类图。',
          'Check the HandoffDeck manager, project copies and source. Keep tasks, notes, profiles and local changes. Verify project identities, the hub and both diagrams.',
        );
  return tr(
    `请帮我检查并更新 ${info}。从 ${release(key)} 核实最新稳定版。先备份，缺失时安装，有新版才升级，不降级。${verify} 遇到无法安全合并的改动先停下说明。仅限本机，不发布、不上传项目数据。请报告版本和验证结果。`,
    `Check and update ${info}. Verify the latest stable release at ${release(key)}. Back up first, install if missing, upgrade only if newer, never downgrade. ${verify} Stop for unresolved conflicts. Work locally, without publishing or uploading project data. Report versions and verification results.`,
  );
}

function copyButton(key) {
  return `<button type="button" data-copy-version="${key}">${tr('复制给 Agent', 'Copy for Agent')}</button>`;
}
function render() {
  const updates = keys.filter((key) => versions[key].status === 'update' && number(versions[key].latest));
  toggle.textContent = keys.map(local).join('　·　');
  notices.innerHTML = updates
    .map(
      (key) => `<div class="version-notice">
    <div><strong>${sources[key].name} ${states.update}</strong>
    <span>${number(versions[key].installed)} → <a target="_blank" rel="noopener noreferrer" href="${release(key)}/tag/${number(versions[key].latest)}">${number(versions[key].latest)}</a></span></div>
    ${copyButton(key)}</div>`,
    )
    .join('');
  details.innerHTML =
    keys
      .map((key) => {
        const row = versions[key];
        const date = row.checked_at
          ? new Date(row.checked_at * 1000).toLocaleString(isEnglish ? 'en' : 'zh-CN', {
              dateStyle: 'short',
              timeStyle: 'short',
            })
          : '';
        const upstream = number(row.latest);
        const state =
          row.disabled && row.installed
            ? tr('联网检查已关闭', 'Online checks disabled')
            : states[row.status] || states.unknown;
        return `<div class="version-row"><div>
      <strong>${local(key)}</strong> · ${html(state)}
      <small><a href="${release(key)}" target="_blank" rel="noopener noreferrer">${tr('公开稳定版', 'Public releases')} ${upstream}</a>
      ${date ? ' · ' + tr('上次核实 ', 'Verified ') + html(date) : ''}</small>
      </div>${updates.includes(key) ? '' : copyButton(key)}</div>`;
      })
      .join('') +
    `<p>${tr('将指令粘贴给 Agent 后再安装或升级。', 'Paste the instructions into your agent to install or update.')}</p>`;
}
async function check(manual) {
  busy = true;
  last = Date.now();
  refresh.disabled = true;
  refresh.textContent = tr('检查中…', 'Checking…');
  if (!versions) toggle.textContent = tr('版本详情', 'Versions');
  try {
    const response = await send('/api/versions', session, { refresh: manual });
    if (keys.some((key) => !response[key])) throw Error();
    versions = response;
    render();
    if (manual) feedback.replaceChildren();
  } catch {
    if (!versions) toggle.textContent = tr('未能获取版本', 'Versions unavailable');
    notices.replaceChildren();
    details.textContent = tr(
      '版本检查失败，请重新打开工作台后再试。',
      'Version check failed. Reopen the workspace and retry.',
    );
  } finally {
    busy = false;
    refresh.disabled = false;
    refresh.textContent = tr('检查更新', 'Check for updates');
    if (manual) expand(true);
  }
}
function expand(open) {
  toggle.setAttribute('aria-expanded', String(open));
  details.hidden = !open;
}
toggle.onclick = () => expand(details.hidden);
refresh.onclick = () => check(true);
panel.addEventListener('click', async (event) => {
  const key = event.target.closest('[data-copy-version]')?.dataset.copyVersion;
  if (!keys.includes(key)) return;
  const instruction = prompt(key);
  try {
    await navigator.clipboard.writeText(instruction);
    feedback.textContent = tr(
      `已复制 ${sources[key].name} 指令，粘贴到 Agent 对话即可。`,
      `${sources[key].name} instructions copied. Paste into your agent chat.`,
    );
  } catch {
    feedback.innerHTML = `<label>${tr('请手动复制以下指令', 'Copy these instructions manually')}<textarea readonly rows="4"></textarea></label>`;
    const field = feedback.querySelector('textarea');
    field.value = instruction;
    field.select();
  }
});

export function checkUpdates(activeSession, engineChanged = false) {
  if (busy || (!engineChanged && Date.now() - last < 5 * 60 * 1000)) return;
  session = activeSession;
  check(false);
}
