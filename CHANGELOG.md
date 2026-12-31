# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.2.0] - 2026-12-31

修复斜杠命令紧贴中文参数的钩子/模板解析断层，并写入「本地 SOP 优先、Skill 自主按时机选用」准则与使用文档。

### 修复

- **`/keyan` 连写中文参数时钩子漏切、模型拿命令去搜索（本场真实事故根因）**：
  - 引擎源码核实：宿主 `isCommand` 仅匹配 `n === name || n.startsWith(name + " ")`，因此 `/keyan联网…`、`/keyan，…`、全角空格均**不会展开 Markdown 模板**；v1.1.0 钩子 `match_switch_cmd` 用分隔符切首词，把 `/keyan联网…` 整串当未知命令漏切，造成“未切模式 + 模型收到原始命令文本”。
  - 新增 `parse_switch_command(user_text, command_names) -> (name, args) | None` 统一命令判定，`match_switch_cmd` 改为它的布尔包装：支持精确名、`COMMAND_SEPARATORS` 分隔参数、紧贴非 ASCII 中文参数（直接作为任务参数）、单字母 ASCII 容错（`/keyang`、`/keyang 建模`）与长命令少一字母容错（`/richan 继续`）；继续拒绝 `/keyanadd`、`/keyanxy`、`/keyan/foo`、`/keyan,hi` 与正文提及命令的场景。
  - 新增 `extract_command_args` 与 `build_daily_switch_context(task_args)`，`build_research_switch_context(task_args="")` 支持附带任务块 `<task_from_command>`：钩子判定切换即自足注入完整状态与参数，并明确指示模型忽略原文残留的 `/keyan…` 前缀。因此无论宿主是否展开模板，最终切换状态与实际执行任务一致。
- **展开模板误把正文示例当参数 / 空参数残留 `$ARGUMENTS`**：
  - 核实宿主 `replaceParameters` 在参数列表为空时原样返回模板，导致单独 `/keyan` 展开后底部残留字面量 `$ARGUMENTS`。
  - `extract_command_args` 只接受紧邻 `<command-name>` 的首行 `<command-args>`（并校验命令名属于对应方向）或原始斜杠前缀，免疫正文示例与 `$ARGUMENTS` 字面量（开发中单元测试曾实测到模板说明文字里的尖括号示例被误抓，已同步改为中文无尖括号表述）。
  - `commands/keyan.md` 与 `commands/richang.md` 改为**条件式诚实文案**：本轮有 `<system-reminder data-role="hook">` 内 `<current_mode>` 注入则遵循钩子；没有钩子注入时不再谎称“钩子已注入完整准则”——`/keyan` 指示先 Read `~/.workbuddy/ecp-mode/core/ecp-research-core.md` 恢复全文后执行，`/richang` 明确从本轮停止 ECP 准则并如实说明未收到钩子确认。两份模板均声明忽略残留字面量 `$ARGUMENTS`。

### 新增

- **科研模式「使用其他 Skill」准则与文档**：
  - `core/ecp-research-core.md` 新增「Skill 与本地 SOP 优先级」条款（4127 → **4319** 字符，4400 硬预算内）：本地 SOP / `rules_lock` / 工程契约永远高于外部 Skill 流程；具体环节遇到匹配特征自主按需加载（不等用户催、不做开局检索仪式）；只取局部方法/工具用法，不照搬其项目初始化、目录模板或交付清单；可用离线 `skill_router` 查候选并在加载前 Read 核验。
  - 精简锚点同步加入对应短语（424 → **469** 字符，上限 640），Mod 适配器 `ECP_CORE` 已通过 `sync_core.py` 同步（`sync_core.py --check` 通过）。
  - `README.md` 新增「科研模式下使用其他 Skill 的规则」专节（本地 SOP 优先、自主触发时机、局部萃取与证据链验收、子代理显式传导、离线 `skill_router` / `audit-candidate` 协同）；`docs/PROMPT_FRAMEWORK.md` 新增第 8 节记录设计动机、预算内例外与「未做新盲评、不宣称分数提升」的诚实边界。
