import { html, icon, send } from './common.js';
import { isEnglish, tr } from './i18n.js';
import { projectArt } from './pathway.js';

const states = new Map([
  ['waiting', tr('已确认等前置', 'Approved, waiting')],
  ['queued', tr('已排队', 'Queued')],
  ['quota', tr('等额度恢复', 'Waiting for quota')],
  ['developing', tr('开发与测试中', 'Coding and testing')],
  ['reviewing', tr('项目经理验收中', 'Manager reviewing')],
  ['fixing', tr('已退回修改', 'Returned for fixes')],
  ['decision', tr('待你拍板', 'Your call')],
  ['blocked', tr('已受阻', 'Blocked')],
  ['cancelled', tr('已取消', 'Cancelled')],
  ['done', tr('验收通过', 'Accepted')],
]);
const active = job => ['waiting', 'queued', 'quota', 'developing', 'reviewing', 'fixing', 'decision'].includes(job.state);
const stateName = job => states.get(job.state) || tr('待核对', 'Check status');
const stamp = date => Number.isFinite(date.valueOf()) ? date.toLocaleString(isEnglish ? 'en-US' : 'zh-CN', {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
}) : '';

export function quotaText(quota) {
  if (quota?.state === 'ready') return tr('常规额度可用', 'Quota available');
  if (quota?.state === 'quota') {
    const reset = quota.reset > 0 && stamp(new Date(quota.reset * 1000));
    return tr('常规额度不足', 'Quota low') + (reset ? tr(` · 预计 ${reset} 恢复`, ` · Reset expected ${reset}`) : '');
  }
  if (quota?.state === 'auth') return tr('请先在本机登录 Codex', 'Sign in to Codex on this computer');
  if (quota?.state === 'error') return tr('暂时无法核实额度', 'Quota check unavailable');
  return tr('启动前核对常规额度', 'Quota checked before starting');
}

function jobRow(job, name) {
  const details = [
    [tr('验收标准', 'Criteria'), job.criteria],
    [tr('测试依据', 'Test evidence'), job.tests],
    [tr('验收意见', 'Review'), job.feedback],
    [tr('涉及文件', 'Files'), job.files?.join('\n')],
  ].filter(([, item]) => item);
  const tone = job.state === 'done' ? 'pass' : ['decision', 'blocked', 'fixing'].includes(job.state) ? 'hold' : '';
  return `<li data-dev-job="${html(job.job)}">
    <div class="dev-job-line">${projectArt(job)}<b>${name}</b>
      <span class="dev-stage ${tone}">${stateName(job)}${Number.isInteger(job.attempt) && job.attempt > 1 ? tr(` · 第 ${job.attempt} 轮`, ` · Round ${job.attempt}`) : ''}</span>
      <time>${stamp(new Date(job.updated))}</time>
    </div>
    <strong>${html(job.title)}</strong>
    ${job.note ? `<p>${html(job.note)}</p>` : ''}
    <div class="dev-job-actions">
      ${details.length ? `<details class="dev-proof">
        <summary>${tr('查看验收详情', 'Review details')} ${icon('down')}</summary>
        <dl>${details.map(([label, body]) => `<dt>${label}</dt><dd>${html(body)}</dd>`).join('')}</dl>
      </details>` : ''}
      ${active(job) ? `<button type="button" data-dev-cancel="${html(job.job)}" aria-label="${tr('取消任务', 'Cancel task')} · ${html(job.title)}">${tr('取消任务', 'Cancel task')}</button>` : ''}
    </div>
  </li>`;
}

export const backlogLink = `<button type="button" class="primary" data-backlog-link>${tr('全局待开发', 'Backlog')} ${icon('arrow')}</button>`;

