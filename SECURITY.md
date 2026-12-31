# 安全策略

## 支持的版本

| 版本 | 是否接收安全修复 |
|---|---|
| 1.x（当前） | ✅ |
| < 1.0 | ❌ |

## 报告漏洞

请**不要**在公开 Issue 中披露可利用细节。请通过 GitHub 仓库的 **Security → Advisories → Report a vulnerability** 私下提交，内容尽量包含：

- 受影响的版本 / 文件 / 行号；
- 复现步骤或最小输入（例如能导致消息被拦截、状态文件越界写入、命令注入的钩子输入）；
- 实际影响与建议修复方向。

维护者会尽快确认并在修复发布后公开致谢（如你愿意）。

## 安全设计承诺

1. **不拦截消息**：`hooks/ecp_mode_hook.py` 所有路径均退出码 0、不写 stderr；任何异常返回空上下文。若发现能让钩子非零退出或阻塞的输入，视为安全漏洞。
2. **最小写入范围**：安装器仅写 `<workbuddy-home>/ecp-mode/`、`<workbuddy-home>/commands/{keyan,richang}.md` 与 `<workbuddy-home>/settings.json` 中的一条 `hooks.UserPromptSubmit` 条目；修改前自动备份。不修改 `MEMORY.md`、`SOUL.md`、WorkBuddy 安装目录或 `app.asar`。
3. **路径安全**：会话 ID 经白名单字符清洗后作为状态文件名；不接受外部传入的任意文件路径作为输出；安装器 `--workbuddy-home` 由使用者显式提供。
4. **提示注入边界**：钩子只向模型注入仓库内的静态准则文本与模式状态，不把用户消息拼接进系统级指令；`additionalContext` 仅包含固定模板与核心准则文件内容。
5. **隐私**：钩子与安装器不联网；调试日志默认不记录用户正文；不收集遥测。
6. **供应链**：核心运行时代码仅依赖 Python 标准库；`tools/verify_doi.py` 仅访问 Crossref 与 OpenAlex 公共 API。修改依赖前请先开 Issue 讨论。

## 不属于安全漏洞的情况

- 模型本身未遵守提示词（提示词是概率性约束，不是访问控制）；
- 用户自行修改 `core/ecp-research-core.md` 或 `commands/*.md` 后造成的行为变化；
- 在顶部 Ask/Quick 模式（只读工具集）下模型无法执行代码；
- 其他插件/Skill 占用同名斜杠命令导致的冲突（见 [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)）。
