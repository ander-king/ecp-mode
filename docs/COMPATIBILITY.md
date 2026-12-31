# 兼容性与实测边界

## 1. 实测基线环境

| 项目 | 值 |
|---|---|
| 宿主 | WorkBuddy 桌面版 **5.13.2**（Windows，Electron；核心 CLI 位于 `resources/app.asar.unpacked/cli/`） |
| 会话运行时 | **Library Runtime**（桌面主聊天进程日志：`[LibraryRuntime] library bootstrap … dispatch skipped`） |
| 插件版本 | ECP Mode v1.2.0（经典双通道） |
| Python | 3.14（安装器与钩子仅依赖标准库，CI 覆盖 3.9 / 3.13 / 3.14） |
| 验证日期 | 2026-12-31 |

> 兼容性结论来自对该版本引擎源码的只读核查与真机验证；WorkBuddy 更新后内部实现可能变化，请以 `python scripts/install.py status` 与 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) 的自检步骤复核。

---

## 2. 各接入通道的实测结论

### 2.1 经典 Markdown 自定义斜杠命令 ✅

- 引擎的 `loadCustomCommands` 明确扫描 `<config>/commands/*.md`（含 Library Runtime 分支）。
- 命令文件支持 YAML frontmatter 的 `description` 与正文中的 `$ARGUMENTS` 占位符。
- 用户输入精确命令名（如 `/keyan`）时，模板正文会被展开为一条用户消息；`/` 菜单会列出并带说明。
- **命名冲突**：若本机已有其他 Skill/命令占用了相同名字（例如 `~/.claude/skills/research/SKILL.md` 会注册 `/research`），输入该名字会命中已有项，不会命中本插件。本项目使用 `/keyan`、`/richang` 拼音名并保留备用别名，避免与常见的 `/research`、`/daily` 冲突。
- **拼写错误**：命令名不精确命中时模板不会展开，原文直接进入模型。钩子为此做了单字母容错（`/keyang`、`/richan` 等）并在注入上下文里强制写明「不要去搜索这个斜杠命令」。

### 2.2 经典 `UserPromptSubmit` 命令钩子 ✅

- 引擎的 `HookManager` 通过 `settings.json` 的 `hooks` 键读取用户级钩子；文件变更会使缓存代数失效。
- `UserPromptSubmit` 在 `SessionManager.addHistory` 阶段执行，**早于** `handleCommands` 命令模板展开。
- 钩子返回的 `hookSpecificOutput.additionalContext` 会被包装成 `<system-reminder data-role="hook">…</system-reminder>` 放在模型输入的**最后一条提醒位**。
- `timeout` 配置项的**单位是秒**（官方 Hooks 文档：默认 60 秒；实测 5.13.2 把 settings 里的值乘以 1000 转为毫秒，`timeout=5000` 对应日志 `timeout=5000000ms`）。本项目安装器写 `"timeout": 10`（10 秒；钩子单次耗时约几十毫秒，异常时宿主可及时终止，且钩子所有分支 fail-open）。旧版安装器写的 `5000` 等于 5000 秒（形同无超时），重新 `install` 即会替换为 `10`。
- 若钩子输出 `{}`，会被当成普通 stdout 字符串 `"{}"` 注入上下文；无注入时必须输出 `{"hookSpecificOutput": {}, "suppressOutput": true}`。
- 钩子异常/非零退出可能导致宿主拦截消息；本项目所有分支均 `exit 0`、stderr 为空，异常时输出空 payload。

### 2.3 Host Mod（`hooks/hooks.json` 的 `modules`）⚠️ 实验性

- 通过桌面 `watchLocalCreatedPlugins` 监听器或插件管理器安装的纯后端 Host Mod（`plugin.json` 不含 `client`）**能够加载**。
- 但实测桌面聊天（Library Runtime）下：
  - Mod 的 `command.register` / `command.run` 未接入聊天斜杠命令表，输入 `/keyan` 会落到模型并触发搜索；
  - `prompt.submit` 在桌面 ACP 桥有特殊放行约定（必须 `return next(e)` 才算提交），处理不当会造成 `UserPromptSubmit operation blocked by hook: Prompt was not submitted by the hook` 拦截所有消息；
  - Mod 的 React 界面槽位（`chat.composer.before` 等）在该版本桌面主窗口不受支持，且 `plugin.json` 写 `client` 字段会连后端 Mod 一起拒载；
  - Mod 源码受静态 AST 门禁扫描（禁止解构 `$`、给 `$` 取别名、对 `$` 用可选链、事件名非字面量）。
- 结论：**桌面版请使用经典双通道**；`plugins/ecp-mode` 作为通用化的实验适配器保留，供支持 Mod 命令的宿主（CLI / ACP / 未来版本）使用。

### 2.4 Agent Plugins 1.0.0（`.workbuddy-plugin` + `skills/`）➖ 不适用

- 官方本地插件规范（`plugin-creator` skill）明确：本地插件暂不支持引用开放平台连接器，且组件模型只有技能、连接器、命令行工具；**hooks / commands / agents 不属于该规范**。
- ECP 需要的是「每轮提示注入 + 模式切换」，技能只能被模型按需加载，无法保证生效，因此不采用该形态（但独立提示词资产 `prompts/` 可直接作为技能内容复制使用）。

---

## 3. 已知边界与限制

| 限制 | 说明 / 规避方式 |
|---|---|
| 顶部原生模式为 Ask / Quick 时无法跑代码 | 这些模式只开放只读工具，模型没有 Bash/Write。科研模式请把顶部切到 **Craft**；钩子注入的准则会提示模型自检工具并给出提醒 |
| 非 Windows 未真机实测 | 安装器与钩子为纯 Python、路径无关；macOS/Linux 理论可用，欢迎提交实测反馈 |
| WorkBuddy 版本差异 | 内部钩子协议/命令扫描目录可能随版本调整；若升级后失效，请对照 [TROUBLESHOOTING.md](TROUBLESHOOTING.md) 检查 `/` 菜单与 `hook_debug.log` |
| 钩子无法强制改模型工具集 | 只能通过注入准则约束行为；无法替换宿主系统提示或工具白名单 |
| 模式状态按 `session_id` 存储 | 若宿主在某场景下不传 `session_id`，会归入 `default` 会话；正常桌面会话均带 session id |
| 每轮注入占少量上下文 | 科研后续轮为约 420 字精简锚点；切换轮与每 12 轮注入完整准则（约 4,100 字符） |
| 中文别名仅精确短语 | 例如整句“进入科研模式”或“切回日常模式：任务…”；正文里提到“科研模式”不会误触 |

---

## 4. 与历史版本/旧安装的兼容

- 安装器会替换任何命令中包含 `ecp_mode_hook.py` 的旧钩子条目（无论旧路径在哪），并把旧 `settings.json` 备份到 `ecp-mode/backups/settings/`。
- 旧版钩子若使用别的状态目录，切换后旧状态不会迁移（新安装默认从 `daily` 开始，需要重新 `/keyan` 一次）。
- 插件版本号遵循语义化版本：`VERSION` 为唯一来源，`.codebuddy-plugin/marketplace.json` 与 `plugins/ecp-mode/.codebuddy-plugin/plugin.json` 的版本由测试校验一致。
