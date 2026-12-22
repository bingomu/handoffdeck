import { html, send } from './common.js';
import { tr } from './i18n.js';

const labels = {
  habit: tr('协作习惯', 'Habit'), preference: tr('使用偏好', 'Preference'),
  strength: tr('你的优势', 'Strength'), risk: tr('潜在盲区', 'Watch point'),
};
const observations = {
  iterate: [tr('看到结果再细调', 'Refining after a reply'),
    tr('在 AI 回复之后，你会指出具体要改的地方。先看一个可用版本，适合这种协作节奏。', 'You specify changes after seeing a response. A small working sample suits that rhythm.')],
  delegate: [tr('先听 AI 的判断', 'Asking for judgment'),
    tr('你会让 AI 先提建议或选方案。可以让它顺带说出什么证据会改变推荐。', 'Ask for the evidence that would change the recommendation.')],
  compare: [tr('比较之后再选', 'Comparing options'),
    tr('你会要求对比不同做法。让 AI 用同一个使用场景试两种方案，差别更容易看清。', 'Compare alternatives on the same real use case.')],
  friction: [tr('希望少一点手动操作', 'Fewer manual steps'),
    tr('你多次提到自动整理、一键处理或省去重复操作。验收时可以直接数还要自己点几次。', 'You ask for automation or fewer steps. Count the remaining manual actions in the review.')],
  visual: [tr('看得见才好判断', 'Visual feedback'),
    tr('你会关注具体画面、布局和可读性。先在一张真实页面上对比，再向全局应用。', 'Check layout and readability on one real screen before applying a design widely.')],
  economy: [tr('关注每次尝试的成本', 'Cost awareness'),
    tr('你会提到成本、免费范围或额度。可以让 AI 动手前先找能复用的结果。', 'Ask what can be reused before spending more time or credits.')],
  boundary: [tr('能说清什么时候该停', 'Setting boundaries'),
    tr('你会明确哪些先不做，哪些等你确认。这给了 AI 判断何时停下的依据。', 'You specify what should wait and where the AI needs your approval.')],
  proof: [tr('会追问实际结果', 'Looking for evidence'),
    tr('你会要求核对、实测或看真实数据。保留一个可复现的例子，方便下次比较。', 'Keep a reproducible example of the real results you ask for.')],
  scenario: [tr('用场景讲清目标', 'Explaining through examples'),
    tr('你会举例说明想要的效果。把最典型的例子留作验收场景，可以减少歧义。', 'Keep a representative example as an acceptance check.')],
  scope: [tr('追加需求时，先后顺序容易留白', 'New scope with no clear priority'),
    tr('这些片段里出现了追加需求，但没看到明确的取舍。AI 可能把新想法和原交付一起做，拖后第一版。', 'These additions lack an explicit priority in the excerpt. Taking them all on could delay the first handoff.')],
  reframe: [tr('方向有时要到第二轮才说清', 'Realigning after a response'),
    tr('部分回复后，你又解释了原意。可能是 AI 理解有偏差，关键任务值得先对齐结果。', 'You clarified your intent after a reply. The AI may have misread it. Agree on the outcome first.')],
  implicit: [tr('简短确认容易丢掉上下文', 'Short approvals rely on context'),
    tr('只说“继续”在原对话里很方便。换到新对话时，AI 需要知道采纳的是哪版方案。', 'A brief go-ahead is handy in context. A new thread may need the chosen version.')],
};

const graphLabels = {
  iterate:tr('回复后再调整','Revisions'), delegate:tr('请 AI 先判断','Delegation'), compare:tr('对比方案','Comparisons'),
  friction:tr('简化操作','Fewer steps'), visual:tr('视觉细节','Visuals'), economy:tr('控制成本','Costs'),
  boundary:tr('划定边界','Boundaries'), proof:tr('要求验证','Verification'), scenario:tr('举例说明','Examples'),
  scope:tr('追加未排序','Unranked additions'), reframe:tr('重新解释','Clarification'), implicit:tr('简短确认','Brief approval'),
};
const experiments = {
  scope: [tr('新想法来了，先排个先后', 'Give new requests a place in line'),
    tr('先交付这轮最重要的一件事。新增想法如果不影响验收，留到下一轮。只有会改变交付范围时，再让我选。', 'Finish the main outcome first. Save additions for later unless they affect acceptance. Ask only if the scope has to change.')],
  reframe: [tr('开工前，先对齐一句话', 'Align on one sentence first'),
    tr('先用一句话复述我要看到的结果，给一个具体例子。只有存在两种不同理解时，再请我选。', 'Describe the result in one sentence and give an example. Ask me only if there are two different interpretations.')],
  implicit: [tr('让 AI 记住你同意的范围', 'Keep the scope with the decision'),
    tr('沿用刚才选定的方案，记录我同意的范围和暂缓项。新的费用、发布和授权仍由我决定。', 'Record my choice, its scope and what stays on hold. Ask me about any new cost, release or permission.')],
  default: [tr('先看一个能验收的结果', 'Start with one checkable outcome'),
    tr('先选一个真实场景，做出最小可用结果。告诉我已核实什么、还缺什么，以及是否需要我决定。', 'Use one real scenario and show the smallest working result. Tell me what is verified, missing or needs a decision.')],
};

