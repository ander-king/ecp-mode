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

Validation happens before any write; if a write or the post-write sync_core call fails,
already-written files are rolled back to their previous contents.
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
# Matches only the version table row, never prose such as "自 ECP Mode v1.0.0 起".
COMPAT_RE = re.compile(r"(\|\s*插件版本\s*\|\s*ECP Mode v)(\d+\.\d+\.\d+)")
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
    out["docs/COMPATIBILITY.md"] = m.group(2) if m else ""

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


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _read_source(path: Path, originals: dict) -> str:
    """Read *path* as UTF-8 text, remembering its exact original bytes."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError("cannot read %s: %s" % (_rel(path), exc))
    originals[path] = raw
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("cannot decode %s as UTF-8: %s" % (_rel(path), exc))


def _rollback(written, adapter_original, restore_adapter: bool) -> int:
    """Restore (path, original_bytes) pairs in reverse order, plus the Mod adapter if asked.

    Returns how many files were restored successfully; individual failures are reported
    as warnings on stderr and never mask the original error.
    """
    restored = 0
    for path, original in reversed(written):
        try:
            path.write_bytes(original)
            restored += 1
        except OSError as exc:
            print("WARNING: rollback could not restore %s: %s" % (_rel(path), exc), file=sys.stderr)
    if restore_adapter:
        try:
            if adapter_original is None:
                if ADAPTER_FILE.exists():
                    ADAPTER_FILE.unlink()
            elif not ADAPTER_FILE.exists() or ADAPTER_FILE.read_bytes() != adapter_original:
                ADAPTER_FILE.write_bytes(adapter_original)
            restored += 1
        except OSError as exc:
            print("WARNING: rollback could not restore %s: %s" % (_rel(ADAPTER_FILE), exc), file=sys.stderr)
    return restored


def bump(new_version: str) -> int:
    if not SEMVER_RE.match(new_version):
        print("Invalid version %r (expected X.Y.Z)" % new_version, file=sys.stderr)
        return 1

    # ---- Phase 1: read, parse and validate every input; nothing is written yet ----
    originals = {}
    try:
        current = _read_source(VERSION_FILE, originals).strip()

        mkt_text = _read_source(MARKETPLACE_FILE, originals)
        try:
            mkt = json.loads(mkt_text)
        except ValueError as exc:
            raise ValueError("invalid JSON in %s: %s" % (_rel(MARKETPLACE_FILE), exc))
        if not isinstance(mkt, dict):
            raise ValueError("invalid %s: top-level JSON value is not an object" % _rel(MARKETPLACE_FILE))

        plugin_text = _read_source(PLUGIN_FILE, originals)
        try:
            plugin = json.loads(plugin_text)
        except ValueError as exc:
            raise ValueError("invalid JSON in %s: %s" % (_rel(PLUGIN_FILE), exc))
        if not isinstance(plugin, dict):
            raise ValueError("invalid %s: top-level JSON value is not an object" % _rel(PLUGIN_FILE))
    except ValueError as exc:
        print("ERROR: %s (nothing was written)" % exc, file=sys.stderr)
        return 1

    compat_text = None
    try:
        compat_text = _read_source(COMPAT_FILE, originals)
    except ValueError as exc:
        print("ERROR: %s (nothing was written)" % exc, file=sys.stderr)
        return 1

    try:
        metadata = mkt.get("metadata")
        if metadata is None and "metadata" not in mkt:
            metadata = {}
            mkt["metadata"] = metadata
        if not isinstance(metadata, dict):
            raise ValueError("`metadata` is not an object")
        metadata["version"] = new_version

        plugins = mkt.get("plugins", [])
        if not isinstance(plugins, list):
            raise ValueError("`plugins` is not a list")
        ecp_entries = []
        for p in plugins:
            if not isinstance(p, dict):
                raise ValueError("`plugins` contains a non-object entry")
            if p.get("name") == "ecp-mode":
                ecp_entries.append(p)
        if not ecp_entries:
            raise ValueError(
                "invalid %s: no plugins[] entry with name == \"ecp-mode\"" % _rel(MARKETPLACE_FILE)
            )
        for p in ecp_entries:
            p["version"] = new_version

        plugin["version"] = new_version
    except ValueError as exc:
        print("ERROR: invalid manifest structure: %s (nothing was written)" % exc, file=sys.stderr)
        return 1

    compat_new, n = COMPAT_RE.subn(lambda m: m.group(1) + new_version, compat_text)
    if n != 1:
        if n == 0:
            print(
                "ERROR: docs/COMPATIBILITY.md has no `| 插件版本 | ECP Mode vX.Y.Z` marker to update (nothing was written)",
                file=sys.stderr,
            )
        else:
            print(
                "ERROR: docs/COMPATIBILITY.md has %d `| 插件版本 | ECP Mode vX.Y.Z` markers; expected exactly 1 (nothing was written)" % n,
                file=sys.stderr,
            )
        return 1

    # Snapshot the Mod adapter (if present) so a failed sync_core run can be undone too.
    adapter_original = None
    try:
        adapter_original = ADAPTER_FILE.read_bytes()
    except FileNotFoundError:
        adapter_original = None
    except OSError as exc:
        print("ERROR: cannot read %s: %s (nothing was written)" % (_rel(ADAPTER_FILE), exc), file=sys.stderr)
        return 1

    try:
        rendered = [
            (VERSION_FILE, (new_version + "\n").encode("utf-8"), originals[VERSION_FILE]),
            (MARKETPLACE_FILE, (json.dumps(mkt, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), originals[MARKETPLACE_FILE]),
            (PLUGIN_FILE, (json.dumps(plugin, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), originals[PLUGIN_FILE]),
            (COMPAT_FILE, compat_new.encode("utf-8"), originals[COMPAT_FILE]),
        ]
    except (TypeError, ValueError) as exc:
        print("ERROR: could not serialise new contents: %s (nothing was written)" % exc, file=sys.stderr)
        return 1

    if current == new_version:
        print("VERSION already %s; realigning the other locations." % new_version)

    # ---- Phase 2: flush in a fixed order; roll back everything on any failure ----
    written = []
    failed_path = None
    try:
        for path, payload, original in rendered:
            failed_path = path
            written.append((path, original))
            path.write_bytes(payload)
    except OSError as exc:
        restored = _rollback(written, adapter_original, restore_adapter=False)
        print("ERROR: failed while writing %s: %s" % (_rel(failed_path), exc), file=sys.stderr)
        print("Rolled back %d file(s) to their previous contents; no version record was left half-updated." % restored, file=sys.stderr)
        return 1

    try:
        cp = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(SYNC_CORE)],
            capture_output=True, text=True, encoding="utf-8",
        )
    except OSError as exc:
        restored = _rollback(written, adapter_original, restore_adapter=False)
        print("ERROR: could not run scripts/sync_core.py: %s" % exc, file=sys.stderr)
        print("Rolled back %d file(s) to their previous contents; no version record was left half-updated." % restored, file=sys.stderr)
        return 1
    if cp.stdout.strip():
        print(cp.stdout.strip())
    if cp.returncode != 0:
        if cp.stderr.strip():
            print(cp.stderr.strip(), file=sys.stderr)
        restored = _rollback(written, adapter_original, restore_adapter=True)
        print("ERROR: scripts/sync_core.py exited with code %d" % cp.returncode, file=sys.stderr)
        print("Rolled back %d file(s) to their previous contents; no version record was left half-updated." % restored, file=sys.stderr)
        return cp.returncode

    # ---- Phase 3: read everything back; if any location still disagrees, undo it all ----
    verify_error = None
    try:
        versions = recorded_versions()
    except (OSError, ValueError) as exc:
        versions = {}
        verify_error = exc
    mismatch = {k: v for k, v in versions.items() if v != new_version}
    if verify_error is not None or not versions or mismatch:
        restored = _rollback(written, adapter_original, restore_adapter=True)
        if verify_error is not None:
            print("ERROR: post-bump verification could not read back recorded versions: %s" % verify_error, file=sys.stderr)
        elif not versions:
            print("ERROR: post-bump verification found no recorded versions at all", file=sys.stderr)
        else:
            details = ", ".join("%s=%r" % (k, v) for k, v in sorted(mismatch.items()))
            print("ERROR: post-bump verification failed; locations still not at %s: %s" % (new_version, details), file=sys.stderr)
        print("Rolled back %d file(s) to their previous contents; no version record was left half-updated." % restored, file=sys.stderr)
        return 1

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
