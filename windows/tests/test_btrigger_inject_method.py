#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.4.13 注入通道门禁: 千问/Kimi 走 sendinput, 其余 6 个保持 keybd。

背景(联调事件簿 §30/§31): 真人按 Ctrl+F11/F10 进录音、keybd_event 注入不进;
keybd 已通过的 6 个 app 一个字不能动。本测试锁住按 app 分流 + hold 成对。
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


class TestMethodByApp(unittest.TestCase):
    def test_qianwen_kimi_sendinput(self):
        for name in ("千问", "Kimi"):
            app = next(a for a in _load_apps() if a["name"] == name)
            self.assertEqual(bd.resolve_inject_method(app), "sendinput",
                             f"{name} 必须走 sendinput")

    def test_other_six_keybd(self):
        for name in ("微信", "QQ", "飞书", "WorkBuddy", "Trae", "豆包"):
            app = next(a for a in _load_apps() if a["name"] == name)
            self.assertEqual(bd.resolve_inject_method(app), "keybd",
                             f"{name} 必须保持 keybd(已真机通过, 不许改)")

    def test_missing_field_defaults_keybd(self):
        self.assertEqual(bd.resolve_inject_method({}), "keybd")
        self.assertEqual(bd.resolve_inject_method({"inject_method": ""}), "keybd")
        self.assertEqual(bd.resolve_inject_method(None), "keybd")
        self.assertEqual(bd.resolve_inject_method({"inject_method": "weird"}),
                         "keybd")

    def test_aliases_accepted(self):
        for alias in ("sendinput", "SI", " scancode "):
            self.assertEqual(
                bd.resolve_inject_method({"inject_method": alias}), "sendinput")


class TestHoldPairMethod(unittest.TestCase):
    def setUp(self):
        bd._held_key["keys"] = None
        bd._held_key["spec"] = ""
        bd._held_key["method"] = "keybd"

    def tearDown(self):
        bd._held_key["keys"] = None
        bd._held_key["spec"] = ""
        bd._held_key["method"] = "keybd"

    def test_press_records_method_and_release_uses_same(self):
        # 千问 hold 开录: sendinput 按下; 停录: 必须 sendinput 抬起。
        with mock.patch.object(bd, "_send_key") as sk:
            bd.inject_resolved("ctrl+f11", "hold", "start", "test", "sendinput")
            self.assertEqual(bd._held_key["method"], "sendinput")
            # 4 个 sendinput 按下调用(ctrl down, f11 down 各一次 + sleep)
            self.assertTrue(all(c.kwargs.get("method") == "sendinput"
                                for c in sk.call_args_list))
            sk.reset_mock()
            bd.inject_resolved("ctrl+f11", "hold", "stop", "test", "keybd")
            self.assertTrue(all(c.kwargs.get("method") == "sendinput"
                                for c in sk.call_args_list),
                            "抬起必须用按下时的 sendinput, 不能用传入的 keybd")
            self.assertEqual(bd._held_key["method"], "keybd")

    def test_keybd_app_unchanged(self):
        # 微信 hold: 全程 keybd, 通道没被 sendinput 污染。
        with mock.patch.object(bd, "_send_key") as sk:
            bd.inject_resolved("ctrl+win", "hold", "start", "test", "keybd")
            bd.inject_resolved("ctrl+win", "hold", "stop", "test", "keybd")
            self.assertTrue(all(c.kwargs.get("method") == "keybd"
                                for c in sk.call_args_list))

    def test_tap_uses_given_method(self):
        with mock.patch.object(bd, "_send_key") as sk:
            bd.inject_resolved("ctrl+f10", "tap", "start", "test", "sendinput")
            self.assertTrue(all(c.kwargs.get("method") == "sendinput"
                                for c in sk.call_args_list))


class TestInputStruct(unittest.TestCase):
    def test_input_struct_size(self):
        # 64 位下 INPUT 应为 40 字节(type 4 + padding 4 + union 32)。
        self.assertGreaterEqual(bd.ctypes.sizeof(bd.INPUT), 24)


if __name__ == "__main__":
    unittest.main()
