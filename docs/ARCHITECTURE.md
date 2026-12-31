# 架构与设计决策

## 1. 总览

ECP Mode 由两条并行通道组成，共享同一份科研准则正文 `core/ecp-research-core.md`：

```mermaid
flowchart TB
    subgraph Classic["经典双通道（主路径，WorkBuddy 5.13.2 桌面实测可用）"]
        CMD["commands/keyan.md · richang.md<br/>（~/.workbuddy/commands/）"]
        HOOK["hooks/ecp_mode_hook.py<br/>（settings.json → hooks.UserPromptSubmit）"]
        STATE[("state/&lt;session_id&gt;.json<br/>{mode, turns, v, updated_at}")]
        CORE["core/ecp-research-core.md"]
        CMD -->|"展开为指令（含 ECP_MODE_SWITCH 标记）"| MODEL["模型输入"]
        CMD -.->|"原始 prompt 先到钩子"| HOOK
        HOOK <--> STATE
        HOOK -->|"additionalContext 注入<br/>（模型输入最后提醒位）"| MODEL
        CORE -->|"完整准则（切换/每 12 轮）"| HOOK
    end
    subgraph Mod["实验性 Host Mod（plugins/ecp-mode）"]
        IDX["hooks/index.js<br/>register(on)"]
        STORE[("$.store<br/>mode:&lt;sid&gt;")]
        IDX <--> STORE
        IDX -->|"command.run 本地 0 Token 气泡"| UI["/ 命令"]
        IDX -->|"prompt.section 追加准则到记忆段"| SYS["系统提示"]
        SYNC["scripts/sync_core.py"] -->|"将 core 写入 ECP_CORE 常量"| IDX
    end
```

## 2. 经典双通道（推荐路径）

### 2.1 为什么是「Markdown 命令 + 经典命令钩子」

在 WorkBuddy 5.13.2 桌面版上的只读源码勘察与实机验证结论（详见 [COMPATIBILITY.md](COMPATIBILITY.md)）：

1. **桌面聊天会话运行在 Library Runtime**：Mod（`hooks/hooks.json` 的 `modules`）虽然能被加载并执行 `prompt.submit`，但 `session.start` 中的 `command.register` 没有接入聊天斜杠命令表；用户输入 `/keyan` 会被当作普通文本发给模型，模型甚至去全盘搜索这个字符串。
2. **经典通道在 Library Runtime 下有明确分支**：引擎的 `loadCustomCommands` 会扫描 `<config>/commands/*.md`，用户输入 `/keyan` 会展开为模板正文；`UserPromptSubmit` 钩子在 `SessionManager.addHistory` 阶段独立执行（不依赖 Mod），且其 `hookSpecificOutput.additionalContext` 被宿主透传到模型输入。
3. **不碰程序安装目录**：无需修改 `app.asar` / `codebuddy-lite-wb.mjs` / 模板哈希清单，WorkBuddy 自动升级不会覆盖。

### 2.2 时序（为什么钩子要做多形态解析）

```
用户输入 /keyan
   │
   ├─► 引擎 SessionManager.addHistory
   │       └─► 执行 settings.json hooks.UserPromptSubmit[].hooks[]
   │               └─► python -X utf8 -B .../ecp_mode_hook.py   (stdin = JSON 事件)
   │                       ├─ 读取/写入 state/<sid>.json
   │                       └─ stdout: {"hookSpecificOutput":{"additionalContext":"..."},"suppressOutput":true}
   │
   └─► handleCommands 扫描 commands/keyan.md（若命令名精确命中）
           └─► 将模板正文（含 [ECP_MODE_SWITCH:RESEARCH] 与 $ARGUMENTS）加入对话历史
                   └─► 模型收到：用户消息（模板）+ 钩子注入的 <system-reminder data-role="hook">（完整 ECP 准则）
```

钩子运行在模板展开**之前**，且不同模型/输入形态下拿到的 `prompt` 可能是裸文本、`<user_query>…</user_query>` 包装、带 `<system-reminder>` 的前后缀，或展开后的 `<command-name>` / marker 文本。因此解析分两层：`extract_user_text()` 负责还原用户输入，`detect_switch_marker()` 负责判断模式标记是否真的来自命令模板。

