# -*- coding: utf-8 -*-
"""
B 机语音链路一键自检 —— 不用对着麦克风说话，也能判断到底哪一环断了。

用法：
    python check_chain.py
或双击桌面上的「诊断 AI Passport 语音.bat」。

它会在大约 5 秒内检查四件事：
  1. 接收器有没有在收（UDP 6980 是否被占）
  2. 数据包有没有真的在流入（读 receiver.log 的包计数是否在增长）
  3. 系统默认录音设备是不是 CABLE Output
  4. CABLE Output 此刻有没有实时声音

然后给出一句话结论。四种典型结论：
  A. 端口没占着        -> B 机收没在跑，双击桌面启动脚本即可
  B. 占着但包数不涨    -> A 机停推了（或网络断了），B 侧无责
  C. 包在涨但没声音    -> 链路完好，是源头没输入，去对着 AI Passport 说话
  D. 包在涨且有声音    -> 全链路正常，去 WorkBuddy 里用
"""
import os
import re
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RECEIVER_LOG = os.path.join(HERE, "receiver.log")
PORT = 6980
PROBE_SEC = 3.0
STAT_WAIT = 7.0   # 接收器每 5 秒打一次统计，等够久才能看到包数在涨


def print_header(title):
    print("")
    print("=" * 58)
    print("  " + title)
    print("=" * 58)


def check_port():
    """端口被占 = 接收器正在收流。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", PORT))
        occupied = False
    except OSError:
        occupied = True
    finally:
        s.close()
    return occupied


def read_packets():
    """从 receiver.log 最后一条统计行里读出有效包数。"""
    if not os.path.isfile(RECEIVER_LOG):
        return None
    try:
        with open(RECEIVER_LOG, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except Exception:
        return None
    hits = re.findall(r"\D(\d{2,})\s*/\s*\d+\s*/\s*\d+", text)
    return int(hits[-1]) if hits else None


def check_default_device():
    try:
        import sounddevice as sd
    except ImportError:
        return None, None, "未安装 sounddevice"
    idx = sd.default.device[0]
    devs = sd.query_devices()
    return idx, devs[idx]["name"], None


def probe_level(idx):
    """在指定录音设备上采样，返回峰值。"""
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError:
        return None
    box = {"peak": 0.0}

    def cb(indata, frames, t, s):
        v = float(abs(indata).max())
        if v > box["peak"]:
            box["peak"] = v

    try:
        with sd.InputStream(device=idx, channels=1, samplerate=48000,
                            blocksize=2048, callback=cb):
            time.sleep(PROBE_SEC)
    except Exception:
        return None
    return box["peak"]


def duplicates(devs, name):
    """找出与 name 实为同一产品的设备索引。

    PortAudio 有时会把长设备名截断（例如 'CABLE Output (VB-Audio Virtual '），
    所以不能简单比较全名相等，改用「短名是长名的前缀」来归为同一组。
    """
    target = name.strip()
    group = []
    for i, d in enumerate(devs):
        if d["max_input_channels"] <= 0:
            continue
        cur = d["name"].strip()
        if cur.startswith(target) or target.startswith(cur):
            group.append(i)
    return group


def main():
    print_header("AI Passport 语音链路自检（B 机）")

    print("[1/4] 检查接收器是否在收 UDP %d ..." % PORT)
    occupied = check_port()
    print("      -> %s" % ("已在收流" if occupied else "没在收流（端口空闲）"))

    print("[2/4] 检查数据包是否在持续流入 ...")
    p1 = read_packets()
    time.sleep(STAT_WAIT if occupied else 1.0)
    p2 = read_packets()
    if p1 is None or p2 is None:
        delta = None
        print("      -> 读不到 receiver.log，无法判断")
    else:
        delta = p2 - p1
        print("      -> 有效包 %d -> %d（这期间新增 %d 包）" % (p1, p2, delta))

    print("[3/4] 检查系统默认录音设备 ...")
    idx, devname, err = check_default_device()
    if err:
        print("      -> %s" % err)
    else:
        print("      -> [%d] %s" % (idx, devname))

    has_audio = None
    if idx is not None:
        print("[4/4] 在默认录音设备上采样 %.0f 秒..." % PROBE_SEC)
        peak = probe_level(idx)
        if peak is None:
            print("      -> 采样失败")
        else:
            has_audio = peak > 0.001
            print("      -> 峰值 %.6f  %s" % (peak, "有声" if has_audio else "无声"))

    print_header("结  论")
    if not occupied:
        print("情况 A：B 机的接收没在跑。")
        print("处理：双击桌面上的「启动 AI Passport 语音.bat」。")
        print("      正常的话守护进程还会每 3 秒检查并自动补拉。")
    elif delta is not None and delta <= 0:
        print("情况 B：B 机在等，但 A 机没推流过来。")
        print("处理：这是 A 机那头的事，去检查 A 机转发器是否还在运行、")
        print("      是否还指向本机 6980。B 机这边无需改动。")
    elif has_audio is False:
        print("情况 C：链路完好，但源头没有输入。")
        print("处理：对着 AI Passport 说话就会有声。")
        print("      若说了仍无声，问题在 A 机的采集源（选错设备/被静音/增益为 0）。")
    elif has_audio is True:
        print("情况 D：全链路正常，声音已到 CABLE Output。")
        print("处理：直接去 WorkBuddy 里用即可。")
    else:
        print("信息不全，无法自动判定。")
        print("      请确认已安装 sounddevice 与 numpy。")

    if idx is not None:
        try:
            import sounddevice as sd
            devs = sd.query_devices()
            same = duplicates(devs, devname)
            if len(same) > 1:
                print("")
                print("注意：本机有 %d 个同款录音设备：索引 %s" %
                      (len(same), ", ".join(str(i) for i in same)))
                print("      它们是各自独立的虚拟声卡副本，只有其中一个接到了声音。")
                print("      当前默认用的是 [%d]，WorkBuddy 建议选「默认设备」，" % idx)
                print("      不要按名字挑，否则可能挑到没声音的那个副本。")
        except Exception:
            pass

    print("")
    print("排障日志：%s / %s" % (os.path.join(HERE, "daemon.log"),
                                os.path.join(HERE, "receiver.log")))
    print("")


if __name__ == "__main__":
    main()
