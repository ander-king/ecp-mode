# 安装、升级与卸载指南

本文档覆盖自动安装（推荐）、手动安装、升级、迁移与卸载。所有操作只涉及 WorkBuddy 的**用户配置目录**（默认 `~/.workbuddy`；若设置了环境变量 `WORKBUDDY_CONFIG_DIR` 则以它为准），不改动 WorkBuddy 程序安装目录。

---

## 1. 前置条件

- WorkBuddy 桌面版（实测 5.13.2 Windows；其他系统见 [COMPATIBILITY.md](COMPATIBILITY.md)）。
- Python 3.9 及以上，仅使用标准库。确认方式：

  ```bash
  python -X utf8 -B --version
  ```

  Windows 上建议用完整路径调用解释器（例如 `py -3 -X utf8 -B ...` 或 `%LOCALAPPDATA%/Programs/Python/Python3xx/python.exe`），避免 `python` 命中 Microsoft Store 占位程序或精简环境。
- Git（可选；也可以下载仓库 ZIP 解压）。

---

## 2. 自动安装（推荐）

```bash
git clone https://github.com/ander-king/ecp-mode.git
cd ecp-mode
python -X utf8 -B scripts/install.py install
```

### 常用参数

| 参数 | 说明 |
|---|---|
| `--workbuddy-home DIR` | 指定 WorkBuddy 配置目录；默认 `$WORKBUDDY_CONFIG_DIR` 或 `~/.workbuddy` |
| `--python PATH` | 写进钩子命令、并用于安装后自检的 Python 解释器路径；默认当前运行安装器的 `sys.executable`。安装器会先把它**规范化为绝对路径**（相对路径按当前目录解析，`~` 展开，裸命令名用 `PATH` 查找结果），探针、钩子命令、自检、`install-manifest.json` 的 `python` 字段与 `--dry-run` 提示都用这同一个绝对路径，因此换工作目录后钩子仍能启动。必须指向**可运行的 Python 3.9+**：存在性检查（带路径分隔符时要求文件存在，裸命令名要求能在 `PATH` 上找到）通过后，再用 `-c` 探针实际跑一次（`python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 2)"`，15 秒超时）。不存在或跑不起来（占位程序、坏掉的 shim、版本低于 3.9 等）时 `install` 在写入前报错退出（返回码 1，零写入） |
| `--dry-run` | 列出将复制/备份/写入的真实计划动作（逐条 `[dry-run] would: …`，包括 `settings.json` 是否需要更新、写 `install-manifest.json`、用哪个解释器跑自检），**不写任何文件、不建目录** |
| `--force` | 允许先备份再覆盖已存在的非 ECP 同名命令（`commands/keyan.md`、`commands/richang.md`）。默认情况下，若目标位置已有同名文件、其内容不含 `[ECP_MODE_SWITCH:` 托管标记且与仓库模板不同，就视为你自有的命令：`install` 报错退出（返回码 1）且**零写入**；只有显式加 `--force` 才会备份到 `ecp-mode/backups/commands/` 后覆盖。文件已含 ECP 标记（ECP 自己安装的）或与仓库模板完全一致时不算冲突，无需 `--force` |

安装完成后脚本会打印目标路径与下一步指引。

### 安装器实际写入了什么

| 路径（相对配置目录） | 动作 | 说明 |
|---|---|---|
| `ecp-mode/hooks/ecp_mode_hook.py` | 复制 | 经典 `UserPromptSubmit` 钩子（纯标准库） |
| `ecp-mode/core/ecp-research-core.md` | 复制 | 科研模式运行时准则正文 |
| `ecp-mode/tools/verify_doi.py` | 复制 | DOI 核验 / 前沿检索小工具 |
| `ecp-mode/install-manifest.json` | 新建 | 版本、安装时间、Python 路径、钩子命令等元数据 |
| `ecp-mode/backups/…` | 备份 | 被覆盖的 `settings.json`（`backups/settings/`）、同名命令文件（`backups/commands/`），以及升级时被覆盖的旧版 hook / core / tools（`backups/managed/`） |
| `commands/keyan.md` | 新建/覆盖 | `/keyan` 自定义斜杠命令（若你已有同名但内容不同的自有文件，默认拒绝覆盖；加 `--force` 才先备份再覆盖） |
| `commands/richang.md` | 新建/覆盖 | `/richang` 自定义斜杠命令（同上） |
| `settings.json` | 修改 | 在 `hooks.UserPromptSubmit` 追加一条命令钩子；**其余所有键与既有 hook 原样保留** |

