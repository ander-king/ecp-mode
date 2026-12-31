# 排障手册

先跑一次状态检查：

```bash
python -X utf8 -B scripts/install.py status
```

它会逐项输出配置目录、安装版本与安装时间、钩子命令、安装文件与命令文件是否存在、状态文件数量以及总体状态（`INSTALLED` / `NOT READY`，后者返回码为 1）。其中两项容易看漏，具体含义与处置如下：

- `  interpreter        : <解释器路径> (OK|MISSING)`：紧跟在钩子 `command` 行下方，取自该命令的第一个词——带路径分隔符时检查文件是否存在，裸命令名（如 `python`）检查能否在 `PATH` 上找到。`MISSING` 表示 `command` 里写的解释器已经不存在（换机、卸载/升级 Python、改过路径），钩子无法执行，`Overall` 必然是 `NOT READY`。处置：`python -X utf8 -B scripts/install.py install --python "<实际存在的解释器路径>"` 重跑安装，再 `status` 复核。`install` 会在写入任何文件前校验 `--python`，填错只会报错退出（返回码 1、零写入），不会破坏现有安装。没有注册钩子时（`Hook registered` 为 `NO`）这一行不会出现。
- `Update available     : installed vX, repository is vY (re-run install to refresh)`：紧随 `Install dir` 行，表示 `ecp-mode/install-manifest.json` 里记录的已安装版本与当前仓库 `VERSION` 不一致，常见于 `git pull` 之后还没重装。这只是提醒，不影响 `Overall`（仍可能是 `INSTALLED`、返回码 0）；重跑 `install` 即刷新安装文件与版本号。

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
- 看 `hook_debug.log`：切换轮应为 `switch_research`，后续轮应为 `research_turn_N`。若后续轮变成 `daily_passthrough`，说明 `session_id` 变了或状态文件丢了（每次安装到新配置目录、或重启时 `WORKBUDDY_CONFIG_DIR` 不同都会造成；另外空闲超过 TTL 的旧会话状态会被其他会话的模式切换自动清理，见第 10 节）。
- 若状态正常但模型仍偶发遗忘：发送一句普通消息触发下一轮锚点注入；或再发一次 `/keyan`（会重新注入完整准则）。长对话每 12 轮会自动重注入一次完整准则。

## 5. `/richang` 之后模型仍沿用科研模式语气

- 切换当轮钩子会注入“历史 ECP 规则即刻失效，恢复原有全局规则”的上下文；但历史消息中的 ECP 长文仍在上下文里，个别模型可能残留一两轮。
- 发送任意一句日常消息即可（日常模式不再注入任何 ECP 内容）；若仍明显残留，开新会话即可彻底干净。

## 6. 安装时提示 `settings.json is not valid JSON ... aborting without changes`

安装器拒绝修改损坏的配置文件。请先修复 `<config>/settings.json`（例如用 JSON 校验工具检查多余逗号/注释），再重新 `install`。安装器不会在失败时写入任何文件。

## 7. 安装后 `status` 显示 `NOT READY`

按输出逐项检查：`Install dir` 是否为 `not installed`（重新运行 `install`）；`MISSING` 的文件是否被杀毒软件隔离；`Hook registered` 是否为 `NO`（查看是否被其他工具改写 `settings.json`）或条目数不是 `1 entry`（重复注册，重跑 `install` 会先清掉自己的旧条目）；`interpreter` 是否为 `MISSING`（按开头说明重跑 `install` 并指定存在的 `--python`）。

## 8. 想查看钩子真实收到了什么

- 默认调试日志（`ecp-mode/state/hook_debug.log`）只记录元数据：时间、会话 ID 前 16 位、原始长度、`decision`、斜杠命令首词（若有）。
- 需要看正文前 80 字时，临时设置环境变量 `ECP_MODE_DEBUG=full` 后重启 WorkBuddy 复现，排障完成后改回 `1` 或 `0`。
- 不想写调试日志：设置 `ECP_MODE_DEBUG=0`。

## 9. 钩子路径包含空格或中文

安装器生成的钩子命令始终给脚本路径加双引号，解释器路径仅在包含空格时加引号，并统一使用正斜杠，通常无需处理。若你手动改过 `settings.json`，请保持：

```json
"command": "\"<PYTHON_PATH>\" -X utf8 -B \"<CONFIG_DIR>/ecp-mode/hooks/ecp_mode_hook.py\""
```

并确认 `timeout` 使用**秒**为单位（推荐 `10`，即 10 秒；官方默认 60 秒。旧版安装器写的 `5000` 实际是 5000 秒、形同无超时保护，重跑 `install` 会自动改为 `10`）。

## 10. 想快速重置某个会话的模式 / 手动清理状态文件

每个会话的状态文件是 `<config>/ecp-mode/state/<session_id>.json`（`session_id` 会清洗掉 `[A-Za-z0-9_-]` 以外的字符，一般就是原值），内容形如：

```json
{"mode": "research", "turns": 3, "v": 2, "updated_at": 1798690891}
```

