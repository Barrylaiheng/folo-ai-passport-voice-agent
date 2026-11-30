# -*- coding: utf-8 -*-
"""跨机发现/寻址的回归测试(单机可跑, 不需要第二台电脑)。

背景(2026-11-30 事故): B 机重启后 WiFi 抢到默认路由, beacon 自报的 "ip"
变成另一块网卡的地址(192.168.31.154), 而 A 机真实可达的是 192.168.110.209。
旧版 A 端**信任自报值**, 于是音频推流与按键直通全发进黑洞, 托盘还显示那个
错地址; B 端的来源白名单又把 A 的新地址当陌生来源丢弃 —— 两侧同时静默失效。

对应四条防线:
  T1 寻址只认「UDP 包来源地址」, 自报 IP 仅留作诊断(rep)
  T2 探测/PONG 能给出"到底通不通"的结论(ok)
  T3 B 端 beacon 自报的 ip 恒等于该包出发网卡的地址(新旧 A 都不会被误导)
  T4 学习来的来源白名单可自愈(带令牌立即改认, 无令牌靠 LEARN_TTL)

运行: python -m unittest windows.tests.test_cross_machine_addressing -v
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
WIN = os.path.dirname(HERE)
ROOT = os.path.dirname(WIN)
sys.path.insert(0, WIN)

import hotkey_forwarder as hf          # noqa: E402
import btrigger_daemon as bd           # noqa: E402


def _free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]
    finally:
        s.close()


class _FakeB(threading.Thread):
    """假 B 机助手: 广播 beacon 时**故意自报一个错地址**, 并应答探测。

    用 unicast 发给 127.0.0.1 而非全局广播, 让测试不依赖"广播能否本机回环";
    包源地址因此是 127.0.0.1 —— 这正是我们要验证的东西: A 端必须记住
    127.0.0.1(真实来源), 而不是报文里那个 192.168.31.154(自报)。
    """

    def __init__(self, listener_port, wrong_ip="192.168.31.154",
                 answer_probes=True):
        super().__init__(daemon=True)
        self.listener_port = listener_port
        self.wrong_ip = wrong_ip
        self.answer_probes = answer_probes
        self.stop_evt = threading.Event()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.sock.settimeout(0.3)
        self.port = self.sock.getsockname()[1]
        self.pongs = 0
        self.beacons = 0

    def run(self):
        deadline = time.time() + 20
        while not self.stop_evt.is_set() and time.time() < deadline:
            pkt = bytes((hf.BEACON_EVT_TYPE,)) + json.dumps({
                "role": "btrigger", "host": "FAKEB",
                "ip": self.wrong_ip, "port": self.port,
            }).encode("utf-8")
            try:
                self.sock.sendto(pkt, ("127.0.0.1", self.listener_port))
                self.beacons += 1
            except OSError:
                pass
            try:
                data, addr = self.sock.recvfrom(64)
                if (self.answer_probes and data
                        and data[0] == hf.PROBE_TYPE and len(data) >= 3):
                    self.sock.sendto(bytes((hf.PONG_TYPE,)) + data[1:3], addr)
                    self.pongs += 1
            except socket.timeout:
                pass
            except OSError:
                break
            self.stop_evt.wait(0.5)

    def stop(self):
        self.stop_evt.set()
        try:
            self.sock.close()
        except OSError:
            pass


class _Fwd:
    def __init__(self):
        self.discovered = {}
        self._beacon_stop = None


class TestA侧寻址只用包来源地址(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = _free_udp_port()
        cls.fwd = _Fwd()
        hf._start_beacon_listener(cls.fwd, cls.port)
        cls.fake = _FakeB(cls.port)
        cls.fake.start()
        # 等发现 + 至少一轮探测往返(探测间隔 5s)
        deadline = time.time() + 12
        while time.time() < deadline:
            ent = cls.fwd.discovered.get("127.0.0.1")
            if ent and ent.get("ok") is True:
                break
            time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.fake.stop()
        try:
            cls.fwd._beacon_stop.set()
        except Exception:
            pass

    def test_T1_自报IP不参与寻址(self):
        d = self.fwd.discovered
        self.assertIn("127.0.0.1", d, f"未按包来源地址建条目: {list(d)}")
        self.assertNotIn("192.168.31.154", d,
                         "自报 IP 被当成目标地址(旧版 bug 复现, 会发进黑洞)")
        self.assertEqual(d["127.0.0.1"].get("rep"), "192.168.31.154",
                         "自报值应作为诊断字段保留")
        self.assertEqual(d["127.0.0.1"].get("port"), self.fake.port)

    def test_T2_探测往返判可达(self):
        self.assertTrue(self.fake.pongs > 0, "假 B 未收到探测包")
        self.assertIs(self.fwd.discovered["127.0.0.1"].get("ok"), True,
                      "探测有应答却没标记可达")


class TestA侧无应答判不可达(unittest.TestCase):
    """对端在, 但探测包没人应答(防火墙拦 UDP / 进程假死)→ 必须判不可达,
    不能因为"beacon 还在刷"就继续往那个地址推流/路由。"""

    @classmethod
    def setUpClass(cls):
        cls.port = _free_udp_port()
        cls.fwd = _Fwd()
        hf._start_beacon_listener(cls.fwd, cls.port)
        cls.fake = _FakeB(cls.port, answer_probes=False)
        cls.fake.start()
        deadline = time.time() + 8
        while time.time() < deadline and "127.0.0.1" not in cls.fwd.discovered:
            time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.fake.stop()
        try:
            cls.fwd._beacon_stop.set()
        except Exception:
            pass

    def test_T2b(self):
        ent = self.fwd.discovered.get("127.0.0.1")
        self.assertIsNotNone(ent, "未发现假 B 的 beacon")
        # 只把「曾通过、现在不通」判成不可达: 先补上 ever=True(模拟以前回过包),
        # 再把"上次应答"推到 PROBE_DEAD 之外, 触发下一轮探测时的不可达判定。
        ent["ever"] = True
        ent["pong_at"] = time.monotonic() - (hf.PROBE_DEAD + 5)
        ent["probed"] = time.monotonic() - (hf.PROBE_EVERY + 1)
        deadline = time.time() + 6
        while time.time() < deadline and ent.get("ok") is not False:
            time.sleep(0.2)
        self.assertIs(ent.get("ok"), False, "长期无应答仍被判为可达")

    def test_T2c_从未应答的旧版B不得误判不可达(self):
        """A 新 + B 旧: 旧版 B 不认 0x23, 永不回包 → 必须保持 ok=None(未知),
        绝不能显示成 ✗(否则音频其实正常却提示故障)。"""
        ent = self.fwd.discovered.get("127.0.0.1")
        self.assertIsNotNone(ent)
        ent["ever"] = False          # 模拟"从来没回过包"
        ent["ok"] = None
        ent["pong_at"] = 0.0
        ent["probed"] = time.monotonic() - (hf.PROBE_EVERY + 1)
        time.sleep(3)                # 至少走一轮探测
        self.assertIs(ent.get("ok"), None, "从未回包的地址被误判为故障")


class TestB侧beacon自报等于源地址(unittest.TestCase):
    """跑真 daemon 子进程, 校验报文 ip == 收包源地址。"""

    def test_T3(self):
        bp, ap = _free_udp_port(), _free_udp_port()
        lis = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        lis.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        lis.bind(("0.0.0.0", bp))
        lis.settimeout(1.0)
        proc = subprocess.Popen(
            [sys.executable, os.path.join(WIN, "btrigger_daemon.py"),
             "--dry-run", "--beacon-port", str(bp), "--port", str(ap),
             "--token", "selftest"],
            cwd=WIN, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            got = None
            deadline = time.time() + 15
            while time.time() < deadline and got is None:
                try:
                    data, addr = lis.recvfrom(1024)
                except socket.timeout:
                    continue
                if data and data[0] == hf.BEACON_EVT_TYPE:
                    got = (json.loads(data[1:].decode("utf-8")), addr[0])
            if got is None:
                self.skipTest("本机未收到广播回环(防火墙/网卡限制), "
                              "此项请在真机上用两台机器复核")
            info, src = got
            self.assertEqual(info.get("role"), "btrigger")
            self.assertEqual(info.get("ip"), src,
                             f"自报 {info.get('ip')} ≠ 包源 {src} "
                             f"(多网卡时必须与出发网卡一致)")
            self.assertIsInstance(info.get("ips"), list)
            self.assertIn(src, info.get("ips") or [],
                          "ips 列表应包含实际发出该包的网卡地址")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            lis.close()


class TestB侧来源白名单自愈(unittest.TestCase):
    TAIL = b"\x01\x02\x03\x04"

    def _pkt(self, tail):
        return bytes((bd.CROSS_EVT_TYPE,)) + b'{"event":"enter"}' + (tail or b"")

    def test_带令牌_令牌对立即改认(self):
        pkt = self._pkt(self.TAIL)
        self.assertTrue(bd.may_relearn(self.TAIL, pkt, time.time()))

    def test_带令牌_令牌错不改认(self):
        pkt = self._pkt(b"\x09\x09\x09\x09")
        self.assertFalse(bd.may_relearn(self.TAIL, pkt, time.time()))

    def test_无令牌_旧来源仍活跃时拒绝(self):
        pkt = self._pkt(b"")
        self.assertFalse(bd.may_relearn(b"", pkt, time.time()))

    def test_无令牌_静默超时后改认(self):
        pkt = self._pkt(b"")
        old = time.time() - (bd.LEARN_TTL + 1)
        self.assertTrue(bd.may_relearn(b"", pkt, old))


if __name__ == "__main__":
    unittest.main(verbosity=2)
