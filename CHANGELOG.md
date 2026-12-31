# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.1.0] - 2026-12-31

状态目录生命周期管理、安装器解释器校验，以及版本发布工具链工程化。

### 新增

- **状态目录生命周期**（`hooks/ecp_mode_hook.py`）：
  - 写入会话状态时附带结构版本 `v`（当前为 `2`）与 `updated_at`（Unix 秒时间戳）。
  - 每次模式切换（`/keyan`、`/richang` 及等价中文说法）时清理其他会话的状态文件：mtime 超过 TTL 的 `*.json` 被删除，当前会话自身状态始终保留。TTL 默认 30 天，可用环境变量 `ECP_MODE_STATE_TTL_DAYS` 调整（非法或越界值回退到默认值）。
  - 同一时机清理遗留超过 1 小时的原子写临时文件 `.tmp-*.json`（`STALE_TMP_SECONDS = 3600`）。
  - 旧版不含 `v`/`updated_at` 的状态文件保持兼容：读取仍只依赖 `mode`/`turns`，下一次写入自动补齐新字段。
  - `hook_debug.log` 不参与清理，继续按体积（超过 120 KB）滚动。
- **版本发布脚本** `scripts/bump_version.py`：
  - `bump_version.py X.Y.Z` 一键同步所有记录版本的位置：`VERSION`、`.codebuddy-plugin/marketplace.json`（`metadata.version` 与 `ecp-mode` 插件条目）、`plugins/ecp-mode/.codebuddy-plugin/plugin.json`、`docs/COMPATIBILITY.md` 的版本标记，并调用 `sync_core.py` 同步 Mod 适配器中的 `ECP_CORE_VERSION`。
  - `bump_version.py --check` 校验全部记录位置与 `VERSION` 一致，不一致时逐项列出并返回 1；unittest 与 CI 均会执行。`CHANGELOG.md` 仍由人工撰写，脚本不生成。
- **CI**：测试矩阵新增 Python 3.14，现为 `ubuntu-24.04` / `windows-latest` × Python 3.9 / 3.13 / 3.14；新增 `concurrency` 组（`ci-${{ github.ref }}`），同一分支的新运行会自动取消尚未完成的旧运行。
- **测试**：unittest 由 38 项增至 47 项（`tests/test_hook.py` +4、`tests/test_installer.py` +4、`tests/test_repo_consistency.py` +1）。新增覆盖：模式切换清理超龄会话状态与遗留临时文件、`ECP_MODE_STATE_TTL_DAYS` 生效、清理不触碰 `hook_debug.log`、无 `v`/`updated_at` 的旧格式状态仍可读取并正常触发第 12 轮重注入；`install` 拒绝不存在的 `--python` 且零写入、安装清单记录用户传入的解释器、`status` 报告 `MISSING` 解释器并返回 1、已安装版本落后时提示 `Update available`；`bump_version.py --check` 一致性。

### 变更

- **钩子内部重构**（`hooks/ecp_mode_hook.py`）：重注入周期常量化 `REINJECT_EVERY = 12`；抽取 `load_core_text()`（核心文件缺失或不可读时返回空串，由调用方降级到精简锚点 `build_compact_anchor()`）、`state_ttl_seconds()`（解析并约束 `ECP_MODE_STATE_TTL_DAYS`）与 `prune_state_dir()`（尽力而为的清理，异常就地吞掉，维持钩子 `exit 0` 且 stderr 为空的契约）。
- **安装器增强**（`scripts/install.py`）：
  - `install` 在写入任何文件之前校验 `--python` 指向的解释器存在（路径形式检查文件是否存在，裸命令名经 `PATH` 查找），缺失时报错并以 1 退出，不做任何写入。
  - `status` 解析钩子命令中的解释器并显示 `interpreter : <路径> (OK|MISSING)`；解释器缺失使状态判为 `NOT READY` 并返回 1。
  - `status` 发现已安装版本与当前仓库 `VERSION` 不同时打印 `Update available` 提示，建议重新运行 `install` 刷新。
- **状态文件格式**：`state/<session>.json` 由 `{"mode", "turns"}` 扩展为同时包含 `"v": 2` 与 `"updated_at"`。
- **文档**：README、CONTRIBUTING、`docs/ARCHITECTURE.md` 补充发版流程、状态生命周期与解释器校验说明；`docs/INSTALL.md` 补充 `--python` 写入前校验、`status` 的 `interpreter` 行与升级后复核步骤；`docs/TROUBLESHOOTING.md` 逐条解释 `status` 新增的 `interpreter : <路径> (OK|MISSING)` 与 `Update available` 两行，并在第 10 节说明状态文件新字段、自动清理规则与 `ECP_MODE_STATE_TTL_DAYS` 的取值与生效方式。

### 修复

- **安装清单记录的 Python 解释器**：`install-manifest.json` 的 `python` 字段此前误记当前运行安装器的 `sys.executable`，现改为记录用户传入的 `--python`，与实际写入 `settings.json` 的钩子命令一致。
- **卸载流程无用代码**：移除 `scripts/install.py` 归档分支中一段永远不会生效的空操作（`if archive.exists() and not (archive / "backups").exists(): pass`）。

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