- **测试与隐私守护**：unittest 由 **128 项增至 136 项**（`test_hook_units.py` +4、`test_hook.py` +4）。新增覆盖紧贴中文参数/连写任务的参数提取、展开与未展开模板一致性矩阵、空参数模板不生成任务块、模板条件式文案契约，以及**调试日志 `cmd` 字段仅记录 ASCII 命令前缀、不泄漏紧贴中文任务正文**（`append_debug` 同步加固）。

### 变更（行为边界变更，已在文档明示）

- `/keyan好`、`/richang好` 等命令名后紧贴单个汉字的形式，由 v1.1.0 的「不切换」调整为「切换并把该汉字及后续内容作为紧贴参数」。原因：中文用户连写 `/keyan联网…` 是真实高频输入，若把“仅 1 个汉字”与“多个汉字紧贴参数”区别对待会产生任意边界；现在统一规定「非 ASCII 紧贴字符一律是参数，ASCII 连续字母才适用拼写容错」，规则无歧义。

## [1.1.0] - 2026-12-31

状态目录生命周期、安装器事务化、版本发布工具链、认知与提示词的克制迭代。

### 新增

- **状态目录生命周期**（`hooks/ecp_mode_hook.py`）：
  - 写入会话状态时附带结构版本 `v`（当前为 `2`）与 `updated_at`（Unix 秒时间戳）；旧版无这两个字段的文件保持兼容（读取只依赖 `mode`/`turns`，下次写入自动补齐）。
  - 每次模式切换（`/keyan`、`/richang` 及中文切换短语）以及科研模式第 12 轮周期重注入时，按 mtime 清理其他会话中超过 TTL 的状态文件（默认 30 天，环境变量 `ECP_MODE_STATE_TTL_DAYS` 可调，非法/越界值回退默认）；当前会话始终保留。
  - 同一时机清理遗留超过 1 小时的原子写临时文件 `.tmp-*.json`；`hook_debug.log` 不参与清理，继续按体积滚动。
- **版本发布工具** `scripts/bump_version.py`：
  - `bump_version.py X.Y.Z` 同步 `VERSION`、`.codebuddy-plugin/marketplace.json`（`metadata.version` 与 `ecp-mode` 插件条目）、`plugins/ecp-mode/.codebuddy-plugin/plugin.json`、`docs/COMPATIBILITY.md` 的「插件版本」表格行，并调用 `sync_core.py` 更新 Mod 适配器的 `ECP_CORE_VERSION`。
  - 先全量读取校验再落盘：COMPATIBILITY 标记必须恰好 1 处、marketplace 必须含 `ecp-mode` 条目、JSON 必须合法；写入、子进程或 `sync_core.py` 任一步失败会回滚已写文件（含 Mod 适配器）并返回非零。
  - `--check` 校验全部 6 个版本记录位置一致；unittest 与 CI 均执行。
- **认知架构与提示词迭代（克制版）**：
  - `core/ecp-research-core.md`（3812 → 4127 字符，sha256 `dc84f191247f`）：新增「反方自检」（关键结论先想 1–2 个最可能推翻它的情形/反例）、「外部化工作记忆」（长任务将关键数值、阶段结论、待办写入 `progress.md`/`results.json` 等工件，压缩或中断后先读回恢复）、「验证前置」（声称已验证前实际重跑关键脚本/断言；核心数字用第二路径复核）。
  - 精简锚点同步加入这两条要点（424 字符，确定性常量）；`docs/PROMPT_FRAMEWORK.md` 新增第 7 节，记录借鉴来源（Anthropic 上下文工程与长程 harness、Reflexion、Chain-of-Verification、Lost in the Middle、prompt caching）与诚实边界（无新增盲评数据，不宣称得分提升）。
