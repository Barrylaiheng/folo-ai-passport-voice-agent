#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.4.15 交付包校验(事件簿 §38): Kimi 手势改回 hold, 千问 tap 冻结。

核对:
  1. 两包内 exe 名/版本 = v0.4.15;
  2. 千问: inject_style=agent, voice_key_mode=tap(冻结), inject_method=sendinput;
  3. Kimi: inject_style=agent, voice_key_mode=hold(§38 改回), inject_method=sendinput;
     键值 ctrl+f11 / ctrl+f10 不变;
  4. 其余 6 个: 无 inject_style, mode 未改, inject_method 未设(仍 keybd);
  5. A 包三处配置一致(顶层 + btrigger/ 两份 + _internal 里 example)。
"""
import json
import os
import zipfile

DIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "windows", "build", "dist")
PKGS = ["AI-Passport-btrigger-v0.4.15.zip", "AI-Passport-Voice-v0.4.15.zip"]
AGENT = {"千问": ("ctrl+f11", "tap", "sendinput"),
         "Kimi": ("ctrl+f10", "hold", "sendinput")}
OTHER = {"微信", "QQ", "飞书", "WorkBuddy", "Trae", "豆包"}

ok = True


def check_cfg(data, where):
    global ok
    apps = {a["name"]: a for a in data["apps"]}
    print(f"  配置 [{where}] ({len(apps)} apps)")
    for name, (key, mode, method) in AGENT.items():
        app = apps.get(name)
        if not app:
            print(f"    [FAIL] 缺 {name}")
            ok = False
            continue
        checks = {
            "voice_key": app.get("voice_key") == key,
            f"voice_key_mode={mode}": app.get("voice_key_mode") == mode,
            "inject_style=agent": app.get("inject_style") == "agent",
            "inject_method=sendinput": app.get("inject_method") == method,
        }
        for label, passed in checks.items():
            if not passed:
                ok = False
            print(f"    {name:6s} {label:26s} "
                  f"{'OK' if passed else 'FAIL'}")
    for name in sorted(OTHER):
        app = apps.get(name)
        if not app:
            print(f"    [FAIL] 缺 {name}")
            ok = False
            continue
        bad = ("inject_style" in app
               or app.get("inject_method"))
        if bad:
            ok = False
        print(f"    {name:10s} 原生手法(无 agent/无 sendinput) "
              f"{'FAIL' if bad else 'OK'}")


for zname in PKGS:
    path = os.path.join(DIST, zname)
    if not os.path.exists(path):
        print(f"[FAIL] {zname} 不存在")
        ok = False
        continue
    zf = zipfile.ZipFile(path)
    names = zf.namelist()
    print(f"--- {zname} ---")
    exe = [n for n in names if n.endswith("v0.4.15.exe")]
    if not exe:
        print("  [FAIL] 包内无 v0.4.15 exe")
        ok = False
    else:
        print(f"  exe: {exe}")
    cfgs = [n for n in names if n.endswith("voice-config.json")
            or n.endswith("voice-config.example.json")]
    if not cfgs:
        print("  [FAIL] 包内无 voice-config")
        ok = False
        continue
    for cn in cfgs:
        try:
            data = json.loads(zf.read(cn))
        except Exception as e:
            print(f"  [FAIL] {cn} JSON 解析失败: {e}")
            ok = False
            continue
        check_cfg(data, cn)
    # A 包必须带 onedir 运行时(散装 exe 缺 python311.dll 是历史坏包)。
    if zname.startswith("AI-Passport-Voice"):
        has_dll = any(n.endswith("_internal/python311.dll") for n in names)
        print(f"  A 包 onedir 运行时 python311.dll: {'OK' if has_dll else 'FAIL'}")
        if not has_dll:
            ok = False
        b_exe = [n for n in names if "btrigger/" in n and n.endswith("v0.4.15.exe")]
        print(f"  A 包内置 B 机助手 v0.4.15: {'OK' if b_exe else 'FAIL'}")
        if not b_exe:
            ok = False

print("=" * 56)
print("PASS: v0.4.15 包校验全部通过" if ok else "FAIL: 包校验有失败项")
raise SystemExit(0 if ok else 1)
