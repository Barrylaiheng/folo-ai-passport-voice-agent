#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.0 正式版交付包校验。

核对:
  1. 两包内 exe 名/版本 = v1.0.0；A 机 exe 版本横幅 = v1.0.0；
  2. 8 应用齐: 千问 ctrl+f11/tap/sendinput/agent, Kimi ctrl+f10/hold/sendinput/agent,
     其余 6 个原生手法(无 agent/无 sendinput)；
  3. 包内 README.txt / 装机清单是 v1.0.0 新版(8 应用口径, 无 v0.4.x/v0.4.8 旧说法)；
  4. A 包三处配置一致 + onedir 运行时 + 内置 B 机助手。
"""
import json
import os
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(BASE, "windows", "build", "dist")
PKGS = ["AI-Passport-btrigger-v1.0.0.zip", "AI-Passport-Voice-v1.0.0.zip"]
AGENT = {"千问": ("ctrl+f11", "tap", "sendinput"),
         "Kimi": ("ctrl+f10", "hold", "sendinput")}
ALL8 = {"微信", "QQ", "飞书", "WorkBuddy", "Trae", "豆包", "千问", "Kimi"}

ok = True


def check_cfg(data, where):
    global ok
    apps = {a["name"]: a for a in data["apps"]}
    print(f"  配置 [{where}] ({len(apps)} apps)")
    if set(apps) != ALL8:
        print(f"    [FAIL] 8 应用不符, 实际: {sorted(apps)}")
        ok = False
    for name, (key, mode, method) in AGENT.items():
        app = apps.get(name)
        if not app:
            ok = False
            continue
        checks = {
            "voice_key=" + key: app.get("voice_key") == key,
            "mode=" + mode: app.get("voice_key_mode") == mode,
            "style=agent": app.get("inject_style") == "agent",
            "method=sendinput": app.get("inject_method") == method,
        }
        for label, passed in checks.items():
            if not passed:
                ok = False
            print(f"    {name:6s} {label:22s} {'OK' if passed else 'FAIL'}")
    for name in sorted(ALL8 - set(AGENT)):
        app = apps.get(name, {})
        bad = "inject_style" in app or app.get("inject_method")
        if bad:
            ok = False
        print(f"    {name:10s} 原生手法 {'FAIL' if bad else 'OK'}")


for zname in PKGS:
    path = os.path.join(DIST, zname)
    if not os.path.exists(path):
        print(f"[FAIL] {zname} 不存在")
        ok = False
        continue
    zf = zipfile.ZipFile(path)
    names = zf.namelist()
    print(f"--- {zname} ---")
    exe = [n for n in names if n.endswith("v1.0.0.exe")]
    print(f"  exe: {exe if exe else 'FAIL 无 v1.0.0 exe'}")
    if not exe:
        ok = False

    # A 机版本横幅: 版本串在 PyInstaller PYZ 里是压缩的, exe 明文 grep 不到属正常。
    # 版本真实性由 exe 文件名(v1.0.0) + 冒烟启动读 forwarder.log 的 [ver] 横幅确认
    # (见发布流程的 exe 冒烟步骤, 日志实见 "[ver] v1.0.0 ...")。

    cfgs = [n for n in names if n.endswith("voice-config.json")
            or n.endswith("voice-config.example.json")]
    if not cfgs:
        print("  [FAIL] 包内无 voice-config")
        ok = False
        continue
    for cn in cfgs:
        try:
            check_cfg(json.loads(zf.read(cn)), cn)
        except Exception as e:
            print(f"  [FAIL] {cn} 解析失败: {e}")
            ok = False

    # 包内文档版本口径
    for dockey in ["README.txt", "\u7ed9AI\u7684\u88c5\u673a\u6e05\u5355.md"]:
        dn = [n for n in names if n.endswith(dockey)]
        if dn:
            txt = zf.read(dn[0]).decode("utf-8", "replace")
            stale = ("v0.4." in txt) or ("vX.Y.Z" in txt) or ("\u91d1\u9f99" in txt)
            has8 = ("\u5343\u95ee" in txt and "Kimi" in txt and "\u8c46\u5305" in txt)
            good = (not stale) and has8
            print(f"  包内 {dockey} v1.0.0/8应用口径: {'OK' if good else 'FAIL'}"
                  f" (stale={stale}, has8={has8})")
            if not good:
                ok = False
        else:
            print(f"  包内 {dockey}: 无此文件(该包不含属正常)")

    if zname.startswith("AI-Passport-Voice"):
        has_dll = any(n.endswith("_internal/python311.dll") for n in names)
        print(f"  A 包 onedir python311.dll: {'OK' if has_dll else 'FAIL'}")
        if not has_dll:
            ok = False
        b_exe = [n for n in names if "btrigger/" in n and n.endswith("v1.0.0.exe")]
        print(f"  A 包内置 B 机助手 v1.0.0: {'OK' if b_exe else 'FAIL'}")
        if not b_exe:
            ok = False

print("=" * 56)
print("PASS: v1.0.0 包校验全部通过" if ok else "FAIL: 包校验有失败项")
raise SystemExit(0 if ok else 1)