- `v` 是状态结构版本（当前为 `2`），`updated_at` 是最后一次写入的 Unix 秒。钩子读取只依赖 `mode` 与 `turns`，旧版本留下的、没有这两个字段的文件照样能读，下次切换模式或写入时自动补上。
- **自动清理**（无需定期手动维护）：每次模式切换（`/keyan`、`/richang` 及其别名与中文切换短语）以及科研模式第 12 轮周期重注入时，钩子会顺手清理 state 目录（按文件 mtime 判断，不读 `updated_at`）：
  - 其他会话的 `*.json`：mtime 距今超过 TTL 的删除。TTL 默认 30 天，可用环境变量 `ECP_MODE_STATE_TTL_DAYS` 调整，单位为天、可取小数（`0.5` 即 12 小时，`0` 表示每次切换都清掉其他会话）；非数字、负数或大于等于 36500 时回退为默认 30 天。与其他 `ECP_MODE_*` 变量一样，要设在启动 WorkBuddy 的环境里，改后重启 WorkBuddy 生效。
  - 遗留的 `.tmp-*.json`（原子写入被打断留下的临时文件）：mtime 超过 1 小时的删除。
  - 当前会话自己的状态文件不受影响；`hook_debug.log` 不参与这项清理，仍按体积滚动（超过约 120 KB 时截断、保留末尾 60 KB）。清理失败会被静默忽略，不影响模式切换。
- **手动重置**：停止 WorkBuddy 后删除 `<config>/ecp-mode/state/<session_id>.json` 即可（下次打开该会话按日常模式处理）；想立刻回收空间，可一并删掉 `state/` 下其他久不使用的 `*.json`，不必等自动清理。不要在 WorkBuddy 运行时删除正在使用的状态文件。

## 11. `install` 拒绝覆盖同名命令 / 报解释器不可用 / 自检失败

- **`refusing to overwrite non-ECP command file(s) ...`**：`commands/keyan.md` 或 `commands/richang.md` 已存在，且不含 `[ECP_MODE_SWITCH:` 托管标记、内容也不同于仓库模板，被判定为你自有的命令。此时安装器不写任何文件（返回码 1；`--dry-run` 同样拒绝）。确需用 ECP 版本替换，请先自行备份，再重跑 `install --force`（会先备份到 `ecp-mode/backups/commands/` 再覆盖）。
- **`is not a usable Python 3.9+ interpreter` / `Python interpreter not found`**：`--python` 指向的文件不存在，或不是能运行的 Python 3.9+（探针 `-c` 执行失败、超时或版本过低）。用 `install --workbuddy-home <目录> --python "<完整解释器路径>"` 重装；相对路径与 `~` 会先被规范化为绝对路径，再写入钩子命令与安装清单。
- **`installed hook failed self-check ... rolled back` / `failed while writing settings.json/install-manifest.json ... rolled back`**：安装器已把本次复制的 5 个文件恢复为安装前内容、把 `settings.json` 恢复原状，没有注册坏钩子，也不会留下 `.ecp-tmp-*` 临时文件；按报错修好原因（例如解释器不可执行、`install-manifest.json` 位置被同名目录占用）后重试即可。`ecp-mode/backups/` 下已生成的备份会保留。

## 12. `/keyan联网…` 连写参数、模式未切或残留 `$ARGUMENTS`（v1.2.0 起）

- **现象 A**：输入 `/keyan联网找一道题`（命令与中文任务之间无空格），发现回复没有按科研模式走，或模型去搜索“keyan联网”。
  - **原因**：WorkBuddy 模板展开只认 `/keyan` 或 `/keyan `（半角空格）。v1.1.x 的钩子用分隔符切首词，把 `/keyan联网…` 整串当成未知命令漏切，于是模板没展开、钩子也没注入。
  - **v1.2.0 行为**：钩子直接识别紧贴中文参数，写入 `research` 状态并注入完整准则 + `<task_from_command>` 参数块，模型直接处理“联网找一道题”部分。**升级方式**：在仓库目录重跑 `python -X utf8 -B scripts/install.py install` 即可替换钩子与两个命令模板（无需改 `settings.json` 结构，但需新开会话确保旧上下文不再残留矛盾指令）。
- **现象 B**：单独输入 `/keyan`，模型提到正文末尾有 `$ARGUMENTS`。
  - **原因**：宿主空参数时不替换模板中的 `$ARGUMENTS` 占位符。v1.2.0 模板已注明该字面量一律忽略，钩子也不会把它当成附带任务。
- **如何快速自检当前生效的是新版钩子**：
  - 在隔离临时状态目录运行（避免污染真实会话状态）：设置环境变量 `ECP_MODE_STATE_DIR=<临时目录>` 后向 `hooks/ecp_mode_hook.py` 传入 JSON `{"session_id":"test","prompt":"<user_query>/keyan联网测试</user_query>"}`，stdout 的 `additionalContext` 应包含 `<task_from_command>` 与“联网测试”。
