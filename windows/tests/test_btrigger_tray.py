# -*- coding: utf-8 -*-
"""B 机托盘状态行/注入目标记录的单元测试(v0.1.0)。

用户拍板的显示优先级:
  P0 = 话打到哪个软件(最重要);
  P1 = 主机连没连上(用真实 learned/learned_at, 不造假二态);
  身份 = 固定"分机", 绝不出现"主机"(B777 里显示主机是错的)。
声音通断不显示: 助手不碰音频(VBAN 独立链路), 不造状态。
"""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btrigger_daemon as bd  # noqa: E402


class TestTrayStatusLines(unittest.TestCase):
    NOW = 1_700_000_000.0

    def test_empty_state_shows_placeholders(self):
        lines = bd.tray_status_lines({}, now=self.NOW)
        self.assertEqual(len(lines), 3)
        self.assertIn("话打到", lines[0])
        self.assertIn("还没说过话", lines[0])
        self.assertIn("分机", lines[1])
        self.assertIn("未连接", lines[2])

    def test_target_is_first_line(self):
        """P0: 话打到哪个软件必须在第一行(悬停 tooltip 也取第一行)。"""
        lines = bd.tray_status_lines(
            {"target": "微信", "target_at": self.NOW - 3}, now=self.NOW)
        self.assertTrue(lines[0].startswith("话打到 → 微信"))
        self.assertIn("3 秒前", lines[0])

    def test_identity_never_says_host(self):
        """身份固定'分机 + 名字', 绝不出现'主机'(防 B777 显示主机)。"""
        lines = bd.tray_status_lines({"ident": "B777"}, now=self.NOW)
        self.assertIn("分机", lines[1])
        self.assertIn("B777", lines[1])
        self.assertNotIn("主机", lines[1])

    def test_peer_line_uses_real_timestamp(self):
        """P1: 主机连通用真实来源 IP + 最近触发时刻, 不造假二态。"""
        lines = bd.tray_status_lines(
            {"peer_ip": "192.168.110.127", "peer_at": self.NOW - 125},
            now=self.NOW)
        self.assertIn("192.168.110.127", lines[2])
        self.assertIn("2 分钟前", lines[2])

    def test_peer_no_timestamp_says_just_now(self):
        lines = bd.tray_status_lines(
            {"peer_ip": "10.0.0.1", "peer_at": self.NOW}, now=self.NOW)
        self.assertIn("刚刚", lines[2])

    def test_age_units(self):
        base = {"target": "Kimi"}
        self.assertIn("45 秒前", bd.tray_status_lines(
            dict(base, target_at=self.NOW - 45), now=self.NOW)[0])
        self.assertIn("2 小时前", bd.tray_status_lines(
            dict(base, target_at=self.NOW - 7200), now=self.NOW)[0])

    def test_no_audio_line(self):
        """不显示声音通断: 助手碰不到音频, 避免假状态。"""
        lines = bd.tray_status_lines({"target": "微信"}, now=self.NOW)
        self.assertFalse(any("声音" in x or "音频" in x for x in lines))

    def test_device_tree_shape(self):
        """分机视角设备树(对齐 A 机画面): 本机是根标当前, 主机是唯一下级。

        第 1 行"话打到"必须是 P0 不放树开头; 第 2 行"本机 ● 分机 · 当前";
        第 3 行"└─ 主机 ..."。B 机下面不挂副机, 树只能有两行。
        """
        lines = bd.tray_status_lines(
            {"target": "微信", "ident": "B777",
             "peer_ip": "192.168.110.127", "peer_at": self.NOW - 120},
            now=self.NOW)
        self.assertTrue(lines[0].startswith("话打到"))
        self.assertIn("●", lines[1])
        self.assertIn("分机", lines[1])
        self.assertIn("当前", lines[1])
        self.assertTrue(lines[2].startswith("└─ 主机"), lines[2])
        self.assertNotIn("├─", "\n".join(lines))  # 没有并列下级

    def test_device_tree_unconnected_shape(self):
        """未收到触发时主机行也保持树形, 显示未连接。"""
        lines = bd.tray_status_lines({"ident": "B777"}, now=self.NOW)
        self.assertTrue(lines[2].startswith("└─ 主机"), lines[2])
        self.assertIn("未连接", lines[2])


class TestNoteTrayTarget(unittest.TestCase):
    def setUp(self):
        self._saved = dict(bd._tray_state)
        bd._tray_state.update({"target": "", "target_at": 0.0})

    def tearDown(self):
        bd._tray_state.clear()
        bd._tray_state.update(self._saved)

    def test_note_app_by_name(self):
        bd.note_tray_target(bd._tray_state,
                            {"name": "微信", "voice_key": "ctrl+win"})
        self.assertEqual(bd._tray_state["target"], "微信")
        self.assertGreater(bd._tray_state["target_at"], 0)

    def test_note_app_falls_back_to_title_contains(self):
        bd.note_tray_target(bd._tray_state,
                            {"title_contains": "WorkBuddy"})
        self.assertEqual(bd._tray_state["target"], "WorkBuddy")

    def test_note_fallback_key(self):
        bd.note_tray_target(bd._tray_state, fallback_key="ctrl+win")
        self.assertEqual(bd._tray_state["target"], "系统语音键(ctrl+win)")

    def test_fallback_marker_not_used_as_name(self):
        """_fallback 占位 dict 不该被当成软件名写进去。"""
        bd.note_tray_target(bd._tray_state,
                            {"_fallback": True, "voice_key": "ctrl+win"})
        self.assertEqual(bd._tray_state["target"], "")

    def test_empty_target_no_change(self):
        bd.note_tray_target(bd._tray_state, {})
        self.assertEqual(bd._tray_state["target"], "")


if __name__ == "__main__":
    unittest.main()
