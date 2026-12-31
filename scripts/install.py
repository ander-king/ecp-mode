#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ECP Mode installer for WorkBuddy (classic dual-channel: commands + UserPromptSubmit hook).

Usage:
    python scripts/install.py install   [--workbuddy-home DIR] [--python PATH] [--dry-run] [--force]
    python scripts/install.py uninstall [--workbuddy-home DIR] [--dry-run]
    python scripts/install.py status    [--workbuddy-home DIR]

What `install` does (all writes are local to the WorkBuddy config directory):
  1. Validates `--python` (exists and actually runs Python 3.9+) and settings.json.
  2. Refuses to overwrite same-named non-ECP commands unless `--force` is given.
  3. Copies the hook, prompt core and DOI helper into  <workbuddy-home>/ecp-mode/,
     and commands/keyan.md + commands/richang.md into <workbuddy-home>/commands/.
  4. Runs a sandboxed self-check of the installed hook with the configured Python.
     If it fails, files copied in step 3 are rolled back and nothing else is written.
  5. Only after the self-check passes: adds one UserPromptSubmit command hook to
     <workbuddy-home>/settings.json (backing up the previous settings.json first,
     keeping all other hooks intact) and writes install-manifest.json.

Safety:
  - Never edits MEMORY.md, the WorkBuddy installation directory, or any app bundle.
  - Invalid settings.json or an unusable `--python` aborts before any write.
  - `--python` is canonicalised to an absolute path before it is probed or written.
  - settings.json / install-manifest.json are written only after the self-check passed;
    if that write fails, settings.json and the copied files are rolled back.
  - Previous hook/core/tools replaced on upgrade are backed up under ecp-mode/backups/managed/.
  - Running install twice is idempotent (replaces its own previous hook entry).
  - `uninstall` removes only ECP-managed hook entries / commands and archives the rest.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK_MARKER = "ecp_mode_hook.py"
MANAGED_COMMANDS = ("keyan.md", "richang.md")
COMMAND_MARKER = "[ECP_MODE_SWITCH:"
# WorkBuddy reads hooks.*.timeout in SECONDS, not milliseconds. Verified on 5.13.2:
# the host turns the configured value into `1e3 * timeout` ms (it logs
# `[HookExecutor] spawn ... timeout=<value*1000>ms`) and defaults to 60 s when the
# key is absent; the official docs and the bundled plugin hooks.json (15 -> 15000ms)
# use seconds too. Writing 5000 here would mean 5,000 seconds, i.e. no real timeout.
HOOK_TIMEOUT_SECONDS = 10


def read_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


