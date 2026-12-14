#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.4.13 交付包校验: 千问/Kimi 带 inject_method=sendinput, 其余 6 个不带。"""
import json
import os
import zipfile

DIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "windows", "build", "dist")
PKGS = ["AI-Passport-btrigger-v0.4.13.zip", "AI-Passport-Voice-v0.4.13.zip"]
SENDINPUT = {"千问", "Kimi"}
ALL = {"微信", "QQ", "飞书", "WorkBuddy", "Trae", "豆包"} | SENDINPUT

ok = True
for zname in PKGS:
    path = os.path.join(DIST, zname)
    if not os.path.exists(path):
        print(f"[FAIL] {zname} 不存在")
        ok = False
        continue
    zf = zipfile.ZipFile(path)
    names = zf.namelist()
    exe = [n for n in names if n.endswith("v0.4.13.exe")]
    cfg = [n for n in names if n.endswith("voice-config.json")]
    print(f"--- {zname} ---")
    print(f"  exe(v0.4.13): {exe}")
    if not exe:
        print("  [FAIL] 包内无 v0.4.13 exe")
        ok = False
    if not cfg:
        print("  [FAIL] 包内无 voice-config.json")
        ok = False
        continue
    for cn in cfg:
        data = json.loads(zf.read(cn))
        apps = {a["name"]: a for a in data["apps"]}
        print(f"  配置: {cn}")
        for name in sorted(ALL):
            app = apps.get(name)
            if not app:
                print(f"    [FAIL] 缺 {name}")
                ok = False
                continue
            m = app.get("inject_method", "")
            expect = "sendinput" if name in SENDINPUT else ""
            flag = "OK" if m == expect else "FAIL"
            if flag == "FAIL":
                ok = False
            print(f"    {name:10s} inject_method={m!r:12s} expect={expect!r:12s} [{flag}]")

print("=" * 50)
print("PASS: v0.4.13 包校验全部通过" if ok else "FAIL: 包校验有失败项")
raise SystemExit(0 if ok else 1)