export function developmentPanel(dispatch, expanded) {
  if (!dispatch?.development) return '';
  const { jobs = [], quota } = dispatch.development;
  const pending = jobs.filter(active);
  const highlight = pending.find(j => j.state === 'decision') ||
    pending.find(j => !['queued', 'waiting'].includes(j.state)) ||
    pending.find(j => j.state === 'queued') || pending[0] || jobs[0];
  const status = !dispatch.continuous ? tr('请先开启连续派工', 'Enable continuous dispatch first')
    : dispatch.paused ? tr('派工已暂停', 'Dispatch paused')
    : !dispatch.online ? tr('派工服务离线', 'Dispatcher offline') : quotaText(quota);
  return `<section class="dev-panel" aria-labelledby="devHeading">
    <div class="dev-bar">
      <div class="dev-name">
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M7 7 2 12l5 5m10-10 5 5-5 5M14 4l-4 16"/></svg>
        <h3 id="devHeading">${tr('Codex 开发', 'Codex development')}</h3>
      </div>
      <span class="dev-quota" role="status">${status}</span>
      <div class="dev-links">
        <button type="button" data-dev-open aria-haspopup="dialog">${icon('plus')}${tr('单项目安排', 'Plan one project')}</button>
        ${backlogLink}
      </div>
    </div>
    ${highlight ? `<details class="dev-jobs" ${expanded ? 'open' : ''}>
      <summary>
        <span class="dev-highlight"><b>${stateName(highlight)}</b> ${projectLabel(highlight, jobs)} · ${html(highlight.title)}</span>
        <span>${tr('开发记录', 'Activity')} · ${jobs.length} ${icon('down')}</span>
      </summary>
      <ol>${jobs.map(job => jobRow(job, projectLabel(job, jobs))).join('')}</ol>
    </details>` : ''}
  </section>`;
}

const defaultCriteria = tr('达到任务要求，相关自动化测试通过，无新增失败。', 'Meet the task requirements and pass relevant automated tests with no new failures.');
const criteria = (text = defaultCriteria) => `<label class="field">${tr('验收标准', 'Acceptance criteria')}
  <textarea name="criteria" rows="2" maxlength="400" required>${html(text)}</textarea></label>`;
const defaultTitle = tr('安排 Codex 开发', 'Plan Codex work');
const closeButton = `<button type="button" data-close>${tr('取消', 'Cancel')}</button>`;
const note = tr('勾选本次交给 Codex 的任务。核对并确认后才会开始开发、测试和验收。', 'Choose the tasks for Codex. Coding, testing and review only start after you confirm the scope.');
const clean = field => field.value.trim().replace(/\s+/g, ' ');
const reasons = new Map([
  ['roadmap', tr('在全局待开发查看前置条件', 'Check prerequisites in Backlog')],
  ['device', tr('需要指定设备', 'Requires a specific device')],
  ['approval', tr('需要人工授权', 'Requires approval')],
  ['waiting', tr('尚未满足执行条件', 'Waiting for prerequisites')],
  ['deferred', tr('暂缓中', 'Deferred')],
  ['busy', tr('已在办理', 'Already in progress')],
]);

function taskPicker(project) {
  const { tasks, excluded = [] } = project;
  return `<button type="button" data-dev-suggestions="${html(project.instance)}">${tr('查看该项目的经理建议', 'View manager suggestions for this project')} ${icon('arrow')}</button>
    ${tasks.length ? `<div class="dev-modes" role="group" aria-label="${tr('任务来源', 'Task source')}">
      <button type="button" data-dev-mode="tasks" aria-pressed="true">${tr('AI 待办', 'AI tasks')} · ${tasks.length}</button>
      <button type="button" data-dev-mode="custom" aria-pressed="false">${tr('新建任务', 'New task')}</button>
    </div>
    <div class="dev-tasks">
      <div class="dev-bulk">
        <label><input type="checkbox" data-dev-all autocomplete="off">${tr('全选', 'Select all')}</label>
        <span data-dev-count aria-live="polite"></span>
      </div>
      ${tasks.map((task, index) => `<div class="dev-choice">
        <label><input type="checkbox" data-dev-task="${index}">
          <span>${html(task.title)}</span>${task.priority ? `<small>${html(task.priority)}</small>` : ''}
        </label>
        ${criteria(task.criteria)}
      </div>`).join('')}
    </div>` : `<p>${tr('暂无可选的原有待办。可查看经理建议，或在这里新建任务。', 'No eligible board tasks. See manager suggestions or create a task here.')}</p>`}
    ${excluded.length ? `<details class="dev-excluded">
      <summary>${tr('暂不能派工', 'Not yet eligible')} · ${excluded.length}</summary>
      <ul>${excluded.map(task => `<li><span>${html(task.title)}</span>
        <b>${reasons.get(task.reason) || tr('需核对', 'Check status')}</b></li>`).join('')}</ul>
    </details>` : ''}
    <div class="dev-custom" ${tasks.length ? 'hidden' : ''}>
      <label class="field">${tr('要开发、测试或修复什么？', 'What should Codex build, test or fix?')}
        <input name="title" type="text" required maxlength="160" autocomplete="off"
          placeholder="${tr('例如，修复重新打开后筛选条件丢失的问题', 'Fix lost filters when reopening the app')}">
      </label>
      <p>${tr('只想运行测试时，标题以「仅测试」开头。', 'For a test run without code changes, start the title with “Test only”.')}</p>
      ${criteria()}
      <label class="dev-check"><input type="checkbox" data-dev-custom>${tr('将这项新任务交给 Codex', 'Include this new task for Codex')}</label>
    </div>`;
}