def now_stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def default_workbuddy_home() -> Path:
    env = os.environ.get("WORKBUDDY_CONFIG_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    return Path.home() / ".workbuddy"


def detect_indent(raw: str) -> int:
    for line in raw.splitlines()[1:]:
        stripped = line.lstrip(" ")
        if stripped and len(line) != len(stripped):
            n = len(line) - len(stripped)
            return n if 0 < n <= 8 else 2
    return 2


def load_settings(wb_home: Path):
    """Return (settings_dict, raw_text_or_None, indent). Raises ValueError on invalid JSON."""
    path = wb_home / "settings.json"
    if not path.exists():
        return {}, None, 2
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError("cannot read settings.json (%s); aborting without changes" % exc) from exc
    if not raw.strip():
        return {}, raw, 2
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("settings.json is not valid JSON (%s); aborting without changes" % exc) from exc
    if not isinstance(data, dict):
        raise ValueError("settings.json root must be a JSON object; aborting without changes")
    return data, raw, detect_indent(raw)


def write_json_atomic(path: Path, data: dict, indent: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".ecp-tmp-%d" % os.getpid())
    text = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    # Write bytes so the file always uses LF on every platform; Path.write_text
    # only gained the `newline` argument in Python 3.10, and this project
    # supports Python 3.9.
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


def backup_file(src: Path, backup_dir: Path, name: str | None = None) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / (name or ("%s.%s.bak" % (src.name, now_stamp())))
    shutil.copy2(src, dest)
    return dest


def build_hook_command(python_exe: str, hook_path: Path) -> str:
    py = (python_exe or sys.executable).strip()
    if "/" in py or "\\" in py or os.sep in py:
        py = Path(py).expanduser().as_posix()
    quoted_py = '"%s"' % py if " " in py else py
    hook_posix = Path(hook_path).as_posix()
    return '%s -X utf8 -B "%s"' % (quoted_py, hook_posix)


def _is_ecp_hook_entry(entry) -> bool:
    return isinstance(entry, dict) and HOOK_MARKER in str(entry.get("command", ""))


def extract_command_interpreter(command: str) -> str:
    """Return the executable token from a hook command such as `"C:/.../python.exe" -X utf8 -B "hook.py"`."""
    c = (command or "").strip()
    if not c:
        return ""
    if c.startswith('"'):
        end = c.find('"', 1)
        return c[1:end] if end > 0 else ""
    return c.split(None, 1)[0]


def interpreter_available(interpreter: str) -> bool:
    if not interpreter:
        return False
    looks_like_path = ("/" in interpreter or "\\" in interpreter or os.sep in interpreter)
    if looks_like_path:
        return Path(interpreter).expanduser().is_file()
    return shutil.which(interpreter) is not None


def describe_hook_timeout(value) -> str:
    """Describe a hooks.*.timeout value the way WorkBuddy reads it: SECONDS (host multiplies by 1000)."""
    if value is None:
        return "not set (host default 60s)"
    if isinstance(value, bool):
        return "unrecognized value %r" % (value,)
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return "unrecognized value %r" % (value,)
    if not math.isfinite(seconds) or seconds < 0:
        return "unrecognized value %r" % (value,)
    text = "%gs (host applies x1000 -> %dms)" % (seconds, int(round(seconds * 1000)))
    if seconds > 300:
        text += ("; unusually large for a prompt hook (unit is seconds) -- legacy ms-style value? "
                 "re-run install to set %ds" % HOOK_TIMEOUT_SECONDS)
    return text


PYTHON_PROBE_CODE = "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 2)"
PYTHON_PROBE_TIMEOUT = 15


def python_executable_problem(python_exe: str) -> str:
    """Return an error message when --python is not a runnable Python 3.9+ interpreter, else ''."""
    py = (python_exe or "").strip()
    if not py:
        return "empty --python value"
    looks_like_path = ("/" in py or "\\" in py or os.sep in py)
    if looks_like_path:
        expanded = Path(py).expanduser()
        if not expanded.is_file():
            return "Python interpreter not found: %s" % py
        runnable = str(expanded)
    else:
        found = shutil.which(py)
        if found is None:
            return "Python interpreter not found on PATH: %s" % py
        runnable = found

    # Existence is not enough: the path may be a placeholder, a broken shim or a
    # different executable entirely, which would make the installed hook fail silently.
    try:
        cp = subprocess.run(
            [runnable, "-c", PYTHON_PROBE_CODE],
            capture_output=True,
            timeout=PYTHON_PROBE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return "%s is not a usable Python 3.9+ interpreter (probe timed out after %ds)" % (
            py, PYTHON_PROBE_TIMEOUT)
    except OSError as exc:
        return "%s is not a usable Python 3.9+ interpreter (cannot start it: %s)" % (py, exc)
    if cp.returncode != 0:
        detail = (cp.stderr or b"").decode("utf-8", errors="replace").strip().splitlines()
        suffix = " (probe exit code %d%s)" % (
            cp.returncode, ": " + detail[-1][:200] if detail else "")
        return "%s is not a usable Python 3.9+ interpreter%s" % (py, suffix)
    return ""


def resolve_interpreter(python_exe: str) -> str:
    """Canonicalise --python into the absolute path that gets written to settings.json.

    Without this, `..\\..\\python.exe` or `~/python.exe` would be probed successfully
    (relative to the installer's cwd / after expanduser) yet stored verbatim in the
    hook command, so the host -- which does not run hooks from the same cwd -- would
    fail to start the interpreter. Does not check that the result exists.
    """
    py = (python_exe or "").strip()
    if not py:
        return ""
    looks_like_path = ("/" in py or "\\" in py or os.sep in py)
    if looks_like_path:
        return str(Path(py).expanduser().resolve())
    found = shutil.which(py)
    if found:
        return str(Path(found).resolve())
    return py


def strip_ecp_hook_entries(ups_list):
    """Return (new_list, removed_count) preserving every non-ECP hook entry."""
    new_list = []
    removed = 0
    for group in ups_list:
        if isinstance(group, dict) and isinstance(group.get("hooks"), list):
            kept = [h for h in group["hooks"] if not _is_ecp_hook_entry(h)]
            removed += len(group["hooks"]) - len(kept)
            if kept:
                g = dict(group)
                g["hooks"] = kept
                new_list.append(g)
        else:
            new_list.append(group)
    return new_list, removed


def add_ecp_hook(settings: dict, command: str) -> int:
    hooks = settings.get("hooks")
    if hooks is None:
        hooks = {}
        settings["hooks"] = hooks
    if not isinstance(hooks, dict):
        raise ValueError("settings.json `hooks` must be a JSON object")
    ups = hooks.get("UserPromptSubmit")
    if ups is None:
        ups = []
    if not isinstance(ups, list):
        raise ValueError("settings.json `hooks.UserPromptSubmit` must be a list")
    new_list, removed = strip_ecp_hook_entries(ups)
    new_list.append({"hooks": [{"type": "command", "command": command, "timeout": HOOK_TIMEOUT_SECONDS}]})
    hooks["UserPromptSubmit"] = new_list
    return removed


def remove_ecp_hook(settings: dict) -> int:
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return 0
    ups = hooks.get("UserPromptSubmit")
    if not isinstance(ups, list):
        return 0
    new_list, removed = strip_ecp_hook_entries(ups)
    if new_list:
        hooks["UserPromptSubmit"] = new_list
    else:
        hooks.pop("UserPromptSubmit", None)
    if not hooks:
        settings.pop("hooks", None)
    return removed


def runtime_selfcheck(hook_path: Path, core_path: Path, python_exe: str) -> list[str]:
    """Run the installed hook in a throwaway state dir and verify the research/daily cycle.

    The hook is launched with `python_exe` -- the very interpreter written into the
    hook command in settings.json -- so the self-check also proves that interpreter works.
    """
    notes = []
    interpreter = (python_exe or "").strip() or sys.executable
    if "/" in interpreter or "\\" in interpreter or os.sep in interpreter:
        interpreter = str(Path(interpreter).expanduser())
    with tempfile.TemporaryDirectory(prefix="ecp_install_selfcheck_") as td:
        env = dict(os.environ)
        env["ECP_MODE_STATE_DIR"] = td
        env["ECP_MODE_CORE_FILE"] = str(core_path)
        env["ECP_MODE_DEBUG"] = "0"

        def run_hook(payload: dict) -> dict:
            cp = subprocess.run(
                [interpreter, "-X", "utf8", "-B", str(hook_path)],
                input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                capture_output=True,
                timeout=20,
                env=env,
            )
            if cp.returncode != 0:
                detail = (cp.stderr or b"").decode("utf-8", errors="replace").strip()
                raise RuntimeError("hook exited with code %d%s" % (
                    cp.returncode, (": " + detail[-300:]) if detail else ""))
            if cp.stderr:
                raise RuntimeError("hook wrote to stderr: %r" % cp.stderr[:200])
            return json.loads(cp.stdout.decode("ascii"))

        r1 = run_hook({"session_id": "install-selfcheck", "prompt": "/keyan"})
        ctx1 = r1.get("hookSpecificOutput", {}).get("additionalContext", "")
        if "<ecp_research_mode>" not in ctx1:
            raise RuntimeError("self-check: /keyan did not inject the ECP core")
        r2 = run_hook({"session_id": "install-selfcheck", "prompt": "analyse this dataset"})
        ctx2 = r2.get("hookSpecificOutput", {}).get("additionalContext", "")
        if "科研模式" not in ctx2:
            raise RuntimeError("self-check: follow-up turn did not inherit research mode")
        r3 = run_hook({"session_id": "install-selfcheck", "prompt": "/richang"})
        ctx3 = r3.get("hookSpecificOutput", {}).get("additionalContext", "")
        if "日常模式" not in ctx3:
            raise RuntimeError("self-check: /richang did not reset to daily mode")
        r4 = run_hook({"session_id": "install-selfcheck", "prompt": "plain message"})
        if r4.get("hookSpecificOutput", {}).get("additionalContext"):
            raise RuntimeError("self-check: daily plain message must not inject context")
        notes.append("hook runtime self-check passed (switch, inherit, reset, daily passthrough)")
    return notes


def copy_source_files(wb_home: Path, target: Path, backup_dir: Path, dry_run: bool) -> list[str]:
    actions = []
    copies = [
        (ROOT / "hooks" / "ecp_mode_hook.py", target / "hooks" / "ecp_mode_hook.py"),
        (ROOT / "core" / "ecp-research-core.md", target / "core" / "ecp-research-core.md"),
        (ROOT / "tools" / "verify_doi.py", target / "tools" / "verify_doi.py"),
    ]
    for src, dst in copies:
        if not src.is_file():
            raise FileNotFoundError("missing repository file: %s" % src)
        if dst.exists() and dst.read_bytes() == src.read_bytes():
            actions.append("unchanged %s" % dst)
            continue
        actions.append("copy %s -> %s" % (src.relative_to(ROOT), dst))
        if not dry_run:
            if dst.exists():
                # Keep the previous version of a managed file before replacing it.
                backup_file(dst, backup_dir / "managed")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())

    commands_dir = wb_home / "commands"
    for name in MANAGED_COMMANDS:
        src = ROOT / "commands" / name
        dst = commands_dir / name
        if not src.is_file():
            raise FileNotFoundError("missing repository file: %s" % src)
        if dst.exists():
            old = dst.read_bytes()
            new = src.read_bytes()
            if old == new:
                actions.append("unchanged %s" % dst)
                continue
            actions.append("backup+overwrite %s" % dst)
            if not dry_run:
                backup_file(dst, backup_dir / "commands")
                dst.write_bytes(new)
        else:
            actions.append("copy commands/%s -> %s" % (name, dst))
            if not dry_run:
                commands_dir.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
    return actions


def find_command_conflicts(wb_home: Path) -> list[Path]:
    """Return command files in <wb_home>/commands that belong to the user, not to ECP.

    A managed command name is considered a conflict when the file already exists,
    its text carries no ECP_MODE_SWITCH marker, and its bytes differ from the
    repository template (i.e. it is a user-authored command with the same name).
    Files identical to our template or already ECP-managed are never conflicts.
    """
    conflicts = []
    commands_dir = Path(wb_home) / "commands"
    for name in MANAGED_COMMANDS:
        dst = commands_dir / name
        if not dst.exists():
            continue
        try:
            old_bytes = dst.read_bytes()
        except OSError:
            old_bytes = None
        if old_bytes is not None:
            if COMMAND_MARKER in old_bytes.decode("utf-8", errors="replace"):
                continue
            try:
                src = ROOT / "commands" / name
                if src.is_file() and old_bytes == src.read_bytes():
                    continue
            except OSError:
                pass
        conflicts.append(dst)
    return conflicts


def install_snapshot_paths(wb_home: Path, target: Path) -> list[Path]:
    """The five files `install` may create or overwrite before settings.json is touched."""
    return [
        target / "hooks" / "ecp_mode_hook.py",
        target / "core" / "ecp-research-core.md",
        target / "tools" / "verify_doi.py",
        wb_home / "commands" / "keyan.md",
        wb_home / "commands" / "richang.md",
    ]


def _snapshot_files(paths) -> dict:
    """Map each path to its current bytes, or None when the file does not exist yet.

    A path that exists but cannot be read (or is not a regular file) raises OSError
    instead of being recorded as None: treating an unreadable pre-existing file as
    "absent" would make a rollback delete data that was there before the install.
    """
    snapshot = {}
    for p in paths:
        p = Path(p)
        if not p.exists() and not p.is_symlink():
            snapshot[p] = None
            continue
        snapshot[p] = p.read_bytes()  # may raise OSError -> caller aborts before any copy
    return snapshot


def _existing_dirs(paths, stop: Path) -> set:
    """Directories that already existed before the install started (never removed on rollback)."""
    keep = set()
    starts = [Path(stop)] + [Path(p).parent for p in paths]
    for start in starts:
        cur = start
        while True:
            if cur.is_dir():
                keep.add(cur)
            if cur.parent == cur:
                break
            cur = cur.parent
    return keep


def _restore_files(snapshot: dict, keep_dirs=()) -> None:
    """Best-effort rollback of `_snapshot_files`: restore old bytes, delete files we created.

    Directories in `keep_dirs` (anything that existed before the install) are never
    removed; directories created by the failed install are only removed via rmdir
    when they are empty. Backups under ecp-mode/backups are deliberately left alone.
    Every error is swallowed: rollback must never mask the original failure.
    """
    keep = {Path(d) for d in keep_dirs}
    emptied = []
    for p, data in snapshot.items():
        p = Path(p)
        try:
            if data is None:
                if p.is_file() or p.is_symlink():
                    p.unlink()
                emptied.append(p.parent)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
        except OSError:
            pass
    for d in sorted(set(emptied), key=lambda x: len(x.parts), reverse=True):
        cur = d
        while True:
            if cur in keep or cur.parent == cur:
                break
            try:
                cur.rmdir()  # fails (and we stop) when the directory is not empty
            except OSError:
                break
            cur = cur.parent
    return None


def _cleanup_atomic_temps(*folders_and_names) -> None:
    """Remove leftover `.<name>.ecp-tmp-*` files from failed atomic writes (best effort)."""
    for folder, name in folders_and_names:
        try:
            candidates = list(Path(folder).glob("." + name + ".ecp-tmp-*"))
        except OSError:
            continue
        for tmp in candidates:
            try:
                if tmp.is_file() or tmp.is_symlink():
                    tmp.unlink()
            except OSError:
                pass


def _rollback_after_write_failure(
    settings_path: Path,
    settings_existed: bool,
    settings_before,
    manifest_path: Path,
    manifest_existed: bool,
    snapshot: dict,
    keep_dirs,
) -> None:
    """Best-effort undo when writing settings.json / install-manifest.json failed.

    Puts settings.json back to its original bytes (or removes it when this run
    created it), drops a manifest created by this run, clears leftover atomic-write
    temp files, then rolls the five copied files back. Backups are kept; every
    error is swallowed so the caller can still report the original failure.
    """
    try:
        if settings_existed and settings_before is not None:
            settings_path.write_bytes(settings_before)
        elif not settings_existed and settings_path.exists():
            settings_path.unlink()
    except OSError:
        pass
    try:
        if not manifest_existed and manifest_path.is_file():
            manifest_path.unlink()
    except OSError:
        pass
    _cleanup_atomic_temps(
        (settings_path.parent, settings_path.name),
        (manifest_path.parent, manifest_path.name),
    )
    _restore_files(snapshot, keep_dirs)
    return None


def cmd_install(args) -> int:
    wb_home = Path(args.workbuddy_home).expanduser().resolve()
    target = wb_home / "ecp-mode"
    backup_dir = target / "backups"
    hook_dst = target / "hooks" / "ecp_mode_hook.py"
    core_dst = target / "core" / "ecp-research-core.md"
    force = bool(getattr(args, "force", False))

    # 1. Canonicalise --python first: probe, hook command, self-check, manifest and the
    #    dry-run plan must all reference the very same absolute interpreter path, so the
    #    stored command keeps working no matter which cwd the host launches hooks from.
    python_exe = resolve_interpreter(args.python)

    # The interpreter written into settings.json must exist AND actually run Python 3.9+.
    py_problem = python_executable_problem(python_exe)
    if py_problem:
        print("[ERROR] %s; nothing was written." % py_problem, file=sys.stderr)
        return 1

    # 2. Existing settings.json must be valid before anything is touched.
    try:
        settings, raw, indent = load_settings(wb_home)
    except ValueError as exc:
        print("[ERROR] %s" % exc, file=sys.stderr)
        return 1

    command = build_hook_command(python_exe, hook_dst)
    new_settings = copy.deepcopy(settings)
    try:
        removed = add_ecp_hook(new_settings, command)
    except ValueError as exc:
        print("[ERROR] %s" % exc, file=sys.stderr)
        return 1

    # 3. Same-named commands that are not ours are never overwritten silently.
    conflicts = find_command_conflicts(wb_home)
    if conflicts and not force:
        print("[ERROR] refusing to overwrite non-ECP command file(s): %s; "
              "re-run with --force to back up and overwrite." % ", ".join(str(p) for p in conflicts),
              file=sys.stderr)
        return 1

    print("[ECP] WorkBuddy config dir: %s" % wb_home)
    print("[ECP] target install dir  : %s" % target)
    print("[ECP] hook command        : %s" % command)
    if removed:
        print("[ECP] replacing %d previous ECP hook entry(ies)" % removed)
    if conflicts:
        print("[ECP] --force: will back up and overwrite non-ECP command file(s): %s"
              % ", ".join(str(p) for p in conflicts))

    # 4. Dry run: print the real plan (copy_source_files must not write in dry-run mode).
    if args.dry_run:
        try:
            planned = copy_source_files(wb_home, target, backup_dir, dry_run=True)
        except OSError as exc:
            print("[ERROR] failed to plan file copies: %s" % exc, file=sys.stderr)
            return 1
        for action in planned:
            print("[dry-run] would: %s" % action)
        if new_settings != settings or raw is None:
            print("[dry-run] would: update settings.json (+1 UserPromptSubmit hook)")
        else:
            print("[dry-run] would: keep settings.json unchanged (already up to date)")
        print("[dry-run] would: write install-manifest.json")
        print("[dry-run] would: run hook self-check with %s" % python_exe)
        print("[dry-run] no files written.")
        return 0

    # 5. Copy files, snapshotting them first so a failed self-check can be rolled back.
    snapshot_paths = install_snapshot_paths(wb_home, target)
    try:
        snapshot = _snapshot_files(snapshot_paths)
    except OSError as exc:
        print("[ERROR] cannot read existing file for rollback snapshot: %s; nothing was written." % exc,
              file=sys.stderr)
        return 1
    keep_dirs = _existing_dirs(snapshot_paths, wb_home)

    try:
        actions = copy_source_files(wb_home, target, backup_dir, dry_run=False)
    except OSError as exc:
        _restore_files(snapshot, keep_dirs)
        print("[ERROR] failed to copy files: %s (partial copies rolled back; settings.json unchanged)"
              % exc, file=sys.stderr)
        return 1
    for action in actions:
        print("  - %s" % action)

    # 6. Self-check with the configured interpreter BEFORE settings.json / manifest are written.
    try:
        notes = runtime_selfcheck(hook_dst, core_dst, python_exe)
    except Exception as exc:  # noqa: BLE001
        _restore_files(snapshot, keep_dirs)
        print("[ERROR] installed hook failed self-check: %s "
              "(copied files rolled back; settings.json unchanged)" % exc, file=sys.stderr)
        return 1

    # 7. Self-check passed: now (and only now) register the hook and write the manifest.
    settings_path = wb_home / "settings.json"
    settings_existed = settings_path.exists()
    try:
        settings_before = settings_path.read_bytes() if settings_existed else None
    except OSError as exc:
        _restore_files(snapshot, keep_dirs)
        print("[ERROR] cannot read existing settings.json for the rollback snapshot: %s "
              "(copied files rolled back; nothing was registered)" % exc, file=sys.stderr)
        return 1
    manifest_path = target / "install-manifest.json"
    manifest_existed = manifest_path.exists()

    try:
        if new_settings != settings or raw is None:
            if settings_existed:
                b = backup_file(settings_path, backup_dir / "settings")
                print("  - backed up settings.json -> %s" % b)
            write_json_atomic(settings_path, new_settings, indent)
            print("  - updated %s (+1 UserPromptSubmit hook)" % settings_path)
        else:
            print("  - settings.json already up to date (no rewrite)")

        manifest = {
            "name": "ecp-mode",
            "version": read_version(),
            "installed_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "workbuddy_home": str(wb_home),
            "python": python_exe,
            "hook_command": command,
            "files": [
                "ecp-mode/hooks/ecp_mode_hook.py",
                "ecp-mode/core/ecp-research-core.md",
                "ecp-mode/tools/verify_doi.py",
                "ecp-mode/install-manifest.json",
                "commands/keyan.md",
                "commands/richang.md",
            ],
        }
        write_json_atomic(manifest_path, manifest, 2)
    except OSError as exc:
        _rollback_after_write_failure(
            settings_path, settings_existed, settings_before,
            manifest_path, manifest_existed,
            snapshot, keep_dirs,
        )
        print("[ERROR] failed while writing settings.json/install-manifest.json: %s "
              "(settings.json and copied files rolled back; nothing was registered)" % exc,
              file=sys.stderr)
        return 1

    for note in notes:
        print("  - %s" % note)

    print("")
    print("[OK] ECP Mode v%s installed." % read_version())
    print("Next steps:")
    print("  1. Open a NEW chat in WorkBuddy and pick Craft mode at the top (so Bash/Write tools are available).")
    print("  2. Type /keyan  (or click 'keyan' in the / menu) to enter research mode.")
    print("  3. Type /richang to return to daily mode.")
    print("  If the / menu does not show keyan/richang yet, fully quit and restart WorkBuddy once.")
    print("  Rollback: python scripts/install.py uninstall")
    return 0


def cmd_uninstall(args) -> int:
    wb_home = Path(args.workbuddy_home).expanduser().resolve()
    target = wb_home / "ecp-mode"
    commands_dir = wb_home / "commands"
    stamp = now_stamp()
    archive = wb_home / ("ecp-mode.uninstalled-%s" % stamp)
    backup_dir = (target / "backups") if target.exists() else (wb_home / "ecp-mode-backups")

    try:
        settings, raw, indent = load_settings(wb_home)
    except ValueError as exc:
        print("[ERROR] %s" % exc, file=sys.stderr)
        return 1

    new_settings = copy.deepcopy(settings)
    removed_hooks = remove_ecp_hook(new_settings)
    cmd_plan = []
    for name in MANAGED_COMMANDS:
        dst = commands_dir / name
        if not dst.exists():
            continue
        try:
            text = dst.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print("[warn] cannot read %s: %s; leaving it untouched" % (dst, exc))
            continue
        if COMMAND_MARKER in text:
            cmd_plan.append(dst)
        else:
            print("[warn] %s was modified and is not ECP-managed anymore; leaving it untouched" % dst)

    print("[ECP] WorkBuddy config dir: %s" % wb_home)
    print("[ECP] hook entries to remove: %d" % removed_hooks)
    for dst in cmd_plan:
        print("[ECP] managed command to remove: %s" % dst)
    if not removed_hooks and not cmd_plan and not target.exists():
        print("[ECP] nothing to uninstall.")
        return 0
    if args.dry_run:
        print("[dry-run] no files changed.")
        return 0

    if removed_hooks and (wb_home / "settings.json").exists():
        try:
            b = backup_file(wb_home / "settings.json", backup_dir / "settings")
            print("  - backed up settings.json -> %s" % b)
        except OSError as exc:
            print("[ERROR] cannot back up settings.json: %s" % exc, file=sys.stderr)
            return 1
        write_json_atomic(wb_home / "settings.json", new_settings, indent)
        print("  - removed ECP hook from settings.json")

    for dst in cmd_plan:
        try:
            backup_file(dst, backup_dir / "commands")
            dst.unlink()
            print("  - removed managed command %s" % dst)
        except OSError as exc:
            print("[warn] could not remove %s: %s" % (dst, exc))

    if target.exists():
        try:
            os.replace(str(target), str(archive))
            print("  - archived install dir -> %s" % archive)
        except OSError as exc:
            print("[warn] could not archive %s: %s" % (target, exc))

    print("[OK] ECP Mode uninstalled. Restart WorkBuddy if the slash menu still shows keyan/richang.")
    return 0


def cmd_status(args) -> int:
    wb_home = Path(args.workbuddy_home).expanduser().resolve()
    target = wb_home / "ecp-mode"
    ok = True
    print("WorkBuddy config dir : %s" % wb_home)

    manifest = target / "install-manifest.json"
    if manifest.is_file():
        try:
            meta = json.loads(manifest.read_text(encoding="utf-8"))
            print("Install dir          : %s (v%s, installed %s)" % (
                target, meta.get("version", "?"), meta.get("installed_at", "?")))
            installed_version = str(meta.get("version") or "")
            if installed_version and installed_version != read_version():
                print("Update available     : installed v%s, repository is v%s (re-run install to refresh)" % (
                    installed_version, read_version()))
        except Exception:
            print("Install dir          : %s (manifest unreadable)" % target)
            ok = False
    else:
        print("Install dir          : %s (not installed)" % target)
        ok = False

    for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py"):
        exists = (target / rel).is_file()
        print("File %-32s: %s" % (rel, "OK" if exists else "MISSING"))
        ok = ok and exists

    try:
        settings, _raw, _indent = load_settings(wb_home)
        ups = (settings.get("hooks") or {}).get("UserPromptSubmit") if isinstance(settings.get("hooks"), dict) else None
        ecp_entries = []
        if isinstance(ups, list):
            for group in ups:
                if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                    for h in group["hooks"]:
                        if _is_ecp_hook_entry(h):
                            ecp_entries.append(h)
        print("Hook registered      : %s (%d entry)" % ("YES" if ecp_entries else "NO", len(ecp_entries)))
        for entry in ecp_entries:
            c = str(entry.get("command", ""))
            print("  command            : %s" % c)
            interp = extract_command_interpreter(c)
            interp_ok = interpreter_available(interp)
            print("  interpreter        : %s (%s)" % (interp or "?", "OK" if interp_ok else "MISSING"))
            print("  timeout            : %s" % describe_hook_timeout(entry.get("timeout")))
            ok = ok and interp_ok
        ok = ok and len(ecp_entries) == 1
    except ValueError as exc:
        print("Hook registered      : NO (settings.json invalid: %s)" % exc)
        ok = False

    for name in MANAGED_COMMANDS:
        p = wb_home / "commands" / name
        exists = p.is_file() and COMMAND_MARKER in p.read_text(encoding="utf-8", errors="replace")
        print("Command %-12s : %s" % ("/" + name[:-3], "OK" if exists else "MISSING"))
        ok = ok and exists

    state_dir = target / "state"
    n_state = len(list(state_dir.glob("*.json"))) if state_dir.is_dir() else 0
    print("Session state files  : %d (%s)" % (n_state, state_dir))
    print("Overall              : %s" % ("INSTALLED" if ok else "NOT READY"))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ecp-mode",
        description="ECP Mode installer for WorkBuddy (research / daily dual mode)",
    )
    parser.add_argument("--version", action="version", version="ecp-mode " + read_version())
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workbuddy-home", default=str(default_workbuddy_home()),
                        help="WorkBuddy config dir (default: $WORKBUDDY_CONFIG_DIR or ~/.workbuddy)")
    common.add_argument("--dry-run", action="store_true", help="show what would happen without writing")

    p_install = sub.add_parser("install", parents=[common], help="install hook, commands and prompt core")
    p_install.add_argument("--python", default=sys.executable,
                           help="Python 3.9+ interpreter written into the hook command (default: current interpreter); "
                                "resolved to an absolute path and probed for real before anything is written")
    p_install.add_argument("--force", action="store_true",
                           help="back up and overwrite existing non-ECP commands/keyan.md or richang.md "
                                "(default: refuse and write nothing)")
    p_install.set_defaults(func=cmd_install)

    p_uninstall = sub.add_parser("uninstall", parents=[common], help="remove ECP hooks/commands and archive the install")
    p_uninstall.set_defaults(func=cmd_uninstall)

    p_status = sub.add_parser("status", parents=[common], help="show installation status")
    p_status.set_defaults(func=cmd_status)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except OSError as exc:
        print("[ERROR] %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
