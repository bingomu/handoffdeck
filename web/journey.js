import { html, icon, options } from './common.js';
import { tr } from './i18n.js';
import { compact, steps, keys, owners, stateText, pathBar, review, focusKey, late } from './pathway.js';
import { ledger, bindLedger } from './ledger.js';
import { createAnalytics } from './analytics.js';

const label = tr('商业路径', 'Business journey');
const editLabel = tr('编辑环节', 'Edit step');
const taskLabel = tr('转为待办', 'Create task');
const saved = tr('商业路径已更新', 'Journey updated');
const message = (err) =>
  err.data?.code === 'journey_conflict'
    ? tr(
        '另一窗口已修改记录。已保留这里的输入，请核对新版本。',
        'This journey changed elsewhere. Your input is preserved. Review the latest record.',
      )
    : err.message;

export function businessJourney({ write, records, render, openDetail, say, navigate, states, instance, localAI, analyticsProject, reload }) {
  const root = document.querySelector('#journeyView'),
    strip = document.querySelector('#journeyStrip');
  const dialog = document.createElement('dialog');
  dialog.id = 'journeyDialog';
  dialog.setAttribute('aria-labelledby', 'journeyTitle');
  document.body.append(dialog);
  let data,
    selected,
    writing = false,
    dirty = false;
  const current = () => new URL(location.href).searchParams.get('step');
  function sync(j) {
    if (!j || (data && j.version <= data.version)) return false;
    data = j;
    return true;
  }
  function pick(key) {
    selected = key;
    const url = new URL(location.href);
    url.searchParams.set('step', key);
    history.replaceState(null, '', url);
  }
  async function save(value) {
    if (writing) throw Error(tr('正在保存', 'Saving'));
    writing = true;
    try {
      data = await write('/api/journey', value, 'PATCH');
      render();
      return data;
    } finally {
      writing = false;
    }
  }
  async function append(base, periods) {
    if (writing) throw Error(tr('正在保存', 'Saving'));
    writing = true;
    try {
      const result = await write('/api/periods', {
        instance: instance(), version: base.version, periods, commit: true,
      });
      const ordered = [...base.periods, ...periods].sort((a, b) => b.start.localeCompare(a.start));
      sync({ ...base, version: result.version, periods: ordered });
      render();
    } catch (err) {
      throw Error(message(err));
    } finally {
      writing = false;
    }
  }
  const analytics = createAnalytics({get: () => data, append, say, instance, localAI, write, analyticsProject, reload});
  bindLedger(document.querySelector('main'), {get: () => data, save, say, select: analytics.select});
  function show(view) {
    root.hidden = view !== 'journey';
    if (root.hidden) root.replaceChildren();
    analytics.show(view);
    strip.hidden = view !== 'home' || !data;
    if (!data) return;
    if (!strip.hidden) strip.innerHTML = compact(data);
    if (root.hidden) return;
    selected = keys.includes(current()) ? current() : focusKey(data);
    const s = data.steps[selected],
      [name, question] = steps[selected];
    const item = records.get(s.task_id);
    const owner = owners[s.owner];
    const due = s.due
      ? `<span class="${late(s) ? 'overdue' : ''}">${late(s) ? tr('复查逾期', 'Review overdue') : tr('复查', 'Review')} ${s.due}</span>`
      : '';
    root.innerHTML = `<section class="path-sheet">
     <div class="path-head"><h2>${tr('从想法到盈利', 'From idea to profit')}</h2>
     ${data.draft ? `<span class="path-draft">${tr('AI 初稿 · 待确认', 'AI draft for review')}</span>` : ''}
     <button type="button" data-ledger-link class="path-open">${tr('经营数据', 'Operating data')} ↓</button></div>
     ${pathBar(data, selected)}
     <div class="station-detail">
       <div class="station-brief">
        <div class="station-row"><h3>${name}</h3><span class="step-label is-${s.state}">${stateText[s.state]}</span>
          <button type="button" class="path-open" data-step-edit>${icon('pencil')} ${editLabel}</button>
        </div>
        <p class="step-question">${question}</p>
        <h4>${tr('判断依据', 'Evidence')}</h4>
        <p class="step-proof">${html(s.evidence || tr('还没有记录。可以写下用户原话、验收结果或数据来源。', 'Add a user quote, acceptance result or source.'))}</p>
       </div>
       <div class="station-action">
        <div class="station-row"><h4>${tr('下一步', 'Next action')}</h4>${s.action ? `<span>${owner}</span>` : ''}${due}</div>
        <p>${html(s.action || tr('把这个问题拆成一件可以完成的事。', 'Define one concrete action.'))}</p>
        ${
          item
            ? `<button class="linked-action" data-step-task>${tr('查看待办', 'View task')} · ${states[item.status]} ↗</button>`
            : s.action
              ? `<button type="button" class="primary" data-make-task>${icon('plus')} ${taskLabel}</button>`
              : `<button type="button" class="primary" data-step-edit>${icon('plus')} ${tr('写下一步', 'Set next action')}</button>`
        }
        ${item?.status === 'done' ? `<p class="step-question">${tr('待办已完成，请根据结果更新判断依据。', 'Task complete. Review the evidence before marking this step verified.')}</p>` : ''}
       </div>
     </div>
    </section><div id="recordsAnchor" tabindex="-1">${ledger(data)}</div>`;
  }
  strip.addEventListener('click', (e) => {
    const k = e.target.closest('[data-station]')?.dataset.station;
    if (k) {
      pick(k);
      navigate('journey');
    }
  });
  root.addEventListener('click', async (e) => {
    const b = e.target.closest('button');
    if (!b || writing) return;
    if (b.dataset.station) {
      pick(b.dataset.station);
      show('journey');
      root.querySelector('[data-station="' + selected + '"]').focus({ preventScroll: true });
    } else if (b.hasAttribute('data-step-edit')) editor();
    else if (b.hasAttribute('data-ledger-link')) {
      const a = root.querySelector('#recordsAnchor');
      a.focus({ preventScroll: true });
      a.scrollIntoView({ block: 'start' });
    } else if (b.hasAttribute('data-step-task')) openDetail(data.steps[selected].task_id);
    else if (b.hasAttribute('data-make-task')) {
      writing = true;
      b.disabled = true;
      try {
        const result = await write('/api/journey/task', { version: data.version, step: selected });
        data = result.journey;
        records.set(result.item.id, result.item);
        render();
        say(tr('已加入待办，可在任务详情中交接。', 'Task created. Open it for the handoff.'));
      } catch (err) {
        say(message(err));
      } finally {
        writing = false;
        b.disabled = false;
      }
    }
  });
  function close() {
    if (!writing && (!dirty || confirm(tr('放弃尚未保存的修改？', 'Discard unsaved changes?'))))
      dialog.close();
  }
  dialog.addEventListener('cancel', (e) => {
    e.preventDefault();
    close();
  });
  function editor() {
    const step = selected,
      original = data,
      s = original.steps[step];
    dialog.innerHTML = `<form id="journeyForm" class="formpad">
      <div class="dialoghead"><h2 id="journeyTitle">${editLabel} · ${steps[step][0]}</h2>
        <button class="iconbtn" type="button" aria-label="${tr('关闭', 'Close')}" data-stop>${icon('close')}</button></div>
      <p class="step-question">${steps[step][1]}</p>
      <label class="field">${tr('当前状态', 'Status')}<select name="state">${options(stateText, s.state)}</select></label>
      <label class="field">${tr('判断依据', 'Evidence')}<textarea maxlength="800" rows="3" name="evidence" placeholder="${tr('来自哪次访谈、试用、验收或订单？', 'Which interview, trial, test or order?')}">${html(s.evidence)}</textarea></label>
      <label class="field">${tr('下一步', 'Next action')}<textarea maxlength="170" rows="2" name="action">${html(s.action)}</textarea></label>
      <div class="step-pair"><label class="field">${tr('办理人', 'Owner')}<select name="owner">${options(owners, s.owner)}</select></label>
       <label class="field">${tr('复查日期（选填）', 'Review date (optional)')}<input type="date" name="due" value="${s.due}"></label></div>
      ${s.task_id ? `<p class="step-question">${tr('修改下一步会解除关联，原待办保持不变。办理人和复查日期仅用于本环节。', 'Changing the action unlinks the original task. Owner and review date apply only to this step.')}</p>` : ''}
      ${original.draft ? `<label class="path-check"><input type="checkbox" name="reviewed">${tr('我已核对整条商业路径', 'I reviewed the entire journey')}</label>` : ''}
      <div class="formerror" role="alert"></div>
      <div class="actions"><button type="button" data-stop>${tr('取消', 'Cancel')}</button><button type="submit" class="primary">${tr('保存', 'Save')}</button></div>
   </form>`;
    const form = dialog.querySelector('form'),
      { state, evidence } = form.elements;
    dirty = false;
    let conflicted = false;
    function check() {
      evidence.required = ['proven', 'blocked', 'skip'].includes(state.value);
      evidence.setCustomValidity(
        evidence.required && !evidence.value.trim()
          ? tr('请填写判断依据。', 'Add evidence for this status.')
          : '',
      );
    }
    check();
    form.oninput = () => {
      dirty = true;
      check();
    };
    for (const b of dialog.querySelectorAll('[data-stop]')) b.onclick = close;
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (writing || conflicted) return;
      const fields = Object.fromEntries(new FormData(form));
      const draft = original.draft && !fields.reviewed;
      delete fields.reviewed;
      const next = { ...s, ...fields, evidence: fields.evidence.trim(), action: fields.action.trim() };
      form.inert = true;
      try {
        await save({ ...original, draft, steps: { ...original.steps, [step]: next } });
        dirty = false;
        dialog.close();
        say(saved);
      } catch (err) {
        const line = form.querySelector('.formerror');
        line.textContent = message(err);
        if (err.data?.journey) {
          conflicted = true;
          const latest = err.data.journey;
          sync(latest);
          render();
          form.querySelector('[type=submit]').disabled = true;
          const compare = document.createElement('p');
          const fresh = latest.steps[step];
          compare.textContent =
            tr('当前记录', 'Latest') +
            ' · ' +
            [stateText[fresh.state], fresh.evidence, fresh.action, owners[fresh.owner], fresh.due]
              .filter(Boolean)
              .join(' / ');
          line.append(compare);
        }
      } finally {
        form.inert = false;
      }
    };
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  return { sync, show, busy: () => writing };
}
