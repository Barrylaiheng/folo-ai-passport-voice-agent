# -*- coding: utf-8 -*-
"""DeskFlow 名字解析的单元测试(v0.4.7)。

背景(2026-11-30 客服机事故): A 机从 DeskFlow 日志拿到的是**屏幕名**, B 机
beacon 宣告的是**计算机名**, 只有默认配置下两者相等。事故机屏幕名
`guestservis` / 计算机名 `WIN-20261110IRL` → 永远匹配不上 → 静默失效。

本测试锁住三件事:
  ① 读名字的优先级(Deskflow.conf [core] computerName 最权威);
  ② 真实配置格式都能解析(1.27 的 .conf / server.conf 的 tab 缩进 / 老 .ini);
  ③ 读不到必须返回空串 —— 绝不猜、绝不编。
"""
import os
import shutil
import socket
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import deskflow_name as dn  # noqa: E402


class Test解析主配置core(unittest.TestCase):
    """Deskflow.conf: [core] computerName = GUI 里写的本机屏幕名。"""

    def test_标准格式(self):
        text = ("[core]\r\ncomputerName=guestservis\r\nlastVersion=1.27.0.0\r\n"
                "\r\n[internalConfig]\r\nscreens\\8\\name=guestservis\r\n")
        self.assertEqual(dn.parse_core_computer_name(text), "guestservis")

    def test_不是本机名时不被段名误导(self):
        """只有 [computer_XXX] 段、没有 [core] → 空串(段名不是本机名)。"""
        text = "[computer_WIN-20261110IRL]\r\nname=WIN-20261110IRL\r\n"
        self.assertEqual(dn.parse_core_computer_name(text), "")

    def test_core段里没有computerName则空(self):
        self.assertEqual(dn.parse_core_computer_name(
            "[core]\r\ncoreMode=2\r\n\r\n[gui]\r\nx=1\r\n"), "")

    def test_大小写不敏感(self):
        self.assertEqual(dn.parse_core_computer_name(
            "[Core]\r\nComputerName=MacBookPro.lan\r\n"), "MacBookPro.lan")

    def test_空文本(self):
        self.assertEqual(dn.parse_core_computer_name(""), "")


class Test解析服务端布局(unittest.TestCase):
    def test_真实格式_tab缩进(self):
        text = ("section: links\n\tWINatrongde:\n\t\tright = guestservis\n"
                "\tguestservis:\n\t\tleft = WINatrongde\n\nsection: options\nend\n")
        self.assertEqual(dn.parse_server_conf_screen(text), "WINatrongde")

    def test_无links段则空(self):
        self.assertEqual(dn.parse_server_conf_screen("section: options\nend\n"), "")


class Test解析客户端配置(unittest.TestCase):
    def test_screen_name优先于name(self):
        text = "[client]\nscreen-name=guestservis\nname=别的名字\n"
        self.assertEqual(dn.parse_client_screen_name(text), "guestservis")

    def test_只有name时退化使用(self):
        self.assertEqual(dn.parse_client_screen_name("[core]\nname=old-style\n"),
                         "old-style")

    def test_不匹配screens下标行(self):
        """`screens\\8\\name=xxx` 不是本机名字键, 不能被弱匹配吃掉。"""
        self.assertEqual(dn.parse_client_screen_name(
            "[internalConfig]\nscreens\\8\\name=WINatrongde\n"), "")


class Test本机名字优先级(unittest.TestCase):
    """真文件路径 + 环境变量隔离: 不读本机真实配置。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dfname-")
        self._env = {k: os.environ.get(k) for k in
                     ("APPDATA", "LOCALAPPDATA", "ProgramData")}
        for k in self._env:
            os.environ[k] = os.path.join(self.tmp, k)
        self.roaming = os.path.join(self.tmp, "APPDATA", "Deskflow")
        self.local = os.path.join(self.tmp, "LOCALAPPDATA", "Deskflow")
        self.programdata = os.path.join(self.tmp, "ProgramData", "Deskflow")
        for d in (self.roaming, self.local, self.programdata):
            os.makedirs(d, exist_ok=True)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, path, text):
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def test_读不到返回空串(self):
        self.assertEqual(dn.local_screen_name(), "")

    def test_core优先于server与client(self):
        self._write(os.path.join(self.roaming, "Deskflow.conf"),
                    "[core]\ncomputerName=core-name\n")
        self._write(os.path.join(self.programdata, "deskflow-server.conf"),
                    "section: links\n\tserver-name:\n\t\tright = x\n")
        self._write(os.path.join(self.roaming, "old.ini"),
                    "[client]\nscreen-name=client-name\n")
        self.assertEqual(dn.local_screen_name(), "core-name")

    def test_没有core时用server布局(self):
        self._write(os.path.join(self.programdata, "deskflow-server.conf"),
                    "section: links\n\tserver-name:\n\t\tright = x\n")
        self.assertEqual(dn.local_screen_name(), "server-name")

    def test_只有老ini时读screen_name(self):
        self._write(os.path.join(self.roaming, "legacy.ini"),
                    "[client]\nscreen-name=client-name\n")
        self.assertEqual(dn.local_screen_name(), "client-name")

    def test_LocalAppData里的1_27主配置也能读到(self):
        """客服机型: 配置不在 Roaming 而在 LocalAppData(旧实现漏了这条路径)。"""
        self._write(os.path.join(self.local, "Deskflow.conf"),
                    "[core]\ncomputerName=local-only\n")
        self.assertEqual(dn.local_screen_name(), "local-only")

    def test_explain列出证据链(self):
        self._write(os.path.join(self.roaming, "Deskflow.conf"),
                    "[core]\ncomputerName=core-name\n")
        rows = dn.explain_local_names()
        self.assertTrue(any("core-name" == n for _, n in rows))


class Test真实环境可用(unittest.TestCase):
    def test_返回值要么为空要么非空字符串(self):
        n = dn.local_screen_name()
        self.assertIsInstance(n, str)
        self.assertEqual(n.strip(), n)


if __name__ == "__main__":
    unittest.main(verbosity=2)
