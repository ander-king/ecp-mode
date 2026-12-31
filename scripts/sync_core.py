# -*- coding: utf-8 -*-
"""Embed core/ecp-research-core.md into the Host Mod adapter and run static checks.

Usage:
    python scripts/sync_core.py            # update plugins/ecp-mode/hooks/index.js in place
    python scripts/sync_core.py --check    # exit 1 if the adapter is out of sync

The sync step is deterministic: the adapter's ECP_CORE constant is always a pure
JSON string literal of the markdown file, so prompt edits never require touching JS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE_FILE = ROOT / "core" / "ecp-research-core.md"
VERSION_FILE = ROOT / "VERSION"
ADAPTER_FILE = ROOT / "plugins" / "ecp-mode" / "hooks" / "index.js"

FORBIDDEN_PATTERNS = [
    (r"(?:const|let|var)\s*\{[^}\n]*\}\s*=\s*\$", "destructuring $ is forbidden by the host AST gate"),
    (r"\$\.\w+\?\.", "optional chaining on $.xxx is forbidden by the host AST gate"),
]


def read_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def replace_const(js_text: str, const_name: str, new_value: str) -> str:
    """Replace `const NAME = <json string>;` on a single line, preserving the rest of the file."""
    pattern = re.compile(r"^const " + re.escape(const_name) + r" = .*;$", re.M)
    matches = pattern.findall(js_text)
    if len(matches) != 1:
        raise RuntimeError("expected exactly one single-line `const %s = ...;`, found %d" % (const_name, len(matches)))
    replacement = "const %s = %s;" % (const_name, json.dumps(new_value, ensure_ascii=False))
    return pattern.sub(lambda _m: replacement, js_text, count=1)


def static_lint(js_text: str) -> list[str]:
    problems = []
    # Full-line comments are documentation; the host gate scans real code only.
    code_only = "\n".join(line for line in js_text.splitlines() if not line.lstrip().startswith("//"))
    for pattern, message in FORBIDDEN_PATTERNS:
        if re.search(pattern, code_only):
            problems.append(message)
    # Every on(...) call must use a string literal event name.
    for m in re.finditer(r"\bon\(\s*([^,\)]+)", code_only):
        first = m.group(1).strip()
        if not (first.startswith("'") or first.startswith('"')):
            problems.append("on() event name must be a string literal, got: %s" % first[:40])
    if "<ecp_research_mode>" not in js_text:
        problems.append("ECP_CORE does not contain the <ecp_research_mode> wrapper")
    return problems


def node_syntax_check(js_text: str) -> str:
    node = os.environ.get("NODE_BIN") or shutil.which("node")
    if not node:
        return "skipped (node not found)"
    cp = subprocess.run(
        [node, "--input-type=module", "--check"],
        input=js_text.encode("utf-8"),
        capture_output=True,
        timeout=30,
    )
    if cp.returncode != 0:
        raise RuntimeError("node ESM syntax check failed:\n" + cp.stderr.decode("utf-8", "replace"))
    return "ok"


def build_adapter() -> tuple[str, str]:
    core_text = CORE_FILE.read_text(encoding="utf-8")
    js_text = ADAPTER_FILE.read_text(encoding="utf-8")
    updated = replace_const(js_text, "ECP_CORE", core_text)
    updated = replace_const(updated, "ECP_CORE_VERSION", read_version())
    return core_text, updated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="check sync state without writing")
    args = parser.parse_args()

    core_text, updated = build_adapter()
    current = ADAPTER_FILE.read_text(encoding="utf-8")
    problems = static_lint(updated)
    if problems:
        print("Static lint failed:", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        return 1

    try:
        node_status = node_syntax_check(updated)
    except Exception as exc:  # noqa: BLE001
        print(str(exc), file=sys.stderr)
        return 1

    digest = hashlib.sha256(core_text.encode("utf-8")).hexdigest()[:12]
    if args.check:
        if current != updated:
            print("OUT OF SYNC: run `python scripts/sync_core.py` (core sha256 %s)" % digest, file=sys.stderr)
            return 1
        print("In sync: core %d chars (sha256 %s), node syntax %s" % (len(core_text), digest, node_status))
        return 0

    if current == updated:
        print("Already up to date: core %d chars (sha256 %s), node syntax %s" % (len(core_text), digest, node_status))
        return 0

    tmp = ADAPTER_FILE.with_name(".sync-" + ADAPTER_FILE.name + ".tmp")
    # Write bytes to keep LF endings on all platforms and stay compatible with
    # Python 3.9 (Path.write_text gained the `newline` argument in 3.10).
    tmp.write_bytes(updated.encode("utf-8"))
    try:
        os.replace(tmp, ADAPTER_FILE)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    print("Synced %s <- core %d chars (sha256 %s), node syntax %s" % (
        ADAPTER_FILE.relative_to(ROOT), len(core_text), digest, node_status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
