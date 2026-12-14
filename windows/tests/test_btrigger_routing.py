# -*- coding: utf-8 -*-
"""B 机路由修复测试(2026-12-14): 让 B 机真正对齐 A 机逻辑。

锁住四件事(真机"点微信/QQ 跳 WorkBuddy"的根因):
  1. 完整表匹配: 微信/豆包(use_fallback 无 voice_key)必须在列, 不再落空
  2. app 自带兜底键: 微信 ctrl+win、豆包 space, 不再注全局 space 注错键
  3. QQ 别名: QQ.exe(真机旧版)与新式 QQNT.exe 都能命中
  4. hold 手势: voice_key_mode=hold 的专属键走按下保持, 不 tap
另锁 A 机同构: use_fallback 从 app 读 fallback_key, _match_app 认别名。
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btrigger_daemon as bd  # noqa: E402
import hotkey_forwarder as hf  # noqa: E402

_WINDOWS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _apps():
    with open(os.path.join(_WINDOWS, "voice-config.json"), encoding="utf-8") as f:
        return (json.load(f) or {}).get("apps") or []


class TestFullTableMatch(unittest.TestCase):
    """修复1: 用完整表匹配, 微信/豆包前台能命中。"""

    def setUp(self):
        self.apps = _apps()

    def test_wechat_matches_by_title(self):
        app = bd.match_app(self.apps, "微信", "Weixin.exe")
        self.assertIsNotNone(app)
        self.assertEqual(app.get("name"), "微信")

    def test_doubao_matches_by_title(self):
        app = bd.match_app(self.apps, "豆包", "Doubao.exe")
        self.assertIsNotNone(app)
        self.assertEqual(app.get("name"), "豆包")

    def test_inject_subset_would_miss_wechat(self):
        """反证: 6 项可注入子集(旧 bug 用的表)确实匹配不到微信。"""
        inject = [a for a in self.apps
                  if str(a.get("voice_key") or "").strip()]
        self.assertIsNone(bd.match_app(inject, "微信", "Weixin.exe"))


class TestAppOwnFallbackKey(unittest.TestCase):
    """修复2: use_fallback 用 app 自带键, 不注全局 space。"""

    def setUp(self):
        self.apps = _apps()

    def _resolve(self, name):
        app = next(a for a in self.apps if a.get("name") == name)
        return bd.resolve_app_injection(app, "space", "hold")

    def test_wechat_uses_ctrl_win(self):
        key, mode, kind = self._resolve("微信")
        self.assertEqual(key, "ctrl+win")
        self.assertEqual(mode, "hold")
        self.assertEqual(kind, "fallback")

    def test_doubao_uses_space(self):
        key, mode, kind = self._resolve("豆包")
        self.assertEqual(key, "space")
        self.assertEqual(kind, "fallback")

    def test_no_fallback_field_falls_back_to_global(self):
        app = {"name": "未知", "use_fallback": True}
        key, mode, kind = bd.resolve_app_injection(app, "ctrl+win", "hold")
        self.assertEqual(key, "ctrl+win")
        self.assertEqual(kind, "fallback")

    def test_dedicated_key_mode_hold(self):
        app = next(a for a in self.apps if a.get("name") == "QQ")
        key, mode, kind = bd.resolve_app_injection(app, "space", "hold")
        self.assertEqual(key, "win+alt")
        self.assertEqual(mode, "hold")
        self.assertEqual(kind, "dedicated")


class TestQQAlias(unittest.TestCase):
    """修复3: QQ.exe 与 QQNT.exe 都命中。"""

    def setUp(self):
        self.apps = _apps()

    def test_qq_new_process(self):
        app = bd.match_app(self.apps, "", "QQNT.exe")
        self.assertEqual((app or {}).get("name"), "QQ")

    def test_qq_old_process(self):
        app = bd.match_app(self.apps, "", "QQ.exe")
        self.assertEqual((app or {}).get("name"), "QQ")

    def test_app_needles_contains_alias(self):
        app = next(a for a in self.apps if a.get("name") == "QQ")
        self.assertIn("qq.exe", bd.app_needles(app))


class TestHoldGesture(unittest.TestCase):
    """修复4: hold 走按下保持, tap 走完整点击。"""

    def setUp(self):
        bd._held_key["keys"] = None
        bd._held_key["spec"] = ""

    def tearDown(self):
        bd._held_key["keys"] = None
        bd._held_key["spec"] = ""

    def test_hold_start_presses(self):
        with mock.patch.object(bd, "press_hold_key") as press, \
                mock.patch.object(bd, "tap_key") as tap:
            bd.inject_resolved("win+alt", "hold", "start", "开录")
        press.assert_called_once()
        tap.assert_not_called()

    def test_hold_stop_releases(self):
        with mock.patch.object(bd, "release_hold_key") as rel, \
                mock.patch.object(bd, "tap_key") as tap:
            bd.inject_resolved("win+alt", "hold", "stop", "停录")
        rel.assert_called_once()
        tap.assert_not_called()

    def test_tap_both_phases(self):
        for phase in ("start", "stop"):
            with mock.patch.object(bd, "tap_key") as tap:
                bd.inject_resolved("ctrl+d", "tap", phase, phase)
            tap.assert_called_once()


class TestAMachineParity(unittest.TestCase):
    """A 机同构: use_fallback 从 app 读键; _match_app 认别名。"""

    def _fwd(self, app):
        fwd = object.__new__(hf.Forwarder)
        fwd.voice_fallback_enabled = True
        fwd.voice_fallback_key = "space"
        fwd.voice_fallback_mode = "hold"
        fwd.apps = [app]
        fwd._disabled_skipped = False
        fwd._vk_held = None
        fwd._app_enabled = {}
        fwd.cdp_port = 0
        fwd.cdp_app = None
        fwd._cdp_active = False
        return fwd

    def test_a_matches_qq_alias(self):
        fwd = self._fwd({"name": "QQ", "title_contains": "",
                         "exe_contains": "QQNT", "exe_aliases": ["QQ.exe"],
                         "voice_key": "win+alt"})
        self.assertEqual(fwd._match_app("", "QQ.exe").get("name"), "QQ")

    def test_a_wechat_uses_own_key(self):
        """A 机微信命中 → 注入 app 自带 ctrl+win, 不是全局 space。"""
        app = {"name": "微信", "title_contains": "微信",
               "exe_contains": "Weixin", "use_fallback": True,
               "fallback_key": "ctrl+win", "fallback_mode": "hold"}
        fwd = self._fwd(app)
        with mock.patch.object(hf, "get_foreground_window_title",
                               return_value=(1, "微信")), \
                mock.patch.object(hf, "get_foreground_process_name",
                                  return_value="Weixin.exe"), \
                mock.patch.object(fwd, "_press_hold_voice_key") as press:
            fwd._route_target = mock.Mock(return_value=None)
            fwd.press_agent_voice_key("开始语音")
        press.assert_called_once()
        self.assertEqual(press.call_args[0][0], "ctrl+win")


if __name__ == "__main__":
    unittest.main()
