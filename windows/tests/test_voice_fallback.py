# -*- coding: utf-8 -*-
"""路线A·全局键兜底(v0.4.8)与勾选栏白名单的单元测试。

覆盖:
  1. v0.4.31 前台未命中任何名单软件(名单外: 浏览器/记事本) → 静默跳过,
     既不注入兜底键, 也不确定性找回(用户拍板: 名单外说话不需要)
  2. 名单内 use_fallback 软件(微信/豆包) → 仍注入兜底键(服务范围内)
  4. 命中应用但被勾选栏禁用 → 静默跳过(不专属键/不兜底/不找回), 开停成对
  7. 禁用走全局键的应用(微信 use_fallback) → 不被兜底重新唤醒
  5. 全局键 hold 型(名单内 use_fallback): 开录按住 / 停录抬起, 状态正确复位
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
    fwd._disabled_skipped = False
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
    def test_unmatched_app_is_silent(self):
        """v0.4.31 名单外软件(记事本)说话 → 静默: 不注入兜底键、不找回。"""
        fwd = _make_fwd(apps=WORK_APPS)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "记事本")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="notepad.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_recover_agent") as recover:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        press.assert_not_called()
        recover.assert_not_called()

    def test_unmatched_app_silent_even_if_fallback_off(self):
        """名单外静默与兜底开关无关: 兜底关时也不再走确定性找回。"""
        fwd = _make_fwd(apps=WORK_APPS,
                        fb={"enabled": False, "key": "ctrl+win", "mode": "hold"})
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "记事本")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="notepad.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_recover_agent") as recover, \
             mock.patch.object(fwd, "_tap_key") as tap:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        tap.assert_not_called()
        recover.assert_not_called()

    def test_use_fallback_app(self):
        """前台命中标记 use_fallback 的应用(微信) → 注入全局键。"""
        fwd = _make_fwd(apps=WORK_APPS)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "微信")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="Weixin.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        press.assert_called_once()

    def test_disabled_app_skips_all(self):
        """专属键 App 被勾选栏禁用 → 完全静默: 不注入它的键, 也不落兜底。

        v0.4.8.1 修: 旧逻辑把禁用 app 置 None 后落进全局键兜底, 微信这类
        认 Ctrl+Win 的应用会被重新唤醒, 禁用形同虚设。正确语义=命中禁用
        应用就静默跳过(不兜底/不找回)。
        """
        apps = [dict(a) for a in WORK_APPS]
        apps[0] = dict(apps[0], enabled=False)  # WorkBuddy 禁用
        fwd = _make_fwd(apps=apps)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "WorkBuddy")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="WorkBuddy.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_tap_key") as tap, \
             mock.patch.object(fwd, "_recover_agent") as recover:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        tap.assert_not_called()
        press.assert_not_called()
        recover.assert_not_called()
        self.assertTrue(fwd._disabled_skipped)

    def test_disabled_fallback_app_not_rewakened(self):
        """禁用走全局键的应用(微信 use_fallback) → 不被兜底重新唤醒(核心回归)。

        这正是 v0.4.8 的线上 bug: 取消勾选微信, 前台在微信按上键, 旧代码
        注入 ctrl+win 把微信唤醒。修后必须一个键都不注入。
        """
        apps = [dict(a) for a in WORK_APPS]
        apps[1] = dict(apps[1], enabled=False)  # 微信禁用
        fwd = _make_fwd(apps=apps)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "微信")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="Weixin.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_tap_key") as tap, \
             mock.patch.object(fwd, "_recover_agent") as recover:
            fwd.press_agent_voice_key("开始语音(UP按下)")
        press.assert_not_called()
        tap.assert_not_called()
        recover.assert_not_called()

    def test_disabled_start_stop_paired(self):
        """开录因禁用跳过 → 停录也跳过(成对), 标志复位, 不乱注入停止键。"""
        apps = [dict(a) for a in WORK_APPS]
        apps[1] = dict(apps[1], enabled=False)  # 微信禁用
        fwd = _make_fwd(apps=apps)
        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "微信")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="Weixin.exe"), \
             mock.patch.object(fwd, "_route_target", return_value=None), \
             mock.patch.object(fwd, "_press_hold_voice_key") as press, \
             mock.patch.object(fwd, "_release_held_voice_key") as release:
            fwd.press_agent_voice_key("开始语音(UP按下)")
            self.assertTrue(fwd._disabled_skipped)
            fwd.press_agent_voice_key("停止语音(UP松开)")
        press.assert_not_called()
        release.assert_not_called()
        self.assertFalse(fwd._disabled_skipped)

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
        """名单内 use_fallback 软件(微信)的 hold 键: 开录按住, 停录抬起并复位。"""
        fwd = _make_fwd(apps=WORK_APPS)
        calls = []

        def fake_press(vk, action):
            fwd._vk_held = (vk,)

        def fake_release(action=""):
            fwd._vk_held = None
            calls.append("released")

        with mock.patch.object(hf, "get_foreground_window_title", return_value=(1, "微信")), \
             mock.patch.object(hf, "get_foreground_process_name", return_value="Weixin.exe"), \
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
