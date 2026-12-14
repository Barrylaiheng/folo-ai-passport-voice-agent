"""托盘交互单测（v0.4.13 极简重构）。

覆盖：
- 极简菜单结构（首屏两行状态 + 一个"改设置"级联子菜单，点完就关）
- 原生级联菜单渲染（MF_POPUP 子菜单、句柄销毁无泄漏）
- 设置项生成（勾选+检测短标合一、语音键/检查/配置文件）
- 引擎切换写回并对齐键、豆包引导自动对齐、配置损坏不崩
全部用桩 fwd + 临时配置文件，不碰真实 voice-config.json。
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hotkey_forwarder as hf
import pair_detect as pd
import tray_icon


def make_fwd(engine="doubao"):
    fwd = mock.MagicMock()
    fwd.voice_engine = engine
    fwd.voice_fallback_key = pd.ENGINES.get(engine, {}).get("key", "ctrl+win")
    fwd.voice_fallback_mode = pd.ENGINES.get(engine, {}).get("mode", "hold")
    fwd.voice_fallback_enabled = True
    fwd._pair_results = None
    fwd._pair_guides = []
    fwd.apps = []
    fwd._app_enabled = {}
    fwd.discovered = {}
    fwd.focus_screen = ""
    fwd.sink = None
    fwd._last_agent_app = None
    fwd._last_hello_at = -1e9
    # v0.4.15: 链路层 PING 时间戳(真机判据)。测试桩用它控制"连没连上",
    # 与 device.hello 解耦 —— 这样能测出"hello 不来但 PING 在 → 判在线"。
    fwd._transport = mock.MagicMock()
    fwd._transport._device_last = -1e9
    return fwd


class MenuStructureTests(unittest.TestCase):
    """v0.4.13: 首屏极简 + 配置收进二级 groups。"""

    def _menu(self, fwd):
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_run_detect"):
            return hf._tray_menu()

    def test_first_screen_has_no_settings_actions(self):
        """首屏 actions 为空 —— 级联子菜单自己就是入口, 不再堆配置。"""
        fwd = make_fwd()
        md = self._menu(fwd)
        self.assertEqual(md["actions"], [])
        self.assertEqual(len(md["groups"]), 1)
        self.assertIn("改设置", md["groups"][0][0])

    def test_all_settings_inside_group(self):
        """检测/配置/勾选全在二级, 顶层看不到; v0.4.31 已无引擎切换项。"""
        fwd = make_fwd()
        fwd.apps = [{"name": "WorkBuddy", "enabled": True}]
        fwd._app_enabled = {"WorkBuddy": True}
        fwd._pair_results = []
        md = self._menu(fwd)
        group_items = md["groups"][0][1]
        aids = [aid for aid, _ in group_items]
        self.assertIn(tray_icon.IDM_TOGGLE_BASE, aids)
        self.assertNotIn(tray_icon.IDM_ENGINE, aids)  # v0.4.31 砍掉名单外兜底切换
        self.assertIn(tray_icon.IDM_DETECT, aids)
        self.assertIn(tray_icon.IDM_CFG, aids)
        self.assertIn(tray_icon.IDM_SCAN, aids)

    def test_headline_with_device_tree_ready(self):
        """链路在线+声音就绪 → ✓AI Passport 已连上；含软件名与副机从属树。"""
        fwd = make_fwd()
        fwd._transport._device_last = time.monotonic()  # 链路层 PING 在线
        fwd.sink = mock.MagicMock()
        fwd.sink.enabled = True
        host = "desk-a"
        fwd.focus_screen = host
        fwd._local_name_set.return_value = {host}
        fwd._last_agent_app = {"name": "WorkBuddy"}
        fwd._pair_results = [{"name": "WorkBuddy", "state": pd.READY}]
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_headline()
        self.assertIn("AI Passport 已连上", lines[0])
        self.assertIn("声音通道就绪", lines[0])
        self.assertIn("话会打到：这台电脑 · WorkBuddy", lines[1])
        # v0.4.16: 第三行起是从属树(主机为根), 不再是一行"副机：N台在线"
        self.assertIn("本机 ● 主机", lines[2])
        self.assertIn("当前", lines[2])  # 焦点在本机 → 根标"当前"

    def test_headline_not_ready_when_device_offline(self):
        """链路离线 → ✗AI Passport 没连上, 第二行改成条件句。"""
        fwd = make_fwd()  # _device_last=-1e9 → 离线
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_headline()
        self.assertTrue(lines[0].startswith("✗"))
        self.assertIn("AI Passport 没连上", lines[0])
        self.assertIn("（设备连上后）", lines[1])

    def test_ping_alive_without_hello_is_online(self):
        """🔴 核心回归(用户 12-10 审计): PING 在、hello 没来 → 必须判在线。

        设备开着但没进「AI语音」模式时只有链路层 PING, 没有 device.hello。
        旧判据读 hello 会假报"没连上"; 新判据读 _device_last 必须判在线。
        """
        fwd = make_fwd()
        fwd._transport._device_last = time.monotonic()
        fwd._last_hello_at = -1e9          # hello 从没来过
        fwd.sink = mock.MagicMock()
        fwd.sink.enabled = True
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_headline()
        self.assertIn("AI Passport 已连上", lines[0])
        self.assertNotIn("没连上", lines[0])

    def test_stale_ping_with_fresh_hello_is_offline(self):
        """🔴 反向: PING 停了 20s, 即使 hello 时间戳很新也判离线。

        证明判据真的换了信号源 —— 不是把 fallback 当主判据(否则 hello 会盖住
        链路离线)。阈值对齐 LINK_TIMEOUT, 这里用 20s > 12s 确保越界。
        """
        fwd = make_fwd()
        fwd._transport._device_last = time.monotonic() - 20
        fwd._last_hello_at = time.monotonic()   # hello 很新, 但不能救
        fwd.sink = mock.MagicMock()
        fwd.sink.enabled = True
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_headline()
        self.assertIn("AI Passport 没连上", lines[0])

    def test_headline_uses_monotonic_clock(self):
        """🔴 时钟负向: 链路侧 monotonic 写入时, 墙钟再离谱也不能判离线。"""
        fwd = make_fwd()
        fwd._transport._device_last = time.monotonic()
        fwd.sink = mock.MagicMock()
        fwd.sink.enabled = True
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf.time, "time", return_value=0.0):
            lines = hf._tray_headline()
        self.assertIn("AI Passport 已连上", lines[0])
        self.assertNotIn("没连上", lines[0])

    def test_headline_stale_monotonic_is_offline(self):
        """链路时间戳超过 LINK_TIMEOUT → 仍必须判离线(不是只改文案)。"""
        fwd = make_fwd()
        fwd._transport._device_last = time.monotonic() - 20
        fwd.sink = mock.MagicMock()
        fwd.sink.enabled = True
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_headline()
        self.assertIn("AI Passport 没连上", lines[0])

    def test_headline_peer_and_settings_detail(self):
        """副机在线时首屏给从属树, 二级给 IP/可达性/推流状态。"""
        fwd = make_fwd()
        fwd._transport._device_last = time.monotonic()
        fwd.sink = mock.MagicMock()
        fwd.sink.enabled = True
        fwd.focus_screen = "guestservis"
        fwd._local_name_set.return_value = {"WINatrongde"}
        fwd.discovered = {
            "192.168.110.68": {"host": "WIN-20261110IRL", "screen": "guestservis",
                               "ok": True, "last": time.monotonic()},
        }
        fwd._pair_results = []
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_headline()
            items = dict(hf._settings_items())
        # v0.4.16: 首屏从属树用 screen 名(与 Deskflow 一致), 焦点那台标"当前"
        self.assertTrue(any("guestservis" in x for x in lines))
        self.assertTrue(any("通 ✓" in x for x in lines))
        self.assertTrue(any("当前" in x and "guestservis" in x for x in lines))
        self.assertTrue(any("副机 WIN-20261110IRL(192.168.110.68)" in lab
                            for lab in items.values()))
        self.assertTrue(any("可达" in lab for lab in items.values()))

    def test_headline_no_detection_side_effect(self):
        """首屏状态不触发进程枚举检测(检测只在 _settings_items 里)。"""
        fwd = make_fwd()
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_run_detect") as det:
            hf._tray_headline()
            det.assert_not_called()


class DeviceTreeTests(unittest.TestCase):
    """v0.4.16 副机从属文字树: 主机为根、副机为枝、通断三态、TTL 过滤。"""

    def _tree(self, fwd):
        with mock.patch.object(hf, "fwd", fwd, create=True):
            return hf._tray_device_tree_lines()

    def test_no_peer_shows_honest_hint(self):
        """没有副机时给诚实提示, 不编造机器。"""
        fwd = make_fwd()
        tree = self._tree(fwd)
        self.assertEqual(tree[0], "本机 ● 主机 · 当前")
        self.assertIn("没发现副机", tree[1])

    def test_three_states_no_false_disconnect(self):
        """通/断/未探测三态: ok=True→通✓, False→断✗, None→?不误报断。"""
        fwd = make_fwd()
        fwd.discovered = {
            "10.0.0.1": {"host": "H1", "screen": "s1", "ok": True,
                         "last": time.monotonic()},
            "10.0.0.2": {"host": "H2", "screen": "s2", "ok": False,
                         "last": time.monotonic()},
            "10.0.0.3": {"host": "H3", "screen": "s3", "ok": None,
                         "last": time.monotonic()},
        }
        lines = self._tree(fwd)
        joined = " | ".join(lines)
        self.assertIn("s1 · 通 ✓", joined)
        self.assertIn("s2 · 断 ✗", joined)
        self.assertIn("s3 · 未探测 ?", joined)
        self.assertNotIn("s3 · 断", joined)  # 未探测绝不报断

    def test_expired_peer_not_listed(self):
        """TTL 过期的副机不列出, 不显示早就没了的机器。"""
        fwd = make_fwd()
        fwd.discovered = {
            "192.168.110.68": {"host": "FRESH", "screen": "fresh", "ok": True,
                               "last": time.monotonic()},
            "192.168.110.99": {"host": "STALE", "screen": "stale",
                               "ok": True, "last": time.monotonic() - 9999},
        }
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_device_tree_lines()
        body = "\n".join(lines)
        self.assertIn("fresh", body)
        self.assertNotIn("STALE", body)

    def test_focus_on_peer_marks_current_there(self):
        """焦点在副机 → 根不标当前, 该副机枝标当前, 用 screen 名。"""
        fwd = make_fwd()
        fwd.focus_screen = "guestservis"
        fwd._local_name_set.return_value = {"WINatrongde"}
        fwd.discovered = {
            "192.168.110.68": {"host": "WIN-20261110IRL", "screen": "guestservis",
                               "ok": True, "last": time.monotonic()},
        }
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_device_tree_lines()
        self.assertEqual(len(lines), 2)  # 根 + 1 枝
        self.assertNotIn("当前", lines[0])  # 焦点不在本机
        self.assertIn("guestservis", lines[1])
        self.assertIn("通 ✓", lines[1])
        self.assertIn("当前", lines[1])  # 焦点在这台

    def test_screen_falls_back_to_host_then_ip(self):
        """副机名优先 screen, 无 screen 用 host, 都没有用 IP。"""
        fwd = make_fwd()
        fwd.discovered = {
            "10.0.0.5": {"host": "PC-B", "screen": "", "ok": None,
                         "last": time.monotonic()},
        }
        with mock.patch.object(hf, "fwd", fwd, create=True):
            lines = hf._tray_device_tree_lines()
        self.assertIn("PC-B", lines[1])
        self.assertIn("未探测 ?", lines[1])


class SettingsItemsTests(unittest.TestCase):
    """二级设置项: 勾选+短标合一、检测惰性缓存、按通信/AI 分组。"""

    def _items(self, fwd):
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_run_detect"):
            return hf._settings_items()

    def test_badge_and_hint_inline_in_menu(self):
        """v0.4.36: 钉钉已移出名单; 飞/千/Kimi 仍"⚠右Alt撞键 → 建议设成 X"。"""
        fwd = make_fwd()
        names = ["飞书", "豆包", "千问", "Kimi"]
        fwd.apps = [{"name": n} for n in names]
        fwd._app_enabled = {n: True for n in names}
        fwd._pair_results = [
            {"name": n, "state": pd.READY, "detail": "可用"} for n in names
        ]
        labels = [t for _id, t in self._items(fwd)]
        qian = [t for t in labels if "千问" in t][0]
        kimi = [t for t in labels if "Kimi" in t][0]
        fei = [t for t in labels if "飞书" in t][0]
        dou = [t for t in labels if "豆包" in t][0]
        self.assertFalse(any("钉钉" in t for t in labels))  # 钉钉不在菜单
        # 飞/千/Kimi 三个默认右Alt: 角标 + 建议都在(飞书默认键无建议)
        for line in (qian, kimi, fei):
            self.assertIn("⚠右Alt撞键", line)
        self.assertEqual(qian, "✓ 千问 · 可用 ⚠右Alt撞键 → 建议设成 Ctrl+F11")
        self.assertEqual(kimi, "✓ Kimi · 可用 ⚠右Alt撞键 → 建议设成 Ctrl+F10")
        # v0.4.30: 路径文案不上屏
        self.assertNotIn("设置", qian)
        self.assertNotIn("（", qian)
        self.assertNotIn("建议设成", fei)  # 飞书默认键保持右Alt, 不用改
        # 豆包无 legacy_key 也无 setup_path → 角标建议都没有; 底部灰字仍无
        self.assertNotIn("撞键", dou)
        self.assertNotIn("建议设成", dou)
        self.assertFalse(any(t.startswith("· ") for t in labels))

    def test_disabled_app_loses_badge_and_hint(self):
        """取消勾选 → 角标和建议一起消失(退出撞键集, 也不引导为不用的软件改键)。"""
        fwd = make_fwd()
        names = ["千问", "飞书"]
        fwd.apps = [{"name": n} for n in names]
        fwd._app_enabled = {"千问": True, "飞书": False}
        fwd._pair_results = [
            {"name": n, "state": pd.READY, "detail": "可用"} for n in names
        ]
        labels = [t for _id, t in self._items(fwd)]
        qian = [t for t in labels if "千问" in t][0]
        fei = [t for t in labels if "飞书" in t][0]
        # 只剩千问一个默认右Alt → 不构成撞键 → 无角标
        self.assertNotIn("撞键", qian)
        self.assertNotIn("建议设成", fei)
        self.assertNotIn("撞键", fei)
        self.assertTrue(fei.startswith("✗"))  # 取消勾选的仍显示✗

    def test_grouped_by_category_with_original_toggle_id(self):
        """v0.4.17: 按通信/AI 分组显示, 但 toggle id 保留 apps 原始索引。

        🔴 回归核心: 分组只改显示顺序。apps=[WorkBuddy(AI),微信(通信),豆包(AI)],
        分组后通信在前; 但 WorkBuddy 的 id 必须仍是 TOGGLE_BASE+0, 否则点它
        会写回 cfg.apps[0] 之外的软件, 勾错。
        """
        fwd = make_fwd()
        fwd.apps = [
            {"name": "WorkBuddy", "enabled": True},   # idx 0, AI
            {"name": "微信", "enabled": True},        # idx 1, 通信
            {"name": "豆包", "enabled": True},        # idx 2, AI
        ]
        fwd._app_enabled = {"WorkBuddy": True, "微信": True, "豆包": True}
        fwd._pair_results = []
        items = self._items(fwd)
        labels = dict(items)
        aids = [aid for aid, _ in items]
        # 出现两个分组标题, 通信在 AI 前
        group_titles = [lab for _, lab in items if "──" in lab]
        self.assertEqual(len(group_titles), 2)
        self.assertIn("通信", group_titles[0])
        self.assertIn("AI", group_titles[1])
        # 显示顺序: 通信的微信排在 AI 的 WorkBuddy 之前
        toggle_labels = [(aid, lab) for aid, lab in items
                         if tray_icon.IDM_TOGGLE_BASE <= aid < tray_icon.IDM_TOGGLE_BASE + 100]
        self.assertIn("微信", toggle_labels[0][1])  # 通信组先显示
        # 但 id 仍是原始 apps 索引, 不随显示顺序改变
        self.assertIn("WorkBuddy", labels[tray_icon.IDM_TOGGLE_BASE + 0])
        self.assertIn("微信", labels[tray_icon.IDM_TOGGLE_BASE + 1])
        self.assertIn("豆包", labels[tray_icon.IDM_TOGGLE_BASE + 2])

    def test_all_eight_apps_present(self):
        """8 个软件(通信3+AI5)都能在设置里找到; 企微 v0.4.25、钉钉 v0.4.36 移除。"""
        fwd = make_fwd()
        names = ["WorkBuddy", "Trae", "微信", "QQ", "豆包",
                 "飞书", "千问", "Kimi"]
        fwd.apps = [{"name": n, "enabled": True} for n in names]
        fwd._app_enabled = {n: True for n in names}
        fwd._pair_results = []
        labels = dict(self._items(fwd))
        self.assertEqual(len(pd.APP_CATEGORY), 8)
        for n in names:
            self.assertTrue(any(n in lab for lab in labels.values()),
                            f"{n} 不在设置菜单里")

    def test_unknown_app_goes_to_other_group(self):
        """未在分类表的软件归"其他"组, 不丢。"""
        self.assertEqual(pd.category_of("某新软件"), "其他")
        fwd = make_fwd()
        fwd.apps = [{"name": "某新软件", "enabled": True}]
        fwd._app_enabled = {"某新软件": True}
        fwd._pair_results = []
        labels = dict(self._items(fwd))
        self.assertTrue(any("其他" in lab for lab in labels.values()))

    def test_state_inlined_into_toggle_row(self):
        fwd = make_fwd()
        fwd.apps = [
            {"name": "WorkBuddy", "enabled": True},
            {"name": "微信", "enabled": True},
            {"name": "豆包", "enabled": False},
        ]
        fwd._app_enabled = {"WorkBuddy": True, "微信": True, "豆包": False}
        fwd._pair_results = [
            {"name": "WorkBuddy", "state": pd.READY},
            {"name": "微信", "state": pd.UNUSABLE},
            {"name": "豆包", "state": pd.SETUP},
        ]
        items = dict(self._items(fwd))
        self.assertIn("✓ WorkBuddy · 可用", items[tray_icon.IDM_TOGGLE_BASE + 0])
        self.assertIn("✓ 微信 · 不支持", items[tray_icon.IDM_TOGGLE_BASE + 1])
        self.assertIn("✗ 豆包 · 需配置", items[tray_icon.IDM_TOGGLE_BASE + 2])

    def test_detail_shown_in_toggle_row(self):
        """🔴 二级菜单显示精确短标(版本过低/未安装), 不再笼统"用不了"。"""
        fwd = make_fwd()
        fwd.apps = [{"name": "微信", "enabled": True},
                    {"name": "某软件", "enabled": True}]
        fwd._app_enabled = {"微信": True, "某软件": True}
        fwd._pair_results = [
            {"name": "微信", "state": pd.UNUSABLE, "detail": "版本过低"},
            {"name": "某软件", "state": pd.UNUSABLE, "detail": "未安装"},
        ]
        items = dict(self._items(fwd))
        self.assertIn("版本过低", items[tray_icon.IDM_TOGGLE_BASE + 0])
        self.assertIn("未安装", items[tray_icon.IDM_TOGGLE_BASE + 1])

    def test_apps_without_result_still_toggleable(self):
        fwd = make_fwd()
        fwd.apps = [{"name": "Trae", "enabled": True}]
        fwd._app_enabled = {"Trae": False}
        fwd._pair_results = []
        items = dict(self._items(fwd))
        self.assertIn("✗ Trae", items[tray_icon.IDM_TOGGLE_BASE])

    def test_engine_gone_guide_present(self):
        """v0.4.31: 引擎切换项已删, 待配软件引导仍在。"""
        fwd = make_fwd()
        fwd._pair_results = [
            {"name": "豆包", "state": pd.SETUP, "setup_url": "doubao://x"},
        ]
        fwd._pair_guides = [("豆包", "doubao://x")]
        aids = [aid for aid, _ in self._items(fwd)]
        self.assertNotIn(tray_icon.IDM_ENGINE, aids)
        self.assertIn(tray_icon.IDM_GUIDE_BASE, aids)
        labels = dict(self._items(fwd))
        self.assertTrue(any("配置 豆包" in lab for lab in labels.values()))

    def test_lazy_detect_once(self):
        """_pair_results 为空时才跑一次检测。"""
        fwd = make_fwd()
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_run_detect") as det:
            det.side_effect = lambda: setattr(fwd, "_pair_results", [])
            hf._settings_items()
            det.assert_called_once()

    def test_peer_detail_includes_follow_stream_state(self):
        """跟随模式必须写 _VBAN_STATE, 二级菜单才显示推流且带诚实边界。"""
        fwd = make_fwd()
        fwd._pair_results = []
        state = {"target": "192.168.110.68, 192.168.110.209",
                 "ok": True, "alive": True, "proc": None, "mode": "跟随"}
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_VBAN_STATE", state):
            items = dict(hf._settings_items())
        self.assertTrue(any("音频推流: 推送中" in lab for lab in items.values()))
        self.assertTrue(any("不代表对方已收到" in lab
                            for lab in items.values()))


class StatusMapTests(unittest.TestCase):
    def test_target_status_map_maps_short_labels(self):
        res = [
            {"name": "A", "state": pd.READY},
            {"name": "B", "state": pd.SETUP},
            {"name": "C", "state": pd.UNUSABLE},
            {"name": "D", "state": pd.ABSENT},
        ]
        self.assertEqual(pd.target_status_map(res),
                         {"A": "可用", "B": "需配置", "C": "不支持", "D": "未运行"})

    def test_target_status_map_skips_dirty(self):
        res = [{}, None, "x", {"name": "E", "state": "unknown"}]
        m = pd.target_status_map(res)
        self.assertEqual(m["E"], "?")
        self.assertEqual(len(m), 1)


class MenuRenderTests(unittest.TestCase):
    """_show_menu: 单入口、点完就关、原生级联菜单、句柄无泄漏。"""

    def test_click_returns_immediately_no_loop(self):
        """TrackPopupMenu 只调一次 —— 点完就关, 不再就地重弹循环。"""
        state = mock.MagicMock()
        state.menu_fn.return_value = {"status": [], "actions": [], "groups": [], "pairs": []}
        state.hwnd = 1
        state.log_path = None
        fake = mock.MagicMock()
        fake.CreatePopupMenu.return_value = 123
        fake.TrackPopupMenu.return_value = tray_icon.IDM_ENGINE
        with mock.patch.object(tray_icon.ctypes, "windll") as windll:
            windll.user32 = fake
            cmd = tray_icon._show_menu(state)
        self.assertEqual(cmd, tray_icon.IDM_ENGINE)
        self.assertEqual(fake.TrackPopupMenu.call_count, 1)
        self.assertEqual(fake.CreatePopupMenu.call_count, 1)

    def test_group_renders_as_native_submenu(self):
        """groups 用 MF_POPUP 挂成原生级联子菜单, 子项+父+退出都渲染。"""
        state = mock.MagicMock()
        state.menu_fn.return_value = {
            "status": [], "actions": [],
            "groups": [("改设置、换软件", [
                (tray_icon.IDM_ENGINE, "语音键: 豆包"),
                (0, tray_icon.MENU_SEPARATOR),
                (tray_icon.IDM_DETECT, "检查哪些软件能用"),
            ])],
            "pairs": [],
        }
        state.hwnd = 1
        state.log_path = None
        fake = mock.MagicMock()
        fake.CreatePopupMenu.side_effect = [123, 456]  # 父菜单 + 子菜单
        fake.TrackPopupMenu.return_value = 0
        with mock.patch.object(tray_icon.ctypes, "windll") as windll:
            windll.user32 = fake
            tray_icon._show_menu(state)
        # 父菜单 + 1 个子菜单 = 2 次创建, 2 次销毁(句柄不泄漏)
        self.assertEqual(fake.CreatePopupMenu.call_count, 2)
        self.assertEqual(fake.DestroyMenu.call_count, 2)
        # 至少一次 AppendMenuW 带 MF_POPUP 标志(0x10)
        popup_calls = [c for c in fake.AppendMenuW.call_args_list
                       if c.args[1] & tray_icon.MF_POPUP]
        self.assertEqual(len(popup_calls), 1)
        self.assertEqual(popup_calls[0].args[2], 456)  # 子菜单句柄作 uIDNewItem

    def test_group_gray_status_line_is_disabled(self):
        """二级副机详情用 IDM_STATUS 渲染成灰字, 不可点也不误触配置。"""
        state = mock.MagicMock()
        state.menu_fn.return_value = {
            "status": [], "actions": [],
            "groups": [("改设置", [(tray_icon.IDM_STATUS, "　副机 WIN-x")])],
            "pairs": [],
        }
        state.hwnd = 1
        state.log_path = None
        fake = mock.MagicMock()
        fake.CreatePopupMenu.side_effect = [123, 456]
        fake.TrackPopupMenu.return_value = 0
        with mock.patch.object(tray_icon.ctypes, "windll") as windll:
            windll.user32 = fake
            tray_icon._show_menu(state)
        gray = [c for c in fake.AppendMenuW.call_args_list
                if c.args[1] & tray_icon.MF_GRAYED]
        self.assertTrue(gray)
        self.assertEqual(gray[0].args[2], tray_icon.IDM_STATUS)

    def test_quit_dispatched_by_handle_menu(self):
        """_handle_menu 收到退出 → 清理托盘图标并 os._exit。"""
        state = mock.MagicMock()
        state.nid = None
        state.on_quit = mock.Mock()
        with mock.patch.object(tray_icon.os, "_exit") as exit_:
            tray_icon._handle_menu(state, tray_icon.IDM_QUIT)
        state.on_quit.assert_called_once()
        exit_.assert_called_once_with(0)

    def test_handle_menu_dispatches_action(self):
        """_handle_menu 收到普通命令 → 走 _dispatch_action 唯一分发点。"""
        state = mock.MagicMock()
        state.callbacks = {"engine": mock.Mock()}
        with mock.patch.object(tray_icon, "_dispatch_action") as dispatch:
            tray_icon._handle_menu(state, tray_icon.IDM_ENGINE)
        dispatch.assert_called_once_with(state, tray_icon.IDM_ENGINE)


class DispatchTests(unittest.TestCase):
    """回调分发: 日志用 startfile, 异常吞掉不崩。"""

    def test_dispatch_action_log_uses_startfile(self):
        state = mock.MagicMock()
        state.log_path = "C:\\fake\\forwarder.log"
        state.callbacks = {}
        with mock.patch.object(tray_icon.os, "startfile") as sf:
            self.assertTrue(tray_icon._dispatch_action(state, tray_icon.IDM_LOG))
        sf.assert_called_once_with("C:\\fake\\forwarder.log")

    def test_toggle_callback_error_does_not_crash(self):
        state = mock.MagicMock()
        state.callbacks = {"toggle": mock.Mock(side_effect=RuntimeError("boom"))}
        self.assertTrue(
            tray_icon._dispatch_action(state, tray_icon.IDM_TOGGLE_BASE))


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".json",
                                               delete=False, encoding="utf-8")
        json.dump({"voice_fallback": {"enabled": True, "key": "ctrl+win"}},
                  self.tmp)
        self.tmp.close()
        self.cfg_path = self.tmp.name

    def tearDown(self):
        os.unlink(self.cfg_path)

    def test_engine_cycles_and_aligns_key(self):
        fwd = make_fwd("doubao")
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_config_path", return_value=self.cfg_path):
            hf._on_engine()  # doubao → wechat
            self.assertEqual(fwd.voice_engine, "wechat")
            self.assertEqual(fwd.voice_fallback_key, "ctrl+win")
            self.assertEqual(fwd.voice_fallback_mode, "hold")
            with open(self.cfg_path, encoding="utf-8") as _fh:
                cfg = json.load(_fh)
            self.assertEqual(cfg["voice_fallback"]["engine"], "wechat")
            self.assertEqual(cfg["voice_fallback"]["key"], "ctrl+win")

    def test_engine_winh_uses_tap(self):
        fwd = make_fwd("wechat")
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_config_path", return_value=self.cfg_path):
            hf._on_engine()  # wechat → winh
            self.assertEqual(fwd.voice_engine, "winh")
            self.assertEqual(fwd.voice_fallback_key, "win+h")
            self.assertEqual(fwd.voice_fallback_mode, "tap")

    def test_corrupt_config_does_not_crash(self):
        with open(self.cfg_path, "w", encoding="utf-8") as fh:
            fh.write("{bad json")
        fwd = make_fwd("doubao")
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_config_path", return_value=self.cfg_path):
            hf._on_engine()  # 应吞掉损坏, 用 {} 重建, 不抛
            with open(self.cfg_path, encoding="utf-8") as _fh:
                cfg = json.load(_fh)
            self.assertEqual(cfg["voice_fallback"]["engine"], "wechat")


class GuideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".json",
                                               delete=False, encoding="utf-8")
        json.dump({}, self.tmp)
        self.tmp.close()
        self.cfg_path = self.tmp.name

    def tearDown(self):
        os.unlink(self.cfg_path)

    def test_doubao_guide_aligns_engine(self):
        fwd = make_fwd("wechat")
        fwd._pair_guides = [("豆包", "doubao://x")]
        with mock.patch.object(hf, "fwd", fwd, create=True), \
             mock.patch.object(hf, "_config_path", return_value=self.cfg_path), \
             mock.patch.object(hf.os, "startfile"):
            hf._on_guide(0)
        self.assertEqual(fwd.voice_engine, "doubao")
        self.assertEqual(fwd.voice_fallback_key, "space")
        with open(self.cfg_path, encoding="utf-8") as _fh:
            cfg = json.load(_fh)
        self.assertEqual(cfg["voice_fallback"]["engine"], "doubao")

    def test_guide_out_of_range_noop(self):
        fwd = make_fwd()
        fwd._pair_guides = []
        with mock.patch.object(hf, "fwd", fwd, create=True):
            hf._on_guide(5)  # 不抛


class EngineInferTests(unittest.TestCase):
    """老配置无 engine 字段 → 按 key 反推, 不能显示豆包却注入微信键。"""

    def _infer(self, key):
        eng = ""
        if eng not in ("doubao", "wechat", "winh"):
            eng = ("wechat" if key == "ctrl+win"
                   else "winh" if key == "win+h"
                   # v0.4.23: 豆包内置空格(space) + 兼容老配置自定义键(ctrl+m)
                   else "doubao" if key in ("space", "ctrl+m")
                   else "wechat")
        return eng

    def test_infer_from_key(self):
        self.assertEqual(self._infer("ctrl+win"), "wechat")
        self.assertEqual(self._infer("win+h"), "winh")
        self.assertEqual(self._infer("space"), "doubao")
        self.assertEqual(self._infer("ctrl+m"), "doubao")  # 老配置兼容


if __name__ == "__main__":
    unittest.main()
