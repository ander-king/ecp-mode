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

钩子运行在模板展开**之前**，且不同模型/输入形态下拿到的 `prompt` 可能是裸文本、`<user_query>…</user_query>` 包装、带 `<system-reminder>` 的前后缀，或展开后的 `<command-name>` / marker 文本。因此 `extract_user_text()` 按以下优先级提取：

1. 文本中出现 `ECP_MODE_SWITCH:RESEARCH` / `ECP_MODE_SWITCH:DAILY` 标记 → 直接采用标记；
2. 存在 `<command-name>/xxx</command-name>` → 还原为 `/xxx` + `<command-args>`；
3. 取最后一个 `<user_query>…</user_query>` 块；
4. 去掉 `<system-reminder …>…</system-reminder>` 块后的剩余文本。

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
- 状态生命周期：写入附带 `v`（结构版本号，当前 2）与 `updated_at`（Unix 秒）；读取只依赖 `mode`/`turns`，旧版无新字段的文件保持兼容。每次模式切换时顺手清理：mtime 超过 TTL（默认 30 天，可用 `ECP_MODE_STATE_TTL_DAYS` 调整）的其他会话状态文件，以及超过 1 小时的遗留 `.tmp-*.json`；`hook_debug.log` 不受影响，继续按体积滚动。

### 2.4 钩子安全契约

| 契约 | 实现 |
|---|---|
| 永不拦截用户消息 | `main()` 外层 `try/except` + `finally: sys.exit(0)`；所有内部异常被捕获并输出空 payload |
| 永不污染 stderr | 全文件不向 stderr 写任何内容；仅用 stdout 输出一行 JSON |
| 编码无关 | 读取用 `sys.stdin.buffer.read().decode("utf-8", errors="replace")`；输出 `json.dumps(..., ensure_ascii=True)` 纯 ASCII，中文以 `\uXXXX` 转义 |
| 空/无内容响应 | 输出 `{"hookSpecificOutput": {}, "suppressOutput": true}`（不输出 `{}`，避免被宿主当普通 stdout 文本注入） |
| 零接管日常 | 日常模式普通消息不写状态、不注入任何上下文 |
| 快速启动 | 仅导入 `json/os/re/sys/time/pathlib`，实测单次执行约几十毫秒，远小于 5000ms 超时 |
| 隐私 | 调试日志默认只记 `ts/sid前16位/raw_len/cmd首词/decision`；不记正文；`ECP_MODE_DEBUG=off` 可关闭；`ECP_MODE_DEBUG=full` 才记前 80 字 |
| 文件体积 | `hook_debug.log` 超过约 120 KB 时保留最后 60 KB 滚动截断 |

### 2.5 注入文本设计

- **切换科研**：`build_research_switch_context()` = 切换确认 + 禁止搜索命令的强指令 + `core/ecp-research-core.md` 全文 + `</current_mode>` 包裹。
- **科研后续轮**：`build_compact_anchor()` 约 300 字精简锚点，覆盖核心行为（自动理解去偏、反套模板、实算/反幻觉、跨域触发与止损、脚本化执行、成图与亲眼看图、轻任务降级、4 类人工边界），并给出核心文件路径以便上下文压缩后 `Read` 恢复全文。
- **周期重注入**：`turns % 12 == 0` 时重注入完整准则，对抗长对话上下文压缩导致的模式遗忘。
- **切换日常**：`DAILY_SWITCH_CONTEXT` 明确重置状态、宣告历史 ECP 规则失效、禁止搜索命令。

### 2.6 命令模板

`commands/keyan.md` / `richang.md` 带 YAML frontmatter `description`（在 `/` 菜单中显示，带 `【模式开关】` 前缀便于识别），正文第一行是机器可读标记 `[ECP_MODE_SWITCH:RESEARCH|DAILY]`，末尾 `$ARGUMENTS` 接收随命令附带的任务内容。命令名选 `keyan` / `richang`（ASCII 拼音），原因：

- 宿主对 Mod 命令名有 `^[A-Za-z0-9_:-]+$` 限制（虽然经典 Markdown 命令没有该限制，但为将来兼容 Mod 保持 ASCII）；
- 避免与用户机器上已有的 `/research`、`/daily` 等 Skill/命令冲突；
- 同时提供 `/ecp-research`、`/daily`、`/ecp-daily` 备用别名。

## 3. 安装器（scripts/install.py）

- **纯标准库**，Python 3.9+。路径全部由 `--workbuddy-home` / `WORKBUDDY_CONFIG_DIR` / `~/.workbuddy` 推导，无硬编码盘符。
- **钩子命令生成**：`"<python>" -X utf8 -B "<hook path>"`，路径统一正斜杠（Windows Git Bash / `bash -c` 可直接执行）。
- **settings 合并**：只识别命令字符串包含 `ecp_mode_hook.py` 的条目为「自己的旧条目」并移除；其他 hook 组原样保留（包括带 matcher 的组）。空数组/空键清理仅在卸载时进行。
- **备份**：覆盖 `settings.json` 与同名命令文件前均备份到 `<config>/ecp-mode/backups/`，带毫秒时间戳避免冲突。
- **原子写**：`settings.json` 先在内存完成全部修改，再写同目录临时文件 + `os.replace`；缩进自动探测（默认 2 空格）。
- **自检**：安装完成后在 `tempfile.TemporaryDirectory` 中用 `ECP_MODE_STATE_DIR` 指向临时目录，真实启动安装版钩子验证四条路径（`/keyan` 切换、后续继承、`/richang` 重置、日常普通消息零注入），不污染真实会话状态。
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
- 安装器 `status` 会解析钩子命令中的解释器路径并校验其存在性，同时提示「已安装版本 ≠ 当前仓库版本」的可更新状态。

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
