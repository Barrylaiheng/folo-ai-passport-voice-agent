# -*- coding: utf-8 -*-
"""校验 B 机键表: 真实配置 8 软件所有键名可解析 + 已真机验证键位未变。

事件簿 §25: space/right-alt/f11/f10 缺键 → ValueError → 崩溃。
本脚本是单变量修复后的即时验证, 门禁测试见 windows/tests/test_btrigger_keytable.py。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "windows"))

import btrigger_daemon as b  # noqa: E402

cfg_path = os.path.join(REPO, "windows", "voice-config.example.json")
with open(cfg_path, encoding="utf-8") as f:
    cfg = json.load(f)

print("=== 逐软件键名解析 ===")
fail = []
for app in cfg["apps"]:
    name = app.get("name")
    specs = []
    if app.get("voice_key"):
        specs.append(("voice_key", app["voice_key"]))
    if app.get("use_fallback"):
        specs.append(("fallback_key", app.get("fallback_key")
                      or cfg.get("voice_fallback", {}).get("key")))
    for field, spec in specs:
        try:
            keys = b.resolve_key_spec(spec)
            print(f"  OK  {name:<6} {field}={spec:<10} → "
                  + ", ".join(k[0] for k in keys))
        except Exception as e:
            fail.append(f"{name}.{field}={spec}: {e}")
            print(f"  FAIL {name:<6} {field}={spec}: {e}")

print("\n=== 已真机通过键位不变(事件簿 §25.2) ===")
pinned = {
    "ctrl": (0x11, 0x1D, False), "win": (0x5B, 0x5B, True),
    "alt": (0x12, 0x38, False), "d": (0x44, 0x20, False),
    "v": (0x56, 0x2F, False),
}
for name, want in pinned.items():
    got = b.VK_SCAN.get(name)
    ok = got == want
    print(f"  {'OK  ' if ok else 'FAIL'} {name}={got} (期望 {want})")
    if not ok:
        fail.append(f"pinned {name}: {got} != {want}")

print("\n=== 兜底函数不抛(未知键) ===")
try:
    r = b._resolve_keys_safe("no-such-key", "unit")
    ok = r is None
    print(f"  {'OK  ' if ok else 'FAIL'} _resolve_keys_safe(未知键) → {r}")
    if not ok:
        fail.append("未知键未返回 None")
except Exception as e:
    fail.append(f"未知键仍抛异常: {e}")
    print(f"  FAIL 未知键抛异常: {e}")

print("\n=== 结论 ===")
if fail:
    print("FAIL")
    for x in fail:
        print("  - " + x)
    sys.exit(1)
print("PASS: 8 软件键名全可解析, 已验证键位未变, 未知键不抛")
