# -*- coding: utf-8 -*-
"""Repository consistency and privacy checks (run on every CI build)."""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_SUFFIXES = {".md", ".py", ".js", ".mjs", ".json", ".yml", ".yaml", ".txt", ".toml"}
# Personal / machine-specific strings that must never leak into the public repo.
FORBIDDEN = [
    "lenovo",
    "WorkBuddyLocalMarket",
    "WorkBuddyHome",
    "\u3010\u6570\u6a21\u8d44\u4ea7\u5e93\u3011",  # 【数模资产库】
    "C:/Users/",
    "C:\\Users\\",
    "D:/【",
]
# Drive-letter paths into personal profile/app folders, regardless of drive letter or case.
FORBIDDEN_RE = [
    re.compile(r"(?i)\b[A-Z]:[\\/](?:Users|WorkBuddy)[\\/]"),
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

    def test_core_prompt_stays_within_size_budget(self):
        """Budget gate against rule bloat: the runtime core must stay compact and keep every invariant."""
        core = (ROOT / "core" / "ecp-research-core.md").read_text(encoding="utf-8")
        self.assertLessEqual(
            len(core),
            4400,
            "core prompt grew beyond its 4400-char budget (%d chars): trim or move detail into prompts/ modules" % len(core),
        )
        for phrase in (
            "反幻觉",
            "来源与置信度解耦",
            "数字可复算",
            "环境与安全",
            "证据缺口诚实",
            "外部化工作记忆",
            "验证前置",
            "反方自检",
            "本地 SOP 优先级",
        ):
            self.assertIn(phrase, core, "core prompt lost required invariant: " + phrase)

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
            low = text.lower()
            for token in FORBIDDEN:
                if token.lower() in low:
                    offenders.append("%s contains %r (case-insensitive)" % (path.relative_to(ROOT), token))
            for rx in FORBIDDEN_RE:
                m = rx.search(text)
                if m:
                    offenders.append("%s contains personal path pattern %r" % (path.relative_to(ROOT), m.group(0)))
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

    def test_command_names_are_consistent_across_surfaces(self):
        """Command names and marks must agree across hook, commands/, installer and Mod adapter."""
        hook = _load_module("_ecp_contract_hook", ROOT / "hooks" / "ecp_mode_hook.py")
        install = _load_module("_ecp_contract_install", ROOT / "scripts" / "install.py")

        research_commands = tuple(hook.RESEARCH_COMMANDS)
        daily_commands = tuple(hook.DAILY_COMMANDS)
        self.assertEqual(
            research_commands,
            ("/keyan", "/ecp-research"),
            "RESEARCH_COMMANDS changed: update commands/*.md, the installer and this contract test together",
        )
        self.assertEqual(
            daily_commands,
            ("/richang", "/ecp-daily", "/daily"),
            "DAILY_COMMANDS changed: update commands/*.md, the installer and this contract test together",
        )

        cmd_dir = ROOT / "commands"
        md_files = {p.name for p in cmd_dir.glob("*.md")}
        self.assertEqual(
            md_files,
            {"keyan.md", "richang.md"},
            "commands/*.md drifted: found %s, expected ['keyan.md', 'richang.md']" % sorted(md_files),
        )
        research_md = research_commands[0].lstrip("/") + ".md"
        daily_md = daily_commands[0].lstrip("/") + ".md"
        self.assertEqual(research_md, "keyan.md", "primary research command must map to keyan.md")
        self.assertEqual(daily_md, "richang.md", "primary daily command must map to richang.md")
        self.assertIn(research_md, md_files, "%s missing from commands/" % research_md)
        self.assertIn(daily_md, md_files, "%s missing from commands/" % daily_md)

        keyan_text = (cmd_dir / "keyan.md").read_text(encoding="utf-8")
        richang_text = (cmd_dir / "richang.md").read_text(encoding="utf-8")
        self.assertIn(hook.RESEARCH_MARK, keyan_text, "keyan.md must contain the research mark %r" % hook.RESEARCH_MARK)
        self.assertIn(hook.DAILY_MARK, richang_text, "richang.md must contain the daily mark %r" % hook.DAILY_MARK)
        self.assertNotIn(hook.DAILY_MARK, keyan_text, "keyan.md must not contain the daily mark")
        self.assertNotIn(hook.RESEARCH_MARK, richang_text, "richang.md must not contain the research mark")
        self.assertIn("$ARGUMENTS", keyan_text, "keyan.md must forward $ARGUMENTS")
        self.assertIn("$ARGUMENTS", richang_text, "richang.md must forward $ARGUMENTS")

        managed = tuple(install.MANAGED_COMMANDS)
        self.assertEqual(
            managed,
            ("keyan.md", "richang.md"),
            "installer MANAGED_COMMANDS changed; keep it aligned with commands/*.md",
        )
        self.assertEqual(
            set(managed),
            md_files,
            "installer MANAGED_COMMANDS %s != commands/*.md %s" % (sorted(managed), sorted(md_files)),
        )

        js = (ROOT / "plugins" / "ecp-mode" / "hooks" / "index.js").read_text(encoding="utf-8")
        registered = set(re.findall(r"\.command\.register\(\{\s*name:\s*'([^']+)'", js))
        dispatched = set(re.findall(r"on\('command\.run',\s*\{\s*command:\s*'([^']+)'", js))

        hook_names = {c.lstrip("/") for c in research_commands + daily_commands}
        expected_registered = hook_names | {"mode-status"}
        self.assertEqual(
            registered,
            expected_registered,
            "index.js registered commands %s != expected %s (missing=%s, unexpected=%s)"
            % (
                sorted(registered),
                sorted(expected_registered),
                sorted(expected_registered - registered),
                sorted(registered - expected_registered),
            ),
        )
        self.assertTrue(
            hook_names <= registered,
            "hook slash commands not registered in index.js: missing %s" % sorted(hook_names - registered),
        )
        self.assertEqual(
            dispatched,
            registered,
            "index.js command.run handlers %s != registered commands %s (missing=%s, unexpected=%s)"
            % (
                sorted(dispatched),
                sorted(registered),
                sorted(registered - dispatched),
                sorted(dispatched - registered),
            ),
        )
        self.assertIn("mode-status", registered, "mode-status must remain registered in index.js")

    def test_readme_has_no_hardcoded_test_count(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        pattern = re.compile(r"\d+\s*项\s*(?:单元)?(?:测试)?用例")
        match = pattern.search(readme)
        self.assertIsNone(
            match,
            "README.md hard-codes a test count (%r); keep counts in CHANGELOG/CI instead"
            % (match.group(0) if match else ""),
        )

    def test_cli_options_are_documented_in_install_md(self):
        options = set()
        for sub in ("install", "uninstall", "status"):
            cp = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts" / "install.py"), sub, "--help"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(
                cp.returncode,
                0,
                "scripts/install.py %s --help failed (rc=%s): %s%s" % (sub, cp.returncode, cp.stdout, cp.stderr),
            )
            options.update(re.findall(r"--[a-z][a-z0-9-]*", cp.stdout))
        options.discard("--help")

        expected_core = {"--dry-run", "--force", "--python", "--workbuddy-home"}
        self.assertTrue(
            expected_core <= options,
            "installer --help no longer exposes expected option(s) %s (found %s)"
            % (sorted(expected_core - options), sorted(options)),
        )
        install_doc = (ROOT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
        missing = sorted(opt for opt in options if opt not in install_doc)
        self.assertEqual(
            missing,
            [],
            "docs/INSTALL.md does not document installer CLI option(s): %s" % ", ".join(missing),
        )

    def test_bump_version_aborts_cleanly_when_marker_missing(self):
        """A missing COMPATIBILITY.md marker must fail before any version file is rewritten."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            files = _make_bump_repo(tmp, compat=b"no marker here")
            cp = _run_bump(tmp)
            combined = (cp.stdout or "") + (cp.stderr or "")
            self.assertNotEqual(
                cp.returncode,
                0,
                "bump_version must exit non-zero when COMPATIBILITY.md lacks the marker; output: %s" % combined,
            )
            self.assertRegex(
                cp.stderr,
                r"(?i)compatibility|marker|插件版本",
                "stderr should explain the missing COMPATIBILITY marker, got: %r" % cp.stderr,
            )
            _assert_files_bytes(self, files, "missing COMPATIBILITY marker")

            mkt = json.loads((tmp / ".codebuddy-plugin" / "marketplace.json").read_text(encoding="utf-8"))
            self.assertEqual(mkt["metadata"]["version"], "1.0.0")
            self.assertEqual(mkt["plugins"][0]["version"], "1.0.0")
            plugin = json.loads((tmp / "plugins" / "ecp-mode" / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(plugin["version"], "1.0.0")

    def test_bump_version_bad_json_writes_nothing(self):
        """An unparseable marketplace.json must abort before any version file is touched."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            files = _make_bump_repo(
                tmp,
                compat=COMPAT_VERSION_ROW,
                marketplace_json=b'{"name": "x", "metadata": {"version": "1.0.0", ',
                sync_core_source="import sys; sys.exit(0)\n",
            )
            cp = _run_bump(tmp)
            combined = (cp.stdout or "") + (cp.stderr or "")
            self.assertNotEqual(
                cp.returncode,
                0,
                "bump_version must exit non-zero on invalid marketplace.json; output: %s" % combined,
            )
            self.assertRegex(
                cp.stderr,
                r"(?i)json|marketplace",
                "stderr should point at the invalid marketplace JSON, got: %r" % cp.stderr,
            )
            _assert_files_bytes(self, files, "invalid marketplace JSON")

    def test_bump_version_requires_ecp_mode_plugin_entry(self):
        """A marketplace without a plugins[] entry named ecp-mode must abort with zero writes."""
        marketplace = (
            b'{"name": "x", "metadata": {"version": "1.0.0"}, '
            b'"plugins": [{"name": "other-plugin", "version": "1.0.0"}]}\n'
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            files = _make_bump_repo(
                tmp,
                compat=COMPAT_VERSION_ROW,
                marketplace_json=marketplace,
                sync_core_source="import sys; sys.exit(0)\n",
            )
            cp = _run_bump(tmp)
            combined = (cp.stdout or "") + (cp.stderr or "")
            self.assertNotEqual(
                cp.returncode,
                0,
                "bump_version must exit non-zero when marketplace.json has no ecp-mode entry; output: %s" % combined,
            )
            self.assertIn(
                "ecp-mode",
                cp.stderr,
                "stderr should name the missing ecp-mode plugin entry, got: %r" % cp.stderr,
            )
            _assert_files_bytes(self, files, "missing ecp-mode marketplace entry")

    def test_bump_version_rejects_multiple_compat_markers(self):
        """More than one version-table row is ambiguous and must abort before any write."""
        compat = (
            "| 插件版本 | ECP Mode v1.0.0（经典双通道） |\n"
            "| 插件版本 | ECP Mode v1.0.0（备份表格） |\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            files = _make_bump_repo(tmp, compat=compat, sync_core_source="import sys; sys.exit(0)\n")
            cp = _run_bump(tmp)
            combined = (cp.stdout or "") + (cp.stderr or "")
            self.assertNotEqual(
                cp.returncode,
                0,
                "bump_version must exit non-zero when the COMPATIBILITY table row appears twice; output: %s" % combined,
            )
            self.assertRegex(
                cp.stderr,
                r"(?i)compatibility|插件版本",
                "stderr should explain the duplicated COMPATIBILITY marker, got: %r" % cp.stderr,
            )
            _assert_files_bytes(self, files, "duplicate COMPATIBILITY markers")

    def test_bump_version_rolls_back_when_sync_fails(self):
        """If sync_core.py fails (even after mutating the adapter), every file must be restored."""
        sync_stub = (
            "import sys\n"
            "from pathlib import Path\n"
            "root = Path(__file__).resolve().parent.parent\n"
            "adapter = root / 'plugins' / 'ecp-mode' / 'hooks' / 'index.js'\n"
            "adapter.write_text('const ECP_CORE_VERSION = \"2.0.0\";\\n', encoding='utf-8')\n"
            "print('simulated sync failure', file=sys.stderr)\n"
            "sys.exit(3)\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            files = _make_bump_repo(
                tmp,
                compat="| 插件版本 | ECP Mode v1.0.0（经典双通道） |\n",
                sync_core_source=sync_stub,
                adapter_text=DEFAULT_ADAPTER,
            )
            cp = _run_bump(tmp)
            combined = (cp.stdout or "") + (cp.stderr or "")
            self.assertNotEqual(
                cp.returncode,
                0,
                "bump_version must propagate a non-zero sync_core exit; output: %s" % combined,
            )
            self.assertIn(
                "rolled back",
                cp.stderr.lower(),
                "stderr should say the partial bump was rolled back, got: %r" % cp.stderr,
            )
            _assert_files_bytes(self, files, "sync_core failure")

    def test_bump_version_only_touches_version_table_marker(self):
        """Only the `| 插件版本 | ECP Mode vX.Y.Z` table row is rewritten; prose mentions stay intact."""
        compat = (
            "# 兼容性\n\n"
            "| 项目 | 值 |\n"
            "|---|---|\n"
            "| 插件版本 | ECP Mode v1.0.0（经典双通道） |\n"
            "\n"
            "历史记录：自 ECP Mode v1.0.0 起，本插件保持双通道兼容。\n"
        )
        sync_stub = r'''
import sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
version = (root / "VERSION").read_text(encoding="utf-8").strip()
adapter = root / "plugins" / "ecp-mode" / "hooks" / "index.js"
out = []
for line in adapter.read_text(encoding="utf-8").splitlines(True):
    if line.startswith("const ECP_CORE_VERSION = "):
        line = 'const ECP_CORE_VERSION = "' + version + '";\n'
    out.append(line)
adapter.write_text("".join(out), encoding="utf-8")
print("Synced ECP_CORE_VERSION -> " + version)
sys.exit(0)
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _make_bump_repo(
                tmp,
                compat=compat,
                sync_core_source=sync_stub,
                adapter_text=DEFAULT_ADAPTER,
            )
            cp = _run_bump(tmp)
            combined = (cp.stdout or "") + (cp.stderr or "")
            self.assertEqual(
                cp.returncode,
                0,
                "bump_version should succeed with a well-formed repo; output: %s" % combined,
            )
            self.assertIn("Bumped 1.0.0 -> 2.0.0", cp.stdout, "stdout should report the bump: %r" % cp.stdout)

            new_compat = (tmp / "docs" / "COMPATIBILITY.md").read_text(encoding="utf-8")
            self.assertIn("| 插件版本 | ECP Mode v2.0.0（经典双通道） |", new_compat, "table row was not bumped")
            self.assertIn(
                "历史记录：自 ECP Mode v1.0.0 起",
                new_compat,
                "prose mention of the old version must not be rewritten by bump_version",
            )
            self.assertEqual(new_compat.count("ECP Mode v2.0.0"), 1, "exactly one location should become v2.0.0")
            self.assertEqual(new_compat.count("ECP Mode v1.0.0"), 1, "the prose mention should remain v1.0.0")

            self.assertEqual((tmp / "VERSION").read_bytes(), b"2.0.0\n")
            mkt = json.loads((tmp / ".codebuddy-plugin" / "marketplace.json").read_text(encoding="utf-8"))
            self.assertEqual(mkt["metadata"]["version"], "2.0.0")
            self.assertEqual(mkt["plugins"][0]["version"], "2.0.0")
            plugin = json.loads((tmp / "plugins" / "ecp-mode" / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(plugin["version"], "2.0.0")
            adapter = (tmp / "plugins" / "ecp-mode" / "hooks" / "index.js").read_text(encoding="utf-8")
            self.assertIn('const ECP_CORE_VERSION = "2.0.0";', adapter)


def _load_module(name, path):
    """Import a standalone script by path under a private module name (never triggers main)."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise AssertionError("cannot import %s (no module spec)" % path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMPAT_VERSION_ROW = "| 插件版本 | ECP Mode v1.0.0（经典双通道） |\n"
DEFAULT_MARKETPLACE = (
    '{"name": "x", "metadata": {"version": "1.0.0"}, '
    '"plugins": [{"name": "ecp-mode", "version": "1.0.0"}]}\n'
).encode("utf-8")
DEFAULT_PLUGIN = b'{"name": "ecp-mode", "version": "1.0.0"}\n'
DEFAULT_ADAPTER = b'const ECP_CORE_VERSION = "1.0.0";\n'


def _as_bytes(value):
    return value.encode("utf-8") if isinstance(value, str) else value


def _make_bump_repo(tmp, compat, marketplace_json=None, plugin_json=None, sync_core_source=None, adapter_text=None):
    """Build a minimal fake repo for scripts/bump_version.py inside *tmp*.

    Returns {path: original_bytes} for every file written, so tests can assert byte-for-byte
    that nothing changed. No sync_core.py or Mod adapter is created unless supplied.
    """
    (tmp / "scripts").mkdir()
    (tmp / ".codebuddy-plugin").mkdir()
    (tmp / "plugins" / "ecp-mode" / ".codebuddy-plugin").mkdir(parents=True)
    (tmp / "docs").mkdir()
    shutil.copyfile(
        str(ROOT / "scripts" / "bump_version.py"),
        str(tmp / "scripts" / "bump_version.py"),
    )
    files = {
        tmp / "VERSION": b"1.0.0\n",
        tmp / ".codebuddy-plugin" / "marketplace.json": _as_bytes(marketplace_json if marketplace_json is not None else DEFAULT_MARKETPLACE),
        tmp / "plugins" / "ecp-mode" / ".codebuddy-plugin" / "plugin.json": _as_bytes(plugin_json if plugin_json is not None else DEFAULT_PLUGIN),
        tmp / "docs" / "COMPATIBILITY.md": _as_bytes(compat),
    }
    if adapter_text is not None:
        hooks_dir = tmp / "plugins" / "ecp-mode" / "hooks"
        hooks_dir.mkdir(parents=True)
        files[hooks_dir / "index.js"] = _as_bytes(adapter_text)
    if sync_core_source is not None:
        files[tmp / "scripts" / "sync_core.py"] = _as_bytes(sync_core_source)
    for path, payload in files.items():
        path.write_bytes(payload)
    return files


def _run_bump(tmp, version="2.0.0", timeout=60):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(tmp / "scripts" / "bump_version.py"), version],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )


def _assert_files_bytes(testcase, files, context):
    for path, original in files.items():
        testcase.assertEqual(
            path.read_bytes(),
            original,
            "%s: %s changed unexpectedly" % (context, path.name),
        )


if __name__ == "__main__":
    unittest.main()
