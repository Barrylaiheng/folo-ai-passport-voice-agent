# -*- coding: utf-8 -*-
"""正确的 VBAN 音频发送端(PCM 16bit), 用于替换有 bug 的第三方 VBANServer.exe。

为什么需要它:
    原 A 机用第三方 VBANServer.exe(Stefano Rampazzo 的 .NET 工具)推流, 其包头
    byte[6](nbc=声道数-1) 被错填为 0xFF(=256 声道), 导致官方 VBAN Receptor 解析
    到非法包头即无容错退出(闪退)。本脚本按 VBAN 协议规范拼包头, 声道字节恒为
    (channels-1), 官方 Receptor 可正常选流。

VBAN 包头(28 字节)布局(与仓库 capture_vban.py / verify_vban.py 解析一致):
    [0:4]   b"VBAN" 魔数
    [4]     sr 字节 = (采样率索引 & 0x1F) | (数据格式 << 5)  格式 0=PCM
    [5]     nbs     = 每帧采样数 - 1   (256 -> 0xFF, 这是正常值!)
    [6]     nbc     = 声道数 - 1       (2 声道 -> 0x01, 旧工具错填 0xFF=BUG)
    [7]     fmt     = (编码 << 4) | (位深格式 & 0x07)  16bit -> 位深=1, 编码=0
    [8:24]  streamname(16 字节, 不足补 \\x00)
    [24:28] framecounter(4 字节小端, 每包 +1)

用法:
    python vban_sender.py --target 192.168.110.209 --port 6980 \\
        --stream Stream1 --samplerate 48000 --channels 2 --device "CABLE Output"
    (--device 为 A 机接收 Passport 声音的虚拟声卡采集端; 可用 --list 查看设备名)
"""
import argparse
import os
import socket
import struct
import sys
import time


def _log_path():
    """日志落到 exe/脚本同目录的 vban_sender.log, 冻结无控制台时也能排查。"""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "vban_sender.log")


def vlog(msg):
    """诊断日志: 始终追加写 vban_sender.log(同目录, 冻结无控制台时排查必需),
    同时尽量打印到真实控制台(有则打印, 无则静默)。不依赖 sys.stdout 重定向,
    避免 PyInstaller 窗口应用 stdout="黑洞"导致日志丢失。
    """
    try:
        with open(_log_path(), "a", encoding="utf-8") as f:
            f.write(str(msg) + "\n")
    except Exception:
        pass
    try:
        print(str(msg))
    except Exception:
        pass


# 采样率 -> VBAN 采样率索引(VBAN 协议固定表, 与 verify_vban.py 一致)
SR_TABLE = {6000: 0, 8000: 7, 11025: 14, 12000: 1, 16000: 8, 22050: 15,
            24000: 2, 32000: 9, 44100: 16, 48000: 3, 64000: 10, 88200: 17,
            96000: 4, 128000: 11, 176400: 18, 192000: 5, 256000: 12,
            352800: 19, 384000: 6, 512000: 13, 705600: 20}


def build_header(sr_idx, nbs, nbc, streamname, framecounter):
    """拼 28 字节 VBAN 包头。nbc=声道数-1(关键修复点)。"""
    sr_byte = (sr_idx & 0x1F) | (0 << 5)          # 数据格式 0 = PCM
    nbs_byte = (nbs - 1) & 0xFF                   # 每帧采样数 - 1
    nbc_byte = (nbc - 1) & 0xFF                   # 声道数 - 1  (修复: 2声道=0x01)
    fmt_byte = (0 << 4) | (1 & 0x07)              # 编码 0(PCM) | 位深 1(16bit)
    name = streamname.encode("ascii", "ignore")[:16].ljust(16, b"\x00")
    return (b"VBAN" + bytes([sr_byte, nbs_byte, nbc_byte, fmt_byte]) +
            name + struct.pack("<I", framecounter & 0xFFFFFFFF))


