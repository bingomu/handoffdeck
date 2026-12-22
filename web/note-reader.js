import { html, icon, creationHistory } from './common.js';
import { tr, isEnglish } from './i18n.js';
import { chooseChat } from './note-target.js';

const handoff = tr('可继续本项目的对话，也可新建。由你确认发送。', 'Continue a project chat or start a new one. You decide when to send.');
const fallback = {
  sensitive: tr('可能含敏感信息，仅套用本地模板。发送前请检查。', 'Local template only. Check for sensitive details before sharing.'),
  long: tr('笔记较长，已用本地模板保留全文。', 'Long note. The local template keeps all the text.'),
  unavailable: tr('本机 AI 不可用，已使用本地模板。', 'Local AI unavailable. Using a template.'),
  busy: tr('本机 AI 正忙，已使用本地模板。', 'Local AI busy. Using a template.'),
  failed: tr('本次润色未成功，已使用本地模板。', 'AI rewrite failed. Using a template.'),
};

// Keep prompt edits in this page only, separate from the saved note and its tasks.
// A revised note is a new object, so it never inherits a previous version's draft.
export function createReader({ write, editNote, kinds, dates, ink }) {
  const dialog = document.querySelector('#noteReader');
  const drafts = new WeakMap();

  return function read(note) {
    let draft = drafts.get(note);
    let promptMode = false;
    const originalTitle = kinds[note.kind];
    dialog.style.setProperty('--note-color', ink(note));
    dialog.oncancel = null;
    dialog.setAttribute('aria-labelledby', 'readerTitle');
    const content = document.createElement('div');
    content.className = 'reader-content';
    dialog.replaceChildren(content);
    content.innerHTML = `
      <div class="reader-head">
        <h2 id="readerTitle"></h2>
        <button class="plain" id="readerEdit">${icon('pencil')}${tr('编辑', 'Edit')}</button>
        <button class="iconbtn" id="readerClose" aria-label="${tr('关闭', 'Close')}">${icon('close')}</button>
      </div>
      <div class="reader-page" tabindex="0">
        <div class="reader-meta">
          ${note.pinned ? icon('pin') : ''}
          ${note.archived ? `<span>${tr('已归档', 'Archived')}</span>` : ''}
          <time datetime="${html(note.updated_at)}">${html(dates.format(new Date(note.updated_at)))}</time>
          ${(note.tags || []).map(t => `<span>#${html(t)}</span>`).join('')}
        </div>
        <div class="reader-body" dir="auto"></div>
      </div>
      <textarea id="readerPrompt" aria-label="${tr('可编辑提示词', 'Editable prompt')}" dir="auto" hidden></textarea>
      <div class="reader-tools">
        <button id="readerCopy">${icon('copy-note')}${tr('复制', 'Copy')}</button>
        <button id="readerPolish"></button>
        <button id="readerChat" class="primary">${icon('new-chat')}${tr('填入 Codex', 'Open in Codex')}</button>
        <p id="readerStatus" role="status"></p>
      </div>`;
    const find = selector => dialog.querySelector(selector);
    const page = find('.reader-page');
    const body = find('.reader-body');
    const title = find('#readerTitle');
    const input = find('#readerPrompt');
    const edit = find('#readerEdit');
    const copy = find('#readerCopy');
    const polish = find('#readerPolish');
    const chat = find('#readerChat');
    const status = find('#readerStatus');
    const text = () => promptMode ? input.value : note.body;
    const current = () => dialog.open && page.isConnected;
    body.textContent = note.body;
    creationHistory(page, note.id, write);
    if (draft) input.value = draft.prompt;

    function feedback(message, error = false) {
      status.textContent = message;
      status.classList.toggle('warning', error);
    }
    function tooLong() {
      return text().length > 16000 && Array.from(text()).length > 16000;
    }
    function refreshActions() {
      const filled = Boolean(text().trim());
      copy.disabled = !filled;
      chat.disabled = !filled || tooLong();
      if (!filled) return feedback(tr('请先填写提示词。', 'Enter a prompt first.'), true);
      if (chat.disabled) return feedback(tr('内容超过 16000 字，请复制或精简后再打开对话。', 'Over 16,000 characters. Copy or shorten it first.'), true);
      if (promptMode && draft.source === 'template')
        return feedback(fallback[draft.reason] || fallback.failed, draft.reason === 'sensitive');
      feedback(promptMode ? tr('提示词可修改，原笔记不变。填入后由你发送。', 'Edit this prompt without changing the note. Review before sending.') : handoff);
    }
    function switchMode(showPrompt) {
      promptMode = showPrompt;
      page.hidden = showPrompt;
      edit.hidden = showPrompt;
      input.hidden = !showPrompt;
      title.innerHTML = showPrompt
        ? `${icon('spark-note')}${tr('提示词', 'Prompt')}<small>${draft.source === 'model' ? tr('本机 AI', 'Local AI') : tr('本地模板', 'Template')}</small>`
        : `${icon('channel-notes')}${originalTitle}`;
      polish.innerHTML = showPrompt
        ? icon('channel-notes') + tr('查看原文', 'Original')
        : icon('spark-note') + (draft ? tr('查看提示词', 'Prompt') : tr('AI 润色', 'AI polish'));
      refreshActions();
      if (showPrompt) {
        // Fit a short prompt to its contents. Long drafts scroll within the editor.
        input.style.height = 'auto';
        input.style.height = input.scrollHeight + 2 + 'px';
      }
    }
    input.oninput = () => {
      draft.prompt = input.value;
      drafts.set(note, draft);
      refreshActions();
    };
    find('#readerClose').onclick = () => dialog.close();
    edit.onclick = () => {
      dialog.close();
      editNote(note.id);
    };
    polish.onclick = async () => {
      if (draft) {
        // Allow a retry after a transient fallback, but never replace an edited draft.
        if (promptMode) draft = drafts.get(note);
        return switchMode(!promptMode);
      }
      chat.disabled = true;
      polish.disabled = true;
      polish.textContent = tr('润色中…', 'Rewriting…');
      feedback(tr('正在本机整理提示词，原笔记保持不变。', 'Rewriting locally. Your original note stays intact.'));
      try {
        const result = await write('/api/notes/polish', { saved_note: {id:note.id, version:note.version}, body: note.body, kind: note.kind, lang: isEnglish ? 'en' : 'zh' });
        if (!current()) return;
        draft = result;
        if (!['busy', 'failed'].includes(result.reason)) drafts.set(note, result);
        input.value = draft.prompt;
        switchMode(true);
        input.scrollTop = 0;
        input.setSelectionRange(0, 0);
      } catch (error) {
        polish.innerHTML = icon('spark-note') + tr('重新润色', 'Retry');
        feedback(error.data ? error.message : tr('无法连接本机服务，请稍后重试。', 'Could not reach the local service. Try again.'), true);
      } finally {
        chat.disabled = !text().trim() || tooLong();
        polish.disabled = false;
      }
    };
    copy.onclick = async () => {
      const value = text();
      try {
        await navigator.clipboard.writeText(value);
        if (current() && text() === value)
          feedback(promptMode ? tr('已复制提示词。', 'Prompt copied.') : tr('已复制笔记全文。', 'Full note copied.'));
      } catch {
        if (!current() || text() !== value) return;
        if (promptMode) input.select();
        else window.getSelection().selectAllChildren(body);
        feedback(tr('已选中全文，请使用系统复制。', 'Text selected. Use your system copy command.'), true);
      }
    };
    chat.onclick = () => chooseChat({
      dialog, content, write, feedback, promptMode,
      draft: { id: note.id, version: note.version, text: text() },
    });
    switchMode(false);
    dialog.showModal();
    page.focus({ preventScroll: true });
  };
}
