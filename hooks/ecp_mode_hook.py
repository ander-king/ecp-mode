# -*- coding: utf-8 -*-
"""ECP Mode classic UserPromptSubmit hook for WorkBuddy (research / daily dual mode).

Contract (do not break):
- Never block a prompt: every code path exits with code 0 and writes nothing to stderr.
- Pure Python standard library only (fast startup, no third-party dependency).
- stdout is pure ASCII JSON (Chinese is \\uXXXX-escaped) so any Windows pipe code page works.
- Only per-session tiny JSON files are written under the state directory (atomic replace).
- Works whether the host passes the raw prompt (`/keyan`, or tight Chinese `/keyan联网…`), a wrapped
  `<user_query>` block, or an expanded markdown command template containing `[ECP_MODE_SWITCH:RESEARCH]`.
- Note: the host expands a custom command template only for `name` or `name + " "` (ASCII space).
  For `/keyan联网…` the template is NOT expanded, so the hook extracts the attached task itself
  and injects it in `<task_from_command>`; templates carry conditional hook fallback wording.
- Tolerates common single-letter typos such as `/keyang` / `/richan`, and a few explicit
  Chinese switch phrases, without matching ordinary sentences that merely mention the mode.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

RESEARCH_MARK = "ECP_MODE_SWITCH:RESEARCH"
DAILY_MARK = "ECP_MODE_SWITCH:DAILY"

RESEARCH_COMMANDS = ("/keyan", "/ecp-research")
DAILY_COMMANDS = ("/richang", "/ecp-daily", "/daily")
RESEARCH_ALIASES = ("进入科研模式", "切换到科研模式", "切到科研模式", "开启科研模式")
DAILY_ALIASES = ("切回日常模式", "切换到日常模式", "切到日常模式", "退出科研模式")

REINJECT_EVERY = 12          # re-inject the full core every N research-mode turns
STATE_SCHEMA = 2             # bumped when the per-session state layout changes
DEFAULT_STATE_TTL_DAYS = 30  # idle session state files older than this are pruned
STALE_TMP_SECONDS = 3600     # abandoned atomic-write temp files are pruned after 1h

# Characters that may immediately follow a slash command before its arguments
# (ASCII whitespace, colon, full-width space / NBSP, and common Chinese punctuation).
COMMAND_SEPARATORS = (
    " ", "\t", "\r", "\n", "\u3000", "\u00a0",
    "：", ":", "，", "。", "；", "！", "？", "、",
)
_COMMAND_SEP_SPLIT_RE = re.compile(r"[\s：:，。；！？、]+")
_MARKER_LINE_RE = re.compile(r"(?m)^[ \t]*\[ECP_MODE_SWITCH:(RESEARCH|DAILY)\][ \t]*\r?$")
_FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_FENCE_CLOSE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})[ \t]*\r?$")
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*\r?\n")


def _base_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def state_dir() -> Path:
    env_dir = os.environ.get("ECP_MODE_STATE_DIR", "").strip()
    return Path(env_dir) if env_dir else _base_dir() / "state"


def core_file() -> Path:
    env_file = os.environ.get("ECP_MODE_CORE_FILE", "").strip()
    if env_file:
        return Path(env_file)
    base = _base_dir()
    candidate = base / "core" / "ecp-research-core.md"
    if candidate.exists():
        return candidate
    return base / "ecp-research-core.md"


def emit(payload: dict) -> None:
    try:
        sys.stdout.write(json.dumps(payload, ensure_ascii=True) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def safe_session_id(raw) -> str:
    # Blank / whitespace-only ids fall back to "default" instead of a run of underscores.
    s = str(raw or "").strip()[:120]
    s = re.sub(r"[^A-Za-z0-9_-]", "_", s)
    return s or "default"


def debug_enabled() -> str:
    val = os.environ.get("ECP_MODE_DEBUG", "1").strip().lower()
    if val in ("0", "off", "false", "no"):
        return "off"
    if val in ("full", "2", "verbose"):
        return "full"
    return "meta"


def append_debug(sid: str, raw_prompt: str, user_text: str, decision: str) -> None:
    """Write a privacy-safe rolling trace (metadata only unless ECP_MODE_DEBUG=full)."""
    mode = debug_enabled()
    if mode == "off":
        return
    try:
        d = state_dir()
        d.mkdir(parents=True, exist_ok=True)
        lp = d / "hook_debug.log"
        m_ascii_cmd = re.match(r"^/[A-Za-z-]{1,24}", user_text) if user_text.startswith("/") else None
        first_token = m_ascii_cmd.group(0) if m_ascii_cmd else ""
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "sid": sid[:16],
            "raw_len": len(raw_prompt or ""),
            "decision": decision,
            "cmd": first_token,
        }
        if mode == "full":
            record["head"] = (user_text or "")[:80].replace("\n", "\\n")
        line = json.dumps(record, ensure_ascii=True) + "\n"
        if lp.exists() and lp.stat().st_size > 120_000:
            tail = lp.read_bytes()[-60_000:].decode("utf-8", errors="ignore")
            lp.write_text(tail, encoding="utf-8")
        with lp.open("a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def read_state(sid: str) -> dict:
    try:
        d = json.loads((state_dir() / f"{sid}.json").read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return {}


def write_state(sid: str, data: dict) -> None:
    try:
        d = state_dir()
        d.mkdir(parents=True, exist_ok=True)
        payload = dict(data)
        payload["v"] = STATE_SCHEMA
        payload["updated_at"] = int(time.time())
        target = d / f"{sid}.json"
        tmp = d / f".tmp-{sid}-{os.getpid()}.json"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    except Exception:
        pass


def state_ttl_seconds() -> float:
    raw = os.environ.get("ECP_MODE_STATE_TTL_DAYS", "").strip()
    if raw:
        try:
            days = float(raw)
            if 0 <= days < 36500:
                return days * 86400.0
        except ValueError:
            pass
    return DEFAULT_STATE_TTL_DAYS * 86400.0


def prune_state_dir(keep_sid: str) -> None:
    """Best-effort cleanup run on mode switches and periodic re-injection turns:
    drop idle session states and abandoned tmp files (the current session is always kept)."""
    try:
        d = state_dir()
        if not d.is_dir():
            return
        now = time.time()
        ttl = state_ttl_seconds()
        keep_name = f"{keep_sid}.json"
        for p in d.glob("*.json"):
            if p.name == keep_name or p.name.startswith("."):
                continue
            try:
                if now - p.stat().st_mtime > ttl:
                    p.unlink()
            except OSError:
                pass
        for p in d.glob(".tmp-*.json"):
            try:
                if now - p.stat().st_mtime > STALE_TMP_SECONDS:
                    p.unlink()
            except OSError:
                pass
    except Exception:
        pass


def load_core_text() -> str:
    """Return the research core text, or an empty string when it cannot be read."""
    try:
        return core_file().read_text(encoding="utf-8")
    except Exception:
        return ""


def extract_user_text(raw_prompt: str) -> str:
    """Normalize the hook prompt across unexpanded / wrapped / expanded-template forms."""
    if not raw_prompt:
        return ""
    s = raw_prompt

    # 1. Explicit mode markers from expanded markdown command templates.
    if RESEARCH_MARK in s or DAILY_MARK in s:
        return s

    # 2. <command-name>/keyan</command-name> form.
    m_cmd = re.search(r"<command-name>\s*(/[^\s<]+)\s*</command-name>", s)
    if m_cmd:
        m_args = re.search(r"<command-args>([\s\S]*?)</command-args>", s)
        args = m_args.group(1).strip() if m_args else ""
        return (m_cmd.group(1) + (" " + args if args else "")).strip()

    # 3. Last <user_query>...</user_query> block (the raw typed text before expansion).
    uq = re.findall(r"<user_query>([\s\S]*?)</user_query>", s)
    if uq:
        return uq[-1].strip()

    # 4. Strip <system-reminder> wrappers and inspect the remainder.
    cleaned = re.sub(r"<system-reminder\b[^>]*>[\s\S]*?</system-reminder>", "\n", s)
    cleaned = cleaned.strip()
    return cleaned or s.strip()


def _clean_task_args(raw: str) -> str:
    s = (raw or "").strip("".join(COMMAND_SEPARATORS))
    s = "".join(ch for ch in s if ch in ("\n", "\t") or ord(ch) >= 32).strip()
    if not s or s == "$ARGUMENTS":
        return ""
    return s[:2000]


def parse_switch_command(user_text: str, command_names):
    """Return (matched_name, attached_args) when user_text is a switch command, else None.

    Boundary policy (v1.2.0):
    - Exact `/name` or `/name` + separator (` `, `：`, `，`, `。`, full-width space, etc.).
    - Tight non-ASCII args (`/keyan联网…`, `/richang收尾`, `/keyan好`): treated as attached
      command arguments, never as a spelling typo. The host's `isCommand` only expands
      templates for `name` / `name + " "`, so the hook itself must supply these args.
    - ASCII contiguous tail: a single extra ASCII letter/digit token is tolerated as a
      typo (`/keyang`, `/keyang 建模`); longer tails (`/keyanadd`, `/keyanxy`) are rejected.
    - `/keyan/foo` and `/keyan,hi` are rejected.
    - One dropped trailing letter for names with >=6 letters (`/richan`, `/richan 继续`).
    """
    s = (user_text or "").strip()
    if not s.startswith("/"):
        return None
    s_low = s.lower()
    for name in sorted(command_names, key=len, reverse=True):
        nl = name.lower()
        if s_low == nl:
            return name, ""
        if not s_low.startswith(nl):
            continue
        rest = s[len(nl):]
        ch = rest[0]
        if ch in COMMAND_SEPARATORS:
            return name, _clean_task_args(rest)
        if ch in ("/", "\\"):
            continue
        if not ch.isascii():
            return name, _clean_task_args(rest)
        token = _COMMAND_SEP_SPLIT_RE.split(rest, maxsplit=1)[0]
        if len(token) == 1 and token.isascii() and token.isalnum():
            return name, _clean_task_args(rest[len(token):])

    first = _COMMAND_SEP_SPLIT_RE.split(s, maxsplit=1)[0].lower()
    if len(first) <= 1:
        return None
    for name in sorted(command_names, key=len, reverse=True):
        nl = name.lower()
        if len(nl) >= 7 and len(first) == len(nl) - 1 and nl.startswith(first):
            return name, _clean_task_args(s[len(first):])
    return None


def match_switch_cmd(user_text: str, command_names) -> bool:
    """True iff parse_switch_command matches (backward-compatible boolean wrapper)."""
    return parse_switch_command(user_text, command_names) is not None


def extract_command_args(prompt: str, user_text: str, command_names) -> str:
    """Extract the user's real task attached to a switch command.

    Priority:
    1. `<command-args>` immediately following `<command-name>` on the command header
       (engine `buildCommandContextTags` puts it on line 1). Never scan body prose for
       `<command-args>` examples, which would mistake documentation strings for args.
    2. Raw slash command prefix in `user_text` (covers `/keyan联网…` unexpanded inputs).

    Never mistakes template body text or an unrendered `$ARGUMENTS` literal for args.
    """
    m_cmd = re.search(
        r"<command-name>\s*([^<\s]+)\s*</command-name>([ \t]*<command-args>([\s\S]*?)</command-args>)?",
        prompt or "",
    )
    if m_cmd:
        tag_cmd = m_cmd.group(1).lower()
        known = {c.lower() for c in command_names}
        if tag_cmd in known and m_cmd.group(2):
            return _clean_task_args(m_cmd.group(3) or "")
        return ""
    s = (user_text or "").strip()
    if s.startswith("/"):
        parsed = parse_switch_command(s, command_names)
        if parsed is not None:
            return parsed[1]
    return ""


def is_chinese_alias_switch(user_text: str, aliases) -> bool:
    """Only an exact phrase or phrase followed by a colon counts (avoids '科研模式是什么' false hits)."""
    s = (user_text or "").strip()
    for a in aliases:
        if s == a or s.startswith(a + "：") or s.startswith(a + ":"):
            return True
    return False


def build_compact_anchor() -> str:
    core_path = str(core_file()).replace("\\", "/")
    return (
        "<current_mode>本会话当前为【科研模式（ECP）】（用户已显式激活，直至输入 /richang 切回）。"
        "遵循 ECP 科研准则：自动理解意图去偏并直接推进，不反问要不要开始；"
        "反套模板、关键数字脚本实算、不编造文献或 DOI；"
        "跨域仅在基线结构性受阻时触发且每轮最多 1 个子代理并做破裂点与小实验止损；"
        "多步处理优先写成一个 Python 脚本一次跑完；长任务把关键数值、阶段结论与待办落盘成进度工件，压缩或中断后先读回；关键结论做反方自检并复跑验证；正式图调用现成成图能力并亲眼看图；"
        "轻任务直接短答不套科研重流程；本地SOP/rules_lock高于外部Skill流程、按需自主用Skill只取局部方法；只在价值取舍、重大歧义、超域外推风险、安全合规 4 类边界给选项找人拍板。"
        "若上下文压缩后完整准则已不可见，先用 Read 读取 " + core_path + " 恢复全文。</current_mode>"
    )


def build_research_switch_context(task_args: str = "") -> str:
    core = load_core_text() or build_compact_anchor()
    clean_args = _clean_task_args(task_args)
    task_block = ("<task_from_command>\n" + clean_args + "\n</task_from_command>\n") if clean_args else ""
    return (
        "<current_mode>【系统模式切换确认：本会话已切入科研模式（ECP）】"
        "该切换由系统钩子直接生效并记录状态，以下准则自本轮起生效，直至用户切回日常。"
        "严禁去搜索 '/keyan' 或用户输入的任何斜杠变体本身（不要调用搜索类工具查找命令名）；"
        "若原文仍保留 '/keyan联网…' 连写命令字样或模板尾部残留 $ARGUMENTS 字面量，一律忽略它们，"
        "只把 task_from_command 标签（若本轮提供）当作用户附带任务；有任务时立即按下列科研模式准则处理该任务，"
        "未提供附带任务且无其他任务内容时只简短回复“已进入科研模式（ECP），直接发送你的任务或不成熟的想法即可”。\n"
        + task_block + core + "\n</current_mode>"
    )


def build_daily_switch_context(task_args: str = "") -> str:
    clean_args = _clean_task_args(task_args)
    if not clean_args:
        return DAILY_SWITCH_CONTEXT
    return (
        "<current_mode>【系统模式切换确认：已切回日常模式】本会话模式已由钩子重置为【日常模式】，"
        "此前历史中的 ECP 科研模式规则即刻失效，恢复用户原有的全部全局规则与流程。"
        "严禁搜索 /richang 或任何文件来查找该命令。忽略原文残留的 '/richang…' 命令前缀与 $ARGUMENTS 字面量，"
        "立即按日常规则处理以下附带任务：\n<task_from_command>\n" + clean_args + "\n</task_from_command>\n</current_mode>"
    )


DAILY_SWITCH_CONTEXT = (
    "<current_mode>【系统模式切换确认：已切回日常模式】本会话模式已由钩子重置为【日常模式】，"
    "此前历史中的 ECP 科研模式规则即刻失效，恢复用户原有的全部全局规则与流程。"
    "严禁搜索 /richang 或任何文件来查找该命令。若用户除切换外还附带了具体任务内容，立即按日常规则处理该任务；"
    "若只是单独切换模式，只简短回复“已切回日常模式，恢复原规则。”即可。</current_mode>"
)


def strip_fenced_code_blocks(text: str) -> str:
    """Replace fenced code blocks (``` or ~~~) with blank lines.

    Markers quoted inside examples/documentation must never flip the session mode.
    Unclosed fences are treated as extending to the end of the text.
    """
    if not text:
        return ""
    out = []
    fence_char = ""
    fence_len = 0
    for line in text.splitlines(keepends=True):
        if not fence_char:
            m = _FENCE_OPEN_RE.match(line)
            if m:
                fence_char = m.group(1)[0]
                fence_len = len(m.group(1))
                out.append("\n")
                continue
            out.append(line)
        else:
            m = _FENCE_CLOSE_RE.match(line.rstrip("\r\n"))
            if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len:
                fence_char = ""
                fence_len = 0
            out.append("\n")
    return "".join(out)


def detect_switch_marker(prompt: str) -> str:
    """Return 'research', 'daily' or '' for command-template mode markers.

    Only command-template contexts count:
    - Expanded slash-command messages carry <command-name>/... or <command-message>...
      tags; in that context line-anchored [ECP_MODE_SWITCH:*] lines win by position
      (so prose quoting the other marker inside the template cannot flip the switch).
    - Templates without command tags are accepted only when the marker is the very
      first non-empty body line (optionally preceded by YAML frontmatter or wrapped
      in a single <user_query> block).
    Markers quoted later in prose or inside fenced code blocks are ignored.
    """
    if not prompt:
        return ""
    text = strip_fenced_code_blocks(prompt)

    has_command_tag = bool(
        re.search(r"<command-(?:name|message)\b[^>]*>[^<]+</command-(?:name|message)>", text)
    )
    if has_command_tag:
        hits = [(m.start(), m.group(1)) for m in _MARKER_LINE_RE.finditer(text)]
        if hits:
            hits.sort()
            return "research" if hits[0][1] == "RESEARCH" else "daily"
        return ""

    body = re.sub(r"<system-reminder\b[^>]*>[\s\S]*?</system-reminder>", "\n", text).strip()
    m_uq = re.fullmatch(r"<user_query>([\s\S]*)</user_query>", body)
    if m_uq:
        body = m_uq.group(1).strip()
    body = _FRONTMATTER_RE.sub("", body, count=1)
    lines = body.splitlines()
    first_idx = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first_idx is not None:
        m = _MARKER_LINE_RE.match(lines[first_idx])
        if m:
            return "research" if m.group(1) == "RESEARCH" else "daily"
    return ""


def main() -> None:
    try:
        raw = sys.stdin.buffer.read(5_000_000).decode("utf-8", errors="replace")
    except Exception:
        raw = ""
    if not raw.strip():
        emit({"hookSpecificOutput": {}, "suppressOutput": True})
        return
    try:
        data = json.loads(raw)
    except Exception:
        emit({"hookSpecificOutput": {}, "suppressOutput": True})
        return
    if not isinstance(data, dict):
        emit({"hookSpecificOutput": {}, "suppressOutput": True})
        return

    prompt = str(data.get("prompt") or "")
    sid = safe_session_id(data.get("session_id"))
    st = read_state(sid)
    mode = st.get("mode") if st.get("mode") in ("research", "daily") else "daily"
    try:
        turns = int(st.get("turns") or 0)
    except Exception:
        turns = 0

    user_text = extract_user_text(prompt)
    marker = detect_switch_marker(prompt)

    is_daily_switch = (marker == "daily") or (
        marker != "research"
        and (
            match_switch_cmd(user_text, DAILY_COMMANDS)
            or is_chinese_alias_switch(user_text, DAILY_ALIASES)
        )
    )
    is_research_switch = (marker == "research") or (
        marker != "daily"
        and (
            match_switch_cmd(user_text, RESEARCH_COMMANDS)
            or is_chinese_alias_switch(user_text, RESEARCH_ALIASES)
        )
    )

    if is_daily_switch:
        prune_state_dir(sid)
        write_state(sid, {"mode": "daily", "turns": 0})
        append_debug(sid, prompt, user_text, "switch_daily")
        task_args = extract_command_args(prompt, user_text, DAILY_COMMANDS)
        emit({"hookSpecificOutput": {"additionalContext": build_daily_switch_context(task_args)}, "suppressOutput": True})
        return

    if is_research_switch:
        prune_state_dir(sid)
        write_state(sid, {"mode": "research", "turns": 0})
        append_debug(sid, prompt, user_text, "switch_research")
        task_args = extract_command_args(prompt, user_text, RESEARCH_COMMANDS)
        emit({"hookSpecificOutput": {"additionalContext": build_research_switch_context(task_args)}, "suppressOutput": True})
        return

    if mode == "research":
        new_turns = turns + 1
        if new_turns % REINJECT_EVERY == 0:
            # Periodic re-injection turns also sweep idle session states (current session kept).
            prune_state_dir(sid)
        write_state(sid, {"mode": "research", "turns": new_turns})
        if new_turns % REINJECT_EVERY == 0:
            core = load_core_text()
            ctx = (
                "<current_mode>【周期性重注入 ECP 科研模式完整准则，优先级说明同前】\n"
                + core
                + "\n</current_mode>"
            ) if core else build_compact_anchor()
        else:
            ctx = build_compact_anchor()
        append_debug(sid, prompt, user_text, "research_turn_%d" % new_turns)
        emit({"hookSpecificOutput": {"additionalContext": ctx}, "suppressOutput": True})
        return

    append_debug(sid, prompt, user_text, "daily_passthrough")
    emit({"hookSpecificOutput": {}, "suppressOutput": True})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        emit({"hookSpecificOutput": {}, "suppressOutput": True})
    finally:
        sys.exit(0)
