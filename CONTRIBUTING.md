# 参与贡献

感谢愿意改进 ECP Mode！以下约定能帮你快速通过 Review。

## 开发环境

- Python 3.9+（仅标准库，不引入第三方运行依赖）。
- Node.js 22（可选，仅用于 `plugins/ecp-mode/hooks/index.js` 的 ESM 语法检查；`scripts/sync_core.py` 在没有 node 时会跳过语法检查）。
- Git。

```bash
git clone https://github.com/ander-king/ecp-mode.git
cd ecp-mode
python -X utf8 -B -m unittest discover -s tests -v
```

## 改动前先读

| 想改什么 | 先读 |
|---|---|
| 钩子逻辑 / 注入文本 / 匹配规则 | `hooks/ecp_mode_hook.py` 文件头契约、`tests/test_hook.py` |
| 安装器 / 卸载 / 备份行为 | `scripts/install.py` 文件头契约、`tests/test_installer.py` |
| 科研准则正文 | `core/ecp-research-core.md`、`docs/PROMPT_FRAMEWORK.md` 第 5 节 |
| Mod 适配器 | `plugins/ecp-mode/hooks/index.js` 文件头注释、`docs/ARCHITECTURE.md` 第 4 节 |
| 文档 / 兼容性结论 | `docs/COMPATIBILITY.md` |

## 硬性约束

1. **钩子永不拦截**：任何分支与异常都必须 `exit 0`、stderr 为空、stdout 为单行纯 ASCII JSON；无注入时输出 `{"hookSpecificOutput": {}, "suppressOutput": true}`。
2. **不引入第三方依赖**（Python 运行时、钩子、测试均只用标准库）。
3. **不写个人路径/密钥**：仓库内不得出现个人用户名、绝对盘符路径、Token。测试 `test_no_personal_absolute_paths_leak` 会检查常见泄漏词。
4. **改 `core/ecp-research-core.md` 后必须运行** `python scripts/sync_core.py` 并提交更新后的 `plugins/ecp-mode/hooks/index.js`（CI 会跑 `--check`）。
5. **改版本号**：运行 `python scripts/bump_version.py X.Y.Z`（自动同步 `VERSION`、`.codebuddy-plugin/marketplace.json`、`plugins/ecp-mode/.codebuddy-plugin/plugin.json`、`docs/COMPATIBILITY.md` 与 Mod 适配器的 `ECP_CORE_VERSION`），再手写 `CHANGELOG.md` 对应条目；`python scripts/bump_version.py --check` 校验全量一致性（CI 亦运行）。脚本先全量校验再写入，任一写入或同步失败会回滚，不会留下半更新的版本记录。
6. **不要往主准则堆单题特例**：遵循 `docs/PROMPT_FRAMEWORK.md` 的错题分层纪律。

## 提交 PR

1. 从 `main` 开分支：`feat/...`、`fix/...`、`docs/...`。
2. 说明动机、改动点、测试方式；涉及提示词改动请附小样本对照或至少说明为什么不会造成规则膨胀。
3. 确保 `python -X utf8 -B -m unittest discover -s tests -v` 全部通过。
4. 新功能请补对应测试；修复 bug 请先写能复现的失败测试。

## Issue

- Bug 报告请附：WorkBuddy 版本、操作系统、`python scripts/install.py status` 输出、`ecp-mode/state/hook_debug.log` 最近若干行（默认不含正文，可放心贴）、复现步骤。
- 安全漏洞请走私密渠道（见 [SECURITY.md](SECURITY.md)）。
