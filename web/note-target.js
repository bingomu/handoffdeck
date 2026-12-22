import { html, icon } from './common.js';
import { tr, isEnglish } from './i18n.js';

const paste = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘V' : 'Ctrl+V';

function activity(value) {
  const date = new Date(value);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleString(isEnglish ? 'en-US' : 'zh-CN', {
    year: sameYear ? undefined : 'numeric', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit', hour12: false,
  });
}

// Keep the original DOM (including edited text, selection and scroll) until the
// picker returns. Each opening owns its requests, even when a note is reopened.
export function chooseChat({ dialog, content, write, feedback, promptMode, draft }) {
  const pane = document.createElement('div');
  pane.className = 'chat-picker';
  pane.innerHTML = `
    <div class="reader-head">
      <button class="iconbtn" id="chatBack" aria-label="${tr('返回笔记', 'Back to note')}">${icon('down')}</button>
      <h2 id="chatTitle">${tr('选择对话', 'Choose a chat')}<small hidden></small></h2>
      <button class="iconbtn" id="chatClose" aria-label="${tr('关闭', 'Close')}">${icon('close')}</button>
    </div>
    <button id="chatNew">
      ${icon('plus')}<strong>${tr('新建对话', 'New chat')}</strong>
      <span>${promptMode ? tr('预填提示词', 'Prefill prompt') : tr('预填笔记原文', 'Prefill note')}</span>
    </button>
    <div class="chat-history">
      <h3>${tr('继续已有对话', 'Continue a chat')}</h3>
      <input hidden type="search" aria-label="${tr('搜索对话', 'Search chats')}" placeholder="${tr('搜索对话', 'Search chats')}">
    </div>
    <div class="chat-threads"></div>
    <p id="chatStatus" role="status"></p>`;
  content.hidden = true;
  dialog.append(pane);
  dialog.setAttribute('aria-labelledby', 'chatTitle');
  const find = s => pane.querySelector(s);
  const list = find('.chat-threads');
  const search = find('input');
  const status = find('#chatStatus');
  const back = find('#chatBack');
  const current = () => dialog.open && pane.isConnected;
  let opening = false;

  function restore() {
    dialog.oncancel = null;
    pane.remove();
    content.hidden = false;
    dialog.setAttribute('aria-labelledby', 'readerTitle');
    content.querySelector('#readerChat').focus({ preventScroll: true });
  }
  dialog.oncancel = event => {
    event.preventDefault();
    if (!opening) restore();
  };
  back.onclick = restore;
  find('#chatClose').onclick = () => dialog.close();
  find('#chatNew').onclick = () => open();
  back.focus({ preventScroll: true });

  async function open(thread) {
    if (opening) return;
    opening = true;
    pane.setAttribute('aria-busy', 'true');
    pane.querySelectorAll('button, input').forEach(el => { el.disabled = true; });
    status.textContent = tr('正在打开 Codex…', 'Opening Codex…');
    try {
      const result = await write('/api/notes/chat', thread ? { ...draft, thread: thread.id } : draft);
      if (!current()) return;
      if (!result.opened) {
        if (thread) {
          if (result.url !== 'codex://threads/' + thread.id) throw Error();
          try {
            await navigator.clipboard.writeText(draft.text);
            result.mode = 'copied';
          } catch {
            result.mode = 'copy_required';
          }
          if (!current()) return;
        } else if (!result.url?.startsWith('codex://new?')) throw Error();
        window.location.assign(result.url);
      }
      restore();
      if (!thread) return feedback(tr('请在 Codex 确认发送。若未打开，可复制后粘贴。', 'Review and send in Codex. If it didn’t open, use Copy.'));
      if (result.mode === 'filled') return feedback(tr('已填入所选对话，请在 Codex 确认发送。', 'Draft filled. Review and send in Codex.'));
      if (result.mode === 'copied')
        return feedback(tr(`已复制。在「${thread.title}」中按 ${paste} 粘贴，确认后再发送。`,
                           `Copied. Press ${paste} in “${thread.title}” and review before sending.`));
      if (result.mode === 'copy_required')
        return feedback(tr('未能自动复制。请点「复制」，再粘贴到所选对话。', 'Use Copy, then paste into the selected chat.'), true);
      feedback(tr('请先检查所选对话的输入框。若为空，可复制后粘贴。', 'Check the selected chat. If it’s empty, copy and paste.'), true);
    } catch (error) {
      if (!current()) return;
      restore();
      const code = error.data?.code;
      feedback(code === 'thread_unavailable' ? tr('该对话已不可用，请重新选择。', 'That chat is no longer available. Choose again.') :
        code === 'note_conflict' ? tr('笔记已更新。请关闭预览，重新打开新版笔记。', 'Note changed. Reopen it to read the latest version.') :
        code === 'session_changed' ? error.message :
        tr('无法确认 Codex 是否已打开。请检查对话，或复制后粘贴。', 'Check Codex for a draft, or copy and paste into a chat.'), true);
    }
  }

  function show(threads) {
    const recent = threads.find(t => !t.side);
    search.hidden = threads.length <= 6;
    const filter = () => {
      const query = search.value.trim().toLocaleLowerCase();
      list.replaceChildren();
      for (const thread of threads) {
        if (!thread.title.toLocaleLowerCase().includes(query)) continue;
        const row = document.createElement('button');
        row.className = 'chat-thread';
        const badge = thread.side ? tr('支线', 'Side chat') : thread === recent ? tr('最近', 'Recent') : '';
        row.innerHTML = `${icon('thread')}<span class="chat-name" dir="auto">${html(thread.title)}</span>
          <span class="chat-activity">${badge ? `<small class="${thread.side ? '' : 'recent-chat'}">${badge}</small>` : ''}
          <time datetime="${html(thread.updated_at)}">${html(activity(thread.updated_at))}</time></span>`;
        row.onclick = () => open(thread);
        list.append(row);
      }
      if (!list.childElementCount) list.textContent = tr('没有匹配的对话', 'No matching chats');
      list.scrollTop = 0;
    };
    search.oninput = filter;
    filter();
  }

  list.textContent = tr('正在查找本项目的对话…', 'Finding chats for this project…');
  status.textContent = tr('仅准备草稿，由你确认发送。', 'Only you can send the draft.');
  write('/api/notes/threads', {}).then(result => {
    if (!current() || opening) return;
    const project = find('#chatTitle small');
    project.textContent = result.project;
    project.hidden = !result.project;
    if (!result.threads.length) {
      list.textContent = result.available
        ? tr('本项目目录下还没有可用的对话。', 'No chats found for this project folder.')
        : tr('暂时无法读取本机对话。可新建对话，或返回复制。', 'Local chats unavailable. Start a new chat or go back to copy.');
      return;
    }
    show(result.threads);
    status.textContent = tr(`继续对话时会用到剪贴板。若未自动填入，按 ${paste} 粘贴。`,
                            `Existing chats may use your clipboard. If the composer stays empty, paste with ${paste}.`);
  }).catch(() => {
    if (current() && !opening) list.textContent = tr('无法读取对话，请返回重试。', 'Unable to load chats. Go back and try again.');
  });
}
