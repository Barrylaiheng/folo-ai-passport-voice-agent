# -*- coding: utf-8 -*-
"""B 机键表门禁(2026-12-14, 事件簿 §25 崩溃fix)。

v0.4.11 真机: 微信/QQ 通过(键在表里), 豆包/飞书/千问/Kimi 一按就崩
(space/right-alt/f11/f10 不在 VK_SCAN → ValueError 未捕获 → 进程死、托盘消失)。
本测试锁住三件事:
  1. 真实配置 8 软件所有键名都能被 resolve_key_spec 解析(不再有缺键)
  2. 已真机通过的键位定义一字不变(ctrl/win/alt/d/v), 防止回归冒险
  3. 未知键名不抛异常(_resolve_keys_safe 收口成日志), 单个坏键不杀进程
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btrigger_daemon as bd  # noqa: E402

_WINDOWS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG = os.path.join(_WINDOWS, "voice-config.example.json")


def _cfg():
    with open(_CONFIG, encoding="utf-8") as f:
        return json.load(f)


class TestKeyTableComplete(unittest.TestCase):
    """真实配置里每个软件的每个键名都能解析——崩过的 4 个重点盯。"""

    def test_every_configured_key_resolves(self):
        cfg = _cfg()
        checked = 0
        for app in cfg["apps"]:
            specs = []
            if app.get("voice_key"):
                specs.append(app["voice_key"])
            if app.get("use_fallback"):
                specs.append(app.get("fallback_key")
                             or cfg.get("voice_fallback", {}).get("key"))
            for spec in specs:
                with self.subTest(app=app.get("name"), key=spec):
                    keys = bd.resolve_key_spec(spec)
                    self.assertTrue(keys, f"{app.get('name')} 的键 {spec} 解析为空")
                    checked += 1
        self.assertGreaterEqual(checked, 8, "配置键名数量异常减少")

    def test_crashed_keys_now_present(self):
        # 事件簿 §25.2 崩掉的四个键, 逐个钉死在表里
        for name in ("space", "right-alt", "f10", "f11"):
            with self.subTest(key=name):
                self.assertIn(name, bd.VK_SCAN, f"缺键 {name} 会再次崩溃")
                keys = bd.resolve_key_spec(name)
                self.assertEqual(len(keys), 1)

    def test_combo_with_crashed_modifier(self):
        # 千问 ctrl+f11 / Kimi ctrl+f10: 组合键里的主键缺一个就崩
        for spec in ("ctrl+f11", "ctrl+f10"):
            with self.subTest(key=spec):
                keys = bd.resolve_key_spec(spec)
                self.assertEqual(len(keys), 2)


class TestVerifiedKeysUnchanged(unittest.TestCase):
    """真机已通过的键位定义不许动——补键是只增不改。"""

    PINNED = {
        "ctrl": (0x11, 0x1D, False),
        "win": (0x5B, 0x5B, True),
        "alt": (0x12, 0x38, False),
        "d": (0x44, 0x20, False),
        "v": (0x56, 0x2F, False),
        "f6": (0x75, 0x40, False),
    }

    def test_pinned_key_values(self):
        for name, want in self.PINNED.items():
            with self.subTest(key=name):
                self.assertEqual(bd.VK_SCAN.get(name), want)


class TestNoCrashOnUnknownKey(unittest.TestCase):
    """未知键名只记日志、跳过本次注入, 绝不让守护进程崩。"""

    def test_resolve_safe_returns_none(self):
        self.assertIsNone(bd._resolve_keys_safe("definitely-unknown-key", "t"))

    def test_resolve_safe_logs_err(self):
        with mock.patch.object(bd, "vlog") as log:
            bd._resolve_keys_safe("definitely-unknown-key", "unit-action")
        self.assertTrue(log.called)
        msg = str(log.call_args[0][0])
        self.assertIn("[err]", msg)
        self.assertIn("跳过本次注入", msg)

    def test_tap_key_unknown_does_not_raise(self):
        # tap_key 被 enter/focus_key 直接调用, 也走安全解析
        with mock.patch.object(bd, "vlog"), \
             mock.patch.object(bd, "_send_key") as send:
            bd.tap_key("definitely-unknown-key", "t")
        send.assert_not_called()

    def test_press_hold_unknown_does_not_raise(self):
        with mock.patch.object(bd, "vlog"), \
             mock.patch.object(bd, "_send_key") as send:
            bd.press_hold_key("definitely-unknown-key", "t")
        send.assert_not_called()
        self.assertIsNone(bd._held_key["keys"])


if __name__ == "__main__":
    unittest.main()
