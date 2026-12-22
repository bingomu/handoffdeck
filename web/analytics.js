import {example,projectHistory,projectUsage} from './history.js';
import { pulse, bindPulse } from './pulse.js';
import { tr } from './i18n.js';
import { createEconomics } from './economics.js';
import { ledger } from './ledger.js';
import { sourceActions } from './sources.js';
import { insights, bindInsights } from './insights.js';
import { openImport } from './ingest.js';

export function createAnalytics({ get, append, say, instance, localAI, write, analyticsProject, reload }) {
  const root = document.querySelector('#analyticsView');
  const dialog = document.createElement('dialog');
  dialog.id = 'popup';
  dialog.setAttribute('aria-labelledby', 'dialogTitle');
  document.body.append(dialog);
  bindInsights(root);
  bindPulse(root, {
    say,
    play: () => write('/api/play', { instance: instance() }, 'POST'),
    async run() {
      await write('/api/pulse', { instances: [instance()] }, 'POST');
      await reload();
    },
  });
  const economics = createEconomics(root, (index,auto) => {
    if (auto) chosenDay = analyticsProject().history.periods[index]?.start;
    paint(auto ? get().periods.findIndex(p=>p.start===start) : index);
  });
  const snapshot = (project) => JSON.stringify([project?.history, project?.pulse, project?.profile, project?.kind]);
  let lastPulse,
    followLatest = true;
  let start = '',
    lastVersion;
  const detail = {open:false, time:false, start:0};
  let chosenDay = '', periodSource;
  root.addEventListener('click',e=>{
    const action = e.target.closest('[data-hist]')?.dataset.hist;
    if (!action) return;
    if (action === 'periods') {
      periodSource = root.querySelector('.economics')?.dataset.synced === 'true' ? 'saved' : 'synced';
      paint(get().periods.findIndex(p=>p.start===start));
      root.querySelector('[data-hist="periods"]').focus({preventScroll:true});
      return;
    }
    if (['ops','time','close'].includes(action)) {
      detail.open = action !== 'close';
      detail.time = action === 'time';
      detail.start = 0;
    } else detail.start = Math.max(0,detail.start + (action==='next'?8:-8));
    root.querySelector('.hist-project').outerHTML = projectHistory(analyticsProject(),detail);
    root.querySelector('.hist-project [data-hist]')?.focus({preventScroll:true});
  });
  function paint(index) {
    const journey = get();
    lastVersion = journey.version;
    const project = analyticsProject();
    lastPulse = snapshot(project);
    const open = ['.eco-funnel details', '.eco-waterfall details', '.eco-model', '.hist-project details'].filter(
      (selector) => root.querySelector(selector)?.open,
    );
    const active = document.activeElement;
    const focused = active?.dataset.ecoField;
    const caret = focused && [active.selectionStart, active.selectionEnd];
    const selected = journey.periods[index] ? index : 0;
    followLatest = selected === 0;
    start = journey.periods[selected]?.start || '';
    const synced = project?.history?.periods || [];
    const preferAuto = !start || synced[0]?.end > journey.periods[0]?.end;
    const auto = synced.length && (!start || (periodSource ? periodSource === 'synced' : preferAuto));
    const row = Math.max(0,synced.findIndex(p=>p.start===chosenDay));
    root.innerHTML =
      example() + projectUsage(project?.history, false) + projectHistory(project,detail) +
      (start && synced.length ? `<div class="hist-switch"><button data-hist="periods">${auto?tr('切换到自有经营记录','Show saved periods'):tr('切换到自动经营周期','Show synced periods')}</button></div>` : '') +
      economics(project, auto ? synced : journey.periods, auto ? row : selected) +
      (project ? pulse([project], { single: true }) : '') +
      sourceActions(journey.periods.length >= 120, localAI()) +
      (start ? insights(journey, selected) : '') +
      (start ? ledger(journey, selected, false) : '');
    for (const selector of open) {
      const details = root.querySelector(selector);
      if (details) details.open = true;
    }
    if (focused) {
      const field = root.querySelector('[data-eco-field="' + focused + '"]');
      field?.focus({ preventScroll: true });
      field?.setSelectionRange(...caret);
    }
    root.querySelector('[data-collect="manual"]').setAttribute('data-add-period', '');
  }
  function select(index, origin) {
    if (root.hidden) return false;
    const fromLedger = origin?.closest('#ledger');
    periodSource = 'saved';
    paint(index);
    const chart = root.querySelector('.insight-trend');
    if (fromLedger) {
      const history = root.querySelector('.ledger-history');
      if (history) history.open = true;
    }
    if (origin) {
      (
        chart?.querySelector('[data-insight-chart]:not([hidden]) [data-show-period][aria-pressed="true"]') ||
        root.querySelector('[data-edit-period]')
      )?.focus({ preventScroll: true });
      (chart || root).scrollIntoView({ block: 'nearest' });
    }
    return true;
  }
  root.addEventListener('click', (e) => {
    const mode = e.target.closest('[data-collect]')?.dataset.collect;
    if (!mode || mode === 'manual' || dialog.open) return;
    const journey = get();
    openImport({
      dialog,
      journey,
      instance: instance(),
      project: document.querySelector('#projectName').textContent,
      mode,
      mapHeaders: localAI()
        ? async (headers) => (await write('/api/periods/map', { headers }, 'POST')).keys
        : null,
      append: async (added) => {
        const original = start,
          originalFollow = followLatest;
        followLatest = false;
        periodSource = 'saved';
        start = added
          .map((p) => p.start)
          .sort()
          .at(-1);
        try {
          await append(journey, added);
        } catch (err) {
          start = original;
          followLatest = originalFollow;
          throw err;
        }
        dialog.close();
        say(tr(`已导入 ${added.length} 期经营记录`, `Imported ${added.length} periods`));
      },
    });
  });
  return {
    select,
    show(view) {
      root.hidden = view !== 'analytics';
      if (root.hidden) {
        if (root.childElementCount) root.replaceChildren();
        return;
      }
      const journey = get();
      if (!journey) return;
      if (
        !root.childElementCount ||
        lastVersion !== journey.version ||
        lastPulse !== snapshot(analyticsProject())
      )
        paint(followLatest ? 0 : journey.periods.findIndex((p) => p.start === start));
      const url = new URL(location.href),
        entry = url.searchParams.get('entry');
      if (entry) {
        url.searchParams.delete('entry');
        history.replaceState(null, '', url);
        if (['manual', 'file', 'ai', 'api'].includes(entry))
          root.querySelector('[data-collect="' + entry + '"]')?.click();
      }
    },
  };
}
