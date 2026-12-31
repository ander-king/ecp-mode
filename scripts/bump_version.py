#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bump or verify the ECP Mode version across every place it is recorded.

Usage:
    python scripts/bump_version.py 1.1.0     # update every recorded version + sync the Mod adapter
    python scripts/bump_version.py --check   # exit 1 if any recorded version differs from VERSION

Locations covered: VERSION, .codebuddy-plugin/marketplace.json (metadata + plugin entry),
plugins/ecp-mode/.codebuddy-plugin/plugin.json, docs/COMPATIBILITY.md, and the
ECP_CORE_VERSION constant in plugins/ecp-mode/hooks/index.js (via scripts/sync_core.py).
CHANGELOG.md is intentionally left for a human-written entry.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
MARKETPLACE_FILE = ROOT / ".codebuddy-plugin" / "marketplace.json"
PLUGIN_FILE = ROOT / "plugins" / "ecp-mode" / ".codebuddy-plugin" / "plugin.json"
COMPAT_FILE = ROOT / "docs" / "COMPATIBILITY.md"
SYNC_CORE = ROOT / "scripts" / "sync_core.py"
ADAPTER_FILE = ROOT / "plugins" / "ecp-mode" / "hooks" / "index.js"

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
COMPAT_RE = re.compile(r"ECP Mode v(\d+\.\d+\.\d+)")
ADAPTER_RE = re.compile(r'^const ECP_CORE_VERSION = "([^"]+)";$', re.M)


def read_current() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def recorded_versions() -> dict:
    out = {"VERSION": read_current()}

    mkt = json.loads(MARKETPLACE_FILE.read_text(encoding="utf-8"))
    out[".codebuddy-plugin/marketplace.json metadata.version"] = str((mkt.get("metadata") or {}).get("version", ""))
    for p in mkt.get("plugins", []):
        if p.get("name") == "ecp-mode":
            out[".codebuddy-plugin/marketplace.json plugins[ecp-mode].version"] = str(p.get("version", ""))

    plugin = json.loads(PLUGIN_FILE.read_text(encoding="utf-8"))
    out["plugins/ecp-mode/.codebuddy-plugin/plugin.json version"] = str(plugin.get("version", ""))

    m = COMPAT_RE.search(COMPAT_FILE.read_text(encoding="utf-8"))
    out["docs/COMPATIBILITY.md"] = m.group(1) if m else ""

    m2 = ADAPTER_RE.search(ADAPTER_FILE.read_text(encoding="utf-8"))
    out["plugins/ecp-mode/hooks/index.js ECP_CORE_VERSION"] = m2.group(1) if m2 else ""
    return out


def check() -> int:
    versions = recorded_versions()
    expected = versions["VERSION"]
    bad = {k: v for k, v in versions.items() if v != expected}
    if bad:
        print("Version mismatch (VERSION is %s):" % expected, file=sys.stderr)
        for k, v in bad.items():
            print("  - %s: %r" % (k, v), file=sys.stderr)
        print("Run `python scripts/bump_version.py %s` to realign." % expected, file=sys.stderr)
        return 1
    print("Version consistent: %s across %d locations" % (expected, len(versions)))
    return 0


def write_bytes(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def bump(new_version: str) -> int:
    if not SEMVER_RE.match(new_version):
        print("Invalid version %r (expected X.Y.Z)" % new_version, file=sys.stderr)
        return 1
    current = read_current()
    if current == new_version:
        print("VERSION already %s; realigning the other locations." % new_version)

    write_bytes(VERSION_FILE, new_version + "\n")

    mkt = json.loads(MARKETPLACE_FILE.read_text(encoding="utf-8"))
    mkt.setdefault("metadata", {})["version"] = new_version
    for p in mkt.get("plugins", []):
        if p.get("name") == "ecp-mode":
            p["version"] = new_version
    write_bytes(MARKETPLACE_FILE, json.dumps(mkt, ensure_ascii=False, indent=2) + "\n")

    plugin = json.loads(PLUGIN_FILE.read_text(encoding="utf-8"))
    plugin["version"] = new_version
    write_bytes(PLUGIN_FILE, json.dumps(plugin, ensure_ascii=False, indent=2) + "\n")

    compat = COMPAT_FILE.read_text(encoding="utf-8")
    compat_new, n = COMPAT_RE.subn("ECP Mode v" + new_version, compat)
    if n == 0:
        print("ERROR: docs/COMPATIBILITY.md has no `ECP Mode vX.Y.Z` marker to update", file=sys.stderr)
        return 1
    write_bytes(COMPAT_FILE, compat_new)

    cp = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(SYNC_CORE)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if cp.stdout.strip():
        print(cp.stdout.strip())
    if cp.returncode != 0:
        print(cp.stderr.strip(), file=sys.stderr)
        return cp.returncode
    print("Bumped %s -> %s" % (current, new_version))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", nargs="?", help="new version in X.Y.Z form")
    parser.add_argument("--check", action="store_true", help="verify every recorded version matches VERSION")
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if not args.version:
        parser.error("provide a version (X.Y.Z) or --check")
    return bump(args.version)


if __name__ == "__main__":
    raise SystemExit(main())
