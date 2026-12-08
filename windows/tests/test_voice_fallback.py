# -*- coding: utf-8 -*-
"""路线A·全局键兜底(v0.4.8)与勾选栏白名单的单元测试。

覆盖:
  1. 前台未命中任何已配置 App 且兜底开 → 注入全局键(而非确定性找回)
  2. 兜底关 → 维持旧的确定性找回(向后兼容)
  3. 前台命中"用兜底键的应用"(微信等) → 注入全局键
  4. 命中应用但被勾选栏禁用 → 跳过注入
  5. 全局键 hold 型: 开录按住 / 停录抬起, 状态正确复位
  6. 勾选回调切换 enabled 后, 内存判定即时变化
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hotkey_forwarder as hf  # noqa: E402
from hotkey_forwarder import Forwarder  # noqa: E402


def _make_fwd(apps=None, fb=None):
    """构造只带兜底相关属性的 Forwarder 实例(不走 __init__, 避免侧效应)。"""
    fwd = Forwarder.__new__(Forwarder)
    fb = fb if fb is not None else {"enabled": True, "key": "ctrl+win", "mode": "hold"}
    fwd.trigger_mode = "mic"
    fwd.apps = apps if apps is not None else []
    fwd.voice_fallback_enabled = bool(fb.get("enabled", True))
    fwd.voice_fallback_key = str(fb.get("key") or "ctrl+win")
    fwd.voice_fallback_mode = str(fb.get("mode") or "hold")
    fwd._app_enabled = {}
    for a in fwd.apps:
        nm = str(a.get("name") or a.get("title_contains") or "")
        if nm:
            fwd._app_enabled[nm] = bool(a.get("enabled", True))
    fwd._vk_held = None
    fwd._cdp_active = False
    fwd._last_agent_app = None
    fwd.cdp_port = 0
    fwd.stop_on_release = True
    return fwd


WORK_APPS = [
    {"name": "WorkBuddy", "title_contains": "WorkBuddy", "exe_contains": "WorkBuddy",
     "voice_key": "ctrl+d", "enabled": True},
    {"name": "微信", "title_contains": "微信", "exe_contains": "Weixin",
     "use_fallback": True, "enabled": True},
]


class TestVoiceFallback(unittest.TestCase):
    def test_unmatched_app_uses_fallback(self):
        """前台未命中任何 App + 兜底开 → 注入全局键, 不找回。"""
        fwd = _make_fwd(apps=WORK_APPS)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "记事本")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="notepad.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_recover_agent") as recover:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        press.assert_called_once_with("ctrl+win", "开始语音(UP按下)")
        recover.assert_not_called()

    def test_fallback_off_recovers(self):
        """兜底关 → 未命中时走旧的确定性找回(向后兼容)。"""
        fwd = _make_fwd(apps=WORK_APPS,
                        fb={"enabled": False, "key": "ctrl+win", "mode": "hold"})
        target = WORK_APPS[0]
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "记事本")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="notepad.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(hf, "find_app_windows", return_value=[999]), \
             mock.patch.object(fwd, "_recover_agent", return_value=(999, "WorkBuddy")), \
             mock.patch.object(fwd, "_tap_key") as tap:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        # 找回后注入的是 WorkBuddy 自己的键, 不是全局兜底键
        self.assertTrue(tap.called)
        self.assertNotEqual(tap.call_args[0][0], "ctrl+win")

    def test_use_fallback_app(self):
        """前台命中标记 use_fallback 的应用(微信) → 注入全局键。"""
        fwd = _make_fwd(apps=WORK_APPS)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "微信")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="Weixin.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        press.assert_called_once()

    def test_disabled_app_falls_through_to_global(self):
        """专属键 App 被勾选栏禁用 → 不注入它的键, 落到全局键兜底。

        禁用语义=不唤醒它; 兜底仍开时, 前台命中的应用被置 None 后走全局键
        (WorkBuddy 不认 Ctrl+Win, 实际无人唤醒; 微信等认 Ctrl+Win 则正常)。
        """
        apps = [dict(a) for a in WORK_APPS]
        apps[0] = dict(apps[0], enabled=False)  # WorkBuddy 禁用
        fwd = _make_fwd(apps=apps)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "WorkBuddy")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="WorkBuddy.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_tap_key") as tap:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        # 绝不注入 WorkBuddy 的专属键 ctrl+d
        tap.assert_not_called()
        # 兜底开 → 注入全局键 ctrl+win
        press.assert_called_once_with("ctrl+win", "开始语音(UP按下)")

    def test_disabled_app_no_fallback_skips(self):
        """专属键 App 禁用 + 兜底也关 → 完全不注入。"""
        apps = [dict(a) for a in WORK_APPS]
        apps[0] = dict(apps[0], enabled=False)
        fwd = _make_fwd(apps=apps,
                        fb={"enabled": False, "key": "ctrl+win", "mode": "hold"})
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "WorkBuddy")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="WorkBuddy.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(hf, "find_app_windows", return_value=[]), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_tap_key") as tap:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        press.assert_not_called()
        tap.assert_not_called()

    def test_hold_release_resets(self):
        """hold 型全局键: 开录按住, 停录抬起并复位 _vk_held。"""
        fwd = _make_fwd(apps=WORK_APPS)
        calls = []

        def fake_press(vk, action):
            fwd._vk_held = (vk,)

        def fake_release(action=""):
            fwd._vk_held = None
            calls.append("released")

        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "记事本")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="notepad.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key", side_effect=fake_press), \
             mock.patch.object(fwd, "_release_held_voice_key", side_effect=fake_release):
            fwd.press_agent_voice_key("开始语音(UP按下)")
            self.assertIsNotNone(fwd._vk_held)
            fwd.press_agent_voice_key("停止语音(UP松开)")
        self.assertEqual(calls, ["released"])
        self.assertIsNone(fwd._vk_held)


if __name__ == "__main__":
    unittest.main()