// Keep the user's edits scoped to a single project and never derive approval from the daily shortlist.
function compose(view, projects, save, review) {
  const select = view.querySelector('#devProject');
  const reviewButton = view.querySelector('[data-dev-review]');
  const saveButton = view.querySelector('[data-dev-save]');
  const panes = new Map();
  let pane, project;
  function selected() {
    if (!project) return [];
    if (!pane.querySelector('.dev-custom').hidden) {
      const box = pane.querySelector('.dev-custom');
      const title = clean(box.querySelector('[name=title]'));
      return title && box.querySelector('[data-dev-custom]').checked
        ? [{title, criteria: clean(box.querySelector('[name=criteria]'))}] : [];
    }
    return [...pane.querySelectorAll('[data-dev-task]:checked')].map(box => {
      const task = project.tasks[Number(box.dataset.devTask)];
      const criteria = clean(box.closest('.dev-choice').querySelector('[name=criteria]'));
      return {id: task.id, version: task.version, title: task.title, criteria};
    });
  }
  function update() {
    const items = selected();
    const valid = items.length > 0 && items.every(item => item.criteria && item.criteria.length <= 400);
    reviewButton.disabled = !valid;
    const custom = pane?.querySelector('.dev-custom');
    saveButton.hidden = !project || !custom || custom.hidden || custom.querySelector('[data-dev-custom]').checked;
    saveButton.disabled = saveButton.hidden || !clean(custom.querySelector('[name=title]')) || !clean(custom.querySelector('[name=criteria]'));
    view.querySelector('.formerror').textContent = '';
    const count = pane?.querySelector('[data-dev-count]');
    if (!project || !count || pane.querySelector('.dev-tasks').hidden) return;
    count.textContent = tr(`已选 ${items.length} / ${project.tasks.length} 项`, `${items.length} of ${project.tasks.length} selected`);
    const all = pane.querySelector('[data-dev-all]');
    all.checked = items.length === project.tasks.length;
    all.indeterminate = items.length > 0 && !all.checked;
  }
  select.onchange = () => {
    project = projects.find(p => p.instance === select.value);
    if (pane) pane.hidden = true;
    if (!project) return update();
    if (!panes.has(project.instance)) {
      const section = document.createElement('div');
      section.innerHTML = taskPicker(project);
      panes.set(project.instance, section);
      view.querySelector('.dev-selection').append(section);
    }
    pane = panes.get(project.instance);
    pane.hidden = false;
    update();
  };
  view.oninput = event => {
    if (event.target.matches('[data-dev-all]')) {
      for (const box of pane.querySelectorAll('[data-dev-task]')) box.checked = event.target.checked;
    }
    update();
  };
  view.onclick = event => {
    const mode = event.target.closest('[data-dev-mode]');
    if (mode) {
      for (const button of pane.querySelectorAll('[data-dev-mode]')) button.setAttribute('aria-pressed', String(button === mode));
      pane.querySelector('.dev-tasks').hidden = mode.dataset.devMode !== 'tasks';
      pane.querySelector('.dev-custom').hidden = mode.dataset.devMode !== 'custom';
      update();
    }
    if (event.target.closest('[data-dev-save]') && !saveButton.disabled) {
      const custom = pane.querySelector('.dev-custom');
      save(project, {title: clean(custom.querySelector('[name=title]')), criteria: clean(custom.querySelector('[name=criteria]'))});
    }
    if (event.target.closest('[data-dev-review]') && !reviewButton.disabled) review(project, selected());
  };
  select.focus();
}

