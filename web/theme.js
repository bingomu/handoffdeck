// Run before the stylesheets so first paint already uses the chosen palette.
(() => {
  const key = 'handoffdeck-appearance';
  const modes = ['system', 'light', 'dark'];
  const system = matchMedia('(prefers-color-scheme: dark)');
  const root = document.documentElement;
  const bar = document.querySelector('meta[name="theme-color"]');
  const lightBar = bar?.content;
  // Project boards use different ports on the same host. Share only this
  // three-value preference. A demo session never touches browser storage.
  const shared = !root.hasAttribute('data-theme-preview') && location.protocol !== 'file:';
  function read() {
    if (!shared) return root.dataset.appearance;
    try {
      const entry = document.cookie.split(/;\s*/).find(part => part.startsWith(key + '='));
      if (entry) return entry.slice(key.length + 1);
    } catch {}
    try { return localStorage.getItem(key); } catch { return null; }
  }

  // Sandboxed diagrams have opaque origins. Send only the resolved palette.
  const diagrams = '#diagramFrame, #sampleDiagram iframe';
  function colorDiagram(frame) {
    frame.contentWindow?.postMessage({type:'hd-appearance', theme:root.dataset.theme}, '*');
  }
  document.addEventListener('load', e => {
    if (e.target.matches?.(diagrams)) colorDiagram(e.target);
  }, true);

  function apply(value) {
    const mode = modes.includes(value) ? value : 'system';
    const theme = mode === 'system' ? (system.matches ? 'dark' : 'light') : mode;
    const changed = theme !== root.dataset.theme;
    root.dataset.appearance = mode;
    root.dataset.theme = theme;
    if (changed) document.querySelectorAll(diagrams).forEach(colorDiagram);
    if (bar) bar.content = theme === 'dark' ? '#2c2a2e' : lightBar;
    for (const radio of document.querySelectorAll('.theme-choices input')) {
      radio.checked = radio.value === mode;
    }
  }

  let temporary = false;
  function sync() {
    if (!temporary) apply(read());
  }
  sync();
  system.addEventListener('change', () => {
    if (root.dataset.appearance === 'system') apply('system');
    else document.querySelectorAll(diagrams).forEach(colorDiagram);
  });
  window.addEventListener('pageshow', sync);
  window.addEventListener('focus', sync);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) sync();
  });
  window.addEventListener('storage', e => {
    if (e.key === key) sync();
  });
  if (shared && window.cookieStore) {
    window.cookieStore.addEventListener('change', e => {
      if (e.changed.concat(e.deleted).some(item => item.name === key)) sync();
    });
  }

  // The same native radio group lives in Settings and the independent sample.
  window.handoffDeckAppearance = (container, tr) => {
    const labels = {system: tr('跟随系统','System'), light: tr('浅色','Light'), dark: tr('深色','Dark')};
    const field = document.createElement('fieldset');
    field.className = 'theme-choices';
    field.innerHTML = `<legend>${tr('外观','Appearance')}</legend>` + modes.map(mode =>
      `<label>
        <input name="appearance" type="radio" value="${mode}">
        <span class="theme-preview" aria-hidden="true"><i></i><i></i></span>
        <span>${labels[mode]}</span>
      </label>`).join('');
    container.append(field);
    apply(root.dataset.appearance);
    field.addEventListener('change', e => {
      const mode = e.target.value;
      if (!modes.includes(mode)) return;
      apply(mode);
      if (!shared) return;
      try { document.cookie = key + '=' + mode + '; Max-Age=31536000; Path=/; SameSite=Strict'; } catch {}
      try { localStorage.setItem(key, mode); } catch {}
      // Sandboxed browsers may deny both stores. Retain the choice in this tab.
      temporary = read() !== mode;
    });
  };
})();
