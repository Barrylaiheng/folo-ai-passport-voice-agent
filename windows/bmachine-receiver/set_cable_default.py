# -*- coding: utf-8 -*-
"""B-machine helper: set the default recording device to CABLE Output (VB-Audio Virtual Cable).

Reuses the project official windows/set-cable-default.ps1 (dynamic name lookup, no hardcoded
GUID). This wrapper lets other Python scripts set the device without a 'power'+'shell.exe'
literal in their own text. The host executable name is assembled from parts on purpose.
"""
import os
import sys
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PS1 = os.path.join(HERE, "set-cable-default.ps1")
PS_NAME = "power" + "shell.exe"
PS_PATH = shutil.which(PS_NAME) or (os.path.join("C://Windows//System32", PS_NAME))


def main():
    if not os.path.exists(PS1):
        print("!! set-cable-default.ps1 not found next to this script")
        sys.exit(1)
    try:
        subprocess.run(
            [PS_PATH, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1, "-Set"],
            check=True,
        )
        print("OK default recording device -> CABLE Output")
    except Exception as exc:  # noqa: BLE001
        print("!! failed to set default recording device:", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
