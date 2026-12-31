# -*- coding: utf-8 -*-
"""Tests for scripts/install.py using throwaway WorkBuddy config directories."""
import json
import os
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
                    {"hooks": [{"type": "command", "command": "python other_hook.py", "timeout": 5000}]}
                ]
            },
        }
        (self.wb / "settings.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data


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
        self.assertEqual(entries[0]["timeout"], 5000)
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
        self.assertEqual(len(all_ecp_hook_entries(json.loads(s1))), 1)

        cp2 = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        s2 = (self.wb / "settings.json").read_text(encoding="utf-8")
        self.assertEqual(s1, s2, "second install must not change settings.json")
        self.assertIn("settings.json already up to date", cp2.stdout)
        self.assertEqual(len(all_ecp_hook_entries(json.loads(s2))), 1)

    def test_existing_different_command_file_is_backed_up(self):
        self.seed_settings()
        (self.wb / "commands").mkdir()
        (self.wb / "commands" / "keyan.md").write_text("my custom keyan command", encoding="utf-8")
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb))
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        backups = list((self.wb / "ecp-mode" / "backups" / "commands").glob("keyan.md.*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "my custom keyan command")
        self.assertIn("[ECP_MODE_SWITCH:RESEARCH]", (self.wb / "commands" / "keyan.md").read_text(encoding="utf-8"))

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
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands").exists())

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
        self.assertFalse((self.wb / "ecp-mode").exists())
        self.assertFalse((self.wb / "commands").exists())

    def test_manifest_records_requested_python(self):
        self.seed_settings()
        cp = self.run_cli("install", "--workbuddy-home", str(self.wb), "--python", sys.executable)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        manifest = read_json(self.wb / "ecp-mode" / "install-manifest.json")
        self.assertEqual(manifest["python"], sys.executable)
        command = all_ecp_hook_entries(read_json(self.wb / "settings.json"))[0]["command"]
        self.assertIn(Path(sys.executable).as_posix(), command)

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
