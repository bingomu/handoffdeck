import { tr, isEnglish, serverError } from './i18n.js';

export const html = (value = '') =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const icon = (id) => '<svg aria-hidden="true"><use href="#' + id + '"/></svg>';
export const options = (values, chosen) =>
  Object.entries(values)
    .map(
      ([id, label]) =>
        '<option value="' +
        html(id) +
        '" ' +
        (id === chosen ? 'selected' : '') +
        '>' +
        html(label) +
        '</option>',
    )
    .join('');

document.querySelector('footer').innerHTML = `<span>© 2026　Made by Genzo</span
          ><a href="https://x.com/robinham" target="_blank" rel="noopener noreferrer" aria-label="X"
            ><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 3h4l12 18h-4zM20 3 4 21" /></svg></a
          ><a
            href="https://github.com/bingomu"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="GitHub"
            ><svg
              viewBox="0 0 24 24"
              aria-hidden="true"
              fill="currentColor"
              style="stroke: none; fill: currentColor"
            >
              <path
                d="M12 .8a11.2 11.2 0 0 0-3.54 21.83c.56.1.76-.24.76-.54v-2.1c-3.12.67-3.78-1.32-3.78-1.32-.51-1.3-1.24-1.64-1.24-1.64-1.01-.7.08-.68.08-.68 1.12.08 1.72 1.15 1.72 1.15.99 1.72 2.61 1.22 3.24.93.1-.73.39-1.22.71-1.5-2.5-.28-5.12-1.25-5.12-5.55 0-1.23.43-2.23 1.15-3.02-.12-.28-.49-1.43.11-2.98 0 0 .94-.3 3.08 1.15a10.6 10.6 0 0 1 5.6 0c2.14-1.45 3.08-1.15 3.08-1.15.6 1.55.23 2.7.11 2.98.72.79 1.15 1.79 1.15 3.02 0 4.3-2.63 5.26-5.14 5.54.4.35.76 1.04.76 2.1v3.07c0 .3.2.65.77.54A11.2 11.2 0 0 0 12 .8z"
              /></svg></a
          ><a class="return-top" href="#top">${tr('返回顶部 ↑', 'Back to top ↑')}</a>`;

document.querySelector('.return-top').addEventListener('click', (event) => {
  event.preventDefault();
  const heading = document.querySelector('h1');
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
  window.scrollTo(0, 0);
});

export async function send(url, session, body = {}, method = 'POST') {
  if (!session) throw Error(tr('请重新打开工作台。', 'Reopen the workspace.'));
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-HandoffDeck-Session': session, 'X-HandoffDeck-Entry': entryChannel(url) },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    const message =
      serverError(data.error) || tr('请核对最新内容后重试。', 'Review the latest changes and retry.');
    throw Object.assign(Error(message), { data });
  }
  return data;
}

export function visitLocal(address, params = {}, task = '') {
  const url = new URL(address);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || !url.port)
    throw Error(tr('未能核对本机工作台地址。', 'Could not verify the local address.'));
  url.searchParams.set('lang', isEnglish ? 'en' : 'zh');
  for (const [key, value] of Object.entries(params)) url.searchParams.set(key, value);
  url.hash = task;
  location.assign(url);
}

// Track the save channel only. No key log, clipboard reads or identity claims.
document.addEventListener('input', e => {
  const el = e.target;
  if (!e.isTrusted || !el.form || !['noteForm','editForm','newForm'].includes(el.form.id)
      || !el.matches('textarea, input[type=text], input:not([type])')) return;
  if (['insertFromPaste','insertFromDrop','insertFromYank'].includes(e.inputType)) el.form.dataset.entry = 'paste';
  else if (e.inputType && !el.form.dataset.entry) el.form.dataset.entry = 'typed';
}, true);
document.addEventListener('reset', e => { if (e.target.dataset) delete e.target.dataset.entry; }, true);

export function entryChannel(url) {
  const form = url.startsWith('/api/notes') ? 'noteForm' : url === '/api/items' ? 'newForm' : 'editForm';
  return document.querySelector('dialog[open] #' + form)?.dataset.entry || 'web';
}