function findings(data, names) {
  const { messages, covered, projects, first, last, paired, confirmed, unavailable } = data;
  const count = tr(`${covered} / ${projects} 个项目有样本`, `${covered} of ${projects} projects represented`);
  const gap = unavailable ? `<p role="status">${tr(`另有 ${unavailable} 个项目暂时无法核对。`, `${unavailable} projects could not be checked.`)}</p>` : '';
  const intro = `<div class="co-base">${count}${messages ? ` · ${first} – ${last}${confirmed < messages ? tr(' · 含待核对片段',' · Includes pending excerpts') : ''}` : ''}</div>${gap}`;
  if (!messages) return `${intro}<div class="co-empty"><h2>${tr('还没有可分析的协作片段', 'No collaboration samples yet')}</h2>
    <p>${tr('这个范围内的创作档案还没有可用的本人发言。可以切换项目或时间范围。','No usable human messages were found in this selection. Try a different project or period.')}</p></div>`;
  const risk = data.findings.find(f => f.category === 'risk' && f.count >= 3);
  const [action, prompt] = experiments[risk?.signal || 'default'];
  const summary = `<details class="co-method"><summary>${tr(`${messages} 条本人发言，${paired} 条可对照 AI 回复`,
      `${messages} human messages, ${paired} with a following reply`)} · ${tr('样本说明', 'Method')}</summary>
    <p>${tr(`仅分析活跃项目创作档案中的发言片段，按原始消息去重。${confirmed} 条来自已确认记录，${messages-confirmed} 条仅见于待核记录。无关的提交、笔记和被忽略的记录不计入。`,
        `Unique messages cited by active projects. ${confirmed} from confirmed records and ${messages-confirmed} from pending records only. Commits, notes and dismissed records are excluded.`)}</p>
    <p>${tr('本机按用词和对话先后识别，每项展示出现最多的一种模式。同一条可以符合多项。AI 上下文取同一对话内相隔两天以内的相邻存档片段，中间可能有遗漏。结果仅供复盘。','Local keyword and sequence matching shows the most frequent pattern in each area. Patterns can overlap. Context uses adjacent archived excerpts in the same thread within two days. Other turns may be missing.')}</p></details>`;
  if (messages < 5 || !paired || !data.findings.some(f => f.count >= 3))
    return `${intro}<div class="co-empty"><h2>${tr('还看不出稳定的协作习惯', 'Too little evidence for a pattern')}</h2>
      <p>${tr('需要至少 5 条本人发言、1 次相邻 AI 回复，且同类表达出现 3 次。','Requires five human messages, a neighboring AI reply and three examples of a pattern.')}</p>${summary}</div>`;
  function example(s) {
    const person = `<p><b>${tr('你', 'You')}</b>${html(s.human)}</p>`;
    const ai = s.ai ? `<p><b>AI</b>${html(s.ai)}</p>` : '';
    return `<div class="co-source" data-project="${html(s.instance)}">
      <button data-visit="creation">${html(names.get(s.instance))} ↗</button>
      <small>${s.day} · ${s.confirmed ? tr('已确认', 'Confirmed') : tr('待核对', 'Pending')}</small>
      ${s.before ? ai + person : person + ai}</div>`;
  }
  function item(category) {
    const f = data.findings.find(x => x.category === category);
    const eyebrow = `<div class="co-label">${labels[category]}</div>`;
    if (!f || f.count < 3) return `<article data-area="${category}">${eyebrow}<h3>${tr('暂时没有足够依据', 'More evidence needed')}</h3></article>`;
    const [headline, takeaway] = observations[f.signal];
    return `<article data-area="${category}">${eyebrow}<h3>${headline}</h3><p>${takeaway}</p>
      <div class="co-tally">${tr(`${f.count} 条发言 · ${f.projects} 个项目`, `${f.count} messages · ${f.projects} projects`)}</div>
      <details><summary>${tr('查看对话依据', 'See excerpts')}</summary>${f.examples.map(example).join('')}</details></article>`;
  }
  return `${intro}<div class="co-lead">
      <div><strong>${tr('下次试试','Try next time')}</strong><h2>${action}</h2>
      <p class="co-prompt">${prompt}</p>
      <button type="button" data-copy-co>${tr('复制这句', 'Copy prompt')}</button></div>
      <div class="co-graph"><strong>${tr('对话中反复出现的做法', 'Recurring patterns')}</strong>
        ${Object.keys(labels).map(key => {
          const finding = data.findings.find(f => f.category === key);
          const n = finding?.count || 0;
          if (n < 3) return '';
          return `<div><span>${graphLabels[finding.signal]}</span><i aria-hidden="true" data-area="${key}"><i style="width:${100 * n/Math.max(...data.findings.map(f => f.count))}%"></i></i><b>${n}</b></div>`;
        }).join('')}
        <small>${tr(`共 ${messages} 条发言，按次数对比，可重叠`, `Out of ${messages} messages. Categories overlap.`)}</small></div>
    </div>
    <div class="co-grid">${Object.keys(labels).map(item).join('')}</div>${summary}`;
}

