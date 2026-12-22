// Only translate static UI and built-in categories. Never rewrite task data.
const lang = new URLSearchParams(location.search).get('lang');
export const isEnglish = lang === 'en' || (lang !== 'zh' && !navigator.language.toLowerCase().startsWith('zh'));
export const tr = (zh, en) => isEnglish ? en : zh;

const labels = {
  '示例项目': 'Demo',
  '所有项目': 'All projects',
  '项目空间': 'Project space',
  '商业经营': 'Business',
  '任务管理': 'Tasks',
  '项目图解': 'Diagrams',
  '创作档案': 'Creation log',
  '版本与交付物': 'Versions & files',
  '商业工具': 'Business tools',
  '商业路径': 'Business journey',
  '数据分析': 'Analytics',
  '项目首页': 'Home',
  '笔记': 'Notes',
  '记笔记': 'New note',
  '笔记状态': 'Note status',
  '搜索笔记、标签或待办': 'Search notes, tags or tasks',
  '按标签筛选': 'Filter by tag',
  '笔记分类': 'Note category',
  '项目频道': 'Views',
  '全局看板': 'Board',
  '推进顺序': 'Up next',
  '模块清单': 'Task list',
  '主干与分支': 'Workstreams',
  '甘特图': 'Gantt chart',
  '流程图': 'Workflow',
  '架构图': 'Architecture',
  '项目模块': 'Module',
  '新待办': 'New task',
  '第一项待办交给谁？': 'Who will take the first task?',
  '新建待办时可以交给 AI、留给自己，或选“共同办理”写下你需要做的下一步。添加后，在任务详情里复制交接语。':
    'Assign it to yourself or AI, or choose Shared and write your next step. Then open the task and copy the handoff.',
  '当前该做的事': 'Current task',
  '待办完成进度': 'Progress',
  '全部待办完成进度': 'Overall progress',
  '正在读取…': 'Loading…',
  '查看模块': 'Module',
  '查看模块任务': 'View module tasks',
  '办理人': 'Owner',
  '筛选办理人': 'Filter by owner',
  '全部办理人': 'All owners',
  '需要我参与': 'Needs me',
  'AI 办理': 'AI',
  '待分配': 'Unassigned',
  '推进方式': 'Track',
  '筛选主干与分支': 'Filter by track',
  '只看主干': 'Main only',
  '只看分支': 'Branches only',
  '待归类': 'Unsorted',
  '任务推进顺序': 'Task sequence',
  '主干与分支任务图': 'Workstreams',
  '项目甘特图': 'Gantt chart',
  '待排期': 'Unscheduled',
  '搜索待排期事项': 'Search unscheduled tasks',
  '选择状态列': 'Choose a status',
  '各模块进展': 'Progress by module',
  '模块任务明细': 'Tasks by module',
  '全部待办': 'All tasks',
  '搜索当前清单': 'Search tasks',
  '筛选': 'Filters',
  'P0 优先': 'P0 only',
  '有计划日期': 'Scheduled',
  '有备注': 'Has notes',
  '清除筛选': 'Clear filters',
  '按状态查看': 'Filter by status',
  '待办列表': 'Task list',
  '暂时无法读取待办。': 'Could not load tasks. ',
  '重新读取': 'Retry',
  '返回顶部 ↑': 'Back to top ↑',
  '关闭': 'Close',
  '事项名称': 'Task title',
  '要完成什么？': 'What needs to get done?',
  '所属环节': 'Stage',
  '你要做的下一步': 'Your next step',
  '添加待办': 'Add task',
};