- **CI**：测试矩阵新增 Python 3.14，现为 `ubuntu-24.04` / `windows-latest` × Python 3.9 / 3.13 / 3.14；新增 `concurrency` 组（`ci-${{ github.ref }}`），同分支新运行自动取消旧运行。
- **测试**：unittest 由 38 项增至 128 项（`test_hook.py` 33、`test_hook_units.py` 50、`test_installer.py` 28、`test_repo_consistency.py` 17）。新增覆盖（含标记误触/代码块防护与中文标点分隔符回归用例）：
  - 钩子纯函数边界（命令匹配与容错、中文别名、多形态输入解析、`safe_session_id`、TTL 解析、核心加载）；
  - 注入文本确定性、缓存友好与篇幅预算（锚点 ≤ 640 字符、core ≤ 4400 字符、core 关键不变量必须保留）；
  - 状态清理/TTL/旧格式兼容/周期重注入清理/调试日志不受影响；
  - 安装器 `--python` 探针与路径规范化（相对路径/`~`/PATH）、冲突保护与 `--force`、`--dry-run` 真实计划、自检前移与失败回滚、第 7 步写盘失败回滚与临时文件清理、升级失败恢复旧文件并备份到 `backups/managed/`、解释器与 timeout 状态检查；
  - 跨文件命令契约（hook 命令元组 ↔ `commands/*.md` ↔ 安装器 `MANAGED_COMMANDS` ↔ Mod 注册/分发名）；
  - `bump_version` 的坏 JSON/缺 `ecp-mode` 条目/缺标记/多标记零写入、sync 失败整批回滚、只改「插件版本」表格行；
  - 文档守护：README 不得写死用例数、`install/uninstall/status --help` 的全部选项必须在 `docs/INSTALL.md` 中说明。
- **文档**：`docs/ARCHITECTURE.md` 新增第 8 节「与前沿实践的对照（2026-12）」（提示缓存与消息级注入、压缩后重注入、注入节奏、Skills vs commands、钩子信任面）；`docs/TROUBLESHOOTING.md` 新增第 11 节（同名命令冲突/解释器不可用/自检与写盘回滚排障）；`docs/INSTALL.md`、`docs/COMPATIBILITY.md`、`README.md`、`CONTRIBUTING.md` 同步新行为。

### 变更

- **钩子**（`hooks/ecp_mode_hook.py`）：重注入周期常量化 `REINJECT_EVERY = 12`；抽取 `load_core_text()`、`state_ttl_seconds()`、`prune_state_dir()`；周期重注入轮同样执行状态清理；精简锚点补充外部化记忆与反方自检要点。
- **安装器事务化**（`scripts/install.py`）：
  - `--python`：先规范化为绝对路径（相对路径、`~`、PATH 裸名），再用 `-c` 探针验证可运行且为 Python 3.9+；探针、钩子命令、自检、清单、`--dry-run` 提示共用同一路径。
  - 顺序改为：校验 → 冲突预检 →（dry-run 输出真实计划）→ 快照 5 个托管文件 → 复制（覆盖旧 hook/core/tools 前备份到 `backups/managed/`）→ 用配置解释器自检 → 通过后才写 `settings.json` 与 `install-manifest.json`。
  - 同名非 ECP 命令（不含 `[ECP_MODE_SWITCH:` 标记且内容异于模板）默认拒绝覆盖并零写入，`--force` 才先备份后覆盖。
  - 自检失败、复制中途 OSError、第 7 步写 settings/manifest 失败：统一回滚 5 个文件并恢复 `settings.json` 原字节、清理 `.*.ecp-tmp-*`、stderr 单行报错无 traceback；快照阶段读不出已存在目标则零写入中止。
  - `status`：解析钩子命令显示 `interpreter : ... (OK|MISSING)` 与 `timeout : 10s (host applies x1000 -> 10000ms)`（旧值 5000 标注为 legacy 并提示重装）；已安装版本与仓库不同时提示 `Update available`。
- **Mod 适配器**：`ECP_CORE` 与 `ECP_CORE_VERSION` 随 core/版本同步（`sync_core.py`）。

### 修复

