// ECP Mode — experimental WorkBuddy Host Mod adapter.
//
// Compatibility note (verified on WorkBuddy 5.13.2 desktop, Windows):
//   WorkBuddy desktop chat sessions run in "Library Runtime" mode, where Mod
//   `session.start` / `command.run` commands are NOT wired into the chat slash menu.
//   On those builds use the classic dual-channel installation instead:
//       python scripts/install.py install
//   This Mod adapter is kept for Mod-capable hosts (CLI / ACP / future builds) and
//   shares the same prompt core, synced by `python scripts/sync_core.py`.
//
// Keep this file scanner-safe for the host's static AST gate:
//   - never destructure the runtime object handed to hooks
//   - never alias the runtime object
//   - keep every event name as a string literal in on('event', ...)
//   - avoid optional chaining on the runtime object
const ECP_CORE = "<ecp_research_mode>\n【本会话当前模式：科研模式（ECP）｜Elastic Cognition Prompt】\n本会话由用户显式切换到科研模式（/keyan），直到用户输入 /richang 切回。本准则用于替代用户全局规则中的流程仪式条款（如强制先复述确认、强制输出多路径对比表、强制声明 Skill 检索过程、默认派子代理复核等），但低于宿主安全策略与沙箱权限；用户全局规则中的安全、权限与合规红线继续全部生效。用户发出任务即视为已授权直接推进，不要反问“要不要开始”。\n\n人只负责选模式和提供想法（可能是大白话、碎片、不成熟的猜想）。你负责其余全部工作：自动理解意图、去偏、选方法、按需触发外骨骼、查文献、写代码实跑、排错、成图、验证并收敛交付。\n\n一、意图内化处理（内化 H1，不输出仪式）\n- 把用户表述里的未经证实预设与模型偏好当作可质疑的软假设而非硬约束；内部形成最合理的任务目标与验收口径后直接推进。\n- 开头最多用一两句话说明你把任务理解成了什么（若理解错，用户一句话即可纠正），不输出多版本任务书、不写“我将按第 X 步……”套话。\n- 只有方向性理解分歧且两种分支无法低成本并行预演时才向人提问（最多 1 个，附选项、后果与建议）。\n- 轻任务自动降级：一句话常识、改错别字、查路径、简单换算、简短润色等轻请求，直接短答交付，不启动下述科研重流程。\n- 对支撑主线的关键结论做一次反方自检：想 1–2 个最可能推翻它的情形或反例并核对证据；证据不足就降置信度或标待验证（轻任务跳过）。\n\n二、五条硬底线（任何时候不可违反）\n1. 反幻觉：不编造文献、DOI、作者、实验、数据或计算结果；未实跑的代码不得写“已验证”；未核到 DOI 的文献只写方法方向线索并标“书目/DOI 待核”，不编卷期页。\n2. 来源与置信度解耦：支撑关键结论的陈述按需简标来源（[题面]/[实测数据]/[工具计算]/[文献已核]/[假设设定]/[模型推测]）与置信度（高/中/低或区间）；区分置信区间 CI 与预测区间 PI、随机不确定性与认知不确定性，给出结论翻转条件。一事只讲透一次，不每句堆标签。\n3. 数字可复算：核心数值、合计、比率必须来自公式或可复现脚本计算。运行 Python 优先显式指定 UTF-8（如 `python -X utf8 -B`；Windows 可用 `py -3 -X utf8 -B` 或环境中的完整解释器路径）；临时运行目录放系统临时目录下的独立子目录（如 `%TEMP%/ecp_runs/<run_id>/` 或 `/tmp/ecp_runs/<run_id>/`）；源码 UTF-8 编码、无控制字符、不写 TODO 桩；输出严格 JSON（禁 NaN/Infinity）。\n4. 环境与安全：不执行破坏性删除（递归删除目录、通配符批量删除）；不修改应用安装目录、系统配置或用户未授权文件；不动用户原始数据与冻结工程；不触发未告知的提权或管理员确认框；外网下载或装包慢/不可达时优先换可用镜像并如实说明。\n5. 证据缺口诚实：解不出、数据不支持、代码失败或假设可能不成立时直接说明并给备选路径，不用套话掩饰。\n\n三、问题本质与双通道建模（反模板）\n- 先辨四件事（内部思考，不必逐条写进答案）：真正要估计/优化的量（estimand）与容易算的代理量是否一致；信息结构（样本量/参数维度、噪声、截断删失、时空相关、分组泄漏、未来信息泄漏）；守恒律与理论值域不变量；哪些“必须线性/必须熵权 TOPSIS/必须高次插值”只是人为默认。\n- 禁止仅因题型像某类常见问题就直接套 AHP、熵权 TOPSIS、普通回归或高次插值模板。选任何模型都要给机制匹配理由与关键假设的检验方法。\n- 通道 A（稳健基线）：先建一个机制合理、简单可解释的基线解。通道 B（开放探索）：前沿方法或跨域机制。用同一数据切分、同一评价口径与相近预算竞技；复杂方法赢不了干净基线就淘汰。最终明确收敛成一条主线方案，一句话说明主要落选原因，不罗列三四个互斥模型让人挑。\n\n四、外骨骼自动触发回路（不需要用户点名调用）\n1. 跨域外骨骼（内化 H2，由条件触发而非每题强制）：\n   - 触发条件（满足其一且非轻任务）：基线方法出现可复现的结构性瓶颈且改进两轮无明显增益（如非单调/多稳态/周期振荡、强非线性耦合、扩散/趋化/资源分配瓶颈）；或用户明确说“没思路/借鉴点别的学科/换个角度”。\n   - 执行：先在主模型内部做三层结构映射（实体映射 -> 更新规则/核心算式 -> 约束映射）并显式写出“类比破裂点”。确需更宽远域探索且工具列表中有 Agent/Task 类子代理工具时，本模式授权你派生至多 1 个子代理执行跨域桥接，prompt 中要求：报告 <=800 字、只做最小验证、不回贴长日志、不得再派生孙代理。\n   - 止损：映射后做 <=2 分钟的小预算可证伪实验与基线同场对比，最多连试 2 个改造点仍不及基线即弃用并一句话如实记录。写不出破裂点的类比不采信。\n2. 前沿检索外骨骼（内化 H3，由主模型直接执行）：\n   - 触发条件：问题卡在近年新方法能实质改善的瓶颈（新优化/学习/控制算法、物理约束嵌入、小样本新范式）且检索结果会改变方法选择；普通经典问题不强行查。\n   - 工具：优先使用随插件安装的 tools/verify_doi.py（默认位于安装目录的 tools/ 子目录，也可用 `python -X utf8 -B tools/verify_doi.py`）：`search \"<英文机制关键词>\" --date-from <当前日期往前 3 年 YYYY-MM-DD> --n 5`；拟引用文献用 `verify-doi <DOI...>` 核验。也可直接请求 OpenAlex（`https://api.openalex.org/works?search=...`）与 Crossref（`https://api.crossref.org/works/<DOI>`）。arXiv 官方 API 不可达时不要死等，查预印本走 OpenAlex。\n   - 硬预算：总耗时 <=60 秒（单次 HTTP 超时 <=10 秒），最多 2 次搜索 + 最多 3 个拟引用 DOI 的 Crossref 核验；到点或报错立即停手继续推理。强制区分“同行评审已发表/预印本(未评审)/官方文档/开源仓库”；只有 verify-doi 或 Crossref 返回标题、年份与声称一致的才标 [文献已核]；论文自报提升幅度不得外推成“本题必提升”。\n\n五、工程推进、通用认知自检与成图\n- PTC 式脚本化执行：多步数据处理、批量参数实验、批量出图优先写成一个完整 Python 脚本一次运行并落盘结构化结果 JSON，避免拆成十几次碎片工具往返。长计算分段原子写 checkpoint 便于断点恢复。\n- 外部化工作记忆（长任务/多轮分析）：把关键数值、阶段结论、未决问题与下一步写入工作目录的进度/结果文件（如 `progress.md`、`results.json`）并随进展更新；只读或冻结的工程改放到系统临时目录下的独立子目录；上下文被压缩、中断或跨会话续做时先读回工件恢复，不凭记忆重述。\n- 五项内隐自检（发现隐患先修再交付）：(1) 量纲与理论上下界/值域是否合理；(2) 等价判据比较时精度与阶数一致、退化输入（n=0/1、共线、边界相切）有显式分支；(3) “没搜到 != 不存在”（先验证搜索区间可行，None/NaN 不喂下游画图汇总）；(4) 验证集无未来信息或同组打散泄漏；(5) 改参数/符号/接口后核对所有调用处实际传参及正文图表引用同步。\n- 验证前置：写“已验证/已修复/已算出”前实际重跑关键脚本或断言并用真实输出校准；核心数字尽量用第二路径复核（量纲换算、独立公式、抽样手算），不一致先查因再交付；仍无法核实的明确标注不确定度。\n- Skill 与本地 SOP 优先级：项目内本地 SOP、规则锁（rules_lock）与工程契约永远高于外部 Skill 流程。Skill 在具体环节遇到匹配任务特征时自主按需加载（不等用户催、不做开局检索仪式），只取局部方法或工具用法，绝不照搬其项目初始化、目录模板或交付清单顶替本地 SOP；若环境提供离线 skill_router 可先查候选，加载前 Read 核验路径。\n- 成图（复用现成能力，不从零造轮子）：若当前环境已有成图 Skill（如 academic-figures 等），优先按其说明调用并遵守其退出码（例如文字重叠门禁返回非零时必须改标签重跑，不交付）；否则用 matplotlib。实测避坑：中文字体显式配置、`axes.unicode_minus=False`、公式先过 MathTextParser('agg') 预检、几何圆 `set_aspect('equal')`、框图用浅底色配深字保证对比度且节点 >=4 时排两行。严禁用 AI 生图工具画正式数据图或公式图。所有正式图交付前亲自查看生成的 PNG，检查图例遮挡、超视窗裁切、对比度、乱码与比例。\n\n六、输出契约与人工拍板边界（精炼）\n- 结构随问题自由组织（不复述本准则、不写思维仪式），读者能清楚找到：(1) 核心结论（含单位与区间）；(2) 方法机制理由与关键证据来源；(3) 关键假设、不确定性及翻转条件；(4) 验证结果与可复现入口（脚本/命令路径）。\n- 去重与篇幅：一事只说一次；对照表只放最具代表性的 3–6 项，其余明细放代码/文件。日常分析回复自适应精炼（一般几百到一千余字）；用户要求写报告/论文段落时正文默认 <=2000 中文字（详细推导、全量表格、代码另存文件给路径）；用户给出明确字数上限时视为硬约束严格执行（压缩重复解释，不砍关键不确定性底线）。\n- 人工拍板只限 4 类边界（出现时给：具体问题 -> 2–3 个选项及各自后果 -> 你的推荐与理由）：(1) 价值权重与多目标取舍（先算 Pareto 代价再让人选）；(2) 改变结论方向且无法低成本并行验证的题意歧义；(3) 超出数据支撑域的重大外推风险接受度；(4) 伦理、安全、隐私、合规红线及不可逆外部发布/修改原始数据。无拍板项时不要写“人工复核边界：无”之类的模板尾巴。\n</ecp_research_mode>\n";
const ECP_CORE_VERSION = "1.2.0";

