# -*- coding: utf-8 -*-
"""Tests for scripts/install.py using throwaway WorkBuddy config directories."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "scripts" / "install.py"
HOOK_MARKER = "ecp_mode_hook.py"


def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def load_installer_module():
    """Import scripts/install.py as an isolated module (unique name; main() is not run)."""
    spec = importlib.util.spec_from_file_location("ecp_install_under_test", INSTALLER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def all_ecp_hook_entries(settings: dict):
    out = []
    ups = (settings.get("hooks") or {}).get("UserPromptSubmit") or []
    for group in ups:
        if isinstance(group, dict):
            for h in group.get("hooks", []):
                if isinstance(h, dict) and HOOK_MARKER in str(h.get("command", "")):
                    out.append(h)
    return out


class InstallerTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ecp_install_test_")
        self.wb = Path(self._td.name) / ".workbuddy"
        self.wb.mkdir()

    def tearDown(self):
        self._td.cleanup()

    def run_cli(self, *args, env_extra=None):
        env = dict(os.environ)
        # Make sure the installer does not pick up a real WorkBuddy home from the env.
        env.pop("WORKBUDDY_CONFIG_DIR", None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(INSTALLER), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            env=env,
        )

    def seed_settings(self):
        data = {
            "enabledPlugins": {"some-plugin@market": True},
            "hooks": {
                "UserPromptSubmit": [
                    # An unrelated user hook with a legacy millisecond-style timeout of 5000.
                    # The installer must preserve it verbatim and never rewrite its timeout.
                    {"hooks": [{"type": "command", "command": "python other_hook.py", "timeout": 5000}]}
                ]
            },
        }
        (self.wb / "settings.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data

    def make_args(self, **overrides):
        values = {"workbuddy_home": str(self.wb), "python": sys.executable, "dry_run": False, "force": False}
        values.update(overrides)
        return argparse.Namespace(**values)

    def cmd_install_in_process(self, args, selfcheck=None):
        """Call cmd_install() in this process, optionally replacing runtime_selfcheck."""
        mod = load_installer_module()
        original = mod.runtime_selfcheck
        if selfcheck is not None:
            mod.runtime_selfcheck = selfcheck
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = mod.cmd_install(args)
        finally:
            mod.runtime_selfcheck = original
        return rc, out.getvalue(), err.getvalue()


class TestInstall(InstallerTestBase):
    def test_install_fresh_creates_everything_and_preserves_other_hooks(self):
        old = self.seed_settings()
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("[OK] ECP Mode", cp.stdout)

        target = self.wb / "ecp-mode"
        for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py", "install-manifest.json"):
            self.assertTrue((target / rel).is_file(), rel)
        for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py"):
            self.assertEqual((target / rel).read_bytes(), (ROOT / rel).read_bytes(), "installed copy must match repo: " + rel)
        self.assertIn("[ECP_MODE_SWITCH:RESEARCH]", (self.wb / "commands" / "keyan.md").read_text(encoding="utf-8"))
        self.assertIn("[ECP_MODE_SWITCH:DAILY]", (self.wb / "commands" / "richang.md").read_text(encoding="utf-8"))

        new = read_json(self.wb / "settings.json")
        self.assertEqual(new["enabledPlugins"], old["enabledPlugins"])
        entries = all_ecp_hook_entries(new)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["type"], "command")
        # WorkBuddy reads hooks.*.timeout in SECONDS (5.13.2 logs `timeout=5000000ms` for
        # a configured 5000). 10 s is intentional; a millisecond-style 5000 means ~83 min.
        self.assertEqual(entries[0]["timeout"], 10)
        self.assertIn("-X utf8 -B", entries[0]["command"])
        # The installer resolves the config dir, which on Windows expands 8.3 short
        # path segments (e.g. RUNNER~1 -> runneradmin). Compare the resolved form.
        self.assertIn((target / "hooks" / "ecp_mode_hook.py").resolve().as_posix(), entries[0]["command"])
        # The unrelated hook must survive untouched.
        self.assertEqual(new["hooks"]["UserPromptSubmit"][0], old["hooks"]["UserPromptSubmit"][0])

        backups = list((target / "backups" / "settings").glob("settings.json.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(read_json(backups[0]), old)

        manifest = read_json(target / "install-manifest.json")
        self.assertEqual(manifest["name"], "ecp-mode")
        self.assertEqual(manifest["version"], (ROOT / "VERSION").read_text(encoding="utf-8").strip())

        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st.returncode, 0, st.stdout)
        self.assertIn("Overall              : INSTALLED", st.stdout)

        # Installed hook works out of the box with a throwaway state dir.
        state = Path(self._td.name) / "state"
        env = dict(os.environ)
        env["ECP_MODE_STATE_DIR"] = str(state)
        env["ECP_MODE_DEBUG"] = "0"
        hook = target / "hooks" / "ecp_mode_hook.py"
        cp2 = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(hook)],
            input=json.dumps({"session_id": "t1", "prompt": "/keyan"}).encode("utf-8"),
            capture_output=True,
            timeout=20,
            env=env,
        )
        self.assertEqual(cp2.returncode, 0)
        self.assertEqual(cp2.stderr, b"")
        ctx = json.loads(cp2.stdout.decode("ascii"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("<ecp_research_mode>", ctx)

    def test_install_is_idempotent_and_replaces_legacy_ecp_hook(self):
        # Legacy ECP entries were written with the old (millisecond-style) timeout of 5000.
        legacy = {
            "hooks": {
                "UserPromptSubmit": [
                    {"hooks": [{"type": "command", "command": '"/old/python.exe" -X utf8 -B "D:/old/ecp_mode_hook.py"', "timeout": 5000}]}
                ]
            }
        }
        (self.wb / "settings.json").write_text(json.dumps(legacy, indent=2) + "\n", encoding="utf-8")
        cp1 = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp1.returncode, 0, cp1.stdout + cp1.stderr)
        self.assertIn("replacing 1 previous ECP hook entry", cp1.stdout)
        s1 = (self.wb / "settings.json").read_text(encoding="utf-8")
        entries1 = all_ecp_hook_entries(json.loads(s1))
        self.assertEqual(len(entries1), 1)
        # The legacy 5000-second timeout must be replaced by the corrected value in seconds.
        self.assertEqual(entries1[0]["timeout"], 10)

        cp2 = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        s2 = (self.wb / "settings.json").read_text(encoding="utf-8")
        self.assertEqual(s1, s2, "second install must not change settings.json")
        self.assertIn("settings.json already up to date", cp2.stdout)
        self.assertEqual(len(all_ecp_hook_entries(json.loads(s2))), 1)

    def test_existing_different_command_file_requires_force_then_backs_up(self):
        old = self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_text(encoding="utf-8")
        (self.wb / "commands").mkdir()
        keyan = self.wb / "commands" / "keyan.md"
        keyan.write_text("my custom keyan command", encoding="utf-8")

        # Without --force the installer refuses to overwrite a non-ECP command and writes nothing.
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("refusing to overwrite non-ECP command file(s)", cp.stderr)
        self.assertIn("--force", cp.stderr)
        self.assertEqual(keyan.read_text(encoding="utf-8"), "my custom keyan command")
        self.assertFalse((self.wb / "commands" / "richang.md").exists())
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertEqual(settings_path.read_text(encoding="utf-8"), settings_before)
        self.assertEqual(read_json(settings_path), old)

        # A dry run without --force is refused as well and prints no plan.
        cp_dry = self.run_cli("install", "--workbuddy-home", str(self.wb), "--dry-run")
        self.assertNotEqual(cp_dry.returncode, 0)
        self.assertIn("--force", cp_dry.stderr)
        self.assertEqual(cp_dry.stdout.strip(), "")
        self.assertEqual(keyan.read_text(encoding="utf-8"), "my custom keyan command")
        self.assertFalse((self.wb / "ecp-mode").exists())

        # With --force the user file is backed up first, then overwritten.
        cp2 = self.run_cli("install", "--workbuddy-home", str(self.wb), "--force")
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        backups = list((self.wb / "ecp-mode" / "backups" / "commands").glob("keyan.md.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "my custom keyan command")
        self.assertIn("[ECP_MODE_SWITCH:RESEARCH]", keyan.read_text(encoding="utf-8"))
        self.assertIn("[ECP_MODE_SWITCH:DAILY]", (self.wb / "commands" / "richang.md").read_text(encoding="utf-8"))

    def test_invalid_settings_aborts_without_any_write(self):
        (self.wb / "settings.json").write_text("{not valid json", encoding="utf-8")
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("not valid JSON", cp.stderr)
        self.assertEqual((self.wb / "settings.json").read_text(encoding="utf-8"), "{not valid json")
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands").exists())

    def test_dry_run_writes_nothing(self):
        self.seed_settings()
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb), "--dry-run")
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("[dry-run]", cp.stdout)
        # The plan lists every real action the installer would take.
        for name in ("ecp_mode_hook.py", "ecp-research-core.md", "verify_doi.py", "keyan.md", "richang.md"):
            self.assertIn(name, cp.stdout)
        self.assertIn("[dry-run] would: copy", cp.stdout)
        self.assertIn("[dry-run] would: update settings.json (+1 UserPromptSubmit hook)", cp.stdout)
        self.assertIn("[dry-run] would: write install-manifest.json", cp.stdout)
        self.assertIn("[dry-run] would: run hook self-check with " + str(Path(sys.executable).resolve()), cp.stdout)
        self.assertIn("[dry-run] no files written.", cp.stdout)
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands").exists())

        # After a real install, a second dry run reports that nothing would change.
        self.assertEqual(self.run_cli("install", "--workbuddy-home", str(self.wb)).returncode, 0)
        before = (self.wb / "settings.json").read_text(encoding="utf-8")
        cp2 = self.run_cli("install", "--workbuddy-home", str(self.wb), "--dry-run")
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        self.assertIn("[dry-run] would: unchanged", cp2.stdout)
        self.assertIn("[dry-run] would: keep settings.json unchanged (already up to date)", cp2.stdout)
        self.assertIn("[dry-run] would: write install-manifest.json", cp2.stdout)
        self.assertIn("[dry-run] no files written.", cp2.stdout)
        self.assertNotIn("[dry-run] would: copy", cp2.stdout)
        self.assertEqual((self.wb / "settings.json").read_text(encoding="utf-8"), before)

    def test_install_without_existing_settings(self):
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        data = read_json(self.wb / "settings.json")
        self.assertEqual(len(all_ecp_hook_entries(data)), 1)
        self.assertEqual(list(data.keys()), ["hooks"])


    def test_install_rejects_missing_python_without_writing(self):
        self.seed_settings()
        missing = (self.wb / "no-such-python.exe").as_posix()
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb), "--python", missing)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("not found", cp.stderr)
        self.assertIn("nothing was written", cp.stderr)
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands").exists())

    def test_install_rejects_non_python_executable_without_writing(self):
        self.seed_settings()
        fake = self.wb / "fake-python.exe"
        fake.write_text("not a python", encoding="utf-8")
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb), "--python", str(fake))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("not a usable Python", cp.stderr)
        self.assertIn("nothing was written", cp.stderr)
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands").exists())

    def test_selfcheck_uses_requested_python_and_runs_before_settings_write(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_text(encoding="utf-8")
        seen = {}

        def fake_selfcheck(hook_path, core_path, python_exe):
            seen["hook_path"] = Path(hook_path)
            seen["core_path"] = Path(core_path)
            seen["python_exe"] = python_exe
            seen["hook_installed"] = Path(hook_path).is_file()
            seen["core_installed"] = Path(core_path).is_file()
            seen["settings_during_check"] = settings_path.read_text(encoding="utf-8")
            seen["manifest_during_check"] = (self.wb / "ecp-mode" / "install-manifest.json").exists()
            return ["fake self-check passed"]

        rc, out, err = self.cmd_install_in_process(
            self.make_args(python=sys.executable), selfcheck=fake_selfcheck)
        self.assertEqual(rc, 0, out + err)
        # The self-check is driven by the very interpreter requested via --python,
        # canonicalised to an absolute path ...
        self.assertEqual(seen["python_exe"], str(Path(sys.executable).resolve()))
        self.assertEqual(
            seen["hook_path"].resolve(),
            (self.wb / "ecp-mode" / "hooks" / "ecp_mode_hook.py").resolve(),
        )
        self.assertEqual(
            seen["core_path"].resolve(),
            (self.wb / "ecp-mode" / "core" / "ecp-research-core.md").resolve(),
        )
        self.assertTrue(seen["hook_installed"])
        self.assertTrue(seen["core_installed"])
        # ... and it happens BEFORE settings.json / install-manifest.json are written.
        self.assertEqual(seen["settings_during_check"], settings_before)
        self.assertFalse(seen["manifest_during_check"])
        self.assertIn("fake self-check passed", out)
        self.assertEqual(len(all_ecp_hook_entries(read_json(settings_path))), 1)
        self.assertTrue((self.wb / "ecp-mode" / "install-manifest.json").is_file())

    def test_selfcheck_failure_rolls_back_and_leaves_settings_untouched(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_bytes()
        target = self.wb / "ecp-mode"

        def boom(*_a, **_k):
            raise RuntimeError("boom")

        rc, _out, err = self.cmd_install_in_process(self.make_args(), selfcheck=boom)
        self.assertEqual(rc, 1)
        self.assertIn("installed hook failed self-check", err)
        self.assertIn("boom", err)
        self.assertIn("copied files rolled back", err)
        self.assertIn("settings.json unchanged", err)
        # settings.json is byte-identical to what it was before the install ...
        self.assertEqual(settings_path.read_bytes(), settings_before)
        # ... no manifest was written ...
        self.assertFalse((target / "install-manifest.json").exists())
        # ... every copied file (hook/core/tools and both commands) is rolled back ...
        for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py"):
            self.assertFalse((target / rel).exists(), rel)
        self.assertFalse((self.wb / "commands" / "keyan.md").exists())
        self.assertFalse((self.wb / "commands" / "richang.md").exists())
        # ... and the directories the failed install created are gone again.
        self.assertFalse((target / "backups").exists())
        self.assertFalse(target.exists())
        self.assertFalse((self.wb / "commands").exists())

    def test_selfcheck_failure_with_force_restores_user_command(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_bytes()
        (self.wb / "commands").mkdir()
        keyan = self.wb / "commands" / "keyan.md"
        keyan.write_text("my custom keyan command", encoding="utf-8")

        def boom(*_a, **_k):
            raise RuntimeError("boom")

        rc, _out, err = self.cmd_install_in_process(self.make_args(force=True), selfcheck=boom)
        self.assertEqual(rc, 1)
        self.assertIn("failed self-check", err)
        # The user's own keyan.md is back with its original bytes ...
        self.assertEqual(keyan.read_bytes(), "my custom keyan command".encode("utf-8"))
        # ... the newly copied richang.md is gone, settings/manifest were never written ...
        self.assertFalse((self.wb / "commands" / "richang.md").exists())
        self.assertEqual(settings_path.read_bytes(), settings_before)
        target = self.wb / "ecp-mode"
        self.assertFalse((target / "install-manifest.json").exists())
        for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py"):
            self.assertFalse((target / rel).exists(), rel)
        # ... and the backup taken by --force is deliberately kept.
        backups = list((target / "backups" / "commands").glob("keyan.md.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "my custom keyan command")

    def test_non_ecp_command_conflict_is_refused_without_force(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_text(encoding="utf-8")
        (self.wb / "commands").mkdir()
        richang = self.wb / "commands" / "richang.md"
        richang.write_text("my custom richang command", encoding="utf-8")

        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("--force", cp.stderr)
        self.assertIn("richang.md", cp.stderr)
        self.assertEqual(richang.read_text(encoding="utf-8"), "my custom richang command")
        self.assertFalse((self.wb / "commands" / "keyan.md").exists())
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertEqual(settings_path.read_text(encoding="utf-8"), settings_before)

        cp2 = self.run_cli("install", "--workbuddy-home", str(self.wb), "--force")
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        backups = list((self.wb / "ecp-mode" / "backups" / "commands").glob("richang.md.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "my custom richang command")
        self.assertEqual(backups[0].read_bytes(), "my custom richang command".encode("utf-8"))
        self.assertIn("[ECP_MODE_SWITCH:DAILY]", richang.read_text(encoding="utf-8"))

        # Once both commands are ECP-managed, a plain re-install needs no --force.
        cp3 = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        self.assertNotIn("--force", cp3.stderr)

    def test_command_file_identical_to_repo_template_is_not_a_conflict(self):
        self.seed_settings()
        (self.wb / "commands").mkdir()
        for name in ("keyan.md", "richang.md"):
            shutil.copy2(ROOT / "commands" / name, self.wb / "commands" / name)
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("unchanged", cp.stdout)
        for name in ("keyan.md", "richang.md"):
            self.assertEqual((self.wb / "commands" / name).read_bytes(), (ROOT / "commands" / name).read_bytes())
        self.assertFalse((self.wb / "ecp-mode" / "backups" / "commands").exists())

    def test_manifest_records_requested_python(self):
        self.seed_settings()
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb), "--python", sys.executable)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        manifest = read_json(self.wb / "ecp-mode" / "install-manifest.json")
        self.assertTrue(Path(manifest["python"]).is_absolute(), manifest["python"])
        self.assertEqual(Path(manifest["python"]).resolve(), Path(sys.executable).resolve())
        command = all_ecp_hook_entries(read_json(self.wb / "settings.json"))[0]["command"]
        self.assertIn(Path(manifest["python"]).as_posix(), command)

    def test_relative_python_path_is_canonicalized(self):
        self.seed_settings()
        try:
            rel = os.path.relpath(sys.executable)
        except ValueError:
            self.skipTest("python interpreter and cwd are on different drives")
        self.assertFalse(os.path.isabs(rel), rel)
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb), "--python", rel)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

        expected = Path(sys.executable).resolve().as_posix()
        manifest = read_json(self.wb / "ecp-mode" / "install-manifest.json")
        self.assertTrue(Path(manifest["python"]).is_absolute(), manifest["python"])
        self.assertEqual(Path(manifest["python"]), Path(sys.executable).resolve())
        self.assertIn(expected, Path(manifest["python"]).as_posix())
        self.assertNotIn("..", manifest["python"])
        command = all_ecp_hook_entries(read_json(self.wb / "settings.json"))[0]["command"]
        self.assertIn(expected, command)
        self.assertNotIn("..", command)
        # The stored absolute command keeps working regardless of the caller's cwd.
        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st.returncode, 0, st.stdout)
        self.assertIn(expected + " (OK)", st.stdout)

    def test_resolve_interpreter_expands_user_and_relative(self):
        mod = load_installer_module()
        self.assertEqual(mod.resolve_interpreter(""), "")
        self.assertEqual(mod.resolve_interpreter("   "), "")
        self.assertEqual(
            mod.resolve_interpreter("~/fake/python.exe"),
            str(Path("~/fake/python.exe").expanduser().resolve()),
        )
        self.assertEqual(
            mod.resolve_interpreter(str(Path(sys.executable))),
            str(Path(sys.executable).resolve()),
        )
        try:
            rel = os.path.relpath(sys.executable)
        except ValueError:
            rel = None
        if rel is not None:
            self.assertEqual(mod.resolve_interpreter(rel), str(Path(sys.executable).resolve()))
        found = shutil.which("python")
        if found:
            resolved = mod.resolve_interpreter("python")
            self.assertEqual(resolved, str(Path(found).resolve()))
            self.assertTrue(Path(resolved).is_absolute())
        # Unknown bare names are passed through untouched; the probe reports them later.
        self.assertEqual(mod.resolve_interpreter("no-such-python-xyz-123"), "no-such-python-xyz-123")

    def test_unreadable_existing_file_aborts_before_copying(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_bytes()
        # A directory squatting on commands/richang.md cannot be snapshotted for rollback.
        blocker = self.wb / "commands" / "richang.md"
        blocker.mkdir(parents=True)

        mod = load_installer_module()
        with self.assertRaises(OSError):
            mod._snapshot_files([blocker])
        missing = self.wb / "definitely-absent.txt"
        self.assertEqual(mod._snapshot_files([missing]), {missing: None})

        rc, _out, err = self.cmd_install_in_process(self.make_args(force=True))
        self.assertEqual(rc, 1)
        self.assertIn("cannot read existing file for rollback snapshot", err)
        self.assertIn("nothing was written", err)
        self.assertTrue(blocker.is_dir())
        self.assertEqual(settings_path.read_bytes(), settings_before)
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands" / "keyan.md").exists())

    def test_step7_write_failure_rolls_back_cleanly(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        settings_before = settings_path.read_bytes()
        target = self.wb / "ecp-mode"
        # A directory squatting on the manifest path makes the final atomic write fail.
        manifest_dir = target / "install-manifest.json"
        manifest_dir.mkdir(parents=True)

        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("[ERROR]", cp.stderr)
        self.assertIn("rolled back", cp.stderr)
        self.assertNotIn("Traceback", cp.stderr)
        self.assertNotIn("Traceback", cp.stdout)
        # settings.json is byte-identical to what it was before the install ...
        self.assertEqual(settings_path.read_bytes(), settings_before)
        # ... the squatting directory is untouched ...
        self.assertTrue(manifest_dir.is_dir())
        # ... no atomic-write temp files are left behind ...
        for folder, name in ((self.wb, "settings.json"), (target, "install-manifest.json")):
            self.assertEqual(list(folder.glob("." + name + ".ecp-tmp-*")), [], str(folder))
        # ... the five copied files are rolled back ...
        for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py"):
            self.assertFalse((target / rel).exists(), rel)
        for name in ("keyan.md", "richang.md"):
            self.assertFalse((self.wb / "commands" / name).exists(), name)
        # ... and every directory the failed install created is gone again.
        self.assertFalse((target / "hooks").exists())
        self.assertFalse((target / "core").exists())
        self.assertFalse((target / "tools").exists())
        self.assertFalse((self.wb / "commands").exists())

    def test_upgrade_failure_rolls_back_to_previous_installed_files(self):
        self.seed_settings()
        settings_path = self.wb / "settings.json"
        target = self.wb / "ecp-mode"
        # A prior, older ECP install is already on disk.
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

        old_files = {
            target / "hooks" / "ecp_mode_hook.py": b"# old hook\n",
            target / "core" / "ecp-research-core.md": b"# old core\n",
            target / "tools" / "verify_doi.py": b"# old tool\n",
            self.wb / "commands" / "keyan.md": b"---\n[ECP_MODE_SWITCH:RESEARCH]\nold keyan\n",
            self.wb / "commands" / "richang.md": b"---\n[ECP_MODE_SWITCH:DAILY]\nold richang\n",
        }
        for path, data in old_files.items():
            path.write_bytes(data)
        manifest_path = target / "install-manifest.json"
        old_manifest = '{"name": "ecp-mode", "version": "0.0.1"}\n'
        manifest_path.write_text(old_manifest, encoding="utf-8")
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        all_ecp_hook_entries(data)[0]["command"] = '"/old/python.exe" -X utf8 -B "D:/old/ecp_mode_hook.py"'
        settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        settings_before = settings_path.read_bytes()

        def boom(*_a, **_k):
            raise RuntimeError("boom")

        rc, _out, err = self.cmd_install_in_process(self.make_args(), selfcheck=boom)
        self.assertEqual(rc, 1)
        self.assertIn("failed self-check", err)
        # Every one of the five files is back to its previous (old) bytes ...
        for path, old in old_files.items():
            self.assertEqual(path.read_bytes(), old, str(path))
        # ... settings.json and the previous manifest are untouched ...
        self.assertEqual(settings_path.read_bytes(), settings_before)
        self.assertEqual(manifest_path.read_text(encoding="utf-8"), old_manifest)
        # ... and the old managed files replaced during the attempt were archived first.
        managed = target / "backups" / "managed"
        hook_backups = list(managed.glob("ecp_mode_hook.py.*.bak"))
        self.assertEqual(len(hook_backups), 1)
        self.assertEqual(hook_backups[0].read_bytes(), b"# old hook\n")
        self.assertEqual(len(list(managed.glob("ecp-research-core.md.*.bak"))), 1)
        self.assertEqual(len(list(managed.glob("verify_doi.py.*.bak"))), 1)

        # With the self-check healthy again the very same upgrade succeeds.
        cp2 = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        for rel in ("hooks/ecp_mode_hook.py", "core/ecp-research-core.md", "tools/verify_doi.py"):
            self.assertEqual((target / rel).read_bytes(), (ROOT / rel).read_bytes(), rel)
        for name in ("keyan.md", "richang.md"):
            self.assertEqual((self.wb / "commands" / name).read_bytes(), (ROOT / "commands" / name).read_bytes(), name)
        new_manifest = read_json(manifest_path)
        self.assertEqual(new_manifest["name"], "ecp-mode")
        self.assertNotEqual(new_manifest.get("version"), "0.0.1")
        hook_backups = list(managed.glob("ecp_mode_hook.py.*.bak"))
        self.assertEqual(len(hook_backups), 2)
        self.assertTrue(all(b.read_bytes() == b"# old hook\n" for b in hook_backups))

    def test_status_reports_missing_interpreter(self):
        self.seed_settings()
        self.assertEqual(self.run_cli("install", "--workbuddy-home", str(self.wb)).returncode, 0)
        settings_path = self.wb / "settings.json"
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        entry = all_ecp_hook_entries(data)[0]
        entry["command"] = '"%s" -X utf8 -B "x/ecp_mode_hook.py"' % (self.wb / "no-such-python.exe").as_posix()
        settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st.returncode, 1, st.stdout)
        self.assertIn("MISSING", st.stdout)

    def test_describe_hook_timeout_uses_seconds(self):
        mod = load_installer_module()
        self.assertEqual(mod.HOOK_TIMEOUT_SECONDS, 10)
        self.assertIn("not set", mod.describe_hook_timeout(None))
        self.assertIn("default 60s", mod.describe_hook_timeout(None))
        self.assertIn("10s (host applies x1000 -> 10000ms)", mod.describe_hook_timeout(10))
        self.assertIn("5000s", mod.describe_hook_timeout(5000))
        self.assertIn("legacy ms-style", mod.describe_hook_timeout(5000))
        self.assertNotIn("legacy ms-style", mod.describe_hook_timeout(60))
        self.assertIn("unrecognized", mod.describe_hook_timeout("soon"))

    def test_status_reports_hook_timeout_in_seconds_and_flags_legacy_value(self):
        self.seed_settings()
        self.assertEqual(self.run_cli("install", "--workbuddy-home", str(self.wb)).returncode, 0)
        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st.returncode, 0, st.stdout)
        self.assertIn("timeout            : 10s (host applies x1000 -> 10000ms)", st.stdout)
        self.assertNotIn("legacy ms-style", st.stdout)

        # A settings.json written by the old installer (timeout 5000, meant as ms) is flagged.
        settings_path = self.wb / "settings.json"
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        all_ecp_hook_entries(data)[0]["timeout"] = 5000
        settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        st2 = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertIn("timeout            : 5000s (host applies x1000 -> 5000000ms)", st2.stdout)
        self.assertIn("legacy ms-style", st2.stdout)
        self.assertIn("re-run install", st2.stdout)

        # Re-running install migrates the legacy value to 10 seconds, still with a single entry.
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        entries = all_ecp_hook_entries(read_json(settings_path))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["timeout"], 10)
        st3 = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st3.returncode, 0, st3.stdout)
        self.assertNotIn("legacy ms-style", st3.stdout)

    def test_status_hints_when_installed_version_differs(self):
        self.seed_settings()
        self.assertEqual(self.run_cli("install", "--workbuddy-home", str(self.wb)).returncode, 0)
        manifest_path = self.wb / "ecp-mode" / "install-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["version"] = "0.0.1"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st.returncode, 0, st.stdout)
        self.assertIn("Update available", st.stdout)


    def test_describe_hook_timeout_handles_non_finite_values(self):
        mod = load_installer_module()
        for bad in (float("nan"), float("inf"), float("-inf"), -1, True, "abc"):
            with self.subTest(bad=bad):
                self.assertIn("unrecognized", mod.describe_hook_timeout(bad))
        self.assertIn("10s", mod.describe_hook_timeout(10))
        self.assertIn("legacy", mod.describe_hook_timeout(5000))
        self.assertIn("default 60s", mod.describe_hook_timeout(None))

    def test_install_with_settings_json_as_directory_fails_cleanly(self):
        (self.wb / "settings.json").mkdir()
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("[ERROR]", cp.stderr)
        self.assertNotIn("Traceback", cp.stderr)
        self.assertFalse((self.wb / "ecp-mode").exists())


class TestUninstall(InstallerTestBase):
    def test_uninstall_removes_only_ecp_parts_and_archives_dir(self):
        old = self.seed_settings()
        self.assertEqual(self.run_cli("install", "--workbuddy-home", str(self.wb)).returncode, 0)
        cp = self.run_cli("uninstall", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("[OK] ECP Mode uninstalled", cp.stdout)

        data = read_json(self.wb / "settings.json")
        self.assertEqual(all_ecp_hook_entries(data), [])
        self.assertEqual(data["hooks"]["UserPromptSubmit"][0], old["hooks"]["UserPromptSubmit"][0])
        self.assertFalse((self.wb / "commands" / "keyan.md").exists())
        self.assertFalse((self.wb / "commands" / "richang.md").exists())
        self.assertFalse((self.wb / "ecp-mode").exists())
        archived = list(self.wb.glob("ecp-mode.uninstalled-*"))
        self.assertEqual(len(archived), 1)
        self.assertTrue((archived[0] / "hooks" / "ecp_mode_hook.py").is_file())

        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertNotEqual(st.returncode, 0)

        # uninstall again is a harmless no-op
        cp2 = self.run_cli("uninstall", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp2.returncode, 0)
        self.assertIn("nothing to uninstall", cp2.stdout)

    def test_uninstall_leaves_user_replaced_command_untouched(self):
        self.seed_settings()
        self.assertEqual(self.run_cli("install", "--workbuddy-home", str(self.wb)).returncode, 0)
        (self.wb / "commands" / "keyan.md").write_text("# my own keyan command\n", encoding="utf-8")
        cp = self.run_cli("uninstall", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn("leaving it untouched", cp.stdout)
        self.assertTrue((self.wb / "commands" / "keyan.md").exists())
        self.assertFalse((self.wb / "commands" / "richang.md").exists())

    def test_status_not_installed(self):
        st = self.run_cli("status", "--workbuddy-home", str(self.wb))
        self.assertEqual(st.returncode, 1)
        self.assertIn("Overall              : NOT READY", st.stdout)


if __name__ == "__main__":
    unittest.main()
