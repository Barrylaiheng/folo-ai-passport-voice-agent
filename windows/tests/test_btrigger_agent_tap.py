#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.4.14 + v0.4.15 门禁: 千问/Kimi 走 A 机同款 agent 真人节奏手法。

§35(v0.4.14): 根因是"发键手法"(A 机 _tap_key 30/80/30ms + attach 默认桌面 +
UIA 聚焦; B 机旧版 hold 硬按约 5s 无节奏无聚焦)。
§38(v0.4.15): 两家手势相反 —— 千问=tap(点一下开/再点一下停), 真机已过、冻结;
Kimi=hold(按住录音、松手停), 需保留 agent 手法(attach/聚焦/30ms)但语义改 hold。
本测试锁住:
  - 只有千问/Kimi 标 inject_style=agent, 其余 6 个一个字不动;
  - 千问 tap: 开/停各一次完整点击, 时序 30/80/30, 每次 attach 桌面;
  - Kimi hold: 开录按下保持(30ms 节奏), 停录抬起(30ms 节奏), 独立状态不碰全局兜底键;
  - 键值/通道不变(千问 ctrl+f11 / Kimi ctrl+f10, 仍 sendinput)。
"""

import json
import os
import unittest
from unittest import mock

import btrigger_daemon as bd

CFG = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                   "voice-config.example.json")


def _load_apps():
    with open(CFG, encoding="utf-8") as f:
        return json.load(f)["apps"]


class TestStyleByApp(unittest.TestCase):
    def test_qianwen_kimi_agent(self):
        for name in ("千问", "Kimi"):
            app = next(a for a in _load_apps() if a["name"] == name)
            self.assertEqual(bd.resolve_inject_style(app), "agent",
                             f"{name} 必须走 agent 真人节奏手法(§35)")

    def test_other_six_untouched(self):
        for name in ("微信", "QQ", "飞书", "WorkBuddy", "Trae", "豆包"):
            app = next(a for a in _load_apps() if a["name"] == name)
            self.assertEqual(bd.resolve_inject_style(app), "",
                             f"{name} 必须保持 B 机原生手法(已真机通过, 不许改)")
            self.assertNotIn("inject_style", app,
                             f"{name} 不该出现 inject_style 字段")

    def test_missing_and_bad_values(self):
        self.assertEqual(bd.resolve_inject_style({}), "")
        self.assertEqual(bd.resolve_inject_style(None), "")
        self.assertEqual(bd.resolve_inject_style({"inject_style": ""}), "")
        self.assertEqual(bd.resolve_inject_style({"inject_style": "weird"}), "")
        self.assertEqual(bd.resolve_inject_style({"inject_style": " AGENT "}), "agent")

    def test_keys_and_method_unchanged(self):
        # §35/§38 只改手法和语义, 不改键值和通道。
        # 千问 tap(点一下开/停, 已过冻结); Kimi hold(按住录音/松手停, §38)。
        expected = {"千问": ("ctrl+f11", "tap", "sendinput"),
                    "Kimi": ("ctrl+f10", "hold", "sendinput")}
        for name, (key, mode, method) in expected.items():
            app = next(a for a in _load_apps() if a["name"] == name)
            self.assertEqual(app["voice_key"], key)
            self.assertEqual(app["voice_key_mode"], mode,
                             f"{name} mode 应与手势语义一致(§38)")
            self.assertEqual(bd.resolve_inject_method(app), method)


class TestAgentTapTiming(unittest.TestCase):
    def test_agent_tap_uses_human_rhythm(self):
        # 修饰键↓ → 30ms → 主键↓ → 80ms → 主键↑ → 30ms → 修饰键↑
        # ctrl+f11: ctrl 是修饰键, f11 是主键 → 两次 0.03 + 一次 0.08。
        with mock.patch.object(bd, "_send_key") as sk, \
             mock.patch.object(bd.time, "sleep") as sl, \
             mock.patch.object(bd, "attach_to_default_desktop") as att, \
             mock.patch.object(bd, "_focus_foreground_input_box") as foc:
            bd.agent_tap_key("ctrl+f11", "test", "sendinput")
            att.assert_called_once()
            foc.assert_called_once()
            # 4 次注入: ctrl↓, f11↓, f11↑, ctrl↑; 全走 sendinput。
            self.assertEqual(sk.call_count, 4)
            self.assertTrue(all(c.kwargs.get("method") == "sendinput"
                                for c in sk.call_args_list))
            # 时序: 0.03(修饰键后) / 0.08(主键按住) / 0.03(主键抬起后)。
            delays = [c.args[0] for c in sl.call_args_list]
            self.assertEqual(delays, [0.03, 0.08, 0.03],
                             "必须是 A 机 30/80/30 真人节奏")

    def test_inject_resolved_agent_toggle_both_phases(self):
        # agent 手法开/停各一次完整点击(toggle), 不进 _held_key 的 hold 通道。
        for phase in ("start", "stop"):
            with mock.patch.object(bd, "agent_tap_key") as atk:
                bd._held_key["keys"] = None
                bd.inject_resolved("ctrl+f11", "tap", phase, "test",
                                   "sendinput", "agent")
                atk.assert_called_once()
                self.assertIn(phase, atk.call_args.args[1])

    def test_inject_resolved_default_unchanged(self):
        # 不传 style 时行为与 v0.4.13 完全一致(6 个软件的保护网)。
        with mock.patch.object(bd, "tap_key") as tk, \
             mock.patch.object(bd, "press_hold_key") as phk, \
             mock.patch.object(bd, "release_hold_key") as rhk:
            bd._held_key["keys"] = None
            bd.inject_resolved("ctrl+d", "tap", "start", "test", "keybd")
            tk.assert_called_once()
            bd.inject_resolved("ctrl+win", "hold", "start", "test", "keybd")
            phk.assert_called_once()
            bd.inject_resolved("ctrl+win", "hold", "stop", "test", "keybd")
            rhk.assert_called_once()


class TestAgentHoldTiming(unittest.TestCase):
    """v0.4.15 §38: Kimi 保留 agent(attach/聚焦/30ms) 但语义改 hold。"""

    def setUp(self):
        bd._agent_hold["keys"] = None
        bd._agent_hold["spec"] = ""
        bd._agent_hold["method"] = "keybd"

    def tearDown(self):
        bd._agent_hold["keys"] = None
        bd._agent_hold["spec"] = ""
        bd._agent_hold["method"] = "keybd"

    def test_agent_hold_press_keeps_key_down(self):
        # ctrl↓ → 30ms → f10↓ 保持; attach+聚焦各一次, 只按不抬。
        with mock.patch.object(bd, "_send_key") as sk, \
             mock.patch.object(bd.time, "sleep") as sl, \
             mock.patch.object(bd, "attach_to_default_desktop") as att, \
             mock.patch.object(bd, "_focus_foreground_input_box") as foc:
            bd.agent_hold_press("ctrl+f10", "test", "sendinput")
            att.assert_called_once()
            foc.assert_called_once()
            self.assertEqual(sk.call_count, 2, "按下阶段只发 ctrl↓ 与 f10↓, 不抬键")
            self.assertTrue(all(c.kwargs.get("up") is False and
                                c.kwargs.get("method") == "sendinput"
                                for c in sk.call_args_list))
            self.assertEqual([c.args[0] for c in sl.call_args_list], [0.03],
                             "必须是 A 机 30ms 真人节奏")
            self.assertIsNotNone(bd._agent_hold["keys"])
            self.assertEqual(bd._agent_hold["method"], "sendinput")

    def test_agent_hold_release_matches_press(self):
        with mock.patch.object(bd, "_send_key") as sk, \
             mock.patch.object(bd.time, "sleep") as sl, \
             mock.patch.object(bd, "attach_to_default_desktop") as att:
            bd.agent_hold_press("ctrl+f10", "test", "sendinput")
            sk.reset_mock()
            sl.reset_mock()
            att.reset_mock()
            bd.agent_hold_release("test stop")
            att.assert_called_once()
            self.assertEqual(sk.call_count, 2, "抬起阶段 f10↑ + ctrl↑")
            self.assertTrue(all(c.kwargs.get("up") is True and
                                c.kwargs.get("method") == "sendinput"
                                for c in sk.call_args_list),
                            "抬起通道必须与按下一致(sendinput), 否则卡键")
            self.assertEqual([c.args[0] for c in sl.call_args_list], [0.03])
            self.assertIsNone(bd._agent_hold["keys"])

    def test_inject_resolved_hold_agent_uses_hold(self):
        # hold+agent → agent_hold_press/release; 不进 tap、不进全局兜底键。
        with mock.patch.object(bd, "agent_hold_press") as ahp, \
             mock.patch.object(bd, "agent_hold_release") as ahr, \
             mock.patch.object(bd, "agent_tap_key") as atk, \
             mock.patch.object(bd, "press_hold_key") as phk, \
             mock.patch.object(bd, "release_hold_key") as rhk:
            bd.inject_resolved("ctrl+f10", "hold", "start", "test",
                               "sendinput", "agent")
            ahp.assert_called_once()
            ahr.assert_not_called()
            atk.assert_not_called()
            phk.assert_not_called()
            rhk.assert_not_called()
            ahp.reset_mock()
            bd.inject_resolved("ctrl+f10", "hold", "stop", "test",
                               "sendinput", "agent")
            ahr.assert_called_once()
            ahp.assert_not_called()
            atk.assert_not_called()

    def test_qianwen_tap_agent_untouched(self):
        # 千问 tap+agent 仍走 agent_tap_key, 不被 Kimi 分支带坏。
        with mock.patch.object(bd, "agent_tap_key") as atk, \
             mock.patch.object(bd, "agent_hold_press") as ahp:
            for phase in ("start", "stop"):
                bd.inject_resolved("ctrl+f11", "tap", phase, "test",
                                   "sendinput", "agent")
            self.assertEqual(atk.call_count, 2)
            ahp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