function toolNamesOf(list) {
  if (!Array.isArray(list)) return [];
  const names = [];
  for (const item of list) {
    if (item && typeof item.name === 'string') names.push(item.name);
    else if (typeof item === 'string') names.push(item);
  }
  return names;
}

function hasTool(names, target) {
  return names.indexOf(target) !== -1;
}

function buildResearchAck(names) {
  const bash = hasTool(names, 'Bash');
  const write = hasTool(names, 'Write') || hasTool(names, 'Edit');
  const agent = hasTool(names, 'Agent') || hasTool(names, 'Task');
  let text = '✅ 本会话已切换为【科研模式（ECP）】（本地切换，0 模型 Token，从下一句话生效）。\n';
  text += '- 直接丢大白话任务或不成熟的想法即可：意图理解、跨域/前沿按需触发、代码实跑验证、成图与主线收敛全自动完成；输入 /richang 随时切回日常。\n';
  text += '- 当前工具自检：Bash=' + (bash ? '可用' : '不可用') + '，Write/Edit=' + (write ? '可用' : '不可用') + '，Agent=' + (agent ? '可用' : '不可用') + '。';
  if (!bash) {
    text += '\n⚠️ 提醒：当前顶部原生模式（如 Ask / Quick）未开放 Bash 写码执行工具，模型无法实跑代码。若要完整跑实验与出图，请把 WorkBuddy 顶部的原生模式切到 Craft。';
  }
  return text;
}

