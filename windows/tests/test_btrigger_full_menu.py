# -*- coding: utf-8 -*-
"""B 机托盘完整菜单测试(v0.1.0 1:1 复刻 A 机前端)。

A 机菜单结构 = 首屏状态行 + "改设置、换软件 ▸" 级联 + 打开日志。
B 机照搬这套形态, 但只放真实数据源: 软件勾选/检测/撞键建议/配置引导。
不搬主机专属的设备连没连/音频推流/副机树(显示即假状态)。
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import btrigger_daemon as bd  # noqa: E402
from tray_icon import (IDM_CFG, IDM_DETECT, IDM_GUIDE_BASE, IDM_SCAN,  # noqa: E402
                       IDM_STATUS, IDM_TOGGLE_BASE, MENU_SEPARATOR)

_WINDOWS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EXAMPLE_CFG = os.path.join(_WINDOWS, "voice-config.example.json")


def _sample_ctx():
    with open(_EXAMPLE_CFG, encoding="utf-8") as f:
        apps = (json.load(f) or {}).get("apps") or []
    return {"results": None, "guides": [], "apps": apps,
            "cfg_path": _EXAMPLE_CFG}


STATE = {"target": "微信", "target_at": 0.0,
         "peer_ip": "", "peer_at": 0.0, "ident": "B777"}


class TestFullMenuShape(unittest.TestCase):
    def test_menu_has_settings_group(self):
        m = bd.btray_menu(STATE, _sample_ctx())
        self.assertEqual(len(m["groups"]), 1)
        self.assertEqual(m["groups"][0][0], "改设置、换软件")
        self.assertEqual(m["actions"], [])
        self.assertEqual(m["pairs"], [])

    def test_status_is_headline(self):
        m = bd.btray_menu(STATE, _sample_ctx())
        self.assertTrue(m["status"][0].startswith("话打到 → 微信"))
        self.assertTrue(any("分机" in x for x in m["status"]))

    def test_settings_items_have_real_actions(self):
        items = bd.btray_settings_items(_sample_ctx())
        labels = [lab for _aid, lab in items]
        aids = [aid for aid, _lab in items]
        self.assertIn("检查哪些软件能用", labels)
        self.assertIn("打开配置文件…", labels)
        self.assertIn(IDM_DETECT, aids)
        self.assertIn(IDM_CFG, aids)
        self.assertIn(IDM_SCAN, aids)

    def test_apps_grouped_by_category(self):
        items = bd.btray_settings_items(_sample_ctx())
        heads = [lab for aid, lab in items
                 if aid == IDM_STATUS and lab.startswith("──")]
        self.assertTrue(heads, "应有分组标题")
        self.assertTrue(any("通信" in h for h in heads))
        self.assertTrue(any("AI" in h for h in heads))

    def test_toggle_ids_match_app_index(self):
        """toggle id 用 apps 原始索引, 分组不改变 id(A 机同款防错位)。"""
        ctx = _sample_ctx()
        items = bd.btray_settings_items(ctx)
        toggles = [aid - IDM_TOGGLE_BASE for aid, _lab in items
                   if aid >= IDM_TOGGLE_BASE]
        self.assertEqual(sorted(toggles), list(range(len(ctx["apps"]))))

    def test_conflict_mark_and_hint_inline(self):
        """可用软件行尾带 ⚠撞键 和 →建议(与 A 机同款)。"""
        items = bd.btray_settings_items(_sample_ctx())
        labels = " ".join(lab for _aid, lab in items)
        self.assertIn("撞键", labels)
        self.assertIn("建议设成", labels)

    def test_no_fake_host_only_status(self):
        """不搬 A 机的设备连没连/音频推流: B 机状态行不含这些假状态。"""
        lines = bd.btray_headline(STATE, _sample_ctx())
        self.assertFalse(any("声音通道" in x or "AI Passport 已连上" in x
                             for x in lines))
        self.assertFalse(any("音频推流" in x for x in lines))

    def test_empty_ctx_no_crash(self):
        """ctx 缺字段也不崩(托盘线程里异常会被吞, 必须自己兜住)。"""
        m = bd.btray_menu(STATE, {})
        self.assertIn("status", m)
        self.assertIn("groups", m)


class TestDetectAndHeadline(unittest.TestCase):
    def test_headline_hints_pending_apps(self):
        """检测到待配置软件时, 状态行末尾加一行提示(真数据)。"""
        results = [{"name": "豆包", "state": "setup"}]
        ctx = {"results": results, "apps": [], "guides": []}
        lines = bd.btray_headline(STATE, ctx)
        self.assertTrue(any("待配置" in x for x in lines))

    def test_headline_no_hint_when_all_ready(self):
        results = [{"name": "微信", "state": "ready"}]
        ctx = {"results": results, "apps": [], "guides": []}
        lines = bd.btray_headline(STATE, ctx)
        self.assertFalse(any("待配置" in x for x in lines))

    def test_guides_only_with_url(self):
        ctx = _sample_ctx()
        ctx["results"] = [
            {"name": "豆包", "state": "setup", "setup_url": "https://x"},
            {"name": "无页面", "state": "setup", "setup_url": ""},
        ]
        ctx["guides"] = [("豆包", "https://x")]
        items = bd.btray_settings_items(ctx)
        from tray_icon import IDM_PAIR_BASE
        guides = [(aid, lab) for aid, lab in items
                  if IDM_GUIDE_BASE <= aid < IDM_PAIR_BASE]
        self.assertEqual(len(guides), 1)
        self.assertIn("豆包", guides[0][1])


class TestDisplayVsInjectSplit(unittest.TestCase):
    """🔴 回归 v0.4.10 bug: 托盘勾选栏曾错用注入子集, 微信/豆包(无 voice_key)消失。"""

    def test_fallback_apps_in_display_not_inject(self):
        """微信/豆包走兜底无 voice_key: 在展示全集, 不在注入子集。"""
        with open(_EXAMPLE_CFG, encoding="utf-8") as f:
            full = (json.load(f) or {}).get("apps") or []
        inject, display = bd.split_apps_for_display(full)
        self.assertEqual(len(display), 8)
        self.assertEqual(len(inject), 6)
        names_inject = {a.get("name") for a in inject}
        names_display = {a.get("name") for a in display}
        self.assertIn("微信", names_display)
        self.assertIn("豆包", names_display)
        self.assertNotIn("微信", names_inject)
        self.assertNotIn("豆包", names_inject)

    def test_menu_shows_all_eight_apps(self):
        """用展示全集渲染, 勾选栏必须 8 个软件全在(含微信/豆包)。"""
        with open(_EXAMPLE_CFG, encoding="utf-8") as f:
            full = (json.load(f) or {}).get("apps") or []
        _inject, display = bd.split_apps_for_display(full)
        ctx = {"results": None, "guides": [], "apps": display}
        m = bd.btray_menu(STATE, ctx)
        toggle_lines = [(aid, lab) for g, its in m["groups"] for aid, lab in its
                        if aid >= IDM_TOGGLE_BASE]
        self.assertEqual(len(toggle_lines), 8)
        shown = " ".join(lab for _, lab in toggle_lines)
        self.assertIn("微信", shown)
        self.assertIn("豆包", shown)

    def test_display_keeps_config_order_for_toggle_writeback(self):
        """展示表保序=配置原序, 保证 toggle idx 写回勾对软件。"""
        with open(_EXAMPLE_CFG, encoding="utf-8") as f:
            full = (json.load(f) or {}).get("apps") or []
        _inject, display = bd.split_apps_for_display(full)
        self.assertEqual([a.get("name") for a in display],
                         [a.get("name") for a in full])

    def test_display_shares_dict_refs_with_inject(self):
        """展示/注入两表共享同一 dict 引用: 勾选 enabled 写回后注入侧同步。"""
        full = [{"name": "微信", "title_contains": "微信"},
                {"name": "飞书", "title_contains": "飞书", "voice_key": "right-alt"}]
        inject, display = bd.split_apps_for_display(full)
        self.assertIs(inject[0], display[1])   # 同一个对象
        display[1]["enabled"] = False
        self.assertIs(inject[0].get("enabled"), False)


if __name__ == "__main__":
    unittest.main()
