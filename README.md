# ECP Mode · 弹性认知提示双模式插件（WorkBuddy）

**Elastic Cognition Prompt (ECP) — 给 WorkBuddy 装上「科研 / 日常」双模式：`/keyan` 进科研，`/richang` 回日常。**

[![CI](https://github.com/ander-king/ecp-mode/actions/workflows/ci.yml/badge.svg)](https://github.com/ander-king/ecp-mode/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![WorkBuddy](https://img.shields.io/badge/WorkBuddy-5.13.2%20desktop-2F6FED.svg)](docs/COMPATIBILITY.md)

> **一句话**：把「人只负责选模式和丢想法，其余自动推进」做成可安装的 WorkBuddy 模式开关——科研模式下自动注入 ECP 准则（反幻觉、反套模板、按需跨域/前沿检索、实跑验证、成图、只在 4 类边界找人拍板）；日常模式下零注入、零干扰，恢复你原有规则。

---

## 目录

- [为什么需要 ECP](#为什么需要-ecp)
- [它怎么工作](#它怎么工作)
- [快速开始](#快速开始)
- [日常使用](#日常使用)
- [实测验证摘要](#实测验证摘要)
- [仓库结构](#仓库结构)
- [WorkBuddy 生态接入说明](#workbuddy-生态接入说明)
- [兼容性](#兼容性)
- [隐私、安全与回滚](#隐私安全与回滚)
- [开发、测试与二次开发](#开发测试与二次开发)
- [文档索引](#文档索引)
- [路线图](#路线图)
- [致谢与许可](#致谢与许可)

---

## 为什么需要 ECP

把任务交给大模型时常见两种失败模式：

1. **流程太厚把模型框死**：强制先复述目标、必须先列 ≥2 条路径、每步必过门禁、每项验证必须派子代理——模型把推理预算花在「对齐流程」上，反而变笨、变啰嗦。
2. **完全没有约束又容易幻觉**：编造 DOI 与实验结果、套用与题目机制不匹配的模板（AHP / 熵权 TOPSIS / 高次插值）、把「没搜到」当「不存在」。

ECP（Elastic Cognition Prompt，弹性认知提示框架）的设计原则是 **「硬底线极紧，软支架极松」**：

- **5 条硬底线**：反幻觉、来源与置信度解耦、关键数字可复算、环境与安全红线、证据缺口诚实。
- **全部其他内容都是软支架**：模型可以跳过、改写或推翻，只需用证据说明；只统一 5 个输出语义锚点，不规定章节模板。
- **按需外骨骼**：跨域桥接（H2）、前沿检索（H3）、意图澄清（H1）、元提示优化（H4，仅供离线调提示词用）——不是每题必走的关卡，满足触发条件才自动启动。
- **把门禁放在末端**：推理阶段放开，正式交付前再用确定性脚本守门。

详细理念、调研借鉴（GEPA / DSPy / TextGrad / SciAgents / ai-sci-skills 等）与小样本实测见 [docs/ecp-framework-background.zh.md](docs/ecp-framework-background.zh.md) 与 [docs/PROMPT_FRAMEWORK.md](docs/PROMPT_FRAMEWORK.md)。

---

## 它怎么工作

```mermaid
flowchart LR
    U["用户输入 /keyan 或 /richang"] --> C["自定义斜杠命令<br/>commands/keyan.md · richang.md"]
    U --> H["UserPromptSubmit 钩子<br/>hooks/ecp_mode_hook.py"]
    H -->|"/keyan（含误拼 /keyang）"| R["写入会话状态 research<br/>本轮注入完整 ECP 准则"]
    H -->|"科研模式后续每轮"| A["注入精简模式锚点<br/>每 12 轮重注入完整准则"]
    H -->|"/richang"| D["写入会话状态 daily<br/>注入『历史 ECP 规则失效』"]
    H -->|"日常普通消息"| P["零注入 passthrough<br/>不拦截、不改写、不打扰"]
    R --> M["WorkBuddy 模型"]
    A --> M
    D --> M
    P --> M
```

**两个模式**

| 模式 | 触发 | 注入行为 | 你的原有规则 |
|---|---|---|---|
| 🌓 日常模式（默认） | 未切换 / `/richang` | **零注入**，钩子原样放行 | 完全按你原来的全局规则走 |
| 🔬 科研模式（ECP） | `/keyan`、`/ecp-research` 或中文“进入科研模式” | 首轮注入完整 ECP 准则；后续每轮注入精简锚点（约 420 字）；每 12 轮自动重注入完整准则防上下文压缩丢失 | 流程仪式条款（强制复述确认、强制多路径展示、默认子代理复核等）按 ECP 内化执行；**安全、权限、合规红线始终保留** |

**关键设计**

- **每个聊天会话独立**：按 `session_id` 把模式存成 `<state>/<sid>.json`，A 会话在科研模式不会污染 B 会话；重启 WorkBuddy 后模式仍在。
- **永不拦截消息**：钩子任何正常/异常分支都 `exit 0`、不写 stderr，stdout 为纯 ASCII JSON（中文 `\uXXXX` 转义，不挑 Windows 管道编码）——从结构上杜绝 `UserPromptSubmit operation blocked by hook` 一类事故。
- **非阻塞注入**：通过引擎原生支持的 `hookSpecificOutput.additionalContext`，把模式准则放在模型输入的最后一条 `<system-reminder data-role="hook">` 提醒位。
- **不依赖 Mod、不改程序**：走的是 WorkBuddy 经典「Markdown 自定义斜杠命令 + 经典命令钩子」通道。实测 WorkBuddy 5.13.2 桌面版聊天运行在 **Library Runtime**，Mod 的 `session.start` / `command.run` 不会注册进聊天斜杠菜单，因此经典通道是当前桌面版可靠可用路径（详见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)）。
- **权重不入库**：仓库不包含任何密钥、token、个人绝对路径；`core/` 与 `hooks/` 均做了通用化处理。

---

## 快速开始

### 环境要求

- WorkBuddy 桌面版（实测 **5.13.2**，Windows；其他版本/系统见 [兼容性](#兼容性)）
- Python **3.9+**（仅用标准库，无需安装任何依赖）
- Git（或直接下载仓库 ZIP）

### 方式 A：克隆 + 一键安装（推荐）

```bash
git clone https://github.com/ander-king/ecp-mode.git
cd ecp-mode
python -X utf8 -B scripts/install.py install
```

> Windows 上如果 `python` 指向 Microsoft Store 存根或精简环境，请改用完整解释器路径，例如：
> `"%LOCALAPPDATA%/Programs/Python/Python3xx/python.exe" -X utf8 -B scripts/install.py install`

安装器是**纯标准库、跨平台、可预演**的：

```bash
# 只看计划，不落盘
python -X utf8 -B scripts/install.py install --dry-run

# 查看安装状态（钩子是否注册、命令是否存在、版本号）
python -X utf8 -B scripts/install.py status

# 指定 WorkBuddy 配置目录（默认 $WORKBUDDY_CONFIG_DIR 或 ~/.workbuddy）
python -X utf8 -B scripts/install.py install --workbuddy-home "D:/path/to/your-workbuddy-home"
```

`install` 的顺序与安全保证：

1. **先校验、零写入兜底**：探测 `--python` 确实是可运行的 Python 3.9+（`-c` 探针，并把解释器规范化为绝对路径）；确认 `settings.json` 合法；若 `commands/keyan.md`、`commands/richang.md` 已有你自有的同名命令（不含 `[ECP_MODE_SWITCH:` 标记且内容不同于仓库模板），默认拒绝覆盖并提示用 `--force`（先备份再覆盖）。
2. **复制文件**：把钩子、提示词核心与 DOI 核验工具复制到 `<workbuddy-home>/ecp-mode/{hooks,core,tools}/`，把 `commands/keyan.md`、`commands/richang.md` 复制到 `<workbuddy-home>/commands/`；被覆盖的旧文件先备份到 `ecp-mode/backups/`。
3. **先自检、后注册**：用配置的解释器在临时状态目录对安装后的钩子跑真实自检（`/keyan` → 继承 → `/richang` → 日常放行）；失败时回滚本次复制的 5 个文件，`settings.json` 与 `install-manifest.json` 都不落盘。
4. **原子写入**：自检通过后才备份并更新 `settings.json`（向 `hooks.UserPromptSubmit` 追加一条指向本插件的命令钩子，替换自己的旧条目并保留其他所有 hook），再写入 `install-manifest.json`。钩子条目 `timeout` 为 `10`（宿主单位是秒）。

### 安装后请这样验证（1 分钟）

1. 在 WorkBuddy **新开一个聊天会话**，把顶部原生模式选为 **Craft**（这样才有 `Bash` / `Write` 等可实跑代码的工具）。
2. 输入 `/keyan` 回车，或在 `/` 菜单里点 **`keyan`**（说明以 `【模式开关】` 开头）。
3. 若 `/` 菜单里暂时没有 `keyan` / `richang`：**手动完全退出并重开一次 WorkBuddy**，再开新会话即可。
4. 接着随便丢一句模糊想法（例如“只有 7 组均值数据，想预测去除率，感觉直接拟合曲线不靠谱”），观察它是否直接按科研模式分析推进：不喊流程口号、不复述目标等你确认、不反问“要不要开始”。
5. 输入 `/richang` 切回日常，下一句应恢复你原来的行为方式。

> 提示：`/keyan 你的想法` 可以一步到位——切换模式并立即处理随命令附带的任务。手滑多打一个 ASCII 字母/数字（如 `/keyang`）总能被容错识别；`/richang`、`/ecp-research` 这类 6 个字母以上的命令少打一个字母（如 `/richan`）也会容错，并明确告诉模型“这是模式切换，不要去搜索这个命令”。命令后可直接跟空格、冒号或常见中文标点（如 `/keyan，帮我建模`、`/richang。`）。

### 方式 B：Windows 一键安装脚本？

直接运行上面的 Python 命令即可；不额外提供 `.bat`，避免批处理编码与安全软件误报问题。

### 卸载 / 升级

```bash
# 卸载：只移除 ECP 的钩子条目与托管命令，安装目录归档为 ecp-mode.uninstalled-<时间戳>
python -X utf8 -B scripts/install.py uninstall

# 升级：git pull 后重新 install（幂等，自动备份 settings.json）
git pull
python -X utf8 -B scripts/install.py install
```

---

## 日常使用

| 你输入 | 效果 |
|---|---|
| `/keyan` | 本会话切入科研模式（本地钩子记录状态，从本轮起生效） |
| `/keyan 我的模糊想法…` | 一步到位：切科研模式并立即按 ECP 准则处理该任务 |
| `/richang` | 切回日常模式，并明确告知模型“此前历史中的 ECP 规则失效” |
| `进入科研模式` / `切回日常模式` | 等价的中文切换说法（整句或后接冒号；普通提到“科研模式”的句子不会误触） |
| 误拼 `/keyang`、`/richan` | 容错后仍按对应模式切换 |
| `/ecp-research` `/daily` `/ecp-daily` | 备用别名，防与机器上其他同名 Skill/命令冲突 |

**命令名为什么是 `/keyan`、`/richang`？**
WorkBuddy 的 `/` 菜单会同时收录内置命令、本地 `commands/*.md` 与 `~/.claude/skills` 里的 Skill。作者机器上已有其他 Skill 占用 `/research`，所以选用几乎不会撞名的拼音命令。若你的机器上也有同名占用，WorkBuddy 会优先使用已有项；可改用备用别名或修改 `commands/` 与钩子里的命令表。

**当前会话是什么模式？**
看状态文件即可：

```bash
python -X utf8 -B -c "import json,glob,os; [print(os.path.basename(p), json.load(open(p,encoding='utf-8'))) for p in glob.glob(os.path.expanduser('~/.workbuddy/ecp-mode/state/*.json')) if not os.path.basename(p).startswith('.')]"
```

- Windows 实际配置目录以 `install.py` 输出为准（若设置了 `WORKBUDDY_CONFIG_DIR` 则以它为准）。
- 状态文件保存 `{"mode": "research"|"daily", "turns": n, "v": 2, "updated_at": <unix秒>}`（`mode`/`turns` 之外是结构版本与更新时间，旧文件缺这两个字段仍兼容）；`hook_debug.log` 默认只记录长度、判定结果与命令首词，**不记录你的正文内容**（设置 `ECP_MODE_DEBUG=full` 才会记录前 80 字，仅排障时短时开启）。

**想修改科研模式准则？**
只需编辑 `core/ecp-research-core.md`，重新 `install`（或直接把修改后的文件复制到 `<workbuddy-home>/ecp-mode/core/ecp-research-core.md`），**无需改代码、无需重启**，下一条科研消息即读取新准则。若同时维护 Mod 适配器，运行 `python scripts/sync_core.py` 同步。

---

## 实测验证摘要

ECP 框架的早期对照实验（每格 n=1 的方向性试点，非统计显著证明；详见 [docs/ecp-framework-background.zh.md](docs/ecp-framework-background.zh.md)）：

- 3 道未参与编写提示词的全新题型，由不知道分组的独立子代理盲评（60 分制）：**ECP 组均值 52.83 vs 裸提示词基线 46.67**。
- 分项均分领先：人工复核边界 9.17 vs 6.33；来源与不确定性 9.17 vs 7.17；抗模板与机制适配 9.33 vs 8.33；科学正确性 9.17 vs 8.00。
- 暴露并修复的真实短板：ECP 组曾出现“信噪比下降”（该维度 7.50 vs 8.67），甚至写出 9,018 字符；改为在任务指令中给 **硬性字数上限 1,800 字符** 后，同一 ECP 实测输出 **1,698 字符**（压缩 81.2%），且保留了量纲统一、CVaR 尾部风险、人工拍板选项与不确定性区分。因此 `core/ecp-research-core.md` 内置了“一事只说一次 + 硬上限视为不可突破约束 + 轻任务降级”等条款。

自动化测试（本仓库 CI，Ubuntu + Windows，Python 3.9 / 3.13 / 3.14）：覆盖钩子安全契约与纯函数边界、模式切换/误触保护/会话隔离/周期性重注入、状态目录自动清理与旧格式兼容、安装器幂等/解释器探针与路径规范化/自检前移与失败回滚/同名命令保护/`--dry-run` 计划/卸载/损坏配置中止、核心与 Mod 适配器同步、跨文件命令契约、版本记录一致性、无个人路径泄漏、ESM 语法检查等；各版本用例数与 CI 结果见 CHANGELOG 与仓库 Actions 页面。

---

## 仓库结构

```text
ecp-mode/
├── README.md                      # 你正在读的文件
├── LICENSE                        # MIT
├── VERSION
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── core/
│   └── ecp-research-core.md       # 科研模式运行时准则（钩子每轮注入的正文）
├── hooks/
│   └── ecp_mode_hook.py           # 经典 UserPromptSubmit 钩子（纯标准库，永不拦截）
├── commands/
│   ├── keyan.md                   # /keyan  自定义斜杠命令
│   └── richang.md                 # /richang 自定义斜杠命令
├── scripts/
│   ├── install.py                 # 跨平台安装 / 卸载 / 状态检查
│   ├── sync_core.py               # 把 core 同步进 Mod 适配器并做静态检查
│   └── bump_version.py            # 一键同步全部版本记录位置并做一致性校验
├── tools/
│   └── verify_doi.py              # Crossref / OpenAlex 文献 DOI 核验与前沿检索
├── plugins/ecp-mode/              # 实验性 Host Mod 适配器（供 Mod-capable 宿主）
│   ├── .codebuddy-plugin/plugin.json
│   └── hooks/{hooks.json,index.js}
├── .codebuddy-plugin/marketplace.json   # 仓库根可直接作为本地目录型市场
├── prompts/                       # 独立提示词资产（不装插件也可直接复制使用）
│   ├── ecp-core-prompt.zh.md      # 主提示词（完整版）
│   ├── ecp-mini-prompt.zh.md      # 弱模型精简版
│   ├── ecp-modules.zh.md          # 模块 A 前沿检索 / B 跨域迁移 / C 成图复用
│   └── ecp-exoskeleton-agents.zh.md # 外骨骼子代理 H1–H4 提示词
├── tests/                         # unittest 测试套件（无第三方依赖）
├── docs/                          # 安装、架构、兼容性、排障、框架背景
└── .github/workflows/ci.yml
```

---

## WorkBuddy 生态接入说明

当前 WorkBuddy 插件生态同时存在多条扩展通道，本项目按「**实测能不能用**」而不是「看起来像不像插件」选型：

| 通道 | 形态 | 在本项目中的角色 | 实测状态（WorkBuddy 5.13.2 桌面版） |
|---|---|---|---|
| **经典双通道（推荐）** | `commands/*.md` + `settings.json` 的 `UserPromptSubmit` 命令钩子 | **主安装路径**：`scripts/install.py install` | ✅ 已实测生效：Library Runtime 会话正常展开命令并执行钩子，`additionalContext` 注入到模型输入最后提醒位 |
| 经典 Markdown 自定义斜杠命令 | `<config>/commands/*.md` | 提供 `/keyan` `/richang` 菜单项与 `$ARGUMENTS` 展开 | ✅ 已实测生效 |
| Host Mod（`hooks/hooks.json` 的 `modules`） | `.codebuddy-plugin` + `module` 插件，本地目录型市场 | 保留为**实验性适配器**（`plugins/ecp-mode`）；逻辑已通用化并带静态门禁检查 | ⚠️ 桌面 5.13.2 的 Library Runtime 不把 Mod `command.register` 接入聊天斜杠菜单，`/keyan` 会当普通文本发给模型；仅在支持 Mod 命令的宿主/未来版本可能可用 |
| Agent Plugins 1.0.0（`.workbuddy-plugin` + `skills/`） | 仅支持技能/连接器/CLI，不支持 hooks/commands | 未采用：本项目需要的是模式切换与每轮提示注入，不是可被模型按需加载的技能 | — |

**为什么不能只做成一个 Skill？** 如果把 ECP 做成 Skill，模型一时没想到调用，用户就永远用不上；而通过钩子把模式准则注入为系统提醒，进入科研模式即必然生效，人只需要选择模式。

**Mod 适配器（实验性）怎么安装（仅适用于支持 Mod 命令的宿主）**

<details>
<summary>展开查看手动步骤</summary>

1. 将仓库克隆到本地任意目录（下文以 `<repo>` 代称）。
2. 把 `plugins/ecp-mode` 复制到 `<workbuddy-home>/plugins/marketplaces/workbuddy-plugins-local/ecp-mode`，并在该目录旁的 `.codebuddy-plugin/marketplace.json` 注册（或直接把 `<repo>` 作为本地目录型市场添加）。
3. 重启宿主，在插件管理里启用 `ecp-mode`。
4. 若宿主加载 Mod 时触发 AST 静态门禁，可运行 `node --input-type=module --check < plugins/ecp-mode/hooks/index.js` 与 `python scripts/sync_core.py --check` 自检。

> 注意：Mod 适配器**不要**与经典通道的 `/keyan` 同时启用，避免命令来源冲突；桌面版用户请只使用经典通道。

</details>

---

## 兼容性

| 项目 | 支持情况 |
|---|---|
| WorkBuddy 桌面版 5.13.2（Windows） | ✅ 实测通过（Library Runtime；经典双通道） |
| 其他 WorkBuddy 桌面版本 | 预期可用（依赖公开的 `commands/*.md` 扫描、`settings.json` 的 `hooks.UserPromptSubmit` 与 `additionalContext` 协议）；欢迎反馈 |
| macOS / Linux | 安装器与钩子为纯 Python 标准库、路径无关，设计上跨平台；未在真机实测 |
| Python | 3.9+（CI 覆盖 3.9 / 3.13 / 3.14） |
| 第三方依赖 | 无（钩子、安装器、测试、DOI 工具均为标准库） |
| 顶部原生模式 | 科研模式建议选 **Craft**（提供 Bash/Write/Agent 工具）；Ask/Quick 为只读工具集，无法实跑代码 |

详细兼容性证据与已知边界见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)。

---

## 隐私、安全与回滚

- **不联网**：钩子、安装器、测试均不发起任何网络请求；只有你或模型主动运行 `tools/verify_doi.py` 时才会访问 Crossref / OpenAlex。
- **不碰核心文件**：不修改 `MEMORY.md`、`SOUL.md`、WorkBuddy 安装目录、`app.asar`、`installed_plugins.json`。
- **只写自己的目录**：安装后新增/修改的只有 `<config>/ecp-mode/`、`<config>/commands/{keyan,richang}.md` 和 `settings.json` 中一条 `hooks.UserPromptSubmit` 条目（改前自动备份）。
- **异常永不拦截**：钩子所有分支与兜底异常均 `exit 0` 且 stderr 为空；无效 JSON、空输入、路径穿越 `session_id` 都有测试覆盖。
- **提示词隐私**：调试日志默认只记录元数据；状态文件只保存模式、轮数、结构版本与更新时间（不含提问正文）。
- **可回滚**：`python scripts/install.py uninstall` 即可撤销；`settings.json` 的多份历史备份在 `ecp-mode/backups/settings/`（卸载后随目录归档到 `ecp-mode.uninstalled-<时间戳>/`）。

漏洞与安全建议请按 [SECURITY.md](SECURITY.md) 私下反馈。

---

## 开发、测试与二次开发

```bash
# 运行全部测试（约 60–90 秒）
python -X utf8 -B -m unittest discover -s tests -v

# 修改 core/ecp-research-core.md 后同步到 Mod 适配器并跑 ESM 语法检查
python scripts/sync_core.py

# 只检查是否同步
python scripts/sync_core.py --check

# 升级版本号：同步 VERSION、两处清单、docs/COMPATIBILITY.md 与 Mod 适配器常量
python scripts/bump_version.py 1.1.0
python scripts/bump_version.py --check
```

- 发版流程：`bump_version.py` 改号 → 手写 `CHANGELOG.md` 条目 → 提交并打 `vX.Y.Z` 标签推送（CI 全绿后再发布 Release）。
- 状态目录生命周期：`state/<session>.json` 带 `v` 与 `updated_at` 字段；每次模式切换以及科研模式第 12 轮周期重注入时，自动清理超过 30 天未活动的其他会话状态（`ECP_MODE_STATE_TTL_DAYS` 可调）及超过 1 小时的遗留临时文件。

- 钩子行为契约写在 `hooks/ecp_mode_hook.py` 文件头；改逻辑前先看 `tests/test_hook.py`。
- 安装器行为契约写在 `scripts/install.py` 文件头；改写入逻辑前先看 `tests/test_installer.py`。
- 想换命令名/别名：同时改 `commands/*.md` 文件名、钩子的 `RESEARCH_COMMANDS`/`DAILY_COMMANDS`、安装器的 `MANAGED_COMMANDS` 与测试。
- 提示词改动建议先跑一轮小样本盲评（见 [docs/PROMPT_FRAMEWORK.md](docs/PROMPT_FRAMEWORK.md) 的验证标准），不要凭感觉堆规则。

---

## 文档索引

- [docs/INSTALL.md](docs/INSTALL.md)：手动安装、迁移、验证、卸载与常见安装问题
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：钩子/命令/状态机/安装器/Mod 适配器架构与设计决策
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)：WorkBuddy 5.13.2 实测结论（Library Runtime、Mod 限制、命令命名冲突、钩子字段）
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)：`/keyan` 无反应、模型全盘搜索命令、消息被拦、菜单不显示等排障手册
- [docs/PROMPT_FRAMEWORK.md](docs/PROMPT_FRAMEWORK.md)：ECP 提示框架结构、使用方式与效果验证标准
- [docs/ecp-framework-background.zh.md](docs/ecp-framework-background.zh.md)：ECP 调研借鉴、关键改动、适用边界与盲评实验原文

---

## 路线图

- [ ] 纯 TS/JS 版安装器（npm / `npx` 一行安装），降低非 Python 用户门槛
- [ ] 更多界面语言（英文模式核心 `core/ecp-research-core.en.md`）与双语命令描述
- [ ] 可配置的“模式别名”与 `ecp.config.json`
- [ ] 若 WorkBuddy 未来开放 Mod 命令或 Agent Plugins 的 hooks/commands，升级 Mod 适配器为正式安装路径
- [ ] 更大规模的效果验证（20 题 × 4 臂 × 3 次，脚本断言 + 双评）

欢迎在 Issue 里提需求或直接 PR（见 [CONTRIBUTING.md](CONTRIBUTING.md)）。

---

## 致谢与许可

- 感谢以下开源工作提供的思想借鉴：`gepa-ai/gepa`、`stanfordnlp/dspy`、`zou-group/textgrad`、`promptfoo/promptfoo`、`lamm-mit/SciAgentsDiscovery`、`uchicago-dsi/ai-sci-skills`、`K-Dense-AI/scientific-agent-skills`、`garrettj403/SciencePlots`。
- ECP 提示框架与 WorkBuddy 接入实现由 [ander-king](https://github.com/ander-king) 整理并开源。
- 本项目以 [MIT License](LICENSE) 发布；欢迎自由使用、修改与分发。
