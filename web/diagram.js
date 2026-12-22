import { html } from './common.js';
import { tr, isEnglish } from './i18n.js';

const panel = document.querySelector('#nativeDiagram');
const lang = isEnglish ? 'en' : 'zh';
let current = '',
  refresh,
  visibleCopy,
  download,
  pending;
function dismiss() {
  panel.classList.remove('expanded');
  document.body.classList.remove('reading-diagram');
  if (document.fullscreenElement === panel) document.exitFullscreen().catch(() => {});
}
function reset() {
  clearInterval(refresh);
  visibleCopy = '';
  pending?.abort();
  if (download) URL.revokeObjectURL(download);
  dismiss();
  panel.replaceChildren();
}
async function expand() {
  if (panel.classList.contains('expanded')) {
    dismiss();
  } else {
    try {
      await panel.requestFullscreen();
    } catch {
      document.body.classList.add('reading-diagram');
    }
    panel.classList.add('expanded');
  }
  setLabel();
}
function setLabel() {
  const button = panel.querySelector('[data-expand]');
  if (button)
    button.textContent = panel.classList.contains('expanded')
      ? tr('退出全屏', 'Exit full screen')
      : tr('全屏', 'Full screen');
}
document.addEventListener('fullscreenchange', () => {
  if (!document.fullscreenElement) {
    dismiss();
    setLabel();
  }
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && panel.classList.contains('expanded')) {
    dismiss();
    setLabel();
  }
});
window.addEventListener('message', ({source, data}) => {
  const frame = panel.querySelector('iframe[data-structure]');
  if (!frame || source !== frame.contentWindow || data?.type !== 'hd-arch-height') return;
  if (Number.isFinite(data.height) && data.height > 0 && data.height < 5000)
    frame.style.height = (data.height + 3) + 'px';
});

function display(kind, version, content, update) {
  const workflow = kind === 'workflow';
  const title = workflow ? tr('任务流程图', 'Task workflow') : tr('系统架构图', 'System architecture');
  const hint = workflow ? tr('按任务环节同步', 'Synced by stage') : tr('本地只读 · 每分钟更新', 'Local source · Updates every minute');
  visibleCopy = content;
  if (download) URL.revokeObjectURL(download);
  download = URL.createObjectURL(new Blob([content], { type: 'text/html;charset=utf-8' }));
  panel.innerHTML = `<div class="diagram-tools">
    <span role="status">${workflow ? 'Archify v' + html(version) + ' · ' : ''}${hint}</span>
    ${workflow ? '' : `<button type="button" data-rescan>${tr('重新扫描', 'Rescan')}</button>`}
    <a href="${html(download)}" download="${kind}-${lang}.html">${tr('下载交互图 HTML', 'Download HTML')}</a>
    <button data-expand type="button"></button>
    </div>
    <iframe id="diagramFrame" sandbox="allow-scripts allow-downloads" referrerpolicy="no-referrer" title="${title}"></iframe>`;
  panel.querySelector('[data-expand]').onclick = expand;
  setLabel();
  if (!workflow) {
    const frame = panel.querySelector('iframe');
    frame.dataset.structure = '';
    frame.style.filter = 'none';
    frame.srcdoc = content;
    panel.querySelector('[data-rescan]').onclick = update;
    return;
  }
  // Keep untrusted task strings away from the parent's session and storage.
  // Apply this restriction to the embedded copy only, preserving the verified download.
  const policy = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; font-src data:; img-src data: blob:; worker-src blob:; form-action 'none'; base-uri 'none'">`;
  // The full-page reader reserves space for a wide toolbar. Fit the nested viewport too.
  const layout = `<style>
    /* Adapt only the embedded classic theme. Keep alternate presets and
       the downloaded Archify document under the reader's control. */
    @media screen {
      html[data-theme="dark"][data-preset="classic"] {
        --bg:#28262a; --panel:#312f33; --panel-border:#5b575d; --mask:#302e32;
        --grid:#504c52; --canvas-dot:#e3d7e023; --lane-stroke:#837984; --lane-fill:#312f3380;
        --text:#fffafa; --text-muted:#e2dbe1; --text-dim:#bcb2bd; --text-faint:#d3cdd2;
        --toolbar-bg:#373538f5; --toolbar-menu-bg:#373538; --toolbar-border:#776f79;
        --toolbar-hover:#594151; --toolbar-text:#fff8fa;
        --frontend-stroke:#82c5d6; --backend-stroke:#85c6a5; --security-stroke:#ec939d;
        --arrow:#cbbdcb; --arrow-emphasis:#85c6a5; --arrow-dashed:#c1aad9;
      }
    }
    html:not([data-present="true"]) .header {padding-right: 370px; margin-bottom: 12px}
    html:not([data-present="true"]) .header h1 {font-size: 18px; line-height: 1.35; overflow-wrap:anywhere}
    html:not([data-present="true"]) .diagram-container > svg {max-height: max(455px, calc(100dvh - 190px))}
    @media(max-width:950px) {
      html:not([data-present="true"]) body {padding: 14px}
      html:not([data-present="true"]) .toolbar {position: relative; justify-content:end; inset:auto; margin: 0 0 8px; width:100%}
      html:not([data-present="true"]) .header {padding: 0; margin:0 0 10px}
      html:not([data-present="true"]) .header-row {flex-wrap:nowrap; align-items:center; gap:8px}
      html:not([data-present="true"]) .header h1 {font-size:16px}
      html:not([data-present="true"]) .diagram-container {padding: 12px 12px 68px; min-height:280px}
    }
    @media(max-width:430px) {
      html:not([data-present="true"]) body {padding: 10px}
      .toolbar-group button {padding-inline:6px!important}
      .diagram-nav {flex-wrap:wrap; justify-content:center; right:6px; max-width:calc(100% - 12px); gap:2px}
      .diagram-nav button {white-space:nowrap; padding-inline:5px}
      html:not([data-present="true"]) .diagram-container {padding-bottom:116px}
      .diagram-nav [aria-controls="route-probe"],.diagram-nav #btn-semantic-lens {min-width:65px}
      .diagram-nav:after {content:""; flex-basis:100%; order:1; height:0}
      .diagram-nav button[data-view] {order:2}
      #btn-present {display:none}
    }
  </style>
  <script>
    window.addEventListener('message', ({source,data}) => {
      if (source!==parent || data?.type!=='hd-appearance' || !['dark','light'].includes(data.theme)) return;
      if (document.documentElement.dataset.theme!==data.theme) document.getElementById('btn-theme')?.click();
    });
  </script>`;
  panel.querySelector('iframe').srcdoc = content
    .replace(/<head\b[^>]*>/i, (tag) => tag + policy)
    .replace(/<\/head>/i, (tag) => layout + tag);
}

