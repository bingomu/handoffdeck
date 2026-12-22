import { isEnglish, tr } from './i18n.js';

const sidebar = document.querySelector('#sidebar');
const mast = document.querySelector('.mast');
const home = mast.querySelector('#brandHome');
home.title = tr('返回全局首页 · 商业全景', 'Back to business overview');
home.setAttribute('aria-label', 'HandoffDeck · ' + home.title);
const channels = document.querySelector('#channelNav');
const mobile = matchMedia('(max-width: 800px)');
const label = tr('设置', 'Settings');
const toggle = document.createElement('button');
toggle.type = 'button';
toggle.id = 'sidebarToggle';
toggle.setAttribute('aria-controls', sidebar.id);
toggle.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">
  <path d="m14.5 6-6 6 6 6"/>
</svg>`;
// The handle follows the divider in both desktop layouts.
sidebar.after(toggle);

const scroll = document.createElement('div');
scroll.className = 'shell-scroll';
scroll.append(...sidebar.childNodes);
sidebar.append(scroll);

const settings = document.createElement('button');
settings.type = 'button';
settings.id = 'openSettings';
settings.setAttribute('aria-label', label);
settings.setAttribute('aria-haspopup', 'dialog');
settings.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">
  <path d="M10 2h4l.6 2.3 2 .9 2.1-1.3 2.8 3L20 9l.6 1.5 2.2.6v3l-2.3.7-.8 1.7 1.2 2-2.8 2.8-2.1-1.2-1.7.7-.6 2.2h-3.4l-.6-2.2-1.7-.7-2.1 1.2-2.8-2.8 1.2-2-.8-1.7-2.3-.7v-3l2.2-.6L4 9 2.5 6.9l2.8-3 2.1 1.3 2-.9Z"/>
  <circle cx="12" cy="12.5" r="3.7"/>
</svg><span class="nav-label">${label}</span>`;

const dialog = document.createElement('dialog');
dialog.id = 'shellSettings';
dialog.setAttribute('aria-labelledby', 'shellTitle');
dialog.innerHTML = `<header>
  <h2 id="shellTitle">${label}</h2>
  <button type="button" aria-label="${tr('关闭', 'Close')}" autofocus>
    <svg aria-hidden="true"><use href="#close"/></svg>
  </button>
</header>
<section id="settingsTheme"></section>
<label>
  <span data-shell-label></span>
  <input type="checkbox" id="settingsLayout" role="switch">
</label>
<div>
  <span>${tr('界面语言', 'Language')}</span>
  <button type="button" id="settingsLanguage" lang="${isEnglish ? 'zh-CN' : 'en'}">${tr('English', '中文')}</button>
</div>
<div>
  <span>${tr('版本与更新', 'Versions and updates')}</span>
  <button type="button" id="settingsVersions">${tr('查看版本', 'View versions')}</button>
</div>`;
document.body.append(dialog);
window.handoffDeckAppearance(dialog.querySelector('#settingsTheme'), tr);
const layout = dialog.querySelector('#settingsLayout');