def list_devices():
    import sounddevice as sd
    vlog("可用音频输入设备:")
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            vlog(f"  [{i}] {dev['name']}  "
                 f"in={dev['max_input_channels']} sr={dev['default_samplerate']}")


def main():
    ap = argparse.ArgumentParser(description="正确的 VBAN 发送端(PCM16)")
    ap.add_argument("--device", default="CABLE Output",
                    help="采集设备名(部分匹配), 默认 CABLE Output(A 机收 Passport 声)")
    ap.add_argument("--target", default=None,
                    help="接收端 IP(如 192.168.110.209); --list 时可省略")
    ap.add_argument("--port", type=int, default=6980)
    ap.add_argument("--stream", default="Stream1")
    ap.add_argument("--samplerate", type=int, default=48000)
    ap.add_argument("--channels", type=int, default=2)
    ap.add_argument("--nbs", type=int, default=256, help="每包采样帧数(默认 256)")
    ap.add_argument("--list", action="store_true", help="列出音频输入设备后退出")
    args = ap.parse_args()

    import sounddevice as sd

    if args.list:
        list_devices()
        return

    if not args.target:
        vlog("[vban-sender] 缺少 --target (接收端 IP)")
        sys.exit(2)

    # 设备解析: 数字=索引; 字符串=部分匹配, 优先挑 2 声道 / 48000 的 CABLE
    try:
        dev_idx = int(args.device)
    except ValueError:
        matches = [(i, d) for i, d in enumerate(sd.query_devices())
                   if args.device in d["name"] and d["max_input_channels"] > 0]
        if not matches:
            vlog(f"[vban-sender] 找不到匹配 '{args.device}' 的输入设备")
            sys.exit(2)
        pref = [m for m in matches if m[1]["max_input_channels"] == 2
                and int(m[1]["default_samplerate"]) == 48000]
        chosen = pref[0] if pref else matches[0]
        dev_idx = chosen[0]
        vlog(f"[vban-sender] 选定设备 [{dev_idx}] {chosen[1]['name']}")

    if args.samplerate not in SR_TABLE:
        vlog(f"[vban-sender] 不支持的采样率 {args.samplerate}(不在 VBAN 表)")
        sys.exit(2)
    sr_idx = SR_TABLE[args.samplerate]
    nbc, nbs = args.channels, args.nbs
    payload = nbs * nbc * 2                                  # 16bit
    # 打印将要发出的包头(用于人工核对 byte[6]=声道数-1)
    hdr0 = build_header(sr_idx, nbs, nbc, args.stream, 0)
    vlog(f"[vban-sender] 包头首包: {hdr0[:8].hex(' ')} "
         f"(byte5 nbs-1={hdr0[5]:#04x}, byte6 nbc-1={hdr0[6]:#04x} "
         f"应为 {nbc-1:#04x})")
    vlog(f"[vban-sender] 推流 -> {args.target}:{args.port} 流={args.stream} "
         f"{args.samplerate}Hz/{nbc}ch/16bit nbs={nbs} payload={payload}B")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # Windows 专治: UDP socket 收到 ICMP 不可达后, 下一次 sendto 会抛
    # WSAECONNRESET(10054)。B 机短暂掉线/接收端未监听即触发, 曾把音频回调
    # 整个杀死(sounddevice 文档: 回调抛异常后回调不再被调用, 且异常不通知
    # 主线程 → 进程变僵尸)。SIO_UDP_CONNRESET=False 是该坑的标准修法。
    # 实测三连坑: ①本机 Python socket 模块没导出 SIO_UDP_CONNRESET 常量;
    # ②socket.ioctl 是白名单制, 传 0x9800000C 直接 ValueError;
    # ③只能用 ctypes 直调 ws2_32.WSAIoctl。三重防御里这只是外层, 内层保命符
    # 是回调里的 try/except(见 cb)。
    def _disable_udp_connreset(s):
        SIO_UDP_CONNRESET = 0x9800000C      # IOC_IN | IOC_VENDOR | 12
        try:
            import ctypes
            zero = ctypes.c_ulong(0)
            ret = ctypes.windll.ws2_32.WSAIoctl(
                s.fileno(), SIO_UDP_CONNRESET,
                ctypes.byref(zero), ctypes.sizeof(zero),   # in: FALSE
                None, 0,
                ctypes.byref(zero), None, None)            # out: bytesReturned
            return ret == 0
        except Exception:
            return False
    if _disable_udp_connreset(sock):
        vlog("[vban-sender] SIO_UDP_CONNRESET=False (UDP 10054 免疫已开启)")
    else:
        vlog("[vban-sender] SIO_UDP_CONNRESET 未生效(非致命, 回调已有兜底)")
    framecounter = 0
    sendfail = [0]  # 用 list 以便回调内可变(回调绝不允许抛异常)

    def cb(indata, frames, time_info, status):
        nonlocal framecounter
        if status:
            vlog(f"[vban-sender] audio status: {status}")
        data = bytes(indata)                                  # int16 交织
        off = 0
        while off + payload <= len(data):
            hdr = build_header(sr_idx, nbs, nbc, args.stream, framecounter)
            try:
                sock.sendto(hdr + data[off:off + payload],
                            (args.target, args.port))
            except OSError as e:
                # 回调内绝不允许异常逃逸: 逃逸=流永久死亡(见上注释)。
                # 只计数不抛出, 主循环心跳日志可见 sendfail 走势。
                sendfail[0] += 1
                if sendfail[0] % 100 == 1:
                    vlog(f"[vban-sender] sendto 失败 x{sendfail[0]}: {e}")
            framecounter += 1
            off += payload

    # ── 自愈主循环(2026-11-02 事故修复) ─────────────────────────────
    # 旧版 `while True: sleep(1)` 对流死亡零感知: WASAPI 流会因音频引擎重启/
    # 设备增删/格式切换被系统中止, sounddevice 文档明确"异常不传播到主线程",
    # 于是进程活着、流死了、永远不推 —— B 机又持续在线时转发器不会重拉,
    # 就成了无人救援的僵尸(2026-11-02 实锤: 用户说话 304 块入卡, 出网 0 包)。
    # 现版: 每秒检查 stream.active, 失活即关流重开(5s 退避), 开流失败持续重试
    # (设备被禁用再启用也能自动恢复)。每 60s 记一次心跳留取证线索。
    REOPEN_BACKOFF = 5.0
    HB_EVERY = 60.0
    attempt = 0
    try:
        while True:
            try:
                with sd.RawInputStream(device=dev_idx,
                                       samplerate=args.samplerate,
                                       channels=nbc, dtype="int16",
                                       blocksize=nbs, callback=cb) as stream:
                    attempt = 0
                    vlog("[vban-sender] 正在推流 (Ctrl+C 停止) ...")
                    hb_last = time.monotonic()
                    while True:
                        time.sleep(1)
                        if not stream.active:
                            vlog("[vban-sender] 音频流已停止(设备变更/异常), 自动重开 ...")
                            break
                        now = time.monotonic()
                        if now - hb_last >= HB_EVERY:
                            hb_last = now
                            vlog(f"[vban-sender] hb: frames={framecounter} "
                                 f"sendfail={sendfail[0]} active={stream.active}")
            except Exception as e:
                # 开流失败也要留痕: except 里静默吞错 = 排障时两眼一抹黑
                vlog(f"[vban-sender] 开流/运行异常: {type(e).__name__}: {e}")
            # 走到这里 = 流失活或开流失败 → 退避后重开
            attempt += 1
            if attempt <= 3 or attempt % 10 == 0:
                vlog(f"[vban-sender] 音频流失活/开流失败, "
                     f"{REOPEN_BACKOFF:.0f}s 后重开(第 {attempt} 次重试) ...")
            time.sleep(REOPEN_BACKOFF)
    except KeyboardInterrupt:
        vlog("\n[vban-sender] 已停止")
    except Exception as e:
        vlog(f"[vban-sender] 错误: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
