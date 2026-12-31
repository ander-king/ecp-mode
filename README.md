<div align="center">
  <img src="docs/assets/banner.png" alt="ECP Mode — 给 WorkBuddy 装上两种大脑" width="100%" />
</div>

<div align="center">

### 给 WorkBuddy 装上两种大脑

**`/keyan` 进入科研模式，`/richang` 回到日常模式。**

Elastic Cognition Prompt · 确定性钩子注入 · 不改系统提示词 · 纯标准库 · 可一键回滚

[![CI](https://github.com/ander-king/ecp-mode/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ander-king/ecp-mode/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ander-king/ecp-mode?color=6D5CF6&label=release)](https://github.com/ander-king/ecp-mode/releases)
[![License](https://img.shields.io/badge/License-MIT-FBBF24.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.9%20%7C%203.13%20%7C%203.14-3776AB.svg)](docs/COMPATIBILITY.md)
[![WorkBuddy](https://img.shields.io/badge/WorkBuddy-5.13.2%20desktop-2F6FED.svg)](docs/COMPATIBILITY.md)
[![Tests](https://img.shields.io/badge/tests-136%20passing-2ED3C6.svg)](CHANGELOG.md)
[![PRs](https://img.shields.io/badge/PRs-welcome-F472B6.svg)](CONTRIBUTING.md)

<sub>中文为主 · <a href="#english">English summary</a> below</sub>

</div>

> **人只负责选模式和丢想法，其余交给它自动推进。**
> ECP 不是又一个提示词模板库，而是一套可安装的「双模式认知外骨骼」：把经过盲评验证的科研准则，通过宿主原生钩子确定性地注入到 WorkBuddy 会话里。

---

## ✨ 为什么值得一试

| 🧠 两种模式，一个开关 | 🛡️ 硬底线极紧，软支架极松 | ⚙️ 工程级交付，不是提示词合集 |
|---|---|---|
| `/keyan` 注入完整科研准则并逐轮保持；`/richang` 立即恢复日常。**日常模式零注入、零干扰**，不拖慢、不“改造”你的其他对话。 | 五条硬底线永不让步：**反幻觉、来源与置信度解耦、数字可复算、环境与安全、证据缺口诚实**；其余条款都是可质疑的软支架，允许模型用证据推翻。 | 纯 Python 标准库单文件钩子，永不拦截消息、任何异常 fail-open；安装器事务化（先校验 / 可预演 / 失败回滚 / 自动备份）；136 个测试 × 3 个 Python 版本 × 2 个系统。 |

## 🎬 它怎么工作

<div align="center">
  <img src="docs/assets/workflow.png" alt="ECP Mode: 日常模式与科研模式工作流" width="100%" />
</div>

- **不改系统提示词、不换工具集**：模式准则只通过 `UserPromptSubmit` 钩子的 `additionalContext` 以消息级系统提醒注入，对齐「提示缓存优先」的工程实践。
- **不靠模型记性**：科研模式每一轮自动注入约 420 字精简锚点，每 12 轮重注入完整准则，上下文压缩或长对话也不易忘。
- **不依赖模板展开**：直接敲 `/keyan`、紧贴中文参数连写 `/keyan联网…`、展开后的命令模板、中文“进入科研模式”都能识别；正文或代码块里引用的 `[ECP_MODE_SWITCH:*]` 不会误触发。

## 🚀 30 秒安装

```bash
git clone https://github.com/ander-king/ecp-mode.git
cd ecp-mode
python -X utf8 -B scripts/install.py install
```

看到 `Overall : INSTALLED` 即可。**新开一个 WorkBuddy 对话**（顶部模式建议选 **Craft**），输入 `/keyan` 或在 `/` 菜单里选择 `keyan`；若菜单未刷新，完全退出并重启 WorkBuddy 一次。

```bash
python -X utf8 -B scripts/install.py status               # 查看安装状态、解释器与 timeout
python -X utf8 -B scripts/install.py install --dry-run    # 零写入预演全部动作
python -X utf8 -B scripts/install.py uninstall            # 卸载并归档，可回滚
```

> 默认只接管你配置目录里的 `ecp-mode/`、`commands/keyan.md`、`commands/richang.md` 与 `settings.json` 中一条 `UserPromptSubmit` 条目；不碰 `MEMORY.md`、不碰 WorkBuddy 程序目录、不覆盖你自有的同名命令（需 `--force` 才先备份再覆盖）。详见 [安装指南](docs/INSTALL.md)。

## 🧭 日常怎么用

| 你输入 | 发生什么 |
|---|---|
| 普通消息（默认） | 日常模式：钩子原样放行，**不注入、不改写、不写状态** |
| `/keyan` 或 `/keyan 只有 7 组均值数据想预测去除率` | 切入科研模式；带任务时立即按 ECP 准则开始推进 |
| `/keyan联网找一道题`、`/richang收尾`（无空格连写中文参数） | 钩子直接识别紧贴参数、切换模式并把后续内容作为任务立即执行（宿主模板本身只对 `/keyan ` 半角空格展开，钩子会补全这一断层） |
| `/keyan` 之后继续聊 | 每轮自动带上精简锚点，按 ECP 准则持续工作 |
| `/richang` | 立即切回日常模式，历史 ECP 规则失效，恢复你的全局规则 |
| 中文“进入科研模式” / “切回日常模式” | 等价切换，同样生效 |
| `/keyang`、`/richan` | 手滑容错；`/keya`、`/keyanadd`、`/keyan/foo` 不会误触发（注意：`/keyan好` 这类紧贴汉字从 v1.2.0 起视为命令 + 参数 `好` 而切换） |
| `/keyan，帮我建模`、`/richang。` | 支持中文标点分隔 |

科研模式做什么：**自动理解意图去偏 → 反套模板选方法 → 按需触发跨域/前沿检索（H1–H4）→ 写脚本实跑 → 验证与不确定性分级 → 成图并亲眼看图 → 收敛一条主线**。只在 4 类边界请人拍板：价值取舍、重大歧义、超域外推、安全合规。

### 科研模式下使用其他 Skill 的规则（本地 SOP 优先、自主按时机选用）

ECP 自己刻意做成「命令模板 + 钩子」而不是 Skill（模式切换必须确定性）；但在科研模式内，**模型如何使用本机已安装的其他 Skill** 遵循下面四条：

1. **本地文件夹规则 / 项目 SOP 优先级永远高于外部 Skill**：进入带有本地 SOP、工程契约或规则锁的项目（例如数模资产库的 `init_project` → `rules_lock.json` → `orchestrator`/`verify_release` 体系）时，先走本地工程流程。外部 Skill（例如 MM-Agent 的 `mathematical-modeling`）自带的工作区初始化（如 `mmagent_workspace.py init`）、目录模板和交付清单**不得顶替**本地初始化、目录结构或 `manifest` 交付要求。
2. **自主按时机加载，不等用户提醒，也不做开局检索仪式**：开局先读项目本地 SOP；在具体环节遇到匹配信号时模型自主判断使用——例如特殊数据清洗、陌生机理方法选型、特定求解器 API/报错调试、因果/计量/统计证伪、正式科研成图（如 `academic-figures`）、英文润色/排版、文献 DOI 核验。不需要用户催“电脑上有 skill 去用”，也不需要在开局为了用 Skill 而先用 Skill。
3. **只取局部方法，产物回到证据链验收**：读 `SKILL.md` 只抽取方法机制、库参数、避坑点或调用命令；凡其流程条款与本地 SOP 冲突，一律忽略。Skill 产出的代码、数值、图、文献仍须经实跑测试、第二路径复核、DOI 核验与 ViewImage 亲眼看图，不得因为“是某 Skill 输出的”就免检。
4. **子代理显式传导 + 候选工具（若本机具备）**：主会话加载过的 Skill 不会自动进入已派出的子代理上下文，派发时必须写明 `SKILL.md` 绝对路径与允许取用的局部范围。若本机数模资产库已安装 v2.2.0+ 的 `contest_lib/skill_router.py`，模型可用它的离线 `query` 检索本机候选 Skill、`refresh` 在本机新装/更新 Skill 后刷新索引，并用 `audit-candidate` 对 GitHub 下载到隔离目录的新候选做只读静态安全审计（不执行其代码；详细引入 SOP 见数模资产库规范文档）。该工具不是 ECP 运行依赖，没有时 ECP 照常工作。

## 🧠 ECP 是什么

ECP（Elastic Cognition Prompt，弹性认知提示）是一套「硬底线极紧、软支架极松」的科研协作框架：

1. **反幻觉**：不编造文献、DOI、作者、实验、数据或计算结果；未实跑不得写“已验证”。
2. **来源与置信度解耦**：按需标注 `[实测数据] / [工具计算] / [文献已核] / [模型推测]`，区分置信区间与预测区间，给出结论翻转条件。
3. **数字可复算**：核心数值、合计、比率必须来自公式或可复现脚本。
4. **环境与安全**：不执行破坏性删除、不改未授权文件、不触发未告知的提权。
5. **证据缺口诚实**：解不出、数据不支持、假设可能不成立时直接说明并给备选路径。

软支架：问题本质四问、双通道建模（稳健基线 × 开放探索）、五项内隐自检、反方自检、外部化工作记忆（长任务进度/结果工件）、验证前置、按需外骨骼（H1 意图去偏 / H2 跨域桥接 / H3 前沿检索 / H4 元提示优化仅离线）。

## 📊 质量与验证

| 维度 | 结果 |
|---|---|
| 早期小样本盲评（n=1/格，方向性证据） | ECP 组 **52.83 / 60** vs 裸提示词基线 **46.67 / 60**（3 道全新题型、独立盲评） |
| 自动化测试 | **136 tests**，Python **3.9 / 3.13 / 3.14**，Ubuntu + Windows，6 个 CI 矩阵任务全绿 |
| 端到端验证 | 临时配置目录实测 install → status → hook 切换/继承/重置/日常放行 → 冲突保护 → uninstall 全通过 |
| 工程护栏 | 状态生命周期清理、解释器探针与路径规范化、自检前移与回滚、`--force` 冲突保护、跨文件契约与版本一致性测试 |

> 诚实声明：盲评每格仅 1 次运行、共 3 题，属于方向性证据而非统计显著结论；v1.1 的认知条款迭代（反方自检 / 外部化记忆 / 验证前置）尚未新增盲评数据，不宣称得分提升。完整数据、口径与复现方式见 [docs/ecp-framework-background.zh.md](docs/ecp-framework-background.zh.md) 与 [docs/PROMPT_FRAMEWORK.md](docs/PROMPT_FRAMEWORK.md)。

## 🔒 隐私、安全与回滚

- **只写自己的目录**：`ecp-mode/`、`commands/{keyan,richang}.md` 与 `settings.json` 一条钩子；改前备份到 `ecp-mode/backups/`。
- **日志不含正文**：`hook_debug.log` 默认只记时间、会话 ID 前 16 位、长度、判定与命令首词；`ECP_MODE_DEBUG=off` 可关闭。
- **钩子永不拦截**：所有分支与异常 `exit 0`、stderr 为空、stdout 纯 ASCII JSON，失败自动退回日常模式。
- **可回滚**：`uninstall` 只移除 ECP 托管内容并归档安装目录；升级失败会回滚已复制文件，`settings.json` 保持原状。

## 🗂 项目结构与文档

<details>
<summary><b>展开查看仓库结构</b></summary>

```text
ecp-mode/
├── README.md / LICENSE / VERSION / CHANGELOG.md / CONTRIBUTING.md / SECURITY.md
├── core/ecp-research-core.md      # 科研模式运行时准则（钩子注入的正文）
├── hooks/ecp_mode_hook.py         # UserPromptSubmit 钩子（纯标准库，单文件）
├── commands/keyan.md              # /keyan  自定义斜杠命令
├── commands/richang.md            # /richang 自定义斜杠命令
├── scripts/install.py             # 跨平台安装 / 卸载 / 状态检查 / 自检回滚
├── scripts/sync_core.py           # 把 core 同步进 Mod 适配器并做静态检查
├── scripts/bump_version.py        # 版本记录一键同步与一致性校验
├── tools/verify_doi.py            # Crossref / OpenAlex DOI 核验与前沿检索
├── plugins/ecp-mode/              # 实验性 Host Mod 适配器（Mod-capable 宿主）
├── prompts/                       # 独立提示词资产（主提示词 / 精简版 / 模块 / 子代理）
├── tests/                         # 136 个 unittest（零第三方依赖）
├── docs/                          # 安装、架构、兼容性、排障、框架背景、设计素材
└── .github/workflows/ci.yml
```

</details>

| 文档 | 内容 |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | 安装、参数、`--dry-run`/`--force`、升级、迁移、卸载与安全保证 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 钩子 / 命令 / 状态机 / 安装器 / Mod 适配器 / 与前沿实践对照 |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | WorkBuddy 5.13.2 实测结论与边界（Library Runtime、hooks、Mod） |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | `/` 菜单、误触、超时、冲突、解释器、状态重置等排障 |
| [docs/PROMPT_FRAMEWORK.md](docs/PROMPT_FRAMEWORK.md) | 三层结构、硬底线与软支架、外骨骼、修改纪律、验证标准 |
| [docs/ecp-framework-background.zh.md](docs/ecp-framework-background.zh.md) | ECP 调研与借鉴（GEPA / DSPy / TextGrad / SciAgents 等）及盲评 |

## 🧩 兼容性

| 环境 | 状态 |
|---|---|
| WorkBuddy 桌面版 5.13.2（Windows） | ✅ 实测通过（Library Runtime；经典双通道） |
| 其他 WorkBuddy 桌面版本 | 预期可用（依赖公开的 `commands/*.md`、`hooks.UserPromptSubmit` 与 `additionalContext` 协议） |
| macOS / Linux | 安装器与钩子纯标准库、路径无关，设计跨平台；未真机实测 |
| Python | 3.9+（CI 覆盖 3.9 / 3.13 / 3.14） |
| 第三方依赖 | 无（钩子、安装器、测试、DOI 工具均为标准库） |

> **为什么不做成 Skill 或 Mod？** Skill 由模型按需自主调用，漏一次整场对话就退回日常；Mod 在桌面 Library Runtime 下不接入聊天命令表。ECP 选择确定性的「命令模板 + `UserPromptSubmit` 钩子」双通道，并保留实验性 Mod 适配器供 Mod-capable 宿主使用。

## 🛠 开发与发布

<details>
<summary><b>展开查看开发、测试与发版命令</b></summary>

```bash
python -X utf8 -B -m unittest discover -s tests   # 136 tests，约 60–90 秒
python -X utf8 -B scripts/sync_core.py --check     # core 与 Mod 适配器同步校验
python -X utf8 -B scripts/bump_version.py --check  # 版本记录一致性校验

# 修改 core/ecp-research-core.md 后同步到 Mod 适配器
python scripts/sync_core.py

# 升级版本号（同步 6 处版本记录，失败回滚）
python scripts/bump_version.py 1.1.0
```

- 钩子行为契约见 [hooks/ecp_mode_hook.py](hooks/ecp_mode_hook.py) 文件头；改前三思 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。
- 提示词改动遵循 [docs/PROMPT_FRAMEWORK.md](docs/PROMPT_FRAMEWORK.md) 第 5 节纪律：不堆单题特例，主准则有 4400 字符硬预算测试守护。
- 欢迎 Issue / PR：Bug 报告请附 WorkBuddy 版本、`install.py status` 输出与 `hook_debug.log` 最近若干行（默认不含正文）。

</details>

## 🗺 Roadmap

- [x] **v1.1.0** — 状态生命周期、事务化安装器、版本发布工具链、提示词与认知支架迭代（反方自检 / 外部化工作记忆 / 验证前置）、文档与 CI 加固
- [ ] 可选 `PreCompact` 压缩指引钩子（默认关闭，opt-in）
- [ ] Mod 适配器行为测试与事件分支整理
- [ ] GitHub Release 工作流与更多平台实测

## 🙏 致谢与许可

- 思想借鉴：`gepa-ai/gepa`、`stanfordnlp/dspy`、`zou-group/textgrad`、`promptfoo/promptfoo`、`lamm-mit/SciAgentsDiscovery`、`uchicago-dsi/ai-sci-skills`、`K-Dense-AI/scientific-agent-skills`、`garrettj403/SciencePlots`。
- 上游工程实践：Anthropic《Effective context engineering for AI agents》《Effective harnesses for long-running agents》与 prompt caching 经验；Reflexion；Chain-of-Verification；Lost in the Middle。
- 本项目以 [MIT License](LICENSE) 发布 · 由 [ander-king](https://github.com/ander-king) 整理并开源 · 欢迎 Star ⭐ 与 PR。

---

<a id="english"></a>

<details>
<summary><b>English summary</b></summary>

**ECP Mode — Give WorkBuddy two brains.** `/keyan` switches the current chat session into **research mode**, where a deterministic `UserPromptSubmit` hook injects the Elastic Cognition Prompt (ECP) playbook; `/richang` switches back to daily mode with zero injection.

- **Deterministic, cache-safe injection**: mode rules ride as message-level `additionalContext` reminders; system prompts and tool sets are never rewritten.
- **Compaction-resilient**: a compact ~420-char anchor is injected every research turn and the full playbook is re-injected every 12 turns.
- **Engineering-grade**: single-file stdlib-only hook (always exits 0, fail-open, ASCII-only JSON), transactional installer (probe, dry-run, rollback, backups, conflict protection), 136 unittests across Python 3.9/3.13/3.14 on Ubuntu & Windows.
- **Honest evidence**: early small-sample blind evaluation 52.83 vs 46.67 (out of 60, single run per cell — directional only); no new blind score is claimed for v1.1 prompt updates.

```bash
git clone https://github.com/ander-king/ecp-mode.git
cd ecp-mode
python -X utf8 -B scripts/install.py install
```

MIT licensed. Docs start at [docs/INSTALL.md](docs/INSTALL.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

</details>