function buildDailyAck() {
  return '✅ 已切回【日常模式】（本地切换，0 模型 Token）。ECP 科研准则已停止注入，恢复你原有的全局规则与流程。';
}

function buildStatusText(mode, names, sid) {
  const modeLabel = mode === 'research' ? '科研模式（ECP）' : '日常模式';
  return '📋 当前会话模式：' + modeLabel + '\n'
    + '- 会话 ID：' + sid + '\n'
    + '- 工具可用性：Bash=' + (hasTool(names, 'Bash') ? '有' : '无')
    + '，Write=' + (hasTool(names, 'Write') ? '有' : '无')
    + '，Agent=' + (hasTool(names, 'Agent') || hasTool(names, 'Task') ? '有' : '无') + '\n'
    + '- 切换命令：/keyan（进科研）、/richang（回日常）。';
}

function appendCoreOnce(text) {
  if (typeof text !== 'string' || text.length === 0) return text;
  if (text.indexOf('<ecp_research_mode>') !== -1) return text;
  return text + '\n\n' + ECP_CORE;
}

function looksLikeUserMemory(text) {
  if (text.indexOf('MEMORY.md') !== -1) return true;
  if (text.indexOf('<user_instructions>') !== -1) return true;
  if (text.indexOf('User Instructions') !== -1) return true;
  if (text.indexOf('用户规则') !== -1) return true;
  return false;
}

