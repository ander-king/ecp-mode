# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
