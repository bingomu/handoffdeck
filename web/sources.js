import { tr } from './i18n.js';
const sources = {
  manual: [
    tr('手动录入', 'Manual entry'),
    tr('记录一个周期', 'Enter one period'),
    'M5 19l4-1 12-12-3-3L6 15zM15 6l3 3M4 21h16',
  ],
  file: [
    tr('文件导入', 'Import data'),
    'CSV / JSON',
    'M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3M12 15V3m-5 5 5-5 5 5',
  ],
  ai: [
    tr('AI 整理', 'AI assistance'),
    tr('复制指令，整理报表', 'Copy a prompt for AI'),
    'M3 14Q10 13 11 5Q12 13 19 14Q12 15 11 22Q10 15 3 14ZM19 2v6m-3-3h6',
  ],
  api: [
    tr('API 接入', 'API access'),
    tr('本机接口与命令', 'Local API and CLI'),
    'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  ],
};
export const sourceName = (mode) => sources[mode]?.[0];
export function sourceActions(full = false, localAI = false) {
  return `<div class="data-sources" aria-label="${tr('接入运营数据', 'Add operating data')}" role="group">
  ${Object.entries(sources)
    .map(
      ([
        mode,
        [title, description, path],
      ]) => `<button data-collect="${mode}" type="button" ${full ? 'disabled' : ''}>
  <span><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${path}"/></svg></span>
  <span><b>${title}</b><small>${mode === 'ai' && localAI ? tr('本机识别表头', 'Match table headers') : description}</small></span></button>`,
    )
    .join('')}</div>
  ${full ? `<p>${tr('每个项目最多可记录 120 个周期，已达上限。', 'The 120-period limit has been reached.')}</p>` : ''}`;
}