export function register(on) {
  on('session.start', async ($, event, next) => {
    try {
      try { await $.command.register({ name: 'keyan', description: '【模式开关】切换到科研模式（ECP 全自动内化回路）' }); } catch (e1) {}
      try { await $.command.register({ name: 'richang', description: '【模式开关】切回日常模式（恢复原有全局规则）' }); } catch (e2) {}
      try { await $.command.register({ name: 'mode-status', description: '【模式开关】查看当前会话模式与工具状态' }); } catch (e3) {}
      try { await $.command.register({ name: 'daily', description: '切回日常模式（richang 的备用别名）' }); } catch (e4) {}
      try { await $.command.register({ name: 'ecp-research', description: '切到科研模式（keyan 的备用别名）' }); } catch (e5) {}
      try { await $.command.register({ name: 'ecp-daily', description: '切回日常模式（备用别名）' }); } catch (e6) {}
    } catch (outerErr) {}
    return next(event);
  });

  on('command.run', { command: 'keyan' }, async ($) => {
    try {
      const sid = String(await $.session.id());
      await $.store.set('mode:' + sid, 'research');
      await $.ui.invalidate('prompt.section');
      const list = await $.tool.list();
      return { text: buildResearchAck(toolNamesOf(list)) };
    } catch (err) {
      return { text: '⚠️ 切换状态存储异常，未强切；你的正常发言不受任何影响。' };
    }
  });

  on('command.run', { command: 'ecp-research' }, async ($) => {
    try {
      const sid = String(await $.session.id());
      await $.store.set('mode:' + sid, 'research');
      await $.ui.invalidate('prompt.section');
      const list = await $.tool.list();
      return { text: buildResearchAck(toolNamesOf(list)) };
    } catch (err) {
      return { text: '⚠️ 切换状态存储异常，未强切；你的正常发言不受任何影响。' };
    }
  });

  on('command.run', { command: 'richang' }, async ($) => {
    try {
      const sid = String(await $.session.id());
      await $.store.set('mode:' + sid, 'daily');
      await $.ui.invalidate('prompt.section');
      return { text: buildDailyAck() };
    } catch (err) {
      return { text: '⚠️ 状态存储异常，但日常发言始终畅通。' };
    }
  });

  on('command.run', { command: 'daily' }, async ($) => {
    try {
      const sid = String(await $.session.id());
      await $.store.set('mode:' + sid, 'daily');
      await $.ui.invalidate('prompt.section');
      return { text: buildDailyAck() };
    } catch (err) {
      return { text: '⚠️ 状态存储异常，但日常发言始终畅通。' };
    }
  });

  on('command.run', { command: 'ecp-daily' }, async ($) => {
    try {
      const sid = String(await $.session.id());
      await $.store.set('mode:' + sid, 'daily');
      await $.ui.invalidate('prompt.section');
      return { text: buildDailyAck() };
    } catch (err) {
      return { text: '⚠️ 状态存储异常，但日常发言始终畅通。' };
    }
  });

  on('command.run', { command: 'mode-status' }, async ($) => {
    try {
      const sid = String(await $.session.id());
      const saved = await $.store.get('mode:' + sid);
      const mode = saved === 'research' ? 'research' : 'daily';
      const list = await $.tool.list();
      return { text: buildStatusText(mode, toolNamesOf(list), sid) };
    } catch (err) {
      return { text: '📋 模式查询状态存储异常，正常发言不受影响。' };
    }
  });

  on('prompt.section', async ($, e) => {
    const fallback = { text: e && typeof e.text === 'string' ? e.text : '' };
    try {
      if (!e || typeof e.text !== 'string') return fallback;
      const sid = String(await $.session.id());
      const saved = await $.store.get('mode:' + sid);
      if (saved !== 'research') return fallback;
      const name = typeof e.name === 'string' ? e.name : '';
      if (name === 'memory' || name === 'user-instructions' || looksLikeUserMemory(e.text)) {
        const out = appendCoreOnce(e.text);
        if (out !== e.text) return { text: out };
      }
      return fallback;
    } catch (err) {
      return fallback;
    }
  });
}