- **`timeout` 单位错误（关键）**：WorkBuddy `settings.json` 的钩子 `timeout` 单位是**秒**（官方文档默认 60 秒；实测 5.13.2 将配置值 ×1000 转为毫秒）。旧安装器写入的 `5000` 实际是 5000 秒、形同无超时保护；改为常量 `HOOK_TIMEOUT_SECONDS = 10`（10 秒）。重跑 `install` 即会把旧 ECP 条目归一为 `10`（只替换 command 含 `ecp_mode_hook.py` 的条目；无关 hook 的 `5000` 保持不动）。
- **隐私清理与泄漏守护加强**：`docs/ecp-framework-background.zh.md`、`prompts/ecp-modules.zh.md`、`docs/INSTALL.md`、`README.md` 中残留的本机路径改为占位符；`test_no_personal_absolute_paths_leak` 改为大小写不敏感并新增 WorkBuddy 配置目录名与个人盘符路径正则（用户主目录与 WorkBuddy 配置目录的盘符路径）。
- **钩子边界修正（F-01 / F-02）**：
  - **模式标记只信任命令模板语境**：`detect_switch_marker()` 先剥离围栏代码块（```` ``` ```` / `~~~`），仅接受含 `<command-name>`/`<command-message>` 标签的展开命令模板中的行首标记，或无标签模板中作为首个非空正文行（可带 YAML frontmatter / 单个 `<user_query>` 包装）的标记；正文或代码块中引用的 `[ECP_MODE_SWITCH:*]` 不再误切模式。
  - **中文标点分隔符与拼写容错边界**：`match_switch_cmd()` 将全角 `，。；！？、` 纳入命令分隔符（与 `:`、`：`、全角空格、NBSP 一致）；单字符拼写容错仅对 ASCII 字母数字生效（`/keyan好` 不再误触，`/keyan，帮我建模`、`/richang。` 正确切换）；状态清理的 TTL 扫描跳过 `.` 开头文件（最近 1 小时内的 `.tmp-*.json` 不会被 TTL=0 误删）。
- **安装器健壮性**：`settings.json` 是目录/不可读、`commands` 文件不可读、`status` 遇到损坏或非对象 manifest 时改为干净报错并返回非零（不再 traceback 或误报 INSTALLED）；`describe_hook_timeout` 对 NaN/Infinity/负数/布尔值返回 `unrecognized`；第 7 步读原 `settings.json` 失败会中止并回滚；`--workbuddy-home` 原先不存在且安装失败时，回滚会移除新建的空配置目录；`sync_core.py` 的 `os.replace` 失败会清理 `.sync-index.js.tmp`。
- **安装清单记录的 Python 解释器**：`manifest["python"]` 改记规范化后的 `--python`（此前误记运行安装器的 `sys.executable`）。
- **拼写容错阈值**：少一字母容错改为要求去掉斜杠后字母数 ≥6（`len(nl) >= 7`），`/keya`、`/dail` 不再误触发切换，`/richan`、`/ecp-researc` 仍容错。
- **`safe_session_id` 空白归一**：纯空白/空输入先 strip 后回落为 `"default"`，不再生成一串下划线；路径穿越仍被清洗。
- **卸载流程无用代码**：移除 `scripts/install.py` 归档分支中永远不会生效的空操作。
- **安装器 `--dry-run`** 改为调用同一复制计划函数输出真实动作（此前仅固定文案）。

## [1.0.2] - 2026-12-31

### 修复

- **Python 3.9 兼容**：`Path.write_text(..., newline="\n")` 的 `newline` 参数自 Python 3.10 才支持，导致 3.9 下安装器写 `settings.json`（`scripts/install.py`）与适配器同步（`scripts/sync_core.py`）抛出 `TypeError`。改为二进制写入 UTF-8，所有平台固定 LF 换行，3.9–3.14 均可运行。

## [1.0.1] - 2026-12-31

CI 与跨平台测试修复，无功能变更。

### 修复

- **Windows 短路径下的安装器测试断言**：`scripts/install.py` 会把 WorkBuddy 配置目录规范化为长路径后写入钩子命令；GitHub Windows runner 的 `TEMP` 使用 8.3 短名（如 `RUNNER~1`），测试原先用未解析的短路径比较导致失败，现改为按 `Path.resolve()` 后的路径断言。
- **CI 的 Python 3.9 任务**：`ubuntu-latest` 已迁移至 Ubuntu 26.04，`actions/setup-python` 暂无 26.04 的 Python 3.9 预构建；CI 矩阵改为固定 `ubuntu-24.04`（3.9 与 3.13 均有官方构建）。
- **CI 依赖升级**：`actions/checkout@v7.0.1`、`actions/setup-python@v7.1.0`、`actions/setup-node@v7.2.0`，消除 Node.js 20 弃用警告。

## [1.0.0] - 2026-12-31

首个开源版本：把 ECP（弹性认知提示）科研/日常双模式插件通用化、工程化并接入 WorkBuddy。

### 新增

- **科研模式核心准则** `core/ecp-research-core.md`：5 条硬底线 + 软支架（问题本质四问、双通道建模、通用认知自检、反模板铁律）+ 外骨骼自动触发回路（H1/H2/H3 内化，H4 不进入解题回路）+ 成图纪律 + 输出契约与 4 类人工拍板边界。
- **经典双通道接入（WorkBuddy 桌面实测可用）**：
  - `hooks/ecp_mode_hook.py`：纯标准库 `UserPromptSubmit` 钩子，按 `session_id` 持久化模式、多形态解析输入（裸文本 / `<user_query>` 包装 / 展开模板 / `<command-name>`）、单字母拼写容错、中文别名、每 12 轮重注入完整准则、默认仅记录元数据的调试日志；所有分支与异常 `exit 0` 且 stderr 为空。
  - `commands/keyan.md`、`commands/richang.md`：自定义斜杠命令模板。
  - `scripts/install.py`：跨平台安装/卸载/状态检查；先校验与备份再原子写入 `settings.json`；幂等并替换旧 ECP 钩子条目；安装后自动运行真实钩子自检。
- **实验性 Host Mod 适配器** `plugins/ecp-mode/`（供支持 Mod 命令的宿主使用；桌面 Library Runtime 限制见 `docs/COMPATIBILITY.md`），核心提示词通过 `scripts/sync_core.py` 单向同步并做静态门禁与 ESM 语法检查。
- **提示词资产** `prompts/`：主提示词（含篇幅硬上限参数槽）、Mini 精简版、按需模块 A/B/C、外骨骼子代理 H1–H4 提示词。
- **工具** `tools/verify_doi.py`：基于 Crossref / OpenAlex 的纯标准库 DOI 核验与前沿检索工具。
- **测试与 CI**：38 项 unittest（钩子安全契约、模式切换与防误触、会话隔离、周期性重注入、安装器幂等/备份/卸载/损坏配置中止、核心同步、无个人路径泄漏、ESM 语法检查），GitHub Actions 覆盖 Ubuntu/Windows × Python 3.9/3.13。
- **文档**：README、安装指南、架构与设计决策、兼容性实测、排障手册、提示词框架说明、ECP 调研与盲评实验背景、安全策略、贡献指南。

### 相对早期本地迭代版本的改进

- 去除所有本机绝对路径与用户名依赖；提示词运行时准则通用化（不再依赖特定 `MEMORY.md` 章节结构）。
- 钩子 v3：修复旧版对“科研模式”等中文短句误触发的风险；调试日志默认不记录用户正文；核心缺失时优雅降级。
- Mod 适配器移除脆弱的 `MEMORY.md` 文本替换逻辑，改为通用「在记忆段追加一次准则」；版本由 `VERSION` 统一到三处清单。
- 安装器补全卸载归档、同名命令备份、损坏配置中止、干跑与状态检查。
- 新增契约测试与 CI，修复了旧测试与硬编码路径绑定的问题。