export function projectLabel(project, projects) {
  const duplicate = projects.some(p => p.instance !== project.instance && p.project === project.project);
  return html(project.project) + (duplicate ? ' · ' + html(project.instance.slice(0, 8)) : '');
}

export function dispatchTerms(quota, items) {
  const testOnly = items.every(item => /^(?:仅测试|只运行测试|只测试|test only\b|run tests only\b)/i.test(item.title));
  return `<div class="dev-terms">
      <strong>${quotaText(quota)}</strong>
      <p>${tr('按优先级在本机副本中执行，任务和所需代码会发送给 Codex。每项最多 3 轮，每轮由 AI 项目经理独立验收。', 'Tasks run by priority in a local copy. Codex receives the task and relevant code. Each task allows up to 3 rounds, each with independent AI manager review.')}</p>
      <p>${testOnly ? tr('本批仅运行测试，不写回源代码。', 'Test runs only. Source files stay unchanged.') :
        tr('验收通过后写回本机项目，再继续下一项。不会推送或发布。', 'Accepted changes are applied locally before continuing. No pushes or releases.')}</p>
      <p>${tr('任务有变化、两次返工仍未通过或需要你拍板时，相关任务等待处理。其他已确认且能执行的任务继续。', 'A changed task, two failed fixes or a pending decision can hold up related work. Other approved tasks continue when ready.')}</p>
      <p>${tr('使用当前 Codex 账号。各时段常规额度均剩余至少 10% 才启动，无法核实时等待，恢复后自动继续。执行中仍可能消耗账户点数，不会自动购买或改用付费 API。', 'Uses your Codex account. All quota windows must have at least 10% left. Work waits if quota is low or unknown and resumes when available. In-flight work may use credits. No automatic purchases or paid API fallback.')}</p>
    </div>`;
}

// Long approvals use one dialog scroll. Keep the full scope visible until the user folds it.
export function reviewList(items, renderItem) {
  const list = `<ol class="dev-scope">${items.map(renderItem).join('')}</ol>`;
  if (items.length <= 4) return list;
  return `<details class="dev-scope-list" open>
    <summary>${tr(`任务与验收标准 · ${items.length} 项`, `Tasks and criteria · ${items.length}`)}</summary>
    ${list}
  </details>`;
}

function confirmScope(view, listing, project, items) {
  view.innerHTML = `<h3 tabindex="-1">${projectArt(project)}${projectLabel(project, listing.projects)}</h3>
    ${reviewList(items, item => `<li><strong>${html(item.title)}</strong><p>${html(item.criteria)}</p></li>`)}
    ${dispatchTerms(listing.quota, items)}
    <p role="alert" class="formerror"></p>
    <div class="actions"><button type="button" data-dev-back>${tr('返回修改', 'Back')}</button>
      <button type="button" class="primary" data-dev-confirm>${tr(`确认开始 · ${items.length} 项`, `Confirm and start (${items.length})`)}</button></div>`;
}

