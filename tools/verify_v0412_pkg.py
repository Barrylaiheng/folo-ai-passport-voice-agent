# -*- coding: utf-8 -*-
"""校验 v0.4.12 两包: exe 版本 + 配置 8 软件键位 + 崩过的 4 键在字段里。"""
import json
import sys
import zipfile
from pathlib import Path

d = Path(__file__).resolve().parent.parent / "windows" / "build" / "dist"
checks = [
    ("B 包", d / "AI-Passport-btrigger-v0.4.12.zip"),
    ("A 包", d / "AI-Passport-Voice-v0.4.12.zip"),
]
fail = []
for label, zpath in checks:
    if not zpath.exists():
        fail.append(f"{label} 不存在: {zpath}")
        continue
    zf = zipfile.ZipFile(zpath)
    names = zf.namelist()
    exes = [n for n in names if n.endswith(".exe")]
    print(f"--- {label} {zpath.name} ({zpath.stat().st_size // 1024 // 1024} MB) ---")
    print("  exe:", exes)
    if not any("v0.4.12" in n for n in exes):
        fail.append(f"{label} 无 v0.4.12 exe: {exes}")

    cfgs = [n for n in names if n.endswith("voice-config.json")]
    for cn in cfgs:
        data = json.loads(zf.read(cn))
        apps = {a["name"]: a for a in data["apps"]}
        print(f"  {cn}: {len(apps)} 个软件")
        # 8 软件键位齐全(崩过的 4 个重点)
        want = {
            "微信": ("fallback_key", "ctrl+win"),
            "QQ": ("voice_key", "win+alt"),
            "豆包": ("fallback_key", "space"),
            "飞书": ("voice_key", "right-alt"),
            "千问": ("voice_key", "ctrl+f11"),
            "Kimi": ("voice_key", "ctrl+f10"),
            "WorkBuddy": ("voice_key", "ctrl+d"),
            "Trae": ("voice_key", "alt+v"),
        }
        for name, (field, val) in want.items():
            got = apps.get(name, {}).get(field)
            ok = got == val
            print(f"    {'OK  ' if ok else 'FAIL'} {name}.{field}={got} (期望 {val})")
            if not ok:
                fail.append(f"{label}/{cn} {name}.{field}={got} != {val}")
        qq = apps.get("QQ", {})
        if qq.get("exe_aliases") != ["QQ.exe"]:
            fail.append(f"{label}/{cn} QQ.exe 别名缺失: {qq.get('exe_aliases')}")

print("\n=== 结论 ===")
if fail:
    print("FAIL")
    for x in fail:
        print("  - " + x)
    sys.exit(1)
print("PASS: 两包 exe 为 v0.4.12, 配置 8 软件键位齐全, QQ 别名在")
