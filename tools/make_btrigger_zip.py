# -*- coding: utf-8 -*-
"""打 B 机专用发布包(只含 btrigger, 不含主程序)。

结构(与 v0.4.4 发布包一致, B 机解压后进顶层目录双击 setup-bmachine.cmd):
    AI-Passport-btrigger-vX/
        AI-Passport-btrigger-vX.exe
        _internal/...
        voice-config.json      ← 出厂 App 路由表(exe 同目录加载)
        setup-bmachine.cmd     ← 管理员放行防火墙 + 注册登录自启
用法: python tools/make_btrigger_zip.py <repo> <dist_dir> <version> <out_zip>
"""
import sys
import zipfile
from pathlib import Path

repo, dist, out = (Path(sys.argv[i]).resolve() for i in (1, 2, 4))
ver = sys.argv[3].strip().lstrip("vV")   # 版本号是字符串, 不能当路径解析
name = f"AI-Passport-btrigger-v{ver}"
src = dist / name
exe = src / f"{name}.exe"
if not exe.is_file():
    sys.exit(f"未找到 {exe}, 请先构建")
top = name + "/"
n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
    dst.write(exe, top + exe.name)
    for p in src.rglob("*"):
        # 运行时产物与出厂配置一律以本脚本写入的为准(避免同名双条目)
        if p.is_file() and p.name not in ("btrigger.log", f"{name}.exe",
                                          "voice-config.json",
                                          "setup-bmachine.cmd"):
            dst.write(p, top + p.relative_to(src).as_posix())
            n += 1
    dst.write(repo / "windows" / "voice-config.example.json",
              top + "voice-config.json")
    dst.write(repo / "windows" / "setup-bmachine.cmd", top + "setup-bmachine.cmd")
print(f"OK: {out} (额外 {n} 个文件)")
