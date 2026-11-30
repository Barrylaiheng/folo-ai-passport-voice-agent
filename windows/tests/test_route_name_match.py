# -*- coding: utf-8 -*-
"""跨机路由「名字匹配」的回归测试(2026-11-30 客服机事故)。

事故: 客服机 DeskFlow 屏幕名 = `guestservis`, Windows 计算机名 = `WIN-20261110IRL`。
A 机拿屏幕名去匹配 beacon 里的 host → 永远匹配不上 → 焦点判定静默失效 →
按键全在本机注入 → A 机一个 0x21 都不发(B 机三次抓包零包)。

修法: beacon 同时宣告 screen(DeskFlow 屏幕名)与 host(Windows 计算机名),
A 机两个都认, screen 优先; 且匹配失败时把"焦点屏幕名 + 所有在线名字"一起打出来。
"""
import os
import socket
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hotkey_forwarder as hf  # noqa: E402


class _Host:
    """最小宿主: 只借 Forwarder 的本机名集合与路由匹配逻辑。"""

    _route_target = hf.Forwarder._route_target
    _local_name_set = hf.Forwarder._local_name_set

    def __init__(self, focus_screen, discovered, screen_map=None,
                 local_screen=""):
        self.focus_screen = focus_screen
        self.discovered = discovered
        self._screen_map = screen_map or {}
        self.local_screen = local_screen


def _ent(host="WIN-20261110IRL", screen="", ip="192.168.110.68"):
    return {"host": host, "screen": screen, "last": time.monotonic(),
            "ok": True, "port": 33334}


class Test按屏幕名匹配(unittest.TestCase):
    def test_screen名匹配优先(self):
        """客服机形态: 屏幕名与计算机名不同 → 必须靠 screen 字段命中。"""
        h = _Host("guestservis", {"192.168.110.68": _ent(screen="guestservis")})
        self.assertEqual(h._route_target(), "192.168.110.68")

    def test_旧版B无screen字段时用计算机名兜底(self):
        """兼容: 旧版 B 的 beacon 没有 screen 字段, 靠 host 匹配(联调机形态)。"""
        h = _Host("WIN-KIG69MGTISP",
                  {"192.168.110.209": _ent(host="WIN-KIG69MGTISP", screen="")})
        self.assertEqual(h._route_target(), "192.168.110.209")

    def test_两个名字都不匹配则兜底本机(self):
        h = _Host("some-other-screen",
                  {"192.168.110.68": _ent(screen="guestservis")})
        self.assertIsNone(h._route_target())

    def test_焦点在本机不路由(self):
        import socket
        h = _Host(socket.gethostname(),
                  {"192.168.110.68": _ent(screen="guestservis")})
        self.assertIsNone(h._route_target())

    def test_大小写不敏感(self):
        h = _Host("GUESTSERVIS",
                  {"192.168.110.68": _ent(screen="guestservis")})
        self.assertEqual(h._route_target(), "192.168.110.68")


class Test别名表兜底(unittest.TestCase):
    """B 机是旧版(无 screen 字段)且 DeskFlow 屏幕名 ≠ 计算机名 时,
    只能靠用户配一次 screen_map。"""

    def test_别名指向IP(self):
        h = _Host("guestservis",
                  {"192.168.110.68": _ent(screen="", host="WIN-20261110IRL")},
                  screen_map={"guestservis": "192.168.110.68"})
        self.assertEqual(h._route_target(), "192.168.110.68")

    def test_别名指向计算机名(self):
        h = _Host("guestservis",
                  {"192.168.110.68": _ent(screen="", host="WIN-20261110IRL")},
                  screen_map={"guestservis": "WIN-20261110IRL"})
        self.assertEqual(h._route_target(), "192.168.110.68")

    def test_别名不存在则仍兜底本机(self):
        h = _Host("guestservis",
                  {"192.168.110.68": _ent(screen="", host="WIN-20261110IRL")},
                  screen_map={"otherscreen": "192.168.110.68"})
        self.assertIsNone(h._route_target())

    def test_有screen字段时优先用screen而非别名(self):
        h = _Host("guestservis",
                  {"192.168.110.68": _ent(screen="guestservis",
                                          host="WIN-20261110IRL"),
                   "192.168.110.209": _ent(screen="other",
                                           host="WIN-KIG69MGTISP")},
                  screen_map={"guestservis": "192.168.110.209"})
        self.assertEqual(h._route_target(), "192.168.110.68")


class Test本机双名字(unittest.TestCase):
    """v0.4.7: 本机判定 = Windows 计算机名 ∪ DeskFlow 屏幕名。

    2026-11-30 审计发现的第二处错配: 旧实现只比 `socket.gethostname()`, 而
    焦点日志给的是屏幕名 —— 屏幕名≠计算机名时鼠标切回本机会被判成"焦点机
    不在线"(功能靠兜底侥幸正确, 日志一直误报); 局域网里若有同名机, 还会把
    按键投到别人电脑上。
    """

    def test_焦点是本机屏幕名时不路由(self):
        h = _Host("my-screen", {"192.168.110.68": _ent(screen="guestservis")},
                  local_screen="my-screen")
        self.assertIsNone(h._route_target())

    def test_同名B机也不误投(self):
        h = _Host("shared", {"192.168.110.68": _ent(screen="shared")},
                  local_screen="shared")
        self.assertIsNone(h._route_target())

    def test_本机屏幕名不影响其他机路由(self):
        h = _Host("guestservis", {"192.168.110.68": _ent(screen="guestservis")},
                  local_screen="my-screen")
        self.assertEqual(h._route_target(), "192.168.110.68")

    def test_屏幕名等于计算机名时行为不变(self):
        host = socket.gethostname()
        h = _Host(host, {"192.168.110.68": _ent(screen="guestservis")},
                  local_screen=host)
        self.assertIsNone(h._route_target())


if __name__ == "__main__":
    unittest.main(verbosity=2)
