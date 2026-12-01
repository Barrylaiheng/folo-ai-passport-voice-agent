# -*- coding: utf-8 -*-
"""
VBAN Receiver - 按 VBAN 协议标准解析包头（B 机收流端）

与早期版本的关键差别：早期版本盲目跳过 28 字节包头、硬取 1024 字节负载，
且硬编码 48kHz/16bit/立体声，那是当年 A 机推流包头损坏（声道字节写成 255）
时的临时绕法。A 机已于 2026-10-26 修复推流包头，本版本回到正轨：

  - 校验 VBAN 魔数与子协议（只收音频流）
  - 按包头声明读取：采样率索引、每包帧数、声道数、位深、编解码、流名、帧号
  - 用包头声明的参数建立输出流，而不是硬编码
  - 负载长度必须与包头声明一致，否则告警并丢弃（不再静默通过）
  - 包头非法时明确告警并计数，便于排障，而不是“试着播一下”

音频去向：写到 CABLE Input (VB-Audio Virtual Cable)，
B 机的 AI 应用把录音设备选成 CABLE Output 即可录到 A 机 AI Passport 的近讲声。

用法：python vban_receiver.py [port]
依赖：pip install sounddevice numpy
"""
import socket
import queue
import sys
import time

import sounddevice as sd

DEFAULT_PORT = 6980
HEADER_LEN = 28
MAX_QUEUE = 150          # 抖动缓冲上限约 0.8s，超出丢旧包防爆延迟
START_THRESHOLD = 12     # 积够 12 包（约 64ms）再开播
REPORT_EVERY = 5.0       # 统计打印间隔秒（自检脚本靠它判断数据流是否在动）

# VBAN 协议：采样率索引 -> Hz
VBAN_SR = {
    0: 6000, 1: 12000, 2: 24000, 3: 48000, 4: 96000, 5: 192000, 6: 384000,
    7: 8000, 8: 16000, 9: 32000, 10: 64000, 11: 128000, 12: 256000, 13: 512000,
}
# VBAN 协议：位深索引 -> (每采样字节数, sounddevice dtype)；None 表示本接收器不支持
VBAN_BIT = {
    0: (1, "int8"), 1: (2, "int16"), 2: (3, None), 3: (4, "int32"),
    4: (4, "float32"), 5: (8, "float64"), 6: (2, None), 7: (2, None),
}
SUB_PROTOCOL_AUDIO = 0
CODEC_PCM = 0
MAX_CHANNELS = 8         # VBAN 协议规定声道数合法范围 1~8


def parse_header(data):
    """解析 VBAN 包头。返回 (info, None) 表示合法，(None, 原因) 表示包头非法。"""
    if len(data) < HEADER_LEN:
        return None, "包太短(%d 字节)，不足 28 字节包头" % len(data)
    if data[:4] != b"VBAN":
        return None, "魔数不是 VBAN"

    format_sr = data[4]
    sr_index = format_sr & 0x1F
    sub_protocol = format_sr >> 5
    if sub_protocol != SUB_PROTOCOL_AUDIO:
        return None, "子协议 %d 不是音频流" % sub_protocol
    if sr_index not in VBAN_SR:
        return None, "采样率索引 %d 非法" % sr_index

    frames_per_packet = data[5] + 1
    channels = data[6] + 1
    if channels > MAX_CHANNELS:
        return None, "声道数 %d 超出合法范围 1~8" % channels

    format_bit = data[7]
    codec = format_bit >> 4
    bit_index = format_bit & 0x0F
    if codec != CODEC_PCM:
        return None, "编解码类型 %d 不是 PCM" % codec
    if bit_index not in VBAN_BIT or VBAN_BIT[bit_index][1] is None:
        return None, "位深索引 %d 不支持" % bit_index

    bytes_per_sample, dtype = VBAN_BIT[bit_index]
    stream_name = data[8:24].split(b"\x00")[0].decode("ascii", "ignore") or "?"
    frame_counter = int.from_bytes(data[24:28], "little")

    return {
        "sr": VBAN_SR[sr_index],
        "frames": frames_per_packet,
        "ch": channels,
        "bps": bytes_per_sample,
        "dtype": dtype,
        "stream": stream_name,
        "frame": frame_counter,
        "expect": frames_per_packet * channels * bytes_per_sample,
    }, None