`settings.json` 中新增的条目形如（解释器路径与钩子路径按实际机器填写）：

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "\"<PYTHON>\" -X utf8 -B \"<WORKBUDDY_HOME>/ecp-mode/hooks/ecp_mode_hook.py\"",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

> `timeout` 的单位是**秒**（`10` = 10 秒；缺省为 60 秒）。实测 WorkBuddy 5.13.2 会把配置值乘以 1000 变成毫秒（日志 `[HookExecutor] spawn ... timeout=10000ms`），所以写成 `5000` 实际是 5000 秒、等于没有超时保护。之前版本的安装器写的就是 `5000`，重跑一次 `install` 即会替换为 `10`。

### 安装器内置的安全保证

1. 先把 `--python` 规范化为绝对路径，再校验它可运行：存在性检查（路径不存在或命令不在 `PATH` 上报错）→ 实际执行 `-c` 探针确认是可用 Python 3.9+（15 秒超时）；任一不满足即报错退出（返回码 1），**不产生任何写入**。之后所有步骤（钩子命令、自检、manifest、dry-run 提示）都使用这个绝对路径。
2. 再读取并校验 `settings.json`；若 JSON 非法直接报错退出，**不产生任何写入**。
3. 同名非 ECP 命令保护：目标 `commands/keyan.md` / `commands/richang.md` 已存在、内容不含 `[ECP_MODE_SWITCH:` 托管标记且与仓库模板不同时，视为你自有的命令，默认拒绝覆盖并报错退出（返回码 1），**不产生任何写入**（`--dry-run` 同样被拒绝）；只有显式 `--force` 才先备份再覆盖。
4. 复制前先为将要触及的 5 个文件做回滚快照；若某个已存在的文件读不出来（或不是普通文件），直接报错退出、**不产生任何写入**。
5. 先复制文件（升级覆盖旧版 hook / core / tools 前，旧文件先备份到 `ecp-mode/backups/managed/<文件名>.<时间戳>.bak`），再用 `--python` 指定的解释器（即真正写进 `settings.json` 的那个）运行安装版钩子的真实自检：`/keyan` → 科研继承 → `/richang` → 日常放行。自检发生在写入 `settings.json` **之前**。
6. 自检失败（或复制中途出错）：尽力回滚本次复制/覆盖的 5 个文件（`ecp-mode/hooks/ecp_mode_hook.py`、`ecp-mode/core/ecp-research-core.md`、`ecp-mode/tools/verify_doi.py`、`commands/keyan.md`、`commands/richang.md`）——原有内容写回原字节、原本不存在的新文件删除、本次新建的空目录移除；`ecp-mode/backups/` 下已生成的备份保留。此时 `settings.json` 与 `install-manifest.json` 不落盘，返回码 1。
7. 自检通过后才写 `settings.json`：写入前先把现有文件复制到 `ecp-mode/backups/settings/settings.json.<时间戳>.bak`，写入采用同目录临时文件 + 原子替换（`os.replace`）；随后写 `install-manifest.json`。若写 `settings.json` 或 manifest 时发生 I/O 错误（例如 `install-manifest.json` 被同名目录占用）：清理残留的 `.*.ecp-tmp-*` 临时文件，把 `settings.json` 恢复为原字节（原本不存在则删除），并回滚已复制的 5 个文件，报错退出（返回码 1，不打印 traceback），不会留下半注册状态。
8. 幂等：重复执行不会产生重复钩子；会清理自己旧版本留下的、命令中包含 `ecp_mode_hook.py` 的钩子条目（便于从旧的手动安装迁移）。

---

## 3. 安装后验证

1. 打开 WorkBuddy → **新开聊天会话** → 顶部选择 **Craft**（提供 Bash/Write 工具）。
2. 输入 `/` 查看菜单是否出现带 `【模式开关】` 说明的 `keyan` 与 `richang`；也可以直接输入 `/keyan`。
3. 若菜单尚未出现，**完全退出并重开 WorkBuddy 一次**（宿主在启动阶段加载命令目录），再开新会话。
4. 命令行侧验证安装状态：

   ```bash
   python -X utf8 -B scripts/install.py status
   ```

   期望看到 `Overall              : INSTALLED`，以及钩子 `command` 下方的 `  interpreter        : <解释器路径> (OK)` 与 `  timeout            : 10s (host applies x1000 -> 10000ms)`。`interpreter` 为 `MISSING` 表示 `command` 里的解释器已不存在（此时 `Overall` 为 `NOT READY`、返回码 1），用 `install --python "<存在的解释器路径>"` 重装即可；`timeout` 一行若显示 `5000s … legacy ms-style value? re-run install`，说明这条钩子是旧版安装器按毫秒写的 `5000`（宿主按秒解读 = 5000 秒），重跑一次 `install` 即会替换为 `10`；若出现 `Update available     : installed vX, repository is vY (re-run install to refresh)`，说明装的是旧版本，重跑 `install` 刷新（详见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)）。

