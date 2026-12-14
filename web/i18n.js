// Only translate static UI and built-in categories. Never rewrite task data.
const lang = new URLSearchParams(location.search).get('lang');
export const isEnglish = lang === 'en' || (lang !== 'zh' && !navigator.language.toLowerCase().startsWith('zh'));
export const tr = (zh, en) => isEnglish ? en : zh;

const labels = {
  '示例项目': 'Demo',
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
  document.querySelector('#trackScope option[value="all"]').textContent = 'All tracks';
  toggle.lang = toggle.hreflang = 'zh-CN';
  toggle.textContent = '中文';
}