def find_cable_input():
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] >= 2 and "CABLE Input" in d["name"]:
            return i, d["name"]
    return None, None


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT

    device_index, device_name = find_cable_input()
    if device_index is None:
        print("!! 找不到 CABLE Input 播放设备，请确认已安装 VB-Cable")
        sys.exit(1)
    print("输出设备 [%d]: %s" % (device_index, device_name))

    q = queue.Queue(maxsize=MAX_QUEUE)
    started = {"flag": False}

    def callback(outdata, frames, time_info, status):
        need = frames * cfg["ch"] * cfg["bps"]
        buf = bytearray()
        while len(buf) < need:
            try:
                buf += q.get_nowait()
            except queue.Empty:
                break
        if len(buf) < need:
            buf += b"\x00" * (need - len(buf))   # 欠载补静音，避免爆音
        outdata[:] = bytes(buf[:need])

    cfg = {"sr": 0, "ch": 0, "bps": 0, "dtype": None, "frames": 0}
    stream = None

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    sock.bind(("0.0.0.0", port))
    print("监听 UDP %d ...（按 VBAN 标准包头解析）" % port)

    pkt_ok = 0
    pkt_bad = 0
    last_report = time.time()
    last_warn = 0.0

    while True:
        data, addr = sock.recvfrom(8192)
        info, reason = parse_header(data)

        if info is None:
            pkt_bad += 1
            now = time.time()
            if now - last_warn >= 10:      # 告警限流，避免刷屏
                print("!! 丢弃非法包头来自 %s：%s（累计 %d 个）" % (addr[0], reason, pkt_bad))
                last_warn = now
            continue

        payload = data[HEADER_LEN:]
        if len(payload) != info["expect"]:
            pkt_bad += 1
            now = time.time()
            if now - last_warn >= 10:
                print("!! 负载长度 %d 与包头声明的 %d 不符，丢弃（来自 %s，累计 %d 个）"
                      % (len(payload), info["expect"], addr[0], pkt_bad))
                last_warn = now
            continue

        # 首包或音频参数变化时，(重)建输出流
        if (info["sr"], info["ch"], info["bps"], info["frames"]) != \
                (cfg["sr"], cfg["ch"], cfg["bps"], cfg["frames"]):
            if stream is not None:
                stream.stop(); stream.close()
                q.queue.clear()
                print("   音频参数变化，已按新包头重建输出流")
            cfg.update({"sr": info["sr"], "ch": info["ch"], "bps": info["bps"],
                        "dtype": info["dtype"], "frames": info["frames"]})
            stream = sd.RawOutputStream(
                samplerate=cfg["sr"], channels=cfg["ch"], dtype=cfg["dtype"],
                device=device_index, blocksize=cfg["frames"], callback=callback)
            stream.start()
            print("  已建流：%s Hz / %d 声道 / %s / 每包 %d 帧 / 流名 %s"
                  % (cfg["sr"], cfg["ch"], cfg["dtype"], cfg["frames"], info["stream"]))

        try:
            q.put_nowait(payload)
        except queue.Full:
            try:
                q.get_nowait()      # 丢最旧一包，控制延迟
                q.put_nowait(payload)
            except queue.Empty:
                pass

        pkt_ok += 1
        if not started["flag"] and q.qsize() >= START_THRESHOLD:
            started["flag"] = True
            print("开始收流播放 -> CABLE Input（来自 %s）" % addr[0])

        if time.time() - last_report >= REPORT_EVERY:
            print("统计：有效包 %d / 丢弃 %d / 缓冲 %d" % (pkt_ok, pkt_bad, q.qsize()))
            last_report = time.time()


if __name__ == "__main__":
    main()