5. 可选：直接调用钩子验证（不依赖宿主）：

   ```bash
   # Git Bash / macOS / Linux 示例（Windows 路径请换成实际配置目录）
   echo '{"session_id":"smoke","prompt":"/keyan"}' | python -X utf8 -B "$HOME/.workbuddy/ecp-mode/hooks/ecp_mode_hook.py"
   ```

   输出应为一行纯 ASCII JSON，其中 `hookSpecificOutput.additionalContext` 含 `<ecp_research_mode>`。

---

## 4. 手动安装（不想运行安装脚本时）

1. 将下列文件复制到配置目录对应位置（`<WB>` 表示 WorkBuddy 配置目录）：

   | 仓库文件 | 目标位置 |
   |---|---|
   | `hooks/ecp_mode_hook.py` | `<WB>/ecp-mode/hooks/ecp_mode_hook.py` |
   | `core/ecp-research-core.md` | `<WB>/ecp-mode/core/ecp-research-core.md` |
   | `tools/verify_doi.py` | `<WB>/ecp-mode/tools/verify_doi.py` |
   | `commands/keyan.md` | `<WB>/commands/keyan.md` |
   | `commands/richang.md` | `<WB>/commands/richang.md` |

2. 先备份 `<WB>/settings.json`，然后向其中加入上面的钩子条目（若已有 `hooks.UserPromptSubmit` 数组则追加，不要覆盖已有内容）。

3. 新开 WorkBuddy 会话测试；未生效则完全退出重开一次。

> 手动安装没有自动备份/自检；推荐优先使用 `scripts/install.py`。

---

## 5. 升级

```bash
cd ecp-mode
git pull
python -X utf8 -B scripts/install.py install
```

- 安装器会覆盖 `<WB>/ecp-mode/` 下的钩子/准则/工具（覆盖前把旧文件备份到 `<WB>/ecp-mode/backups/managed/`），并把旧 `settings.json` 再备份一份；钩子条目替换为最新命令，`timeout` 统一写为 `10`（秒；旧版安装器误按毫秒写入的 `5000` 会被一并替换）。
- 已保存的会话模式状态（`ecp-mode/state/*.json`）保留不动。
- 升级后用 `python -X utf8 -B scripts/install.py status` 复核：`Install dir` 显示的版本应为新版本，且不再出现 `Update available` 一行；`interpreter` 应为 `OK`；`timeout` 应为 `10s (host applies x1000 -> 10000ms)`。
- 若你改过 `<WB>/ecp-mode/core/ecp-research-core.md` 且不想被覆盖，请把改动同步回仓库的 `core/ecp-research-core.md` 再升级。

---

## 6. 从旧的手动安装迁移

如果你的 `settings.json` 里已经有一条指向旧路径的 `ecp_mode_hook.py` 钩子（例如早期版本放在其他目录），直接运行 `scripts/install.py install` 即可：安装器会移除旧条目、写入新条目，并把旧 `settings.json` 备份。旧目录不会自动删除，可在确认新安装正常后自行清理。

---

## 7. 卸载

```bash
python -X utf8 -B scripts/install.py uninstall
```

行为：

1. 从 `settings.json` 删除所有命令中包含 `ecp_mode_hook.py` 的钩子条目；其他 hook 与配置原样保留；若 `UserPromptSubmit`/`hooks` 因此为空则移除空键。
2. 删除 `commands/keyan.md`、`commands/richang.md`——**仅当文件内容仍含 `[ECP_MODE_SWITCH:` 托管标记**；若你已把文件替换成自己的内容，会保留并提示。
3. 把 `<WB>/ecp-mode/` 整体改名归档为 `<WB>/ecp-mode.uninstalled-<时间戳>/`（不执行递归删除，备份随归档保留）。
4. 提示重启 WorkBuddy（若 `/` 菜单缓存了旧命令）。

如需彻底清理，确认归档目录无用后手动删除 `<WB>/ecp-mode.uninstalled-*` 即可。