// Anchor the label to the visible icon, including after the rail has scrolled.
let hinted;
let keyboardHint = false;
function dismissLabel() {
  hinted?.classList.remove('show-label');
  hinted = null;
  keyboardHint = false;
}
function placeLabel() {
  if (!hinted) return;
  const { top, height } = hinted.getBoundingClientRect();
  hinted.style.setProperty('--label-y', top + height / 2 + 'px');
}
function showLabel(event) {
  if (mobile.matches || !document.body.classList.contains('sidebar-closed')) return;
  const button = event.target.closest('button');
  if (!button || event.pointerType === 'touch') return;
  const keyboard = event.type === 'focusin';
  if (keyboard && !button.matches(':focus-visible')) return;
  // Layout changes can fire pointerover under a stationary mouse. Only actual
  // movement should take the label away from a keyboard user.
  if (keyboardHint && event.type === 'pointerover') return;
  dismissLabel();
  keyboardHint = keyboard;
  hinted = button;
  placeLabel();
  button.classList.add('show-label');
}
sidebar.addEventListener('pointerover', showLabel);
sidebar.addEventListener('focusin', showLabel);
sidebar.addEventListener('pointermove', event => {
  if (keyboardHint && (event.movementX || event.movementY)) showLabel(event);
});
function leaveLabel(event) {
  if (keyboardHint !== (event.type === 'focusout')) return;
  if (hinted?.contains(event.target) && !hinted.contains(event.relatedTarget)) dismissLabel();
}
sidebar.addEventListener('pointerout', leaveLabel);
sidebar.addEventListener('focusout', leaveLabel);
sidebar.addEventListener('click', dismissLabel);
scroll.addEventListener('scroll', placeLabel);
window.addEventListener('resize', placeLabel);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') dismissLabel();
});

function storageKey() {
  return 'handoffdeck:sidebar:' + (mobile.matches ? 'mobile' : 'desktop');
}
function savedOpen() {
  try {
    const saved = localStorage.getItem(storageKey());
    if (saved == null && mobile.matches && !channels) {
      // Leave space for the decision on a first phone visit. Never save this default.
      const query = new URLSearchParams(location.search);
      if ((query.get('tab') || 'overview') === 'overview' && !query.has('plan') && !query.has('brief')) return false;
    }
    return saved !== 'closed';
  } catch {
    return true;
  }
}

function apply(open, persist = false) {
  dismissLabel();
  // Project pages use a native disclosure on narrow screens, managed by board.js.
  const native = Boolean(mobile.matches && channels);
  toggle.hidden = native;
  if (native) {
    if (persist) channels.open = open;
    open = channels.open;
  } else if (persist) {
    if (open && channels) channels.open = true;
    try {
      localStorage.setItem(storageKey(), open ? 'open' : 'closed');
    } catch {
      // Keep the control usable when browser storage is disabled.
    }
  }
  // On desktop only the labels collapse. Keep the same destinations and focus order.
  sidebar.hidden = mobile.matches && !native && !open;
  document.body.classList.toggle('sidebar-closed', !native && !open);
  const parent = mobile.matches ? mast : sidebar;
  if (settings.parentNode !== parent) parent.append(settings);
  if (mobile.matches) settings.title = label;
  else settings.removeAttribute('title');
  toggle.setAttribute('aria-expanded', String(open));
  toggle.title = mobile.matches
    ? open
      ? tr('收起导航', 'Hide navigation')
      : tr('展开导航', 'Show navigation')
    : open
      ? tr('收起侧栏', 'Collapse sidebar')
      : tr('展开侧栏', 'Expand sidebar');
  toggle.setAttribute('aria-label', toggle.title);
  layout.checked = open;
  dialog.querySelector('[data-shell-label]').textContent = mobile.matches
    ? tr('展开导航', 'Show navigation')
    : tr('展开侧栏', 'Expand sidebar');
}

toggle.onclick = () => apply(toggle.getAttribute('aria-expanded') !== 'true', true);
settings.onclick = () => {
  if (mobile.matches && channels) layout.checked = channels.open;
  dialog.showModal();
};
dialog.querySelector('header button').onclick = () => dialog.close();
layout.onchange = () => apply(layout.checked, true);
dialog.querySelector('#settingsLanguage').onclick = () => document.querySelector('#language').click();
dialog.querySelector('#settingsVersions').onclick = () => {
  dialog.close();
  const version = document.querySelector('#versions .version-toggle');
  if (!version) return;
  if (version.getAttribute('aria-expanded') !== 'true') version.click();
  version.focus({ preventScroll: true });
  document.querySelector('#versions').scrollIntoView({ block: 'start' });
};

mobile.addEventListener('change', () => apply(savedOpen()));
apply(savedOpen());
