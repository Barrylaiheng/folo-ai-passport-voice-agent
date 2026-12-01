# -*- coding: utf-8 -*-
"""B-machine keepalive daemon (pure Python, stdlib only).

Keeps the AI Passport VBAN receiver alive on this PC:
  - sets the default recording device to CABLE Output once at startup (via set_cable_default.py)
  - every few seconds, if UDP 6980 is not listening, (re)launches vban_receiver.py
Run it persistently: setup-receiver.cmd registers a login shortcut in
shell:startup. See README.md in this directory (route 2 of the audio guide).
"""
import os
import sys
import time
import socket
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK_INTERVAL = 3
RECEIVER_LOG = os.path.join(HERE, "receiver.log")
DAEMON_LOG = os.path.join(HERE, "daemon.log")
# 常驻三件套，缺一不可，否则表现为「刚装好能用，过一会儿就没声音」：
#   DETACHED_PROCESS          脱离父进程控制台
#   CREATE_NEW_PROCESS_GROUP  自成进程组，不受父组信号影响
#   CREATE_BREAKAWAY_FROM_JOB 关键：脱离父进程所属的 Windows 作业对象，
#                             否则作业对象关闭时会把子进程一起杀掉
DETACH_FLAGS = 0x00000008 | 0x00000200 | 0x01000000


def _log(path, msg):
    """写日志。pythonw 无控制台，日志是排障的唯一依据。"""
    line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + msg
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def venv_python():
    if sys.platform.startswith("win"):
        return os.path.join(HERE, ".venv", "Scripts", "pythonw.exe")
    return os.path.join(HERE, ".venv", "bin", "pythonw")


def port_in_use(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True
    finally:
        try:
            s.close()
        except Exception:
            pass


def set_device():
    try:
        subprocess.run([venv_python(), os.path.join(HERE, "set_cable_default.py")], check=False)
    except Exception:
        pass


def main():
    set_device()
    _log(DAEMON_LOG, "daemon started; monitoring UDP 6980")
    print("B-machine daemon started; monitoring UDP 6980 ...")
    while True:
        try:
            if not port_in_use(6980):
                logf = open(RECEIVER_LOG, "a", encoding="utf-8", buffering=1)
                kwargs = {}
                if sys.platform.startswith("win"):
                    kwargs["creationflags"] = DETACH_FLAGS
                env = dict(os.environ)
                env["PYTHONUNBUFFERED"] = "1"   # 让接收器日志即时落盘，便于排障
                subprocess.Popen(
                    [venv_python(), os.path.join(HERE, "vban_receiver.py")],
                    cwd=HERE, stdin=subprocess.DEVNULL,
                    stdout=logf, stderr=subprocess.STDOUT,
                    close_fds=True, env=env, **kwargs)
                _log(DAEMON_LOG, "receiver not listening -> relaunched (detached)")
                print("relaunched vban_receiver.py")
        except Exception as exc:
            _log(DAEMON_LOG, "loop error: %s" % exc)
            print("loop error:", exc)
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