export function developmentDialog({ dialog, modal, say, session, changed }) {
  const request = body => send('/api/development', session(), body);
  const title = text => { dialog.querySelector('#dialogTitle').textContent = text; dialog.scrollTop = 0; };
  let submitting = false;
  dialog.addEventListener('cancel', event => {
    if (submitting) event.preventDefault();
  });
  async function commit(view, body) {
    if (submitting) return;
    submitting = true;
    dialog.inert = true;
    const button = view.querySelector(body.action === 'save' ? '[data-dev-save]' : '.primary');
    const before = button.textContent;
    button.textContent = tr('正在提交…', 'Submitting…');
    try {
      const result = await request(body);
      dialog.close();
      changed(result);
      say(body.action === 'save' ? tr('已存为待办，尚未派工。', 'Saved to the board. No work started.') :
        body.action === 'cancel' ? tr('已取消，原待办保留。', 'Cancelled. Original task kept.') :
        tr('已确认，可在开发记录查看进度。', 'Confirmed. Follow progress in Activity.'));
    } catch (err) {
      if (!err.data) button.disabled = true;
      view.querySelector('.formerror').textContent = err.data ? err.message :
        tr('未收到回执，请先核对开发记录。', 'No receipt. Check activity before trying again.');
    } finally {
      button.textContent = before;
      dialog.inert = false;
      submitting = false;
    }
  }
  async function open() {
    modal(`<section class="dev-dialog" role="status">${tr('正在核对项目…', 'Checking projects…')}</section>`, defaultTitle);
    const shell = dialog.querySelector('.dev-dialog');
    let listing;
    try {
      listing = await request({action: 'list'});
    } catch (err) {
      shell.textContent = err.message;
      return;
    }
    // Never reopen a dismissed dialog after a slow response.
    if (!dialog.open || !shell.isConnected) return;
    shell.removeAttribute('role');
    const { projects, paused, online } = listing;
    if (paused || !online || !projects.length) {
      shell.textContent = paused ? tr('开发派工已暂停。请在今日重点点击「继续开发派工」，再安排开发。', 'Resume development dispatch in Today before planning work.')
        : !online ? tr('派工服务离线。请先启动本机项目经理并开启连续派工。', 'Start the local manager and enable continuous dispatch first.')
        : tr('没有可用的项目。请检查已授权的项目是否暂停或失联。', 'Check that an authorized project is connected and unpaused.');
      return;
    }
    shell.innerHTML = `<div class="dev-choose">
      <p>${note}</p>
      <label class="field">${tr('开发项目', 'Project')}
        <span class="select-shell"><select id="devProject" required>
          <option value="" selected disabled>${tr('请选择一个项目', 'Choose one project')}</option>
          ${projects.map(p => `<option value="${html(p.instance)}">${projectLabel(p, projects)}${p.tasks.length ? tr(` · ${p.tasks.length} 项可选`, ` · ${p.tasks.length} available`) : ''}</option>`).join('')}
        </select>${icon('down')}</span>
      </label>
      <div class="dev-selection"></div>
      <p role="alert" class="formerror"></p>
      <div class="actions">${closeButton}
        <button type="button" data-dev-save hidden disabled>${tr('只存为待办', 'Save only')}</button>
        <button type="button" class="primary" data-dev-review disabled>${tr('核对范围', 'Review scope')} ${icon('arrow')}</button>
      </div>
    </div><div class="dev-confirm" hidden></div>`;
    const choose = shell.querySelector('.dev-choose'), confirm = shell.querySelector('.dev-confirm');
    const save = (project, item) => commit(choose, {
      action: 'save', instance: project.instance, token: project.token, items: [item],
    });
    compose(choose, projects, save, (project, items) => {
      confirmScope(confirm, listing, project, items);
      choose.hidden = true;
      confirm.hidden = false;
      title(tr('确认本次授权范围', 'Confirm this batch'));
      confirm.querySelector('h3').focus();
      confirm.querySelector('[data-dev-back]').onclick = () => {
        confirm.hidden = true;
        choose.hidden = false;
        title(defaultTitle);
        choose.querySelector('[data-dev-review]').focus();
      };
      confirm.querySelector('[data-dev-confirm]').onclick = () => commit(confirm, {
        action: 'start', instance: project.instance, token: project.token,
        items: items.map(({ id, version, title, criteria }) =>
          id ? { id, version, criteria } : { title, criteria }),
      });
    });
  }
  function cancel(id, jobs) {
    const job = jobs.find(entry => entry.job === id);
    if (!job || !active(job)) return;
    modal(`<section class="dev-dialog">
      <h3>${projectArt(job)}${projectLabel(job, jobs)}</h3>
      <strong>${html(job.title)}</strong>
      <p>${tr('撤销这一项的开发授权，保留原待办。', 'Revoke approval for this task while keeping the original to-do.')}</p>
      <p role="alert" class="formerror"></p>
      <div class="actions"><button type="button" data-close>${tr('保留任务', 'Keep task')}</button>
      <button type="button" class="primary" data-dev-stop>${tr('确认取消', 'Cancel task')}</button></div>
    </section>`, tr('取消这项开发任务？', 'Cancel this task?'));
    const view = dialog.querySelector('.dev-dialog');
    view.querySelector('[data-dev-stop]').onclick = () => commit(view, {action: 'cancel', job: job.job});
  }
  return { open, cancel };
}
