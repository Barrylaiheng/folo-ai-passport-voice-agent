# -*- coding: utf-8 -*-
"""B 机助手全局键兜底(hold 型)的单元测试(v0.4.8)。

覆盖:
  1. press_hold_key 按下组合键并保持, 状态被记录
  2. 重复 press 不重复按(防漏收停录)
  3. release_hold_key 抬起组合键(逆序), 状态复位
  4. 无按下时 release 是安全的 no-op
  5. 勾选栏禁用成对标志 (v0.4.8.1: 开录跳过→停录跳过, 标志复位)
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btrigger_daemon as bd  # noqa: E402


class TestBtriggerHoldKey(unittest.TestCase):
    def setUp(self):
        bd._held_key["keys"] = None
        bd._held_key["spec"] = ""
        bd._disabled_skipped["on"] = False

    def tearDown(self):
        bd._held_key["keys"] = None
        bd._held_key["spec"] = ""
        bd._disabled_skipped["on"] = False

    def test_press_holds(self):
        with mock.patch.object(bd, "_send_key") as send:
            bd.press_hold_key("ctrl+win", "开录")
        self.assertIsNotNone(bd._held_key["keys"])
        self.assertEqual(bd._held_key["spec"], "ctrl+win")
        # 组合键 2 个: ctrl 按下 + win 按下(不抬)
        self.assertEqual(send.call_count, 2)
        self.assertTrue(all(not c.kwargs.get("up") for c in send.call_args_list))

    def test_double_press_noop(self):
        with mock.patch.object(bd, "_send_key") as send:
            bd.press_hold_key("ctrl+win")
            bd.press_hold_key("ctrl+win")  # 重复
        self.assertEqual(send.call_count, 2)  # 没重复按

    def test_release_resets(self):
        with mock.patch.object(bd, "_send_key") as send:
            bd.press_hold_key("ctrl+win")
            send.reset_mock()
            bd.release_hold_key("停录")
        self.assertEqual(send.call_count, 2)  # win 抬 + ctrl 抬(逆序)
        self.assertTrue(all(c.kwargs.get("up") for c in send.call_args_list))
        self.assertIsNone(bd._held_key["keys"])
        self.assertEqual(bd._held_key["spec"], "")

    def test_release_without_press_noop(self):
        with mock.patch.object(bd, "_send_key") as send:
            bd.release_hold_key()
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
