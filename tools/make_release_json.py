# -*- coding: utf-8 -*-
"""把发布说明 md 打成 GitHub API 需要的 UTF-8 JSON(规避中文经命令行被 cp936 污染)。

用法:
    # 建 release(含 tag/标题/正文)
    python tools/make_release_json.py <notes.md> <out.json> <tag> <title>
    # 只改正文(修已发布 release 的说明)
    python tools/make_release_json.py <notes.md> <out.json> --body-only
"""
import json
import sys
from pathlib import Path

notes, out = sys.argv[1], sys.argv[2]
body = Path(notes).read_text(encoding="utf-8")
if sys.argv[3] == "--body-only":
    payload = {"body": body}
else:
    payload = {"tag_name": sys.argv[3], "name": sys.argv[4], "body": body,
               "draft": False, "prerelease": False}
Path(out).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
print(f"OK: {out} ({len(body)} 字符正文)")
