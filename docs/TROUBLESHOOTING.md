# 排障手册

先跑一次状态检查：

```bash
python -X utf8 -B scripts/install.py status
```

它会输出配置目录、安装版本、钩子命令、命令文件是否存在以及总体状态（`INSTALLED` / `NOT READY`）。

---

## 1. `/` 菜单里看不到 `keyan` / `richang`

可能原因与处理：

1. **命令文件不在配置目录**：确认 `<config>/commands/keyan.md` 与 `richang.md` 存在（`status` 会显示 `MISSING`）。若你设置了 `WORKBUDDY_CONFIG_DIR`，安装器与宿主必须指向同一目录。
2. **WorkBuddy 在安装前已启动并缓存了命令列表**：**完全退出并重新打开 WorkBuddy**，再开新会话。
3. **同名冲突**：如果 `/` 菜单里有同名项但描述不是以 `【模式开关】` 开头，说明被其他命令/Skill 占用。可改敲备用别名 `/ecp-research`、`/daily`，或重命名 `commands/*.md` 并同步修改 `hooks/ecp_mode_hook.py` 的命令元组。

## 2. 输入 `/keyan` 后模型开始全盘搜索文件 / 回答得像没切模式

这说明 `/keyan` 没有被命令模板展开，而是作为普通文本发给了模型，同时钩子也没有识别到切换。

排查顺序：

1. 检查钩子是否注册：`python scripts/install.py status` 应显示 `Hook registered: YES (1 entry)` 且命令指向存在的 `ecp_mode_hook.py`。
2. 检查 `<config>/ecp-mode/state/hook_debug.log` 最近一行：
   - 若 `decision` 是 `research_turn_*` 或 `switch_research` → 钩子生效，问题在命令模板或模型表现，重开新会话再试；
   - 若 `decision` 是 `daily_passthrough` 且 `cmd` 是 `/keyan` → 会话状态被其他因素重置或 `session_id` 变化，重新发送一次 `/keyan`；
   - 若日志没有新行 → 钩子没有被宿主执行，检查 `settings.json` 的 `hooks` 是否被改写/覆盖，并重启 WorkBuddy。
3. 手工验证钩子本身：

   ```bash
   echo '{"session_id":"debug","prompt":"/keyan"}' | python -X utf8 -B "$HOME/.workbuddy/ecp-mode/hooks/ecp_mode_hook.py"
   ```

   正常应输出一行纯 ASCII JSON，包含 `additionalContext` 且含 `<ecp_research_mode>`。
4. 确认没有同时启用旧的 Mod 插件版本（见下一条）。

## 3. 出现 `UserPromptSubmit operation blocked by hook: Prompt was not submitted by the hook`

这是宿主对 `prompt.submit` 钩子（Mod 通道）的拦截提示，**不是**本项目的经典钩子产生的（经典钩子不注册 `prompt.submit`，且永远 exit 0）。通常是：

- 之前安装过实验性 Mod 插件 `ecp-mode` 且仍处于启用状态；或
- 机器上其他 Mod/插件注册了 `prompt.submit` 并直接 `return {...}` 而没有 `return next(e)`。

处理：

1. 在 WorkBuddy「设置 → 插件」里停用/卸载 `ecp-mode` 这个 Mod 插件；
2. 或检查 `<config>/settings.json` 的 `enabledPlugins` 中把 `ecp-mode@...` 置为 `false`；
3. 完全重开 WorkBuddy。本项目的经典通道不需要也不依赖该 Mod。

## 4. 切到科研模式后模型仍按老规则（要求先复述确认、强制多路径等）

- 确认当前会话状态文件为 `research`（见 README 的查看状态命令）。
- 看 `hook_debug.log`：切换轮应为 `switch_research`，后续轮应为 `research_turn_N`。若后续轮变成 `daily_passthrough`，说明 `session_id` 变了或状态目录被清空（每次安装到新配置目录、或重启时 `WORKBUDDY_CONFIG_DIR` 不同都会造成）。
- 若状态正常但模型仍偶发遗忘：发送一句普通消息触发下一轮锚点注入；或再发一次 `/keyan`（会重新注入完整准则）。长对话每 12 轮会自动重注入一次完整准则。

## 5. `/richang` 之后模型仍沿用科研模式语气

- 切换当轮钩子会注入“历史 ECP 规则即刻失效，恢复原有全局规则”的上下文；但历史消息中的 ECP 长文仍在上下文里，个别模型可能残留一两轮。
- 发送任意一句日常消息即可（日常模式不再注入任何 ECP 内容）；若仍明显残留，开新会话即可彻底干净。

## 6. 安装时提示 `settings.json is not valid JSON ... aborting without changes`

安装器拒绝修改损坏的配置文件。请先修复 `<config>/settings.json`（例如用 JSON 校验工具检查多余逗号/注释），再重新 `install`。安装器不会在失败时写入任何文件。

## 7. 安装后 `status` 显示 `NOT READY`

按输出逐项检查：`Install dir` 是否为 `not installed`（重新运行 `install`）；`MISSING` 的文件是否被杀毒软件隔离；`Hook registered` 是否为 `NO`（查看是否被其他工具改写 `settings.json`）。

## 8. 想查看钩子真实收到了什么

- 默认调试日志（`ecp-mode/state/hook_debug.log`）只记录元数据：时间、会话 ID 前 16 位、原始长度、`decision`、斜杠命令首词（若有）。
- 需要看正文前 80 字时，临时设置环境变量 `ECP_MODE_DEBUG=full` 后重启 WorkBuddy 复现，排障完成后改回 `1` 或 `0`。
- 不想写调试日志：设置 `ECP_MODE_DEBUG=0`。

## 9. 钩子路径包含空格或中文

安装器生成的钩子命令对解释器路径与脚本路径都加了双引号，并统一使用正斜杠，通常无需处理。若你手动改过 `settings.json`，请保持：

```json
"command": "\"<PYTHON_PATH>\" -X utf8 -B \"<CONFIG_DIR>/ecp-mode/hooks/ecp_mode_hook.py\""
```

并确认 `timeout` 是毫秒（推荐 `5000`）。

## 10. 想快速重置某个会话的模式

停止 WorkBuddy 后删除 `<config>/ecp-mode/state/<session_id>.json` 即可（下次打开该会话按日常模式处理）。不要在 WorkBuddy 运行时删除正在使用的状态文件。
