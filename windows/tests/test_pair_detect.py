"""pair_detect 状态机单测（不碰真机，全走依赖注入）。

🔴 v0.4.22 产品定义：判"能否配合 Voice 用"(静态兼容性), 不判"开没开"。
覆盖铁律：
- 装没装/版本都来自注册表卸载项(installed/installed_versions), 与进程无关
- 装了+版本够 → 可用；版本低于门槛 → 版本过低；没装 → 未安装
- 默认无语音键 → 需配置；读不到注册表 → 保守不假报未安装
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pair_detect as pd


def ctx_of(installed=None, installed_versions=None, cables=None, engine=""):
    """v0.4.22: installed=卸载项名字列表, installed_versions={名字:版本}。"""
    return {"installed": installed, "installed_versions": installed_versions or {},
            "cables": cables or [], "engine": engine,
            "running": {}, "versions": {}}  # 保留字段兼容旧引用, 判定不再用


def rule(name, **kw):
    base = {"name": name, "exe": name.lower(), "install_kw": name.lower()}
    base.update(kw)
    return base


class DetectOneTests(unittest.TestCase):
    def test_ready_when_installed_and_version_ok(self):
        """装了+版本够 → 可用（不依赖进程）。"""
        r = pd.detect_one(rule("微信", install_kw="微信", min_ver="4.1.8",
                               key="ctrl+win", mode="hold"),
                          ctx_of(installed=["微信"],
                                 installed_versions={"微信": "4.1.8"}))
        self.assertEqual(r["state"], pd.READY)
        self.assertEqual(r["key"], "ctrl+win")

    def test_unusable_when_version_too_low(self):
        """微信 3.9 < 4.1.8 → 版本过低（用户真机实测，本机就是 3.9）。"""
        r = pd.detect_one(rule("微信", install_kw="微信", min_ver="4.1.8"),
                          ctx_of(installed=["微信"],
                                 installed_versions={"微信": "3.9.12.51"}))
        self.assertEqual(r["state"], pd.UNUSABLE)
        # v0.4.23: 短标带目标版本, 用户一眼知道升到哪
        self.assertEqual(r["detail"], "版本过低·请升4.1.8+")
        self.assertIn("3.9.12", r["reason"])
        self.assertIn("4.1.8", r["reason"])

    def test_doubao_version_gate(self):
        """🔴 v0.4.23: 豆包改成版本门槛(内置空格语音), 2.40.0 是分界。"""
        r_ok = pd.detect_one(rule("豆包", install_kw="豆包", min_ver="2.40.0",
                                  key="space", mode="hold"),
                             ctx_of(installed=["豆包"],
                                    installed_versions={"豆包": "2.40.8"}))
        self.assertEqual(r_ok["state"], pd.READY)
        self.assertEqual(r_ok["key"], "space")
        self.assertEqual(r_ok["mode"], "hold")
        r_low = pd.detect_one(rule("豆包", install_kw="豆包", min_ver="2.40.0",
                                   key="space", mode="hold"),
                              ctx_of(installed=["豆包"],
                                     installed_versions={"豆包": "2.30.0"}))
        self.assertEqual(r_low["state"], pd.UNUSABLE)
        self.assertEqual(r_low["detail"], "版本过低·请升2.40.0+")

    def test_qq_version_gate_and_key(self):
        """🔴 v0.4.24: QQ 真机截图确认内置 Win+Alt 语音, 9.9.31 是门槛。"""
        qq = rule("QQ", install_kw="qq", install_ex=("浏览器", "游戏", "音乐", "拼音", "TIM"),
                  min_ver="9.9.31", key="win+alt", mode="hold")
        r_ok = pd.detect_one(qq, ctx_of(installed=["QQ"],
                                        installed_versions={"QQ": "9.9.38.55173"}))
        self.assertEqual(r_ok["state"], pd.READY)
        self.assertEqual(r_ok["key"], "win+alt")
        self.assertEqual(r_ok["mode"], "hold")
        r_low = pd.detect_one(qq, ctx_of(installed=["QQ"],
                                         installed_versions={"QQ": "9.9.20"}))
        self.assertEqual(r_low["state"], pd.UNUSABLE)
        self.assertEqual(r_low["detail"], "版本过低·请升9.9.31+")

    def test_qq_install_ex_excludes_qq_family(self):
        """🔴 QQ install_kw='qq' 会命中 QQ浏览器/QQ音乐等, 必须靠 install_ex 排除。"""
        qq = rule("QQ", install_kw="qq", install_ex=("浏览器", "游戏", "音乐", "拼音", "TIM"),
                  min_ver="9.9.31", key="win+alt", mode="hold")
        # 只装了 QQ浏览器 → 没装 QQ → 未安装
        r = pd.detect_one(qq, ctx_of(installed=["QQ浏览器"],
                                     installed_versions={"QQ浏览器": "11.0"}))
        self.assertEqual(r["state"], pd.UNUSABLE)
        self.assertIn("未安装", r.get("detail", ""))

    def test_ready_when_version_unreadable(self):
        """🔴 v0.4.22: 读不到版本 → 不猜版本过低, 标可用(静态装了就可用)。"""
        r = pd.detect_one(rule("微信", install_kw="微信", min_ver="4.1.8"),
                          ctx_of(installed=["微信"], installed_versions={}))
        self.assertEqual(r["state"], pd.READY)
        self.assertIn("读不到", r["reason"])

    def test_setup_when_need_setup(self):
        """need_setup 通用机制仍在(供未来默认无键软件用); 豆包 v0.4.23 起已不走这条。"""
        r = pd.detect_one(rule("某待测软件", install_kw="某待测软件", need_setup=True,
                               setup_url="app://x", cable=True),
                          ctx_of(installed=["某待测软件"]))
        self.assertEqual(r["state"], pd.SETUP)
        self.assertEqual(r["setup_url"], "app://x")
        self.assertTrue(r["cable"])

    def test_unusable_when_no_voice_key(self):
        """无语音键软件 + 已安装 → 无语音键（不是未安装）。中立假名。"""
        r = pd.detect_one(rule("某无语音软件", install_kw="novoiceapp", no_voice=True),
                          ctx_of(installed=["novoiceapp"]))
        self.assertEqual(r["state"], pd.UNUSABLE)
        self.assertEqual(r["detail"], "无语音键")

    def test_no_voice_not_installed_says_uninstalled(self):
        """🔴 注册表没记录 → 未安装（已装 vs 没装要区分）。"""
        r = pd.detect_one(rule("某无语音软件", install_kw="novoiceapp", no_voice=True),
                          ctx_of(installed=["workbuddy"]))
        self.assertEqual(r["state"], pd.UNUSABLE)
        self.assertEqual(r["detail"], "未安装")

    def test_no_voice_install_probe_none_is_conservative(self):
        """🔴 探针没读到(installed=None) → 保守判无语音键, 不假报未安装。"""
        r = pd.detect_one(rule("某无语音软件", install_kw="novoiceapp", no_voice=True), ctx_of())
        self.assertEqual(r["state"], pd.UNUSABLE)
        self.assertEqual(r["detail"], "无语音键")
        self.assertNotIn("未安装", r["detail"])

    def test_unusable_even_if_absent_for_no_voice(self):
        r = pd.detect_one(rule("某无语音软件", install_kw="novoiceapp", no_voice=True), ctx_of())
        self.assertEqual(r["state"], pd.UNUSABLE)

    def test_not_installed_says_uninstalled(self):
        """🔴 v0.4.22: 卸载项没命中 → 未安装（静态结论, 不再是"未运行"）。"""
        r = pd.detect_one(rule("WorkBuddy", install_kw="workbuddy", key="ctrl+d"),
                          ctx_of(installed=["微信", "钉钉"]))
        self.assertEqual(r["state"], pd.UNUSABLE)
        self.assertEqual(r["detail"], "未安装")
        self.assertNotIn("未运行", r["reason"])

    def test_probe_none_is_conservative(self):
        """🔴 读不到注册表 → 保守标需配置, 不假报未安装/可用。"""
        r = pd.detect_one(rule("WorkBuddy", install_kw="workbuddy", key="ctrl+d"),
                          ctx_of(installed=None))
        self.assertEqual(r["state"], pd.SETUP)
        self.assertNotIn("未安装", r["reason"])

    def test_target_status_map_prefers_detail(self):
        """🔴 精确短标优先于 STATE 标签。"""
        res = [{"name": "微信", "state": pd.UNUSABLE, "detail": "版本过低·请升4.1.8+"},
               {"name": "某软件", "state": pd.UNUSABLE, "detail": "未安装"},
               {"name": "豆包", "state": pd.SETUP},
               {"name": "Y", "state": pd.READY}]  # 无 detail → 回退
        m = pd.target_status_map(res)
        self.assertEqual(m["微信"], "版本过低·请升4.1.8+")
        self.assertEqual(m["某软件"], "未安装")
        self.assertEqual(m["豆包"], "需配置")
        self.assertEqual(m["Y"], "可用")

    def test_ready_without_version_rule(self):
        """WorkBuddy/Trae 无版本门槛 → 装了即可用。"""
        r = pd.detect_one(rule("WorkBuddy", install_kw="workbuddy", key="ctrl+d"),
                          ctx_of(installed=["workbuddy 5.12.3"]))
        self.assertEqual(r["state"], pd.READY)

    def test_install_kw_matches_chinese_and_version_suffix(self):
        """🔴 真机卸载项: 中文软件用中文名, WorkBuddy 带版本后缀, 全靠 install_kw 子串。"""
        self.assertEqual(pd._installed_match(
            rule("Kimi", install_kw="kimi"), ["kimi"]), "kimi")
        self.assertEqual(pd._installed_match(
            rule("WorkBuddy", install_kw="workbuddy"), ["workbuddy 5.12.3"]),
            "workbuddy 5.12.3")
        self.assertEqual(pd._installed_match(
            rule("钉钉", install_kw="钉钉"), ["钉钉"]), "钉钉")

    def test_wechat_excludes_qiwei_and_devtools(self):
        """🔴 微信 kw='微信' 会子串命中'企业微信/微信开发者工具', 必须用 install_ex 排除。"""
        installed = ["微信", "企业微信", "微信开发者工具 2.01.2510290"]
        r = rule("微信", install_kw="微信", install_ex=("企业微信", "开发者工具"))
        self.assertEqual(pd._installed_match(r, installed), "微信")

    def test_ready_ignores_process_state(self):
        """🔴 v0.4.22 核心: 装了就可用, 与进程开没开完全无关(测试 ctx 里 running 为空)。"""
        r = pd.detect_one(rule("Trae", install_kw="trae", key="alt+v"),
                          ctx_of(installed=["trae cn (user)", "workbuddy"]))
        self.assertEqual(r["state"], pd.READY)
        self.assertEqual(r["detail"], "")


class DetectAllTests(unittest.TestCase):
    def test_order_and_count(self):
        results = pd.detect_all(ctx_of())
        self.assertEqual(len(results), len(pd.RULES))
        self.assertEqual([r["name"] for r in results],
                         [r["name"] for r in pd.RULES])

    def test_custom_rules(self):
        results = pd.detect_all(ctx_of(), rules=[rule("X", exe="x")])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "X")


class KeyConflictTests(unittest.TestCase):
    """v0.4.26 静态撞键预警: 只标启用且可用里共用同一键的软件, 不碰系统。"""

    def _res(self, name, state=None, key="right-alt"):
        return {"name": name, "state": state or pd.READY}

    def _rules(self):
        # 4 个 right-alt(钉/飞/千/Kimi) + 1 个 space(豆包) + 1 个 ctrl+win(微信)
        return [
            {"name": "钉钉", "key": "right-alt"},
            {"name": "飞书", "key": "right-alt"},
            {"name": "千问", "key": "right-alt"},
            {"name": "Kimi", "key": "right-alt"},
            {"name": "豆包", "key": "space"},
            {"name": "微信", "key": "ctrl+win"},
        ]

    def test_same_key_grouped_only(self):
        results = [self._res(n) for n in ("钉钉", "飞书", "千问", "Kimi", "豆包")]
        out = pd.key_conflicts(results, rules=self._rules())
        self.assertEqual(set(out["marks"]), {"钉钉", "飞书", "千问", "Kimi"})
        self.assertTrue(all(v == "右Alt" for v in out["marks"].values()))
        self.assertNotIn("豆包", out["marks"])
        self.assertEqual(len(out["groups"]), 1)
        self.assertEqual(out["groups"][0]["key"], "right-alt")
        self.assertIn("撞键:", out["groups"][0]["note_lines"][0])

    def test_single_use_no_conflict(self):
        """只有一个 right-alt 软件启用 → 无撞键, 不标。"""
        results = [self._res("钉钉"), self._res("豆包")]
        out = pd.key_conflicts(results, rules=self._rules())
        self.assertEqual(out, {"marks": {}, "groups": [], "advice": []})

    def test_qianwen_moved_off_right_alt(self):
        """v0.4.32: 千问 RULES 键改 ctrl+f11(真机只收组合键, F9 单键设不了), 不与飞书撞右Alt。"""
        qw = [r for r in pd.RULES if r["name"] == "千问"]
        self.assertEqual(len(qw), 1)
        self.assertEqual(qw[0]["key"], "ctrl+f11")
        self.assertIn("ctrl+f11", pd.KEY_LABEL)
        self.assertEqual(pd.KEY_LABEL["ctrl+f11"], "Ctrl+F11")
        results = [self._res(n) for n in ("飞书", "千问")]
        out = pd.key_conflicts(results, rules=pd.RULES)
        self.assertEqual(out["marks"], {})  # 一个 right-alt + 一个 ctrl+f11 → 不撞

    def test_dingtalk_removed_from_roster(self):
        """🔴 v0.4.36: 钉钉整条移除名单(真机过滤合成键, 用户拍板不要了)。
        RULES/APP_CATEGORY/KEY_LABEL 三处都不得再有钉钉, 防止 manual 死代码复活。"""
        self.assertNotIn("钉钉", [r["name"] for r in pd.RULES])
        self.assertNotIn("钉钉", pd.APP_CATEGORY)
        self.assertNotIn("ctrl+f9", pd.KEY_LABEL)
        self.assertNotIn("shift+win", pd.KEY_LABEL)
        self.assertFalse(hasattr(pd, "is_manual"))  # manual 机制已删

    def test_v0428_all_keys_distinct_no_conflict(self):
        """v0.4.36: 飞/千/Kimi 出厂错开三键, 用真 RULES 不再有任何撞键。"""
        results = [self._res(n) for n in ("飞书", "千问", "Kimi")]
        out = pd.key_conflicts(results, rules=pd.RULES)
        self.assertEqual(out["marks"], {})
        self.assertEqual(out["groups"], [])
        keys = {r["name"]: r["key"] for r in pd.RULES if r["name"] in
                ("飞书", "千问", "Kimi")}
        self.assertEqual(keys, {"飞书": "right-alt",
                                "千问": "ctrl+f11", "Kimi": "ctrl+f10"})
        self.assertEqual(len(set(keys.values())), 3)  # 三键互不相同

    def test_no_key_user_action_field(self):
        """v0.4.28: key_user_action 旧字段已移除(引导走 setup_path/key_setup_hints)。"""
        for r in pd.RULES:
            self.assertNotIn("key_user_action", r, r.get("name"))

    def test_not_ready_excluded(self):
        """版本过低/未安装/不支持的软件不参与 —— 免造假预警。"""
        results = [
            self._res("钉钉", pd.READY),
            self._res("飞书", pd.UNUSABLE),  # 版本过低等, 用不了键
            self._res("千问", pd.READY),
        ]
        out = pd.key_conflicts(results, rules=self._rules())
        self.assertNotIn("飞书", out["marks"])
        self.assertEqual(set(out["marks"]), {"钉钉", "千问"})

    def test_disabled_app_leaves_conflict(self):
        """取消勾选某软件 → 它退出撞键集, 角标当场消失。"""
        results = [self._res(n) for n in ("钉钉", "飞书", "千问")]
        enabled = {"钉钉": True, "飞书": False, "千问": True}
        out = pd.key_conflicts(results, enabled=enabled, rules=self._rules())
        self.assertNotIn("飞书", out["marks"])
        self.assertEqual(set(out["marks"]), {"钉钉", "千问"})

    def test_human_label_not_raw_key(self):
        """角标用右Alt/空格等人话, 不露 right-alt 这种内部 key。"""
        results = [self._res("钉钉"), self._res("飞书")]
        out = pd.key_conflicts(results, rules=self._rules())
        line = " ".join(out["groups"][0]["note_lines"])
        self.assertIn("右Alt", line)
        self.assertNotIn("right-alt", line)


class KeySetupHintTests(unittest.TestCase):
    """v0.4.28 改键引导: 行尾"建议设成 X（路径）", 常态显示、不依赖撞键。"""

    def _res(self, name, state=None):
        return {"name": name, "state": state or pd.READY}

    def test_hints_for_apps_with_setup_path(self):
        results = [self._res(n) for n in ("飞书", "千问", "Kimi", "豆包")]
        hints = pd.key_setup_hints(results)
        self.assertEqual(hints["千问"], "建议设成 Ctrl+F11")
        self.assertEqual(hints["Kimi"], "建议设成 Ctrl+F10")
        # 飞书=默认键不用改; 豆包无 setup_path → 都不提示
        self.assertNotIn("飞书", hints)
        self.assertNotIn("豆包", hints)

    def test_no_setup_path_in_hint_text(self):
        """v0.4.30: 路径文案不上屏(正常人知道去软件设置), 只有'建议设成 X'。"""
        hints = pd.key_setup_hints([self._res(n) for n in ("千问", "Kimi")])
        for text in hints.values():
            self.assertNotIn("设置", text)
            self.assertNotIn("→", text)
            self.assertNotIn("（", text)

    def test_hint_not_raw_key(self):
        """引导用人话 Ctrl+F10/Ctrl+F11, 不露内部 key。"""
        hints = pd.key_setup_hints([self._res("千问"), self._res("Kimi")])
        self.assertNotIn("ctrl+f11", hints["千问"])
        self.assertNotIn("ctrl+f10", hints["Kimi"])

    def test_hint_only_for_ready_and_enabled(self):
        """版本过低/未勾选不提示 —— 免骚扰, 也避免对用不了的软件假引导。"""
        results = [
            {"name": "千问", "state": pd.READY},
            {"name": "某版本过低软件", "state": pd.UNUSABLE},
            {"name": "Kimi", "state": pd.READY},
        ]
        hints = pd.key_setup_hints(results, enabled={
            "千问": True, "某版本过低软件": True, "Kimi": False})
        self.assertIn("千问", hints)
        self.assertNotIn("某版本过低软件", hints)  # 版本过低
        self.assertNotIn("Kimi", hints)  # 未勾选


class LegacyConflictMarkTests(unittest.TestCase):
    """v0.4.29: 出厂默认撞键角标(基于 legacy_key), 与钦定键错开无关。"""

    def _res(self, name, state=None):
        return {"name": name, "state": state or pd.READY}

    def test_three_legacy_right_alt_all_marked(self):
        """v0.4.36: 飞/千/Kimi 出厂默认右Alt → 标 ⚠右Alt撞键(钉钉已移出名单)。"""
        results = [self._res(n) for n in ("飞书", "千问", "Kimi")]
        marks = pd.legacy_conflict_marks(results)
        self.assertEqual(set(marks), {"飞书", "千问", "Kimi"})
        self.assertTrue(all(v == "右Alt" for v in marks.values()))
        self.assertNotIn("right-alt", str(marks))

    def test_other_apps_not_marked(self):
        """微信/QQ/豆包/WorkBuddy/Trae 无 legacy_key → 不标。"""
        results = [self._res(n) for n in ("微信", "QQ", "豆包", "WorkBuddy", "Trae")]
        self.assertEqual(pd.legacy_conflict_marks(results), {})

    def test_disabled_app_leaves_group(self):
        """取消勾选一个 → 它退出撞键集, 角标当场消失; 剩 ≥2 仍标。"""
        results = [self._res(n) for n in ("飞书", "千问", "Kimi")]
        marks = pd.legacy_conflict_marks(results, enabled={"Kimi": False})
        self.assertNotIn("Kimi", marks)
        self.assertEqual(set(marks), {"飞书", "千问"})

    def test_single_left_no_mark(self):
        """只剩一个默认右Alt软件 → 不构成撞键, 不标。"""
        results = [self._res("飞书")]
        self.assertEqual(pd.legacy_conflict_marks(results), {})

    def test_not_ready_excluded(self):
        """版本过低/未安装的不标 —— 免对用不了的软件假预警。"""
        results = [self._res("千问", pd.READY), self._res("飞书", pd.UNUSABLE)]
        self.assertEqual(pd.legacy_conflict_marks(results), {})


class EngineTests(unittest.TestCase):
    def test_engines_have_key_mode_hint(self):
        for name, e in pd.ENGINES.items():
            self.assertIn("key", e, name)
            self.assertIn("mode", e, name)
            self.assertIn("hint", e, name)
            self.assertIn(e["mode"], ("hold", "tap"), name)

    def test_doubao_engine_uses_space_not_ctrl_win(self):
        """v0.4.23: 豆包最新版内置空格语音(space/hold)，不再是自定义 Ctrl+M。"""
        self.assertEqual(pd.ENGINES["doubao"]["key"], "space")
        self.assertEqual(pd.ENGINES["doubao"]["mode"], "hold")
        self.assertEqual(pd.ENGINES["wechat"]["key"], "ctrl+win")
        self.assertEqual(pd.ENGINES["winh"]["key"], "win+h")


class FormatTests(unittest.TestCase):
    def test_ready_no_hint_setup_has_hint(self):
        results = [
            {"name": "WorkBuddy", "state": pd.READY, "reason": "已安装", "hint": "悬停核对"},
            {"name": "某待测软件", "state": pd.SETUP, "reason": "默认无键",
             "hint": "设快捷键 + 选 CABLE"},
        ]
        lines = pd.format_tray_lines(results)
        self.assertFalse(any("悬停核对" in l for l in lines), "可用不该附引导")
        self.assertTrue(any("设快捷键" in l for l in lines), "需配置必须附引导")
        self.assertTrue(any("私有配置" in l for l in lines), "必须声明读不到的边界")

    def test_disclaimer_present(self):
        lines = pd.format_tray_lines([])
        self.assertTrue(any("快捷键/麦克风" in l for l in lines))


class VoiceConfigSyncTests(unittest.TestCase):
    """🔴 键位四处同源门禁：RULES.key/mode 必须与两份 voice-config 的
    voice_key/voice_key_mode 一致。防止改键只改一处导致假承诺(用户照着设、
    我们仍发旧键)。v0.4.36 钉钉移除后, 这里锁所有在用专属键应用。"""

    def _cfg(self, fname):
        import json
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), fname)
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_all_dedicated_keys_synced_in_both_configs(self):
        """有 key+setup_path 的专属键应用, RULES 与两份配置必须同源。"""
        dedicated = [r for r in pd.RULES if r.get("key") and not r.get("use_fallback")
                     and r.get("name") in ("飞书", "千问", "Kimi")]
        self.assertTrue(dedicated)
        for fname in ("voice-config.json", "voice-config.example.json"):
            cfg = self._cfg(fname)
            for rule in dedicated:
                app = next((a for a in cfg.get("apps", [])
                            if a.get("name") == rule["name"]), None)
                self.assertIsNotNone(app, f"{fname} 缺 {rule['name']} 配置")
                self.assertEqual(app.get("voice_key"), rule["key"], fname)

    def test_dingtalk_absent_from_both_configs(self):
        """🔴 v0.4.36: 钉钉必须从两份配置彻底移除, 防止注入端 revive 死应用。"""
        for fname in ("voice-config.json", "voice-config.example.json"):
            cfg = self._cfg(fname)
            self.assertNotIn("钉钉", [a.get("name") for a in cfg.get("apps", [])], fname)


if __name__ == "__main__":
    unittest.main()
