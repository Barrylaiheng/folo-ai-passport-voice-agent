# -*- coding: utf-8 -*-
"""校验 v0.4.11 两个发布包内配置确实带本次修复字段。"""
import zipfile
import json
from pathlib import Path

d = Path(__file__).resolve().parent.parent / "windows" / "build" / "dist"
checks = [
    ("B 包", d / "AI-Passport-btrigger-v0.4.11.zip"),
    ("A 包", d / "AI-Passport-Voice-v0.4.11.zip"),
]
for label, zpath in checks:
    zf = zipfile.ZipFile(zpath)
    names = zf.namelist()
    exes = [n for n in names if n.endswith(".exe")]
    print(f"--- {label} {zpath.name} ---")
    print("  exe:", exes)
    cfgs = [n for n in names if n.endswith("voice-config.json")]
    for cn in cfgs:
        apps = {a["name"]: a for a in json.loads(zf.read(cn))["apps"]}
        wx = apps["微信"]
        qq = apps["QQ"]
        db = apps["豆包"]
        print(f"  {cn}")
        print("    微信:", {k: wx.get(k) for k in ("use_fallback", "fallback_key", "fallback_mode")})
        print("    QQ  :", {k: qq.get(k) for k in ("voice_key", "exe_aliases")})
        print("    豆包:", {k: db.get(k) for k in ("use_fallback", "fallback_key")})
        ok = (wx.get("fallback_key") == "ctrl+win" and
              qq.get("exe_aliases") == ["QQ.exe"] and
              db.get("fallback_key") == "space")
        print("    字段校验:", "PASS" if ok else "FAIL")