`extract_user_text()` 按以下优先级提取：

1. 文本中出现 `ECP_MODE_SWITCH:RESEARCH` / `ECP_MODE_SWITCH:DAILY` 标记 → 保留原文交由标记判定与后续命令匹配（标记本身不再无条件视为切换）；
2. 存在 `<command-name>/xxx</command-name>` → 还原为 `/xxx` + `<command-args>`；
3. 取最后一个 `<user_query>…</user_query>` 块；
4. 去掉 `<system-reminder …>…</system-reminder>` 块后的剩余文本。

`detect_switch_marker()` 的判定规则（v1.1 加固）：

- 先剥离围栏代码块（```` ``` ```` / `~~~`，未闭合围栏视为延伸到文末），再识别 `[ECP_MODE_SWITCH:*]`；
- 含 `<command-name>` / `<command-message>` 标签的展开命令模板：只认**行首锚定**的标记行，按出现位置取最早的；
- 无命令标签的裸模板：只认**首个非空正文行**（允许前置 YAML frontmatter 或单个 `<user_query>` 包裹）就是标记行的情况；
- 正文中、代码块中引用的 `[ECP_MODE_SWITCH:*]` 一律忽略，不会翻转当前模式或把科研会话切回日常；无标记命中时仍回退到命令名 / 中文别名匹配；
- 命令分隔符兼容 ASCII 空白、`:`、`：`、全角空格、NBSP 与常见中文标点（`，。；！？、`）；单字符拼写容错仅对 ASCII 字母数字生效（`/keyang` 仍容错，`/keyanadd` 不误触）。**v1.2.0 起行为变更**：命令名后紧贴非 ASCII 汉字（如 `/keyan好`、`/keyan联网…`）视为「命令 + 紧贴中文参数」并切换，参数由钩子显式注入 `<task_from_command>`，不再按拼写容错规则拒绝。

这样无论宿主/模型怎样包装或命令模板是否已经展开，**模式切换都不依赖模板展开成功**；钩子识别到切换后自己会把完整准则注入，并在上下文中明确写「严禁搜索 /keyan 或任何斜杠变体」。

### 2.3 状态机

```
                 /keyan 或 /keyang 或 进入科研模式
      ┌────────┐ ───────────────────────────────────► ┌──────────┐
      │ daily  │                                      │ research │
      │(默认)  │ ◄─────────────────────────────────── │          │
      └────────┘        /richang 或 /richan 或 切回日常模式  └──────────┘
        │ 普通消息：注入为空                             │ 普通消息：每轮注入精简锚点
        │                                                │ 每 12 轮：重注入完整准则
