# -*- coding: utf-8 -*-
"""Pure-function unit tests for hooks/ecp_mode_hook.py (in-process, no subprocess).

The hook module is loaded by file path under a dedicated module name; its
``if __name__ == "__main__"`` guard keeps ``main()`` from running.
Every test restores ``os.environ`` and the module globals afterwards.
"""
import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "ecp_mode_hook.py"
CORE = ROOT / "core" / "ecp-research-core.md"


def load_hook_module():
    module_name = "ecp_mode_hook_loaded_for_unit_tests"
    spec = importlib.util.spec_from_file_location(module_name, str(HOOK))
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError("cannot load hook module from %s" % HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hook = load_hook_module()

DEFAULT_TTL_SECONDS = 2592000.0  # 30 days * 86400
ENV_KEYS = (
    "ECP_MODE_STATE_DIR",
    "ECP_MODE_CORE_FILE",
    "ECP_MODE_STATE_TTL_DAYS",
    "ECP_MODE_DEBUG",
)


def wrap_ctx(inner: str) -> str:
    """Same wrapper shape as tests/test_hook.py: two system-reminder blocks + inner text."""
    return (
        '<system-reminder data-role="user-context">\n<user_info>\nOS: win\n</user_info>\n</system-reminder>\n'
        '<system-reminder data-role="additional-data">\n<current_time>12:00</current_time>\n</system-reminder>\n'
        + inner
    )


class HookUnitBase(unittest.TestCase):
    """Isolates env vars, module globals and a scratch directory for every test."""

    def setUp(self):
        self._env_backup = {k: os.environ.get(k) for k in ENV_KEYS}
        self._globals_backup = dict(vars(hook))
        for k in ENV_KEYS:
            os.environ.pop(k, None)
        self._td = tempfile.TemporaryDirectory(prefix="ecp_hook_units_")
        self.addCleanup(self._td.cleanup)
        self.tmpdir = Path(self._td.name)

    def tearDown(self):
        for k in list(vars(hook).keys()):
            if k not in self._globals_backup:
                delattr(hook, k)
        for k, v in self._globals_backup.items():
            setattr(hook, k, v)
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class TestMatchSwitchCmd(HookUnitBase):
    def test_exact_research_commands_match_only_research_list(self):
        self.assertTrue(hook.RESEARCH_COMMANDS)
        for cmd in hook.RESEARCH_COMMANDS:
            with self.subTest(cmd=cmd):
                self.assertTrue(hook.match_switch_cmd(cmd, hook.RESEARCH_COMMANDS))
                self.assertFalse(hook.match_switch_cmd(cmd, hook.DAILY_COMMANDS))

    def test_exact_daily_commands_match_only_daily_list(self):
        self.assertTrue(hook.DAILY_COMMANDS)
        for cmd in hook.DAILY_COMMANDS:
            with self.subTest(cmd=cmd):
                self.assertTrue(hook.match_switch_cmd(cmd, hook.DAILY_COMMANDS))
                self.assertFalse(hook.match_switch_cmd(cmd, hook.RESEARCH_COMMANDS))

    def test_mixed_case_is_matched_case_insensitively(self):
        research_cases = ["/KEYAN", "/KeyAn", "/ECP-RESEARCH", "/Ecp-Research"]
        for text in research_cases:
            with self.subTest(text=text):
                self.assertTrue(hook.match_switch_cmd(text, hook.RESEARCH_COMMANDS))
        for text in ("/RICHANG", "/RichAng", "/ECP-DAILY", "/Daily", "/DAILY"):
            with self.subTest(text=text):
                self.assertTrue(hook.match_switch_cmd(text, hook.DAILY_COMMANDS))

    def test_commands_with_arguments_are_matched(self):
        cases = [
            ("/keyan 我要建模", hook.RESEARCH_COMMANDS),
            ("/keyan\t只有7组均值数据", hook.RESEARCH_COMMANDS),
            ("/keyan\n顺便看看思路", hook.RESEARCH_COMMANDS),
            ("/keyan\r\n建模", hook.RESEARCH_COMMANDS),
            ("/keyan:建模", hook.RESEARCH_COMMANDS),
            ("/keyan：建模", hook.RESEARCH_COMMANDS),
            ("/ecp-research 帮我看看", hook.RESEARCH_COMMANDS),
            ("/richang：总结", hook.DAILY_COMMANDS),
            ("/richang: 总结一下", hook.DAILY_COMMANDS),
            ("/daily 汇报进度", hook.DAILY_COMMANDS),
            ("/daily\t继续", hook.DAILY_COMMANDS),
            ("/ecp-daily：收尾", hook.DAILY_COMMANDS),
            ("  /keyan  \n", hook.RESEARCH_COMMANDS),
            # Chinese full-width punctuation is a valid command separator too.
            ("/keyan，帮我建模", hook.RESEARCH_COMMANDS),
            ("/keyan。", hook.RESEARCH_COMMANDS),
            ("/keyan；任务", hook.RESEARCH_COMMANDS),
            ("/keyan！紧急", hook.RESEARCH_COMMANDS),
            ("/keyan？确认一下", hook.RESEARCH_COMMANDS),
            ("/keyan、建模", hook.RESEARCH_COMMANDS),
            ("/richang，收尾", hook.DAILY_COMMANDS),
            ("/richang。", hook.DAILY_COMMANDS),
            ("/ecp-research，任务", hook.RESEARCH_COMMANDS),
            ("/ecp-daily；收尾", hook.DAILY_COMMANDS),
        ]
        for text, names in cases:
            with self.subTest(text=text):
                self.assertTrue(hook.match_switch_cmd(text, names))

    def test_one_extra_trailing_letter_is_tolerated(self):
        cases = [
            ("/keyang", hook.RESEARCH_COMMANDS),
            ("/keyanx", hook.RESEARCH_COMMANDS),
            ("/KEYANG", hook.RESEARCH_COMMANDS),
            ("/keyang 建模", hook.RESEARCH_COMMANDS),
            ("/ecp-researchx", hook.RESEARCH_COMMANDS),
            ("/richanga", hook.DAILY_COMMANDS),
            ("/richangx", hook.DAILY_COMMANDS),
            ("/dailyx", hook.DAILY_COMMANDS),
            ("/dailys", hook.DAILY_COMMANDS),
            ("/ecp-dailyx", hook.DAILY_COMMANDS),
        ]
        for text, names in cases:
            with self.subTest(text=text):
                self.assertTrue(hook.match_switch_cmd(text, names))

    def test_two_extra_letters_are_rejected(self):
        cases = [
            ("/keyanxy", hook.RESEARCH_COMMANDS),
            ("/ecp-researchxy", hook.RESEARCH_COMMANDS),
            ("/richangxy", hook.DAILY_COMMANDS),
            ("/dailyxy", hook.DAILY_COMMANDS),
            ("/dailyss", hook.DAILY_COMMANDS),
            ("/ecp-dailyxy", hook.DAILY_COMMANDS),
        ]
        for text, names in cases:
            with self.subTest(text=text):
                self.assertFalse(hook.match_switch_cmd(text, names))

    def test_non_trailing_typos_are_not_tolerated(self):
        for text in ("/ekyan", "/keyna", "/keyn", "/richnag", "/richng", "/aily", "/ecp-aily"):
            with self.subTest(text=text):
                self.assertFalse(hook.match_switch_cmd(text, hook.RESEARCH_COMMANDS))
                self.assertFalse(hook.match_switch_cmd(text, hook.DAILY_COMMANDS))

    def test_one_dropped_letter_is_tolerated_only_for_long_names(self):
        # >= 6 letters (slash excluded) tolerate one dropped trailing letter:
        # /richan -> /richang, /ecp-researc -> /ecp-research, /ecp-dail -> /ecp-daily.
        self.assertTrue(hook.match_switch_cmd("/richan", hook.DAILY_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/richan", hook.RESEARCH_COMMANDS))
        self.assertTrue(hook.match_switch_cmd("/ecp-researc", hook.RESEARCH_COMMANDS))
        self.assertTrue(hook.match_switch_cmd("/ECP-RESEARC", hook.RESEARCH_COMMANDS))
        self.assertTrue(hook.match_switch_cmd("/ecp-dail", hook.DAILY_COMMANDS))
        self.assertTrue(hook.match_switch_cmd("/Richan", hook.DAILY_COMMANDS))
        self.assertTrue(hook.match_switch_cmd("/richan 继续", hook.DAILY_COMMANDS))
        # 5-letter commands (/keyan, /daily) are too short for dropped-letter tolerance.
        self.assertFalse(hook.match_switch_cmd("/keya", hook.RESEARCH_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/keya", hook.DAILY_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/dail", hook.DAILY_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/dail", hook.RESEARCH_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/dai", hook.DAILY_COMMANDS))
        # Dropping two letters from a long name is still rejected.
        self.assertFalse(hook.match_switch_cmd("/richa", hook.DAILY_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/ecp-dai", hook.DAILY_COMMANDS))

    def test_non_command_inputs_are_rejected(self):
        cases = [
            "keyan",
            "richang",
            "/keynote 演讲",
            "/keynotes are",
            "/keyanxia is not a command",
            "/",
            "",
            "   ",
            None,
            "/ keyan",
            "/keyan,hi",
            "/keyan/foo",
            # ASCII contiguous non-typo strings and subpath/comma forms are still rejected.
            "/keyanadd",
            "请用 /keyan 进入科研模式",
            "我刚才输入了 /richang 测试",
            "keyan /richang",
        ]
        for text in cases:
            with self.subTest(text=text):
                self.assertFalse(hook.match_switch_cmd(text, hook.RESEARCH_COMMANDS))
                self.assertFalse(hook.match_switch_cmd(text, hook.DAILY_COMMANDS))


class TestChineseAliasSwitch(HookUnitBase):
    def _alias_cases(self):
        cases = []
        for alias in hook.RESEARCH_ALIASES:
            cases.append((alias, hook.RESEARCH_ALIASES, hook.DAILY_ALIASES))
        for alias in hook.DAILY_ALIASES:
            cases.append((alias, hook.DAILY_ALIASES, hook.RESEARCH_ALIASES))
        return cases

    def test_each_alias_exact_and_colon_forms(self):
        self.assertTrue(hook.RESEARCH_ALIASES)
        self.assertTrue(hook.DAILY_ALIASES)
        for alias, own, other in self._alias_cases():
            with self.subTest(alias=alias):
                self.assertTrue(hook.is_chinese_alias_switch(alias, own))
                self.assertTrue(hook.is_chinese_alias_switch(alias + "：", own))
                self.assertTrue(hook.is_chinese_alias_switch(alias + ":", own))
                self.assertTrue(hook.is_chinese_alias_switch(alias + "：顺便总结这段话", own))
                self.assertTrue(hook.is_chinese_alias_switch(alias + ": please continue", own))
                self.assertFalse(hook.is_chinese_alias_switch(alias, other))

    def test_surrounding_whitespace_is_stripped(self):
        for alias, own, _ in self._alias_cases():
            with self.subTest(alias=alias):
                self.assertTrue(hook.is_chinese_alias_switch("  " + alias + "  ", own))
                self.assertTrue(hook.is_chinese_alias_switch("\t" + alias + "\n", own))
                self.assertTrue(hook.is_chinese_alias_switch(" " + alias + "：任务", own))

    def test_alias_followed_by_space_or_comma_is_not_a_switch(self):
        for alias, own, _ in self._alias_cases():
            with self.subTest(alias=alias):
                self.assertFalse(hook.is_chinese_alias_switch(alias + " 帮我看看", own))
                self.assertFalse(hook.is_chinese_alias_switch(alias + "，顺便", own))
                self.assertFalse(hook.is_chinese_alias_switch(alias + "。", own))

    def test_ordinary_sentences_mentioning_modes_are_not_switches(self):
        cases = [
            "科研模式是什么",
            "日常模式和科研模式区别",
            "进入科研模式 帮我看看",
            "我想进入科研模式可以吗",
            "开启科研模式之后会怎样",
            "退出科研模式的后果",
            "切回日常模式吧",
            "切换科研模式",
            "科研模式",
            "日常模式",
            "：进入科研模式",
            "请大家进入科研模式：",
            "日常模式和科研模式区别有哪些",
        ]
        for text in cases:
            with self.subTest(text=text):
                self.assertFalse(hook.is_chinese_alias_switch(text, hook.RESEARCH_ALIASES))
                self.assertFalse(hook.is_chinese_alias_switch(text, hook.DAILY_ALIASES))

    def test_empty_inputs(self):
        for text in ("", "   ", None, "：", ":"):
            with self.subTest(text=text):
                self.assertFalse(hook.is_chinese_alias_switch(text, hook.RESEARCH_ALIASES))
                self.assertFalse(hook.is_chinese_alias_switch(text, hook.DAILY_ALIASES))


class TestExtractUserText(HookUnitBase):
    def test_empty_none_and_whitespace_only(self):
        self.assertEqual(hook.extract_user_text(""), "")
        self.assertEqual(hook.extract_user_text(None), "")
        self.assertEqual(hook.extract_user_text("   \n\t "), "")

    def test_research_marker_is_returned_verbatim(self):
        raw = "前言\n[ECP_MODE_SWITCH:RESEARCH]\n这是明确的会话模式切换命令\n用户随命令附带的内容：\n"
        self.assertEqual(hook.extract_user_text(raw), raw)
        # The marker wins over every other shape and whitespace is not trimmed.
        raw2 = (
            "  [ECP_MODE_SWITCH:RESEARCH]\n"
            "<command-name>/richang</command-name>\n"
            "<user_query>/richang</user_query>\n"
            "<system-reminder data-role=\"x\">hidden</system-reminder>  "
        )
        self.assertEqual(hook.extract_user_text(raw2), raw2)

    def test_daily_marker_is_returned_verbatim(self):
        raw = "[ECP_MODE_SWITCH:DAILY]\nbody <user_query>/keyan</user_query>"
        self.assertEqual(hook.extract_user_text(raw), raw)
        raw2 = "\n[ECP_MODE_SWITCH:DAILY]\n"
        self.assertEqual(hook.extract_user_text(raw2), raw2)

    def test_command_name_without_args(self):
        self.assertEqual(hook.extract_user_text("<command-name>/keyan</command-name>"), "/keyan")
        self.assertEqual(hook.extract_user_text("<command-name>\n/keyan\n</command-name>"), "/keyan")
        raw = "<command-message>richang</command-message> <command-name> /richang </command-name>"
        self.assertEqual(hook.extract_user_text(raw), "/richang")

    def test_command_name_with_args_is_joined_with_single_space(self):
        raw = "<command-name>/keyan</command-name>\n<command-args> 建模 </command-args>"
        self.assertEqual(hook.extract_user_text(raw), "/keyan 建模")
        raw_multi = (
            "<command-name>/keyan</command-name>\n"
            "<command-args> 第一行\n第二行 </command-args>"
        )
        self.assertEqual(hook.extract_user_text(raw_multi), "/keyan 第一行\n第二行")
        raw_blank_args = (
            "<command-name>/richang</command-name>\n<command-args>   </command-args>"
        )
        self.assertEqual(hook.extract_user_text(raw_blank_args), "/richang")

    def test_command_name_wins_over_user_query_and_reminders(self):
        raw = (
            '<system-reminder data-role="user-context">\n<user_info>\nOS: win\n</user_info>\n</system-reminder>\n'
            "<command-name>/richang</command-name>\n"
            "<command-args> 总结 </command-args>\n"
            "<user_query>/keyan</user_query>"
        )
        self.assertEqual(hook.extract_user_text(raw), "/richang 总结")

    def test_last_user_query_block_is_used_and_stripped(self):
        raw = "<user_query>第一个</user_query>\n<user_query>  /keyan  </user_query>"
        self.assertEqual(hook.extract_user_text(raw), "/keyan")
        raw3 = (
            "<user_query>line1\nline2</user_query>"
            "<user_query>\n  第二个\n 任务 \n</user_query>"
        )
        self.assertEqual(hook.extract_user_text(raw3), "第二个\n 任务")

    def test_user_query_inside_system_reminder_wrapper(self):
        self.assertEqual(
            hook.extract_user_text(wrap_ctx("<user_query> 只有7个均值数据 </user_query>")),
            "只有7个均值数据",
        )
        self.assertEqual(
            hook.extract_user_text(wrap_ctx("<user_query>/keyan</user_query>")),
            "/keyan",
        )

    def test_plain_text_after_stripping_system_reminders(self):
        self.assertEqual(hook.extract_user_text(wrap_ctx("普通文本")), "普通文本")
        self.assertEqual(hook.extract_user_text(wrap_ctx("  多行\n文本  ")), "多行\n文本")
        raw = '你好\n<system-reminder data-role="x">隐藏</system-reminder>'
        self.assertEqual(hook.extract_user_text(raw), "你好")
        raw_two_blocks = (
            '<system-reminder data-role="user-context">\n<user_info>\nOS: win\n</user_info>\n</system-reminder>\n'
            "第一段\n"
            '<system-reminder data-role="additional-data">\n<current_time>12:00</current_time>\n</system-reminder>\n'
        )
        self.assertEqual(hook.extract_user_text(raw_two_blocks), "第一段")

    def test_reminder_only_prompt_falls_back_to_raw_stripped(self):
        raw = '  <system-reminder data-role="x">只有提醒</system-reminder>  '
        self.assertEqual(hook.extract_user_text(raw), raw.strip())

    def test_plain_text_is_returned_stripped(self):
        self.assertEqual(hook.extract_user_text("  帮我润色一句话  "), "帮我润色一句话")
        self.assertEqual(hook.extract_user_text("/keyan"), "/keyan")
        self.assertEqual(hook.extract_user_text("\n继续分析\n"), "继续分析")
        self.assertEqual(hook.extract_user_text("只有7组均值数据想预测去除率"), "只有7组均值数据想预测去除率")


class TestSafeSessionId(HookUnitBase):
    SAFE_RE = re.compile(r"^[A-Za-z0-9_-]+$")

    def assertSafe(self, result):
        self.assertIsInstance(result, str)
        self.assertTrue(result)
        self.assertRegex(result, self.SAFE_RE)
        self.assertNotIn("/", result)
        self.assertNotIn("\\", result)
        self.assertNotIn("..", result)

    def test_falsy_inputs_fall_back_to_default(self):
        for raw in (None, "", 0):
            with self.subTest(raw=raw):
                self.assertEqual(hook.safe_session_id(raw), "default")

    def test_whitespace_only_falls_back_to_default(self):
        for raw in ("   ", "\t\n", " \t\r\n "):
            with self.subTest(raw=repr(raw)):
                self.assertEqual(hook.safe_session_id(raw), "default")
                self.assertSafe(hook.safe_session_id(raw))

    def test_surrounding_whitespace_is_stripped(self):
        self.assertEqual(hook.safe_session_id("  sX  "), "sX")
        self.assertEqual(hook.safe_session_id("\t会话-1\n"), "__-1")
        self.assertEqual(hook.safe_session_id("  " + "c" * 200 + "  "), "c" * 120)

    def test_path_traversal_is_neutralized(self):
        for raw in ("../../evil", "..\\..\\evil", "a/b/c", "C:\\Windows\\x", "..", "."):
            with self.subTest(raw=raw):
                self.assertSafe(hook.safe_session_id(raw))
        self.assertEqual(hook.safe_session_id("../../evil"), "______evil")
        self.assertEqual(hook.safe_session_id("..\\..\\evil"), "______evil")
        self.assertEqual(hook.safe_session_id("a/b/c"), "a_b_c")
        self.assertEqual(hook.safe_session_id("C:\\Windows\\x"), "C__Windows_x")
        self.assertEqual(hook.safe_session_id(".."), "__")

    def test_length_is_capped_at_120(self):
        long_id = "s" * 130 + "/../../"
        out = hook.safe_session_id(long_id)
        self.assertEqual(len(out), 120)
        self.assertEqual(out, "s" * 120)
        self.assertSafe(out)

        exact = "b" * 120
        self.assertEqual(hook.safe_session_id(exact), exact)
        self.assertEqual(len(hook.safe_session_id("b" * 121)), 120)

        mixed = hook.safe_session_id("a" * 119 + "/" + "b" * 10)
        self.assertEqual(len(mixed), 120)
        self.assertEqual(mixed, "a" * 119 + "_")

    def test_valid_characters_are_preserved(self):
        for raw in ("sess-001", "sess_ABC_123", "abc-DEF_123", "A1_b-2", "default"):
            with self.subTest(raw=raw):
                self.assertEqual(hook.safe_session_id(raw), raw)

    def test_non_ascii_and_separators_become_underscores(self):
        self.assertEqual(hook.safe_session_id("会话-1"), "__-1")
        self.assertEqual(hook.safe_session_id("用户 abc"), "___abc")
        self.assertEqual(hook.safe_session_id("a  b"), "a__b")
        self.assertEqual(hook.safe_session_id("a b"), "a_b")
        self.assertEqual(hook.safe_session_id("sess/2026.12"), "sess_2026_12")
        self.assertEqual(hook.safe_session_id("会话"), "__")

    def test_numeric_id_is_stringified(self):
        self.assertEqual(hook.safe_session_id(123), "123")
        self.assertSafe(hook.safe_session_id(123))


class TestStateTtlSeconds(HookUnitBase):
    def test_default_when_env_unset(self):
        self.assertNotIn("ECP_MODE_STATE_TTL_DAYS", os.environ)
        self.assertEqual(hook.state_ttl_seconds(), DEFAULT_TTL_SECONDS)
        self.assertEqual(hook.state_ttl_seconds(), 30 * 86400)
        self.assertIsInstance(hook.state_ttl_seconds(), float)

    def test_valid_values_are_converted_to_seconds(self):
        cases = [
            ("0", 0.0),
            ("0.5", 43200.0),
            (" 2 ", 172800.0),
            ("1", 86400.0),
            ("30", 2592000.0),
            ("0.25", 21600.0),
            ("0.0", 0.0),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                os.environ["ECP_MODE_STATE_TTL_DAYS"] = raw
                value = hook.state_ttl_seconds()
                self.assertEqual(value, expected)
                self.assertIsInstance(value, float)

    def test_invalid_or_out_of_range_values_fall_back_to_default(self):
        cases = ["-1", "abc", "36500", "36500.0", "", "   ", "inf", "nan", "-0.1", "1e9", "30d", "0,5"]
        for raw in cases:
            with self.subTest(raw=raw):
                os.environ["ECP_MODE_STATE_TTL_DAYS"] = raw
                self.assertEqual(hook.state_ttl_seconds(), DEFAULT_TTL_SECONDS)

    def test_upper_boundary_is_exclusive(self):
        os.environ["ECP_MODE_STATE_TTL_DAYS"] = "36499.5"
        self.assertEqual(hook.state_ttl_seconds(), 36499.5 * 86400.0)
        os.environ["ECP_MODE_STATE_TTL_DAYS"] = "36500"
        self.assertEqual(hook.state_ttl_seconds(), DEFAULT_TTL_SECONDS)

    def test_value_is_read_on_every_call(self):
        os.environ["ECP_MODE_STATE_TTL_DAYS"] = "0"
        self.assertEqual(hook.state_ttl_seconds(), 0.0)
        os.environ["ECP_MODE_STATE_TTL_DAYS"] = "3"
        self.assertEqual(hook.state_ttl_seconds(), 259200.0)
        os.environ.pop("ECP_MODE_STATE_TTL_DAYS")
        self.assertEqual(hook.state_ttl_seconds(), DEFAULT_TTL_SECONDS)


class TestLoadCoreText(HookUnitBase):
    def test_env_core_file_is_read(self):
        core = self.tmpdir / "custom-core.md"
        core.write_text("# hello核心\nline2\n", encoding="utf-8")
        os.environ["ECP_MODE_CORE_FILE"] = str(core)
        self.assertEqual(hook.load_core_text(), "# hello核心\nline2\n")

    def test_missing_env_core_file_returns_empty(self):
        os.environ["ECP_MODE_CORE_FILE"] = str(self.tmpdir / "no-such-core.md")
        self.assertEqual(hook.load_core_text(), "")

    def test_blank_env_core_file_falls_back_to_repo_core(self):
        expected = CORE.read_text(encoding="utf-8")
        self.assertIn("<ecp_research_mode>", expected)
        for blank in ("", "   ", "\t"):
            with self.subTest(blank=repr(blank)):
                os.environ["ECP_MODE_CORE_FILE"] = blank
                self.assertEqual(hook.load_core_text(), expected)

    def test_core_path_pointing_to_directory_returns_empty(self):
        os.environ["ECP_MODE_CORE_FILE"] = str(self.tmpdir)
        self.assertEqual(hook.load_core_text(), "")

    def test_unset_env_returns_repo_core(self):
        self.assertNotIn("ECP_MODE_CORE_FILE", os.environ)
        expected = CORE.read_text(encoding="utf-8")
        self.assertIn("<ecp_research_mode>", expected)
        text = hook.load_core_text()
        self.assertEqual(text, expected)
        self.assertIn("<ecp_research_mode>", text)


class TestSwitchMarkerAndSeparators(HookUnitBase):
    def test_fullwidth_and_nbsp_separators_are_accepted(self):
        for sep in ("\u3000", "\u00a0"):
            with self.subTest(sep=repr(sep)):
                self.assertTrue(hook.match_switch_cmd("/keyan" + sep + "建模", hook.RESEARCH_COMMANDS))
                self.assertTrue(hook.match_switch_cmd("/richang" + sep, hook.DAILY_COMMANDS))

    def test_detect_switch_marker_prefers_line_anchored_marker(self):
        prompt = "[ECP_MODE_SWITCH:RESEARCH]\nbody mentions [ECP_MODE_SWITCH:DAILY] in prose"
        self.assertEqual(hook.detect_switch_marker(prompt), "research")
        self.assertEqual(hook.detect_switch_marker("[ECP_MODE_SWITCH:DAILY]\nbody [ECP_MODE_SWITCH:RESEARCH]"), "daily")

    def test_detect_switch_marker_ignores_prose_and_code_block_mentions(self):
        # Inline mentions are never commands; only template structure counts.
        self.assertEqual(hook.detect_switch_marker("x [ECP_MODE_SWITCH:DAILY] y [ECP_MODE_SWITCH:RESEARCH]"), "")
        self.assertEqual(hook.detect_switch_marker("x [ECP_MODE_SWITCH:RESEARCH] y"), "")
        self.assertEqual(hook.detect_switch_marker("x [ECP_MODE_SWITCH:DAILY] y"), "")
        self.assertEqual(hook.detect_switch_marker("no markers here"), "")
        self.assertEqual(hook.detect_switch_marker(""), "")
        # Marker must be the first non-empty body line, not mid-prose.
        self.assertEqual(hook.detect_switch_marker("请看：\n[ECP_MODE_SWITCH:DAILY]\n不是命令"), "")
        # Fenced code blocks are stripped before inspection (F-01 repro).
        codeblock = "帮我看看这段文档里的标记是什么意思：\n```\n[ECP_MODE_SWITCH:DAILY]\n```\n它是不是一个开关？"
        self.assertEqual(hook.detect_switch_marker(codeblock), "")
        self.assertEqual(hook.detect_switch_marker("~~~\n[ECP_MODE_SWITCH:RESEARCH]\n~~~\ntail"), "")
        # Unclosed fence hides everything after it.
        self.assertEqual(hook.detect_switch_marker("```\n[ECP_MODE_SWITCH:RESEARCH]\nbody"), "")

    def test_detect_switch_marker_accepts_command_template_contexts(self):
        # Expanded command template with <command-name>/<command-message> tags:
        # line-anchored marker is authoritative even if user args quote the other marker.
        expanded = (
            "<command-message>keyan</command-message> <command-name>/keyan</command-name>\n"
            "[ECP_MODE_SWITCH:RESEARCH]\n用户附带：\n```\n[ECP_MODE_SWITCH:DAILY]\n```\n"
        )
        self.assertEqual(hook.detect_switch_marker(expanded), "research")
        expanded_daily = (
            "<command-message>richang</command-message> <command-name>/richang</command-name>\n"
            "[ECP_MODE_SWITCH:DAILY]\n正文引用 [ECP_MODE_SWITCH:RESEARCH]\n"
        )
        self.assertEqual(hook.detect_switch_marker(expanded_daily), "daily")
        # Leading marker accepted after YAML frontmatter or a single <user_query> wrapper.
        self.assertEqual(hook.detect_switch_marker("---\ndescription: x\n---\n[ECP_MODE_SWITCH:DAILY]\nbody"), "daily")
        self.assertEqual(hook.detect_switch_marker("<user_query>[ECP_MODE_SWITCH:RESEARCH]\nbody</user_query>"), "research")
        # A command tag alone with no marker line does not switch.
        self.assertEqual(hook.detect_switch_marker("<command-name>/keyan</command-name>\n普通正文"), "")


class TestInjectionBudget(HookUnitBase):
    """Injected texts must be deterministic (cache-friendly) and size-bounded (attention budget)."""

    MAX_ANCHOR_CHARS = 640
    MAX_DAILY_CHARS = 400
    MAX_SWITCH_OVERHEAD_CHARS = 700

    def test_compact_anchor_is_deterministic_and_bounded(self):
        a1 = hook.build_compact_anchor()
        a2 = hook.build_compact_anchor()
        self.assertEqual(a1, a2, "compact anchor must be byte-identical across calls (no timestamp/session data)")
        self.assertLessEqual(len(a1), self.MAX_ANCHOR_CHARS)
        self.assertIn("<current_mode>", a1)
        self.assertIn("</current_mode>", a1)
        self.assertIn("ecp-research-core.md", a1)
        self.assertIn("进度工件", a1)
        self.assertIn("反方自检", a1)

    def test_research_switch_context_is_deterministic_and_wraps_core(self):
        c1 = hook.build_research_switch_context()
        c2 = hook.build_research_switch_context()
        self.assertEqual(c1, c2)
        core = hook.load_core_text()
        self.assertIn(core, c1)
        self.assertLessEqual(len(c1), len(core) + self.MAX_SWITCH_OVERHEAD_CHARS)
        self.assertTrue(c1.startswith("<current_mode>"))
        self.assertTrue(c1.endswith("</current_mode>"))

    def test_daily_switch_context_is_static_and_small(self):
        self.assertIsInstance(hook.DAILY_SWITCH_CONTEXT, str)
        self.assertLessEqual(len(hook.DAILY_SWITCH_CONTEXT), self.MAX_DAILY_CHARS)
        self.assertIn("失效", hook.DAILY_SWITCH_CONTEXT)


class TestTightCJKAndCommandArgs(unittest.TestCase):
    def test_tight_cjk_and_chinese_punct_switch_and_extract_args(self):
        cases = [
            ("/keyan联网找一道数模题，并完整的完成他", hook.RESEARCH_COMMANDS, "联网找一道数模题，并完整的完成他"),
            ("/keyan好", hook.RESEARCH_COMMANDS, "好"),
            ("/keyan（做优化）", hook.RESEARCH_COMMANDS, "（做优化）"),
            ("/richang收尾整理", hook.DAILY_COMMANDS, "收尾整理"),
            ("/richang好", hook.DAILY_COMMANDS, "好"),
            ("/keyan，帮我建模", hook.RESEARCH_COMMANDS, "帮我建模"),
            ("/keyan 带空格任务", hook.RESEARCH_COMMANDS, "带空格任务"),
            ("/keyang 手滑带任务", hook.RESEARCH_COMMANDS, "手滑带任务"),
            ("/richan 少字母", hook.DAILY_COMMANDS, "少字母"),
        ]
        for text, names, expected_args in cases:
            with self.subTest(text=text):
                parsed = hook.parse_switch_command(text, names)
                self.assertIsNotNone(parsed)
                self.assertEqual(parsed[1], expected_args)
                self.assertTrue(hook.match_switch_cmd(text, names))
                self.assertEqual(hook.extract_command_args("", text, names), expected_args)

    def test_near_misses_still_rejected_and_no_cross_mode(self):
        for text in ("/keyanadd", "/keyanxy", "/keyan/foo", "/keyan,hi", "/keynotes 介绍", "/keyang建模", "请用 /keyan联网"):
            with self.subTest(text=text):
                self.assertFalse(hook.match_switch_cmd(text, hook.RESEARCH_COMMANDS))
                self.assertFalse(hook.match_switch_cmd(text, hook.DAILY_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/keyan联网", hook.DAILY_COMMANDS))
        self.assertFalse(hook.match_switch_cmd("/richang收尾", hook.RESEARCH_COMMANDS))

    def test_extract_args_from_expanded_template_and_literal_arguments_immunity(self):
        prompt_with_args = (
            "<command-message>keyan</command-message> <command-name>/keyan</command-name> <command-args>做双目标规划</command-args>\n"
            "[ECP_MODE_SWITCH:RESEARCH]\n正文……\n$ARGUMENTS"
        )
        self.assertEqual(hook.extract_command_args(prompt_with_args, prompt_with_args, hook.RESEARCH_COMMANDS), "做双目标规划")
        prompt_no_args = (
            "<command-message>keyan</command-message> <command-name>/keyan</command-name>\n"
            "[ECP_MODE_SWITCH:RESEARCH]\n正文……\n$ARGUMENTS"
        )
        user_text = hook.extract_user_text(prompt_no_args)
        self.assertEqual(hook.extract_command_args(prompt_no_args, user_text, hook.RESEARCH_COMMANDS), "")
        self.assertEqual(hook.build_research_switch_context("联网查资料").count("<task_from_command>"), 1)
        self.assertIn("联网查资料", hook.build_research_switch_context("联网查资料"))
        self.assertNotIn("<task_from_command>", hook.build_research_switch_context(""))
        self.assertIn("收尾", hook.build_daily_switch_context("收尾"))

    def test_debug_cmd_field_does_not_leak_tight_cjk_task_body(self):
        with tempfile.TemporaryDirectory() as td:
            old = os.environ.get("ECP_MODE_STATE_DIR")
            os.environ["ECP_MODE_STATE_DIR"] = td
            try:
                hook.append_debug("s_dbg", "/keyan秘密任务", "/keyan秘密任务", "switch_research")
                log = (Path(td) / "hook_debug.log").read_text(encoding="utf-8")
                self.assertIn('"cmd": "/keyan"', log)
                self.assertNotIn("秘密任务", log)
            finally:
                if old is None:
                    os.environ.pop("ECP_MODE_STATE_DIR", None)
                else:
                    os.environ["ECP_MODE_STATE_DIR"] = old


if __name__ == "__main__":
    unittest.main()