export function createCollaboration(root, session) {
  let seq = 0, instance = '', days = 0, signature = '', sources = [];
  const output = () => root.querySelector('.co-results');
  async function update() {
    const token = ++seq;
    const names = new Map(sources.map(p => [p.instance, p.project]));
    output().textContent = tr('正在核对本机记录…', 'Reading local records…');
    try {
      const data = await send('/api/collaboration', session(), {instance, days});
      if (token === seq) output().innerHTML = findings(data, names);
    } catch {
      if (token === seq) output().textContent = tr('没能核对这些记录，请刷新重试。', 'Could not check the records. Please refresh.');
    }
  }
  root.addEventListener('change', e => {
    if (e.target.matches('[data-co-project]')) instance = e.target.value;
    else if (e.target.matches('[data-co-days]')) days = Number(e.target.value);
    else return;
    update();
  });
  root.addEventListener('click', async e => {
    const copy = e.target.closest('[data-copy-co]');
    if (e.target.closest('[data-co-update]')) return update();
    if (!copy) return;
    const p = root.querySelector('.co-prompt');
    try {
      await navigator.clipboard.writeText(p.textContent);
      copy.textContent = tr('已复制', 'Copied');
    } catch {
      const region = document.createRange();
      region.selectNodeContents(p);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(region);
      copy.textContent = tr('已选中，请复制', 'Selected. Copy now.');
    }
  });
  return {show(visible, projects) {
    if (!visible) {
      if (!root.hidden) { seq++; root.hidden = true; root.replaceChildren(); signature = ''; }
      return;
    }
    sources = projects.filter(p => !p.demo && p.stage !== 'paused');
    const key = JSON.stringify(sources.map(p => [p.instance, p.project, p.available, p.new_creation]));
    if (signature === key) return;
    signature = key;
    root.hidden = false;
    if (!sources.some(p => p.instance === instance)) instance = '';
    root.innerHTML = `<div class="co-filters">
      <select aria-label="${tr('项目范围','Project scope')}" data-co-project>
        <option value="">${tr('所有活跃项目','All active projects')}</option>
        ${sources.map(p => `<option value="${html(p.instance)}">${html(p.project)}${sources.some(q => q !== p && q.project === p.project) ? ' · ' + html(p.instance.slice(0,8)) : ''}</option>`).join('')}
      </select>
      <select aria-label="${tr('分析时段','Period')}" data-co-days>
       <option value="0">${tr('全部时间','All dates')}</option>
       <option value="30">${tr('近 30 天','Last 30 days')}</option>
       <option value="90">${tr('近 90 天','Last 90 days')}</option>
      </select>
      <button data-co-update>${tr('更新分析','Refresh')}</button>
    </div><div class="co-results" aria-live="polite"></div>`;
    root.querySelector('[data-co-project]').value = instance;
    root.querySelector('[data-co-days]').value = String(days);
    update();
  }};
}