```

状态文件：`<config>/ecp-mode/state/<sanitized_session_id>.json`

```json
{"mode": "research", "turns": 3, "v": 2, "updated_at": 1798690891}
```

- `session_id` 经 `[^A-Za-z0-9_-] → "_"` 清洗并截断 120 字符，防路径穿越。
- 写入采用临时文件 + `os.replace` 原子替换；任何 IO/解析异常均被吞掉并回落。
- 状态文件不存在或损坏时按 `daily` 处理（fail-open，绝不误注入科研准则）。
- 切换到 `daily` 时 `turns` 归零；切换到 `research` 时 `turns` 归零。
- 切换为 `daily` 的当轮额外注入一段「历史 ECP 规则即刻失效」上下文，避免前几轮科研模式历史残留影响日常对话。
- 状态生命周期：写入附带 `v`（结构版本号，当前 2）与 `updated_at`（Unix 秒）；读取只依赖 `mode`/`turns`，旧版无新字段的文件保持兼容。每次模式切换以及科研模式第 12 轮周期重注入时顺手清理：mtime 超过 TTL（默认 30 天，可用 `ECP_MODE_STATE_TTL_DAYS` 调整）的其他会话状态文件，以及超过 1 小时的遗留 `.tmp-*.json`；`hook_debug.log` 不受影响，继续按体积滚动。

### 2.4 钩子安全契约

| 契约 | 实现 |
|---|---|
| 永不拦截用户消息 | `main()` 外层 `try/except` + `finally: sys.exit(0)`；所有内部异常被捕获并输出空 payload |
| 永不污染 stderr | 全文件不向 stderr 写任何内容；仅用 stdout 输出一行 JSON |
| 编码无关 | 读取用 `sys.stdin.buffer.read().decode("utf-8", errors="replace")`；输出 `json.dumps(..., ensure_ascii=True)` 纯 ASCII，中文以 `\uXXXX` 转义 |
| 空/无内容响应 | 输出 `{"hookSpecificOutput": {}, "suppressOutput": true}`（不输出 `{}`，避免被宿主当普通 stdout 文本注入） |
| 零接管日常 | 日常模式普通消息不写状态、不注入任何上下文 |
| 快速启动 | 仅导入 `json/os/re/sys/time/pathlib`，实测单次执行约几十毫秒，远小于 10 秒钩子超时（宿主按秒解析配置，官方默认 60 秒；旧版安装器写的 5000 实为 5000 秒） |
| 隐私 | 调试日志默认只记 `ts/sid前16位/raw_len/cmd首词/decision`；不记正文；`ECP_MODE_DEBUG=off` 可关闭；`ECP_MODE_DEBUG=full` 才记前 80 字 |
| 文件体积 | `hook_debug.log` 超过约 120 KB 时保留最后 60 KB 滚动截断 |

### 2.5 注入文本设计

- **切换科研**：`build_research_switch_context()` = 切换确认 + 禁止搜索命令的强指令 + `core/ecp-research-core.md` 全文 + `</current_mode>` 包裹。
- **科研后续轮**：`build_compact_anchor()` 约 420 字精简锚点，覆盖核心行为（自动理解去偏、反套模板、实算/反幻觉、跨域触发与止损、脚本化执行、外部化工作记忆与反方自检、成图与亲眼看图、轻任务降级、4 类人工边界），并给出核心文件路径以便上下文压缩后 `Read` 恢复全文；同时设 640 字符上限与确定性断言（不含时间戳/会话 ID）。
- **周期重注入**：`turns % 12 == 0` 时重注入完整准则，对抗长对话上下文压缩导致的模式遗忘。
- **切换日常**：`DAILY_SWITCH_CONTEXT` 明确重置状态、宣告历史 ECP 规则失效、禁止搜索命令。

### 2.6 命令模板

`commands/keyan.md` / `richang.md` 带 YAML frontmatter `description`（在 `/` 菜单中显示，带 `【模式开关】` 前缀便于识别），正文第一行是机器可读标记 `[ECP_MODE_SWITCH:RESEARCH|DAILY]`，末尾 `$ARGUMENTS` 接收随命令附带的任务内容。命令名选 `keyan` / `richang`（ASCII 拼音），原因：

- 宿主对 Mod 命令名有 `^[A-Za-z0-9_:-]+$` 限制（虽然经典 Markdown 命令没有该限制，但为将来兼容 Mod 保持 ASCII）；
- 避免与用户机器上已有的 `/research`、`/daily` 等 Skill/命令冲突；
- 同时提供 `/ecp-research`、`/daily`、`/ecp-daily` 备用别名。

## 3. 安装器（scripts/install.py）

- **纯标准库**，Python 3.9+。路径全部由 `--workbuddy-home` / `WORKBUDDY_CONFIG_DIR` / `~/.workbuddy` 推导，无硬编码盘符。
- **钩子命令生成**：`"<python>" -X utf8 -B "<hook path>"`，路径统一正斜杠（Windows Git Bash / `bash -c` 可直接执行）；`--python` 先规范化为绝对路径（相对路径按当前目录、`~/` 展开、PATH 裸名解析），探针、钩子命令、自检、`install-manifest.json` 与 dry-run 提示共用同一路径。条目注册为 `{"type": "command", "command": ..., "timeout": 10}`，单位是秒（实测 5.13.2 把配置值 ×1000 转成毫秒，官方默认 60 秒），按毫秒的直觉填大数会让超时形同虚设。
- **settings 合并**：只处理 `hooks.UserPromptSubmit` 中命令字符串包含 `ecp_mode_hook.py` 的条目（视为「自己的旧条目」移除后追加一条）；其他 hook 组原样保留（包括带 matcher 的组）。`PreCompact` 等事件当前不注册也不清理。空数组/空键清理仅在卸载时进行。
- **备份**：覆盖前一律先备份到 `<config>/ecp-mode/backups/`，分 `settings/`、`commands/`、`managed/`（升级覆盖旧版 hook/core/tools 前）三类，文件名带毫秒时间戳避免冲突；`--dry-run` 不备份，失败回滚也不删已产生的备份。
- **原子写**：`settings.json` 先在内存完成全部修改，再写同目录临时文件 + `os.replace`；缩进自动探测（默认 2 空格）。
- **自检与回滚**：5 个托管文件复制完、`settings.json` 尚未写入时，在 `tempfile.TemporaryDirectory` 中用 `ECP_MODE_STATE_DIR` 指向临时目录，真实启动安装版钩子验证四条路径（`/keyan` 切换、后续继承、`/richang` 重置、日常普通消息零注入），不污染真实会话状态。自检失败、复制中途 `OSError`、或最后写 `settings.json` / `install-manifest.json` 失败时统一回滚：把这 5 个文件恢复为安装前快照（新建的删除、被覆盖的写回原字节），写盘失败时恢复 `settings.json` 原字节（或删掉新建的）并清理遗留临时文件，返回 1 且不吐 traceback。快照阶段若目标路径存在却读不出，直接报错零写入；自检失败时 `settings.json` 与 `install-manifest.json` 本就未写入。
- **卸载**：只删 ECP 托管条目；托管命令仅当内容仍含 `[ECP_MODE_SWITCH:` 标记时删除，否则保留并警告；安装目录整体改名归档（不递归删除）。

## 4. 实验性 Host Mod 适配器（plugins/ecp-mode）

- 结构：`.codebuddy-plugin/plugin.json` + `hooks/hooks.json`（`{"modules":["./index.js"]}`）+ `hooks/index.js`（`export function register(on)`）。
- 命令注册：`session.start` 中逐个 `try/catch` 注册 `keyan` / `richang` / `mode-status` / `daily` / `ecp-research` / `ecp-daily`；`command.run` 仅返回 `{ text }`（不带自建 `context` 数组，避免触发宿主 `commandRunContextProblem` 校验异常）。
- **不注册 `prompt.submit`**：从结构上杜绝任何拦截普通消息的可能（历史事故：桌面 ACP 桥要求 `prompt.submit` 必须 `return next(e)`，直接返回对象会被判为「Prompt was not submitted by the hook」而丢弃所有消息）。
- 模式状态：官方 `$.store` 按 `mode:<session_id>` 持久化；切换后调用 `$.ui.invalidate('prompt.section')`（参数是字符串事件名）清缓存。
- 提示注入：`prompt.section` 在科研模式下把 `ECP_CORE` 追加到用户记忆段（仅当其尚未包含 `<ecp_research_mode>`）；日常模式原样返回。
- 静态门禁兼容：不使用 `$` 解构、不取别名、事件名全部为字符串字面量、不对 `$` 使用可选链；`scripts/sync_core.py` 内置静态检查 + `node --input-type=module --check` 语法检查。
- 已知限制：WorkBuddy 5.13.2 桌面 Library Runtime 不把 Mod 命令接入聊天斜杠菜单（详见 COMPATIBILITY.md），因此该通道不默认安装。

## 5. 核心提示词与 Mod 适配器的单一事实来源

`core/ecp-research-core.md` 是唯一需要人工维护的科研准则源文件：

- 经典钩子在每次切换/每 12 轮时**直接读取**该文件；
- Mod 适配器通过 `scripts/sync_core.py` 把该文件内容写成 `index.js` 中的 `const ECP_CORE = "<JSON 字符串>";` 常量，并同步 `ECP_CORE_VERSION`（来自 `VERSION`）；
- 测试 `tests/test_repo_consistency.py` 中的 `sync_core.py --check` 保证两者不漂移。

## 6. 版本与发布工程化

- `python scripts/bump_version.py X.Y.Z` 一次更新 `VERSION`、`.codebuddy-plugin/marketplace.json`（`metadata.version` + 插件条目版本）、`plugins/ecp-mode/.codebuddy-plugin/plugin.json`、`docs/COMPATIBILITY.md` 的版本标记，并调用 `scripts/sync_core.py` 写入 `ECP_CORE_VERSION`。
- `python scripts/bump_version.py --check` 校验所有记录位置彼此一致；unittest 与 CI 都会运行。
- `CHANGELOG.md` 仍由人工按 Keep a Changelog 风格撰写，脚本不自动生成发布说明。
- 安装器 `status` 会解析钩子命令中的解释器路径并校验其存在性、打印每条 ECP 钩子的 timeout 解析值（如 `10s (host applies x1000 -> 10000ms)`；遇到旧版 5000 这类毫秒直觉值会提示重新 install；缺省则标注宿主默认 60 秒），同时提示「已安装版本 ≠ 当前仓库版本」的可更新状态。

## 7. 关键设计决策记录

| 决策 | 原因 |
|---|---|
| 不把 ECP 做成 Skill 让模型按需加载 | 模型没想起来调用时用户永远不会用；钩子注入是确定性的模式级行为 |
| 不把 ECP 全文塞进 `MEMORY.md` / 长期记忆 | `MEMORY.md` 每轮全量注入，会让日常模式也背着科研框架；且修改用户记忆文件风险高 |
| 不重写 `MEMORY.md` 文本 | 通用插件不能假设用户记忆里有特定章节结构；改为在注入的准则里声明「本准则替代流程仪式条款，但安全红线保留」 |
| 不改 `SOUL.md` / 认知矩阵 / `app.asar` | 避免全局身份污染与自动更新覆盖；用户配置目录的公开接口足够 |
| 不依赖 Mod 的 `command.run` | 在桌面 Library Runtime 上不生效（实测 `/keyan` 落入普通文本） |
| 钩子不注册 `prompt.submit` 拦截 | 一旦拦截逻辑与宿主协议不一致就会阻塞全部聊天；模式提示用 `additionalContext` 更安全 |
| 错误时 fail-open（按日常处理 / 空注入） | 可用性优先：插件故障最多是「科研模式暂时没生效」，绝不能让用户发不出消息 |
| 纯标准库、零依赖 | 降低安装门槛与供应链风险；单文件易审计 |

## 8. 与前沿实践的对照（2026-12）

把 ECP 的几个关键取舍放回 2026 年底的公开实践里对照：每条先写外部做法与来源，再写我们据此做了什么、放弃了什么。外部资料只用来校准设计判断，不构成兼容性承诺。

### 8.1 提示缓存：状态切换走消息，不动系统提示与工具集

Anthropic 工程博客《Lessons from building Claude Code: prompt caching is everything》讲得很直白：提示缓存按请求前缀逐字节匹配，系统提示词、工具定义、模型任何一处在中途变动，从变动处往后的缓存全部失效。所以 Claude Code 进入 Plan Mode 时不换工具集，而是让模型收到一条说明当前状态的系统消息；中途才确定的信息（如日期）放进下一条用户消息或工具结果里的 `<system-reminder>`，而不是回头改系统提示。

ECP 对照：经典钩子从不改写系统提示词与工具集，模式切换和每轮锚点都只走 `UserPromptSubmit` 的 `additionalContext`，以消息级系统提醒贴在用户消息之后，对缓存前缀零改动。实验性 Mod 适配器靠 `prompt.section` 把准则追加进记忆段，这段文本落在请求前缀里，模式切换时 `$.ui.invalidate('prompt.section')` 让注入段出现或消失，前缀随之改写、缓存重新预热；叠加桌面 Library Runtime 不把 Mod 命令接入聊天斜杠命令表这一实测限制（§4、[COMPATIBILITY.md](COMPATIBILITY.md)），官方路径坚持经典双通道又多了一条与模型无关的理由。

来源：<https://claude.com/blog/lessons-from-building-claude-code-prompt-caching-is-everything>

### 8.2 压缩之后：不押注一次性的回注时机

Claude Code 的 hooks 在压缩前后都留了口子：`PreCompact` 在压缩前触发，退出码 0 时纯文本 stdout 成为压缩摘要的指令；`SessionStart` 的 matcher 支持 `startup`/`resume`/`clear`/`compact`/`fork`，其 stdout 或 `additionalContext` 会成为新上下文的开头；压缩完成后还有 `PostCompact`。

WorkBuddy 5.13.2 介于两者之间，要分清「官方文档承认的」与「安装包里有的」。官方 Hook 文档列出 7 个事件，含 `PreCompact`（matcher 匹配 `trigger`：`manual`/`auto`，exit 0 时 stdout 作为压缩指导），`SessionStart` 的 `source` 则写着「目前仅支持 `startup`」，也没有 `PostCompact`。只读核查 5.13.2 安装包与宿主日志可见：`PreCompact` 的原始 stdout 除进入压缩指令外，还会存入 `hookContexts.preCompactInstructions`（社区 runtime-facts 记录了该字段）——“下一条用户消息尾部再注入”这一行为由 5.13.2 bundle 核实；`SessionStart` 实际会 emit `source=compact` 并执行钩子；`PostCompact` 的输出被丢弃。但这些都是未文档化的实现细节——宿主取的是原始 stdout 字符串，照官方示例输出 JSON 会让整段 JSON 进压缩器——再注入效果也未经真机验证，跨版本没有保证。

ECP 的取舍：不押注未文档化、未验证的压缩回注时机。科研模式每轮都注入约 420 字的精简锚点（含 `core/ecp-research-core.md` 路径，摘要挤掉全文也能 `Read` 回来），每 12 轮重注入完整准则（§2.5），所以「压缩后有没有钩子来救」不影响模式保持。`PreCompact` 列为 P2 可选增强，尚未实现、当前版本不注册；将来若做，约定为默认关闭的 opt-in 开关、只读取 research 状态、输出纯文本指引（保留当前模式、核心文件路径、未决决策与待办）。在此之前钩子只接管 `UserPromptSubmit` 一个事件，保持最小侵入面。

来源：<https://code.claude.com/docs/zh-CN/hooks>、<https://www.workbuddy.ai/docs/zh/ide/Features/Hooks>、<https://github.com/renky1025/agent-skills/blob/main/workbuddy-context-handoff/references/runtime-facts.md>

### 8.3 注入节奏：周期重注入是经验值，不是定律

长会话里早期指令的遵从率会随轮数衰减，这是做 agent 的人的共同体感：把关键提醒放到靠近生成位置的消息尾部、按周期重新 grounding，比只在开场写一次更稳。社区常见做法是每 5–10 轮重注入一次关键上下文，同时控制注入文本别把窗口吃满。我们没找到公开的对照实验，所以把这些数字当经验而非定律。

ECP 取 `REINJECT_EVERY = 12`：比常见的 5–10 轮更稀疏，因为科研模式每轮已有锚点兜底，完整准则只在锚点不够用时补强；锚点本身贴在消息尾部，紧邻生成位置。它写成 `hooks/ecp_mode_hook.py` 的模块常量而非环境变量，是为了不让配置面继续膨胀（现有 `ECP_MODE_*` 只覆盖调试、状态目录与 TTL）。这个值应按实际模型与题型做 A/B，我们不自称最优。

### 8.4 Skills 与命令模板：模式切换要确定性

Claude Code 插件文档写明 Commands 是较旧的格式、新工作建议写成 Skill：Skill 是 `SKILL.md` 加可选的 `references/`、`scripts/`，由模型按 description 自主触发，用户也能按名调用。方向没错，但模式切换是确定性状态，不能交给"模型想起来调一下"——漏一次，整场科研对话就在日常模式里跑完。

所以 ECP 保留 `commands/keyan.md`、`commands/richang.md` 作为 `/keyan`、`/richang` 的菜单入口与状态标记（正文首行 `ECP_MODE_SWITCH`），由钩子对标记和命令名双重识别，不依赖模板是否展开（§2.2）。`prompts/` 下的长文维持独立文件，将来若包成 Skill 的参考文档可以直接搬，但不承载切换逻辑。

来源：<https://code.claude.com/docs/zh-CN/plugins/components>

### 8.5 钩子的信任面：把需要信任的东西缩到最小

钩子是宿主以当前用户身份直接拉起的外部进程，不走模型工具调用那层确认与沙箱——装一个钩子，实质是让一段代码在这台机器上随每次提问长期执行。Claude Code 把这类命令交给用户自行审查；Codex 更进一步，非托管钩子须先审查再信任，信任按当前内容哈希记录，钩子有增改就回到待审查。

ECP 的回应是把需要信任的东西缩到最小：钩子与安装器都是纯标准库单文件，装前可整份读完；安装器只写 `<config>/ecp-mode/**`、`commands/{keyan,richang}.md` 与 `settings.json` 里 `hooks.UserPromptSubmit` 的一条，不碰 `MEMORY.md` 与程序目录；默认拒绝覆盖不含 `ECP_MODE_SWITCH` 标记的同名命令（确需覆盖得显式 `--force`，先备份再写）；`--dry-run` 只列计划不落盘；先探测 `--python` 可运行再动手；自检在写 `settings.json` 之前用临时状态目录跑完，失败则回滚已复制的 5 个文件、`settings.json` 保持原样；钩子运行期任何异常都 fail-open 为日常模式，故障上限是"科研模式暂时没生效"。

来源：<https://code.claude.com/docs/zh-CN/hooks>、<https://developers.openai.com/codex/hooks>

### 8.5 命令解析与模板展开的一致性边界（v1.2.0 源码核实）

针对真实会话事故“输入 `/keyan联网…` 后模式未切换、模型拿命令名去搜索”，对照 WorkBuddy 5.13.2 CLI 引擎源码核实了两个底层事实：

1. **宿主自定义命令展开 `isCommand` 只认精确名或紧跟半角空格**：
   - 源码逻辑为 `n === i.name || n.startsWith(i.name + " ")`。因此 `/keyan` 或 `/keyan 建模` 会展开 `commands/keyan.md`；而 `/keyan联网…`、`/keyan，帮我建模`、全角空格 `/keyan　建模` **不会展开模板**，原始文本直接进模型上下文。
   - 这解释了为何只改钩子或只改模板都会“两张皮”：只改模板，连写输入根本不走模板；只让钩子切模式但不在注入里带上参数，模型看到的仍是带斜杠命令前缀的原始输入。
2. **宿主参数替换 `replaceParameters` 在空参数时原样返回模板**：
   - 当参数列表为空时函数提前返回，模板中的 `$ARGUMENTS` 不被替换，模型会在展开消息末尾看到字面量 `$ARGUMENTS`（已在真实会话落盘 JSONL 中证实）。

**v1.2.0 双通道一致设计**：

- **钩子侧（自足权威）**：`parse_switch_command` 识别精确、分隔符、单字母容错及紧贴非 ASCII 参数四种形式，返回 `(命令名, 参数)`；`extract_command_args` 只从 `<command-name>` 后紧邻的首行 `<command-args>`（而非正文里的示例字符串）或原始斜杠前缀提取真实任务，忽略 `$ARGUMENTS` 字面量。只要钩子判定切换，注入的 `<current_mode>` 就包含完整准则（或日常重置声明）与 `<task_from_command>`（若有参数），明确指示模型忽略残留的 `/keyan…` 前缀直接处理任务——因此**无论宿主是否展开模板，最终状态与任务都一致**。
- **模板侧（条件式诚实兜底）**：`commands/keyan.md` / `commands/richang.md` 改为两分支：有钩子 `<current_mode>` 注入则听钩子；无钩子注入则不谎称“钩子已注入准则”，`/keyan` 模板指示先 Read `~/.workbuddy/ecp-mode/core/ecp-research-core.md` 恢复全文，`/richang` 模板明确从本轮起停止 ECP 准则并如实告知未收到钩子确认。
