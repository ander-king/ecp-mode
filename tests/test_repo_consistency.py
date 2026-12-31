# -*- coding: utf-8 -*-
"""Repository consistency and privacy checks (run on every CI build)."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_SUFFIXES = {".md", ".py", ".js", ".mjs", ".json", ".yml", ".yaml", ".txt", ".toml"}
# Personal / machine-specific strings that must never leak into the public repo.
FORBIDDEN = [
    "lenovo",
    "WorkBuddyLocalMarket",
    "\u3010\u6570\u6a21\u8d44\u4ea7\u5e93\u3011",  # 【数模资产库】
    "C:/Users/",
    "C:\\Users\\",
    "D:/【",
]


class TestRepoConsistency(unittest.TestCase):
    def test_version_and_manifests_are_consistent(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")

        mkt = json.loads((ROOT / ".codebuddy-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(mkt["metadata"]["version"], version)
        names = [p["name"] for p in mkt["plugins"]]
        self.assertIn("ecp-mode", names)
        entry = [p for p in mkt["plugins"] if p["name"] == "ecp-mode"][0]
        self.assertEqual(entry["version"], version)
        src = (ROOT / entry["source"]).resolve()
        self.assertTrue(src.is_dir(), "marketplace source dir missing: %s" % src)

        plugin = json.loads((src / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "ecp-mode")
        self.assertEqual(plugin["version"], version)
        hooks = json.loads((src / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertEqual(hooks["modules"], ["./index.js"])

    def test_commands_and_core_assets_exist(self):
        core = (ROOT / "core" / "ecp-research-core.md").read_text(encoding="utf-8")
        self.assertTrue(core.startswith("<ecp_research_mode>"))
        self.assertTrue(core.rstrip().endswith("</ecp_research_mode>"))
        for name, marker, desc in (
            ("keyan.md", "[ECP_MODE_SWITCH:RESEARCH]", "切换到科研模式"),
            ("richang.md", "[ECP_MODE_SWITCH:DAILY]", "切回日常模式"),
        ):
            text = (ROOT / "commands" / name).read_text(encoding="utf-8")
            self.assertIn(marker, text)
            self.assertIn("$ARGUMENTS", text)
            self.assertIn(desc, text.split("---")[1])
        for p in ("ecp-core-prompt.zh.md", "ecp-mini-prompt.zh.md", "ecp-modules.zh.md", "ecp-exoskeleton-agents.zh.md"):
            self.assertTrue((ROOT / "prompts" / p).is_file(), p)

    def test_core_embedded_in_mod_adapter_is_in_sync(self):
        cp = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts" / "sync_core.py"), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

    def test_bump_version_check_passes(self):
        cp = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts" / "bump_version.py"), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("Version consistent", cp.stdout)

    def test_mod_adapter_is_valid_esm(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        js = (ROOT / "plugins" / "ecp-mode" / "hooks" / "index.js").read_text(encoding="utf-8")
        cp = subprocess.run(
            [node, "--input-type=module", "--check"],
            input=js.encode("utf-8"),
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(cp.returncode, 0, cp.stderr.decode("utf-8", "replace"))
        self.assertNotIn('const ECP_CORE = "";', js)

    def test_no_personal_absolute_paths_leak(self):
        offenders = []
        me = Path(__file__).resolve()
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            if ".git" in path.parts or path.resolve() == me:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for token in FORBIDDEN:
                if token in text:
                    offenders.append("%s contains %r" % (path.relative_to(ROOT), token))
        self.assertEqual(offenders, [])

    def test_verify_doi_cli_help(self):
        cp = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(ROOT / "tools" / "verify_doi.py"), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("verify-doi", cp.stdout)


if __name__ == "__main__":
    unittest.main()
