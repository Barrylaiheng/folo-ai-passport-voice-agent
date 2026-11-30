# -*- coding: utf-8 -*-
"""按 git 跟踪文件重建 PUBLIC_FILES.json 的公开文件清单。

背景: 这份清单是仓库的"公开范围"白名单, tools/check_scope.py 是 fail-closed 门禁
(清单必须与 git ls-files 完全一致)。v0.4.x 新增的文件没登记 → 门禁在自己的仓库上
就是红的 → 公众 clone 下来第一眼看到的就是失败的门禁。

用法: python tools/sync_public_files.py
"""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
scope_path = ROOT / "PUBLIC_FILES.json"
scope = json.loads(scope_path.read_text(encoding="utf-8"))

tracked = set(
    f for f in subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "-z"]).decode("utf-8").split("\0") if f)

# 本次新增、尚未提交的文件也要进清单(提交后 git ls-files 才会包含它们)
pending = {
    ".gitattributes",
    "docs/AI-INSTALL.zh-CN.md",
    "docs/CROSS_MACHINE.zh-CN.md",
    "docs/ISSUES.zh-CN.md",
    "docs/STATUS-v0.4.5-zh-CN.md",
    "tools/add_bom.py",
    "tools/fetch_release.ps1",
    "tools/make_btrigger_zip.py",
    "tools/make_release_json.py",
    "tools/sync_public_files.py",
    "windows/tests/test_cross_machine_addressing.py",
    "windows/tests/test_route_name_match.py",
}

before = set(scope["files"])
scope["files"] = sorted(tracked | pending)
scope_path.write_text(json.dumps(scope, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
added = sorted(set(scope["files"]) - before)
print(f"已更新清单: {len(scope['files'])} 个文件")
print(f"本次新增 {len(added)} 项: " + ", ".join(added))
