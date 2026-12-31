# 安装、升级与卸载指南

本文档覆盖自动安装（推荐）、手动安装、升级、迁移与卸载。所有操作只涉及 WorkBuddy 的**用户配置目录**（默认 `~/.workbuddy`；若设置了环境变量 `WORKBUDDY_CONFIG_DIR` 则以它为准；作者本机为 `D:/WorkBuddyHome`），不改动 WorkBuddy 程序安装目录。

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
| `--python PATH` | 写进钩子命令的 Python 解释器路径；默认当前运行安装器的 `sys.executable`。必须指向存在的解释器（带路径分隔符时要求文件存在，裸命令名要求能在 `PATH` 上找到），否则 `install` 在写入前报错退出 |
| `--dry-run` | 只打印将要执行的动作，不写任何文件 |

安装完成后脚本会打印目标路径与下一步指引。

### 安装器实际写入了什么

| 路径（相对配置目录） | 动作 | 说明 |
|---|---|---|
| `ecp-mode/hooks/ecp_mode_hook.py` | 复制 | 经典 `UserPromptSubmit` 钩子（纯标准库） |
| `ecp-mode/core/ecp-research-core.md` | 复制 | 科研模式运行时准则正文 |
| `ecp-mode/tools/verify_doi.py` | 复制 | DOI 核验 / 前沿检索小工具 |
| `ecp-mode/install-manifest.json` | 新建 | 版本、安装时间、Python 路径、钩子命令等元数据 |
| `ecp-mode/backups/…` | 备份 | 被覆盖的 `settings.json` / 同名命令文件的备份 |
| `commands/keyan.md` | 新建/覆盖 | `/keyan` 自定义斜杠命令（若你有同名不同内容文件，先备份再覆盖） |
| `commands/richang.md` | 新建/覆盖 | `/richang` 自定义斜杠命令 |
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
            "timeout": 5000
          }
        ]
      }
    ]
  }
}
```

> `timeout` 的单位是**毫秒**（`5000` = 5 秒）。写成 `5` 会被宿主当成 5 毫秒立即杀掉进程。

### 安装器内置的安全保证

1. 先校验 `--python`：路径不存在或命令不在 `PATH` 上直接报错退出（返回码 1），**不产生任何写入**。
2. 再读取并校验 `settings.json`；若 JSON 非法直接报错退出，**不产生任何写入**。
3. 写入前先把现有 `settings.json` 复制到 `ecp-mode/backups/settings/settings.json.<时间戳>.bak`。
4. 写入采用同目录临时文件 + 原子替换（`os.replace`）。
5. 幂等：重复执行不会产生重复钩子；会清理自己旧版本留下的、命令中包含 `ecp_mode_hook.py` 的钩子条目（便于从旧的手动安装迁移）。
6. 安装后在系统临时目录里运行一次安装版钩子的真实自检：`/keyan` → 科研继承 → `/richang` → 日常放行。

---

## 3. 安装后验证

1. 打开 WorkBuddy → **新开聊天会话** → 顶部选择 **Craft**（提供 Bash/Write 工具）。
2. 输入 `/` 查看菜单是否出现带 `【模式开关】` 说明的 `keyan` 与 `richang`；也可以直接输入 `/keyan`。
3. 若菜单尚未出现，**完全退出并重开 WorkBuddy 一次**（宿主在启动阶段加载命令目录），再开新会话。
4. 命令行侧验证安装状态：

   ```bash
   python -X utf8 -B scripts/install.py status
   ```

   期望看到 `Overall              : INSTALLED`，以及钩子 `command` 下方的 `  interpreter        : <解释器路径> (OK)`。`interpreter` 为 `MISSING` 表示 `command` 里的解释器已不存在（此时 `Overall` 为 `NOT READY`、返回码 1），用 `install --python "<存在的解释器路径>"` 重装即可；若出现 `Update available     : installed vX, repository is vY (re-run install to refresh)`，说明装的是旧版本，重跑 `install` 刷新（详见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)）。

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

- 安装器会覆盖 `<WB>/ecp-mode/` 下的钩子/准则/工具，并把旧 `settings.json` 再备份一份；钩子条目替换为最新命令。
- 已保存的会话模式状态（`ecp-mode/state/*.json`）保留不动。
- 升级后用 `python -X utf8 -B scripts/install.py status` 复核：`Install dir` 显示的版本应为新版本，且不再出现 `Update available` 一行；`interpreter` 应为 `OK`。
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