export function creationHistory(container, id, request) {
  const history = document.createElement('details');
  history.className = 'creation-history';
  const title = document.createElement('summary');
  title.textContent = tr('创作记录', 'Revision history');
  const list = document.createElement('div');
  history.append(title, list);
  container.append(history);
  const labels = {
    legacy: tr('旧记录 · 来源待核', 'Imported · source unknown'),
    typed: tr('网页输入', 'Typed in editor'), paste: tr('含粘贴或拖入', 'Pasted or dropped'),
    web: tr('网页保存', 'Editor save'), api: tr('接口保存', 'API save'),
    cli: tr('命令行 · 来源待核', 'CLI · source unknown'),
    codex: tr('Codex 辅助', 'Codex-assisted'), automation: tr('程序写入', 'Programmatic'),
    model: tr('AI 整理稿', 'AI draft'), template: tr('模板整理稿', 'Template draft'),
    draft_model: tr('采用 AI 整理稿', 'AI draft adopted'), draft_template: tr('采用模板稿', 'Template adopted'),
    conversion: tr('由笔记转为任务', 'Converted from note'),
  };
  function line(node, tag, text) {
    const child = document.createElement(tag);
    child.textContent = text;
    node.append(child);
    return child;
  }
  history.ontoggle = async () => {
    if (!history.open || history.dataset.loading) return;
    history.dataset.loading = '1';
    list.textContent = tr('读取本机记录…','Reading local history…');
    try {
      const data = await request('/api/creation', {id});
      if (!history.isConnected) return;
      list.replaceChildren();
      if (!data.entries.length) {
        line(list,'p',tr('本机暂无记录。下次保存后开始留存。','No local history yet. Tracking starts on the next save.'));
        return;
      }
      const related = Object.entries(data.tasks).filter(([key])=>key!==id).map(([,name])=>name);
      if (related.length) line(list, 'p', tr('关联任务　','Linked tasks · ')+related.join(' · '));
      if (data.mentions.length) line(list, 'p', tr('内容提及　','Mentioned · ')+data.mentions.join(' · '));
      const commits = rows => rows.map(r=>[r.commit.slice(0,9),...r.tags,
        r.contains && tr('后续标签 ','Later tag ')+r.contains].filter(Boolean).join(' ')).join(' · ');
      if (data.mentioned_commits?.length) line(list,'p',tr('原文引用的提交　','Mentioned commits · ')+commits(data.mentioned_commits));
      if (data.references?.length) line(list,'p',tr('提交中已引用　','Referenced by · ')+commits(data.references));
      for (const e of data.entries) {
        const row = document.createElement('details');
        const metaOnly = e.kind !== 'draft' && !e.fields.some(k => ['title','body','note','human_step','redacted'].includes(k));
        const origin = [labels[e.source] || tr('待核','Unknown'), metaOnly && tr('仅属性','Metadata only')].filter(Boolean);
        const stamp = new Date(e.saved).toLocaleString(isEnglish?'en-US':'zh-CN', {hour12:false});
        line(row,'summary',origin.join(' · ')+' · '+stamp);
        if (e.baseline) line(row,'small',tr('上方为补录时间。','Imported at the time above. ')+
          (e.data.updated_at ? tr('原记录更新于 ','Last update ')+new Date(e.data.updated_at).toLocaleString() : ''));
        if (e.baseline && e.revision>0) line(row,'small',tr('补录时的修订号为 ','Revision at import ')+
          e.revision+tr('，更早版本未保留。','. Earlier revisions unavailable.'));
        if (e.head) line(row,'small',tr('保存时的代码　','HEAD at save · ')+[e.head.slice(0,9),...e.tags].join(' · '));
        if (e.kind==='task') {
          const statuses = {todo:'待处理',active:'进行中',done:'已完成',later:'暂缓'};
          line(row,'small',tr('状态　','Status · ')+tr(statuses[e.data.status] || e.data.status, e.data.status));
        }
        const previous = data.entries.find(p => p.seq < e.seq && p.kind === e.kind);
        if (previous && !metaOnly && e.kind !== 'draft') {
          for (const k of ['title', 'body', 'note', 'human_step']) {
            if (!e.fields.includes(k)) continue;
            const old = previous.data[k] || '';
            const next = e.data[k] || '';
            if (!old || old.includes('〔疑似凭据') || next.includes('〔疑似凭据')) continue;
            const a = Array.from(old), b = Array.from(next);
            let prefix=0, suffix=0;
            while (prefix < a.length && prefix < b.length && a[prefix]===b[prefix]) prefix++;
            while (suffix < Math.min(a.length,b.length)-prefix && a[a.length-1-suffix]===b[b.length-1-suffix]) suffix++;
            const before = a.slice(prefix, a.length-suffix).join('');
            const after = b.slice(prefix, b.length-suffix).join('');
            if (before) line(row,'small',tr('改前片段　','Before · ')+before);
            if (after) line(row,'small',tr('改后片段　','After · ')+after);
          }
        }
        line(row, 'p', [e.data.title,e.data.body,e.data.note,e.data.human_step,e.data.prompt].filter(Boolean).join('\n'));
        list.append(row);
      }
      line(list, 'small', tr('来源按保存途径记录。代码版本表示当时进度，不能单独证明作者或已实现。','Save channels and Git revisions do not certify authorship or implementation.'));
    } catch (e) {
      list.textContent = e.message || tr('记录读取失败，请重试。','History unavailable. Retry.');
    } finally {
      delete history.dataset.loading;
    }
  };
}