const errors = {
  '此工具已在别处更新，请保留改动并重新打开核对。':'Changed elsewhere. Copy your edits and reopen this tool to check.',
  '请检查商业工具的记录内容。':'Check the fields for this tool.',
  '本工具记录过多，请精简后保存。':'Reduce the amount of data for this tool before saving.',
  '请填写具体贡献和核对结果，移除凭据后确认。':'Describe your work, remove credentials, then confirm.',
  '关联记录已更新，请核对最新版本。':'The linked record changed. Review its latest version.',
  '记录已更正，请查看最新版本。':'Already corrected. Review the latest entry.',
  '清单已更新或确认已过期，请刷新后重新勾选。': 'The backlog changed or your review expired. Refresh and select the tasks again.',
  '请勾选任务，且不要重复选择。': 'Select one or more distinct tasks.',
  '请只勾选可安排的本机 AI 任务。': 'Select eligible local AI tasks only.',
  '请选择同项目的任务。': 'Choose tasks from the same project.',
  '请先恢复本机项目经理和派工，再重新确认。': 'Restore the local manager and dispatch, then confirm again.',
  '项目或待办已变化，请核对后重新确认。': 'The project or tasks changed. Review the latest scope and confirm again.',
  '请限定为本机开发或测试，不要包含凭据、外发、付费或上线操作。': 'Limit work to local coding or testing. Exclude credentials, sending, payments and releases.',
  '已有同名待办，请核对原任务。': 'A task with this title exists. Check the original task.',
  '任务已结束，请刷新。': 'This task has ended. Refresh the page.',
  '请填写里程碑时间和目标，分别不超过 80 和 500 字。': 'Enter a time (80 characters max) and a goal (500 max) for each milestone.',
  '最多可填写 16 个里程碑。': 'Add up to 16 milestones.',
  '请核对方案确认状态。': 'Check the plan review status.',
  '请提交完整的发布与营收资料。': 'Submit the complete release and revenue plan.',
  '发布资料过长或格式不正确。': 'Check the length and format of the release plan.',
  '金额请填写非负数，最多 12 位整数、2 位小数。': 'Use nonnegative amounts with up to 12 digits and two decimals.',
  '填写金额时请选择币种。': 'Choose a currency for the amounts.',
  '请检查起草选项，补充说明最多 800 字。': 'Check draft options. Add up to 800 characters of context.',
  '项目资料已更改，请核对后再保存。': 'This profile changed. Review the latest version before saving.',
  '笔记已更改，请核对后再保存。': 'This note changed. Review the latest version before saving.',
  '笔记已更改，请核对后再转为待办。': 'Close this dialog and check the updated note before converting it.',
  '请填写关键结果或指标名称。': 'Enter a name for the metric or key result.',
  '当前值与目标值请留空或填写数字，单位单独填写。': 'Use numbers or leave values blank. Enter the unit separately.',
  '最多可填写 20 项目标。': 'Enter up to 20 objectives.',
  '每项目标最多可填写 20 条关键结果。': 'Enter up to 20 key results per objective.',
  '目标须为 1 至 400 字。': 'Enter an objective of 1–400 characters.',
  '每条笔记最多 12 个标签。': 'Each note can have up to 12 tags.',
  '标签须为 1 至 24 字的单行文字。': 'Use 1–24 characters per tag on a single line.',
  '笔记颜色须为六位十六进制色值。': 'Choose a six-digit hex color.',
  '请核对笔记颜色和标签。': 'Check the note color and tags.',
  '请核对笔记内容、类别和语言。': 'Check the note text, category and language.',
  '请核对笔记内容和语言。': 'Check the note text and language.',
  '笔记内容须为 1 至 12000 字。': 'Write a note of 1–12,000 characters.',
  '标题须为 1 至 170 字。': 'Use a title between 1 and 170 characters.',
  '备注最多 12000 字，下一步最多 400 字。': 'Limit notes to 12,000 characters and the next step to 400.',
  '共同办理需要写明人的下一步。': 'Add your next step for this shared task.',
  '请为主干或分支选择阶段。': 'Choose a stage for this track.',
  '结束日期不能早于开始日期。': 'The end date cannot be earlier than the start date.',
  '起止日期请同时留空或填写 YYYY-MM-DD 日期。': 'Enter both dates or leave both blank.',
  '找不到这项待办。': 'Task not found.',
  '已有同编号的待办，请刷新。': 'Task ID already in use. Refresh the board.',
  '待办已更改，请核对最新内容后重试。': 'The task changed. Review the latest version before retrying.',
  '工作台已重启或切换项目，请重新打开对应项目。': 'Board restarted or switched projects. Reopen the correct board.',
  '交接任务属于其他项目，请核对工作目录。': 'Wrong project. Check your working directory.',
  '暂时无法读写，请刷新核对。': 'Storage unavailable. Refresh to check your changes.',
};

export function serverError(message) {
  if (!isEnglish || !message) return message;
  return errors[message] ?? (/[\u4e00-\u9fff]/.test(message) ? 'Check the task and try again.' : message);
}

export function localizeBoard(data) {
  if (!isEnglish) return;
  data.modules = {
    product: 'Product', ui: 'Design', core: 'Core', data: 'Data',
    quality: 'Testing', release: 'Release', unassigned: 'Unsorted',
  };
  const stages = {
    define: ['Scope', 'Agree on the scope and acceptance criteria', 'Alternatives'],
    build: ['Build', 'Make the main workflow usable', 'Improvements'],
    verify: ['Verify', 'Check results and recovery after a failure', 'Extra tests'],
    ship: ['Ship', 'Deliver a working version with a rollback plan', 'Follow-ups'],
  };
  for (const [key, [title, outcome, branch]] of Object.entries(stages)) {
    Object.assign(data.roadmap.stages[key], { title, outcome, branch });
  }
}

const toggle = document.querySelector('#language');
const target = isEnglish ? 'zh' : 'en';
function nextURL() {
  const url = new URL(location.href);
  url.searchParams.set('lang', target);
  return url;
}
toggle.href = nextURL();
toggle.addEventListener('click', () => { toggle.href = nextURL(); });

if (isEnglish) {
  document.documentElement.lang = 'en';
  document.title = 'HandoffDeck';
  document.querySelector('#brandCn').hidden = true;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let text = walker.nextNode(); text; text = walker.nextNode()) {
    const source = text.nodeValue.trim().replace(/\s+/g, ' ');
    if (Object.hasOwn(labels, source)) text.nodeValue = labels[source];
  }
  for (const attr of ['aria-label', 'placeholder']) {
    for (const el of document.querySelectorAll('[' + attr + ']')) {
      const source = el.getAttribute(attr);
      if (Object.hasOwn(labels, source)) el.setAttribute(attr, labels[source]);
    }
  }
  const allTracks = document.querySelector('#trackScope option[value="all"]');
  if (allTracks) allTracks.textContent = 'All tracks';
  toggle.lang = toggle.hreflang = 'zh-CN';
  toggle.textContent = '中文';
}