export async function syncDiagram(kind, items, session, version) {
  const local = kind === 'architecture';
  const key = local ? JSON.stringify([kind,items.map(t=>[t.id,t.status])]) :
    kind && items.length ? JSON.stringify([kind, version, items.map((t) => [t.id, t.version])]) : '';
  if (current === key) return;
  current = key;
  reset();
  if (!key) return;
  const controller = (pending = new AbortController());
  const message = document.createElement('div');
  message.className = 'sync-message';
  message.setAttribute('role', 'status');
  panel.append(message);
  if (!version && !local) {
    message.textContent = tr(
      '本机未找到 Archify。可在页底复制安装指令。',
      'Archify is missing. Copy installation instructions at the bottom of the page.',
    );
    return;
  }
  message.textContent = local ? tr('正在读取本地项目结构…', 'Reading local source…') : tr(
    'Archify 正在根据最新待办生成交互图…',
    'Archify is building the diagram from current tasks…',
  );
  let busy = false;
  async function update() {
    if (busy || controller.signal.aborted) return;
    busy = true;
    const rescan = panel.querySelector('[data-rescan]');
    if (rescan) rescan.disabled = true;
    try {
      const response = await fetch('/api/diagram', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-HandoffDeck-Session': session },
        body: JSON.stringify({ kind, lang }),
        signal: controller.signal,
      });
      if (!response.ok) throw await response.json();
      const content = await response.text();
      if (!response.headers.get('content-type')?.startsWith('text/html') || !/<head\b/i.test(content))
        throw Error();
      if (controller.signal.aborted) return;
      if (visibleCopy !== content) display(kind, version, content, update);
      else if (local) panel.querySelector('[role="status"]').textContent = tr(
        '刚刚扫描 · 结构未变', 'Checked now · No changes',
      );
    } catch (error) {
      if (controller.signal.aborted) return;
      if (rescan) {
        panel.querySelector('[role="status"]').textContent = tr(
          '更新失败 · 保留上次结果', 'Update failed · Showing last result',
        );
        return;
      }
      message.replaceChildren();
      message.textContent =
        error.code === 'diagram_unavailable'
          ? tr('请检查本机 Archify 和 Node 安装。', 'Check the local Archify and Node installations.')
          : tr(
              '交互图未能生成，仍可在下方查看和编辑待办。',
              'Diagram unavailable. You can still review and edit tasks below.',
            );
      const retry = document.createElement('button');
      retry.textContent = tr('重试', 'Retry');
      retry.onclick = () => {
        current = '';
        syncDiagram(kind, items, session, version);
      };
      message.append(retry);
    } finally {
      busy = false;
      if (rescan) rescan.disabled = false;
    }
  }
  if (local) refresh = setInterval(() => {
    if (!document.hidden) update();
  }, 60000);
  await update();
}
