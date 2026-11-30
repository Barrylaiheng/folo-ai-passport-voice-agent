# -*- coding: utf-8 -*-
"""给 .ps1 加上 UTF-8 BOM。

Windows PowerShell 5.1 读取无 BOM 的 .ps1 时按本地 ANSI 代码页(GBK) 解码,
中文注释/字符串会被误解成乱码, 进而报"语句块缺少右 }"这类莫名其妙的解析错误。
PowerShell 5.1 只有看到 BOM 才会按 UTF-8 解析。
"""
import pathlib
import sys

for p in sys.argv[1:]:
    f = pathlib.Path(p)
    data = f.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        print(f"skip (已有 BOM): {f.name}")
        continue
    f.write_bytes(b"\xef\xbb\xbf" + data)
    print(f"已加 BOM: {f.name} ({len(data)} → {len(data) + 3} 字节)")
