# -*- coding: utf-8 -*-
"""Subprocess tests for hooks/ecp_mode_hook.py (the classic UserPromptSubmit hook)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "ecp_mode_hook.py"
CORE = ROOT / "core" / "ecp-research-core.md"


def wrap_ctx(inner: str) -> str:
    return (
        '<system-reminder data-role="user-context">\n<user_info>\nOS: win\n</user_info>\n</system-reminder>\n'
        '<system-reminder data-role="additional-data">\n<current_time>12:00</current_time>\n</system-reminder>\n'
        + inner
    )


class HookTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="ecp_hook_test_")
        self.state_dir = self._td.name

    def tearDown(self):
        self._td.cleanup()

    def run_raw(self, stdin_bytes: bytes, extra_env=None):
        env = dict(os.environ)
        env["ECP_MODE_STATE_DIR"] = self.state_dir
        if extra_env:
            env.update(extra_env)
        cp = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(HOOK)],
            input=stdin_bytes,
            capture_output=True,
            timeout=20,
            env=env,
        )
        return cp

    def run_hook(self, payload, extra_env=None):
        cp = self.run_raw(json.dumps(payload, ensure_ascii=False).encode("utf-8"), extra_env)
        self.assertEqual(cp.returncode, 0, "hook must always exit 0, stderr=%r" % cp.stderr[:300])
        self.assertEqual(cp.stderr, b"", "hook must never write stderr")
        self.assertTrue(all(b < 128 for b in cp.stdout), "stdout must be pure ASCII JSON")
        out = json.loads(cp.stdout.decode("ascii"))
        self.assertTrue(out.get("suppressOutput"))
        self.assertIsInstance(out.get("hookSpecificOutput"), dict)
        return out

    @staticmethod
    def ctx(out):
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def state(self, sid):
        return json.loads((Path(self.state_dir) / (sid + ".json")).read_text(encoding="utf-8"))

    def assert_state(self, sid, mode, turns):
        st = self.state(sid)
        self.assertEqual(st.get("mode"), mode)
        self.assertEqual(st.get("turns"), turns)
        self.assertEqual(st.get("v"), 2)
        self.assertIsInstance(st.get("updated_at"), int)


class TestSafetyContract(HookTestBase):
    def test_empty_stdin_no_context(self):
        cp = self.run_raw(b"")
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(cp.stderr, b"")
        out = json.loads(cp.stdout.decode("ascii"))
        self.assertNotIn("additionalContext", out["hookSpecificOutput"])

    def test_invalid_json_no_context(self):
        cp = self.run_raw(b"{broken json!!!")
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(cp.stderr, b"")
        out = json.loads(cp.stdout.decode("ascii"))
        self.assertNotIn("additionalContext", out["hookSpecificOutput"])

    def test_non_object_json_no_context(self):
        cp = self.run_raw(b"[1, 2, 3]")
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(cp.stderr, b"")
        out = json.loads(cp.stdout.decode("ascii"))
        self.assertNotIn("additionalContext", out["hookSpecificOutput"])

    def test_invalid_utf8_replaced_not_crash(self):
        cp = self.run_raw(b'{"session_id":"s_bad","prompt":"\xff\xfe test"}')
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(cp.stderr, b"")
        json.loads(cp.stdout.decode("ascii"))

    def test_path_traversal_session_id_is_sanitized(self):
        out = self.run_hook({"session_id": "../../evil", "prompt": "hello"})
        self.assertEqual(self.ctx(out), "")
        names = os.listdir(self.state_dir)
        self.assertTrue(all("/" not in n and "\\" not in n for n in names))
        self.assertFalse((Path(self.state_dir).parent / "evil.json").exists())

    def test_missing_core_file_falls_back_gracefully(self):
        missing = str(Path(self.state_dir) / "no-such-core.md")
        out = self.run_hook(
            {"session_id": "s_nocore", "prompt": "/keyan"},
            extra_env={"ECP_MODE_CORE_FILE": missing},
        )
        ctx = self.ctx(out)
        self.assertIn("科研模式", ctx)
        self.assertIn("<current_mode>", ctx)
        self.assertEqual(self.state("s_nocore")["mode"], "research")


class TestModeSwitching(HookTestBase):
    def test_daily_default_passthrough(self):
        out = self.run_hook({"session_id": "sA", "prompt": "帮我写个周报"})
        self.assertEqual(self.ctx(out), "")

    def test_expanded_keyan_template_injects_full_core(self):
        expanded = (
            "<command-message>keyan</command-message> <command-name>/keyan</command-name>\n"
            "[ECP_MODE_SWITCH:RESEARCH]\n这是明确的会话模式切换命令\n用户随命令附带的内容：\n"
        )
        out = self.run_hook({"session_id": "sA", "prompt": expanded})
        ctx = self.ctx(out)
        self.assertIn("<ecp_research_mode>", ctx)
        self.assertIn("已切入科研模式", ctx)
        self.assertEqual(self.state("sA")["mode"], "research")
        self.assert_state("sA", "research", 0)

    def test_raw_keyan_switches_and_forbids_searching_command(self):
        out = self.run_hook({"session_id": "sC", "prompt": "/keyan"})
        ctx = self.ctx(out)
        self.assertIn("已切入科研模式", ctx)
        self.assertIn("严禁去搜索", ctx)
        self.assertEqual(self.state("sC")["mode"], "research")

    def test_wrapped_user_query_keyan(self):
        out = self.run_hook({"session_id": "sD", "prompt": wrap_ctx("<user_query>/keyan</user_query>")})
        self.assertIn("已切入科研模式", self.ctx(out))
        self.assertEqual(self.state("sD")["mode"], "research")

    def test_chinese_punctuation_after_command_switches(self):
        out = self.run_hook({"session_id": "sCnCmd", "prompt": "/keyan，帮我建模"})
        self.assertIn("已切入科研模式", self.ctx(out))
        self.assertEqual(self.state("sCnCmd")["mode"], "research")
        out2 = self.run_hook({"session_id": "sCnCmd", "prompt": "/richang，收尾"})
        self.assertIn("已切回日常模式", self.ctx(out2))
        self.assertEqual(self.state("sCnCmd")["mode"], "daily")

    def test_marker_in_fenced_code_block_does_not_flip_research_mode(self):
        self.run_hook({"session_id": "sFence", "prompt": "/keyan"})
        msg = wrap_ctx(
            "<user_query>帮我看看这段文档里的标记是什么意思：\n"
            "```\n[ECP_MODE_SWITCH:DAILY]\n```\n它是不是一个开关？</user_query>"
        )
        out = self.run_hook({"session_id": "sFence", "prompt": msg})
        ctx = self.ctx(out)
        self.assertIn("科研模式", ctx)
        self.assertNotIn("已切回日常模式", ctx)
        self.assertEqual(self.state("sFence")["mode"], "research")
        self.assertEqual(self.state("sFence")["turns"], 1)

    def test_marker_in_code_block_does_not_switch_daily_session(self):
        sid = "sFenceD"
        msg = "<user_query>```\n[ECP_MODE_SWITCH:RESEARCH]\n```</user_query>"
        out = self.run_hook({"session_id": sid, "prompt": msg})
        self.assertEqual(self.ctx(out), "")
        self.assertFalse((Path(self.state_dir) / (sid + ".json")).exists())

    def test_keyan_with_inline_task(self):
        out = self.run_hook({"session_id": "sE", "prompt": "/keyan 只有7组均值数据想预测去除率"})
        ctx = self.ctx(out)
        self.assertIn("已切入科研模式", ctx)
        self.assertIn("<ecp_research_mode>", ctx)
        self.assertEqual(self.state("sE")["mode"], "research")

    def test_typo_keyang_switches(self):
        out = self.run_hook({"session_id": "s_typo", "prompt": wrap_ctx("<user_query>/keyang</user_query>")})
        ctx = self.ctx(out)
        self.assertIn("已切入科研模式", ctx)
        self.assertIn("严禁去搜索", ctx)
        self.assertEqual(self.state("s_typo")["mode"], "research")

    def test_typo_dropped_letter_richan_switches_back(self):
        self.run_hook({"session_id": "sT", "prompt": "/keyan"})
        out = self.run_hook({"session_id": "sT", "prompt": "/richan"})
        self.assertIn("已切回日常模式", self.ctx(out))
        self.assertEqual(self.state("sT")["mode"], "daily")

    def test_alias_ecp_research_and_daily(self):
        self.run_hook({"session_id": "sAlias", "prompt": "/ecp-research"})
        self.assertEqual(self.state("sAlias")["mode"], "research")
        self.run_hook({"session_id": "sAlias", "prompt": "/daily"})
        self.assertEqual(self.state("sAlias")["mode"], "daily")

    def test_chinese_aliases(self):
        out = self.run_hook({"session_id": "sCn", "prompt": "进入科研模式"})
        self.assertIn("已切入科研模式", self.ctx(out))
        self.assertEqual(self.state("sCn")["mode"], "research")
        out = self.run_hook({"session_id": "sCn", "prompt": "切回日常模式：顺便总结这段话"})
        self.assertIn("已切回日常模式", self.ctx(out))
        self.assertEqual(self.state("sCn")["mode"], "daily")

    def test_false_positive_protection(self):
        # Similar words / prose mentioning the commands must never switch modes.
        cases = [
            "/keynote 怎么做演讲",
            "/keyanxia is not a command",
            "我刚才是输入 /keyan 测试过",
            "科研模式是什么",
            "日常模式和科研模式有什么区别",
            "请问 /richang 是什么意思",
        ]
        for i, text in enumerate(cases):
            sid = "sFp%d" % i
            out = self.run_hook({"session_id": sid, "prompt": wrap_ctx("<user_query>%s</user_query>" % text)})
            self.assertEqual(self.ctx(out), "", "false positive on: %s" % text)
            self.assertFalse((Path(self.state_dir) / (sid + ".json")).exists(), "state written on: %s" % text)


class TestResearchLoop(HookTestBase):
    def test_followup_turns_inherit_compact_anchor(self):
        self.run_hook({"session_id": "sR", "prompt": "/keyan"})
        out = self.run_hook({"session_id": "sR", "prompt": wrap_ctx("<user_query>只有7个均值数据怎么建模</user_query>")})
        ctx = self.ctx(out)
        self.assertIn("科研模式（ECP）", ctx)
        self.assertIn("ecp-research-core.md", ctx)
        self.assert_state("sR", "research", 1)

    def test_twelfth_turn_reinjects_full_core(self):
        self.run_hook({"session_id": "s12", "prompt": "/keyan"})
        last = ""
        for i in range(12):
            last = self.ctx(self.run_hook({"session_id": "s12", "prompt": "turn %d" % (i + 1)}))
        self.assertIn("周期性重注入", last)
        self.assertIn("<ecp_research_mode>", last)
        self.assertEqual(self.state("s12")["turns"], 12)

    def test_session_isolation(self):
        self.run_hook({"session_id": "sA", "prompt": "/keyan"})
        out_b = self.run_hook({"session_id": "sB", "prompt": "帮我润色一句话"})
        self.assertEqual(self.ctx(out_b), "")
        out_a = self.run_hook({"session_id": "sA", "prompt": "继续"})
        self.assertIn("科研模式", self.ctx(out_a))

    def test_anchored_research_marker_wins_over_prose_daily_marker(self):
        prompt = (
            "<command-message>keyan</command-message> <command-name>/keyan</command-name>\n"
            "[ECP_MODE_SWITCH:RESEARCH]\n"
            "用户附带任务：请解释为什么 [ECP_MODE_SWITCH:DAILY] 标记不会把科研模式切回日常\n"
        )
        out = self.run_hook({"session_id": "sMix", "prompt": prompt})
        self.assertIn("已切入科研模式", self.ctx(out))
        self.assertEqual(self.state("sMix")["mode"], "research")

    def test_richang_switch_injects_reset_context_then_daily_passthrough(self):
        self.run_hook({"session_id": "sA", "prompt": "/keyan"})
        out = self.run_hook({"session_id": "sA", "prompt": "/richang"})
        ctx = self.ctx(out)
        self.assertIn("已切回日常模式", ctx)
        self.assertIn("失效", ctx)
        self.assert_state("sA", "daily", 0)
        out2 = self.run_hook({"session_id": "sA", "prompt": "普通日常问题"})
        self.assertEqual(self.ctx(out2), "")

    def test_expanded_richang_marker(self):
        self.run_hook({"session_id": "sM", "prompt": "/keyan"})
        out = self.run_hook({"session_id": "sM", "prompt": "[ECP_MODE_SWITCH:DAILY]\nbody"})
        self.assertIn("已切回日常模式", self.ctx(out))
        self.assertEqual(self.state("sM")["mode"], "daily")

    def test_debug_log_is_metadata_only_by_default(self):
        secret = "这是我的私密研究想法-20261231"
        self.run_hook({"session_id": "sPriv", "prompt": "/keyan"})
        self.run_hook({"session_id": "sPriv", "prompt": secret})
        log = (Path(self.state_dir) / "hook_debug.log").read_text(encoding="ascii")
        self.assertIn("switch_research", log)
        self.assertIn("research_turn_1", log)
        self.assertNotIn("私密", log)
        # ASCII JSON escapes would contain \u79c1 if prompt text were logged at all
        self.assertNotIn("\\u79c1", log)

    def test_debug_can_be_disabled(self):
        self.run_hook({"session_id": "sOff", "prompt": "hello"}, extra_env={"ECP_MODE_DEBUG": "0"})
        self.assertFalse((Path(self.state_dir) / "hook_debug.log").exists())


class TestStateLifecycle(HookTestBase):
    def _age(self, path: Path, seconds_ago: float) -> None:
        ts = time.time() - seconds_ago
        os.utime(path, (ts, ts))

    def test_switch_prunes_idle_session_states_and_abandoned_tmp_files(self):
        state_dir = Path(self.state_dir)
        old = state_dir / "s_old.json"
        old.write_text(json.dumps({"mode": "research", "turns": 4}), encoding="utf-8")
        fresh = state_dir / "s_fresh.json"
        fresh.write_text(json.dumps({"mode": "research", "turns": 1}), encoding="utf-8")
        stale_tmp = state_dir / ".tmp-s_old-999.json"
        stale_tmp.write_text("{}", encoding="utf-8")

        self._age(old, 40 * 86400)
        self._age(fresh, 2 * 86400)
        self._age(stale_tmp, 3 * 3600)

        self.run_hook({"session_id": "s_new", "prompt": "/keyan"})

        self.assertFalse(old.exists(), "idle session state older than 30 days must be pruned")
        self.assertTrue(fresh.exists(), "a 2-day-old session state must be kept")
        self.assertFalse(stale_tmp.exists(), "abandoned tmp file older than 1h must be pruned")
        self.assert_state("s_new", "research", 0)

    def test_state_ttl_is_configurable_via_env(self):
        state_dir = Path(self.state_dir)
        recent = state_dir / "s_recent.json"
        recent.write_text(json.dumps({"mode": "research", "turns": 2}), encoding="utf-8")
        self._age(recent, 2 * 86400)

        # Default 30-day TTL keeps it; a 1-day TTL set via env prunes it on the next switch.
        self.run_hook({"session_id": "s_check", "prompt": "/keyan"})
        self.assertTrue(recent.exists())

        self.run_hook(
            {"session_id": "s_tight", "prompt": "/keyan"},
            extra_env={"ECP_MODE_STATE_TTL_DAYS": "1"},
        )
        self.assertFalse(recent.exists())

    def test_pruning_never_touches_debug_log(self):
        self.run_hook({"session_id": "s_debug", "prompt": "/keyan"})
        log = Path(self.state_dir) / "hook_debug.log"
        self.assertTrue(log.exists())
        self._age(log, 400 * 86400)
        self.run_hook({"session_id": "s_debug", "prompt": "/richang"})
        self.assertTrue(log.exists(), "hook_debug.log has its own size-based rotation")

    def test_old_schema_state_without_metadata_is_still_readable(self):
        legacy = Path(self.state_dir) / "s_legacy.json"
        legacy.write_text(json.dumps({"mode": "research", "turns": 11}), encoding="utf-8")
        out = self.run_hook({"session_id": "s_legacy", "prompt": "继续分析"})
        self.assertIn("周期性重注入", self.ctx(out))
        self.assert_state("s_legacy", "research", 12)

    def test_prune_keeps_recent_tmp_files_even_with_zero_ttl(self):
        state_dir = Path(self.state_dir)
        recent_tmp = state_dir / ".tmp-s_x-123.json"
        recent_tmp.write_text("{}", encoding="utf-8")
        self._age(recent_tmp, 600)  # 10 minutes old
        self.run_hook(
            {"session_id": "s_zero", "prompt": "/keyan"},
            extra_env={"ECP_MODE_STATE_TTL_DAYS": "0"},
        )
        self.assertTrue(recent_tmp.exists(), "TTL sweep must skip dot-files; tmp files are only pruned after 1h")

    def test_periodic_reinjection_also_prunes_idle_states(self):
        state_dir = Path(self.state_dir)
        periodic = state_dir / "s_periodic.json"
        # Legacy layout (no v / updated_at): must stay readable and be upgraded on write.
        periodic.write_text(json.dumps({"mode": "research", "turns": 11}), encoding="utf-8")
        idle = state_dir / "s_idle.json"
        idle.write_text(json.dumps({"mode": "research", "turns": 3}), encoding="utf-8")
        self._age(idle, 40 * 86400)

        out = self.run_hook({"session_id": "s_periodic", "prompt": "继续"})

        self.assertIn("周期性重注入", self.ctx(out))
        self.assertFalse(idle.exists(), "periodic re-injection turn must prune idle session states")
        self.assertTrue(periodic.exists(), "the current session state must never be pruned")
        self.assert_state("s_periodic", "research", 12)


class TestTightChineseCommandE2E(HookTestBase):
    def test_keyan_tight_cjk_switches_and_executes_task(self):
        sid = "s_tight_cn"
        out = self.run_hook({"session_id": sid, "prompt": wrap_ctx("<user_query>/keyan联网找一道数模题，并完整的完成他</user_query>")})
        ctx = self.ctx(out)
        self.assertIn("已切入科研模式", ctx)
        self.assertIn("<ecp_research_mode>", ctx)
        self.assertIn("<task_from_command>\n联网找一道数模题，并完整的完成他\n</task_from_command>", ctx)
        self.assertIn("严禁去搜索", ctx)
        self.assert_state(sid, "research", 0)

        # 后续普通科研轮次持续注入精简锚点
        out2 = self.run_hook({"session_id": sid, "prompt": "继续"})
        self.assertIn("科研模式（ECP）", self.ctx(out2))
        self.assert_state(sid, "research", 1)

    def test_richang_tight_cjk_switches_back_to_daily_with_task(self):
        sid = "s_tight_daily"
        self.run_hook({"session_id": sid, "prompt": "/keyan"})
        out = self.run_hook({"session_id": sid, "prompt": wrap_ctx("<user_query>/richang收尾整理文档</user_query>")})
        ctx = self.ctx(out)
        self.assertIn("已切回日常模式", ctx)
        self.assertIn("<task_from_command>\n收尾整理文档\n</task_from_command>", ctx)
        self.assertNotIn("<ecp_research_mode>", ctx)
        self.assert_state(sid, "daily", 0)

    def test_hook_and_template_decisions_never_contradict(self):
        # 模拟宿主引擎 isCommand: n == name or n.startswith(name + ' ') 才会展开模板
        # 不变量：只要展开模板，钩子 marker 判定必须与钩子命令判定一致（不会模板说切了但钩子没切/反向）
        inputs = [
            "/keyan", "/keyan 建模", "/keyan联网找题", "/keyan，帮我建模",
            "/keyan\u3000建模", "/richang", "/richang 收尾", "/richang收尾", "/richang。",
        ]
        for i, raw in enumerate(inputs):
            with self.subTest(raw=raw):
                name = "/richang" if raw.startswith("/richang") else "/keyan"
                expected_mode = "daily" if name == "/richang" else "research"
                engine_expands = (raw == name or raw.startswith(name + " "))
                sid = f"s_cons_{i}"
                out = self.run_hook({"session_id": sid, "prompt": raw})
                # 钩子必须识别全部这 8 种合法分隔/连写切换输入
                self.assert_state(sid, expected_mode, 0)
                if engine_expands:
                    # 构造展开后的模板消息：command-name 标签 + 模板标记 + 模板正文
                    tpl = Path(ROOT / "commands" / ("richang.md" if expected_mode == "daily" else "keyan.md")).read_text(encoding="utf-8")
                    body = tpl.split("---", 2)[2]
                    args_part = raw[len(name):].strip()
                    args_tag = f" <command-args>{args_part}</command-args>" if args_part else ""
                    expanded = f"<command-message>{name[1:]}</command-message> <command-name>{name}</command-name>{args_tag}\n{body}"
                    out2 = self.run_hook({"session_id": sid + "_exp", "prompt": expanded})
                    self.assert_state(sid + "_exp", expected_mode, 0)
                    ctx2 = self.ctx(out2)
                    if args_part:
                        self.assertIn(args_part, ctx2)
                    else:
                        # 空参数展开模板时，不能把模板正文或字面量 $ARGUMENTS 当成附带任务
                        self.assertNotIn("<task_from_command>", ctx2)
                else:
                    # 模板未展开时模型收到原始 user_query + 钩子注入：钩子注入必须自足且明确指出参数
                    self.assertIn("<current_mode>", self.ctx(out))

    def test_command_templates_use_conditional_honest_wording(self):
        for fname in ("keyan.md", "richang.md"):
            txt = (ROOT / "commands" / fname).read_text(encoding="utf-8")
            self.assertIn("<system-reminder data-role=\"hook\">", txt)
            self.assertIn("$ARGUMENTS", txt)
            self.assertIn("残留字面量", txt)
            self.assertNotIn("钩子已在本轮注入了完整的", txt)
        self.assertIn("core/ecp-research-core.md", (ROOT / "commands" / "keyan.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
