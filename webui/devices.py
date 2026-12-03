"""Thin wrappers that run _devices_boot.py and parse its JSON. Used by the connection picker
(serial + GPIB ports) and the USB-DAC audio-output picker."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOOT = os.path.join(HERE, "_devices_boot.py")
MARK_A, MARK_B = "<<<UPLDEV>>>", "<<<ENDUPLDEV>>>"


def _run(args, timeout):
    try:
        r = subprocess.run([sys.executable, BOOT, *args], cwd=ROOT, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": "timed out"}
    out = r.stdout or ""
    i, j = out.find(MARK_A), out.find(MARK_B)
    if i == -1 or j == -1:
        err = (r.stderr or "").strip().splitlines()
        return {"error": err[-1] if err else "no output"}
    try:
        return json.loads(out[i + len(MARK_A):j].strip())
    except json.JSONDecodeError:
        return {"error": "bad JSON"}


def ports(timeout=15):
    return _run(["ports"], timeout)


def audio(timeout=20):
    return _run(["audio"], timeout)


def audio_in(timeout=20):
    return _run(["audioin"], timeout)


def rates(device, timeout=30):
    return _run(["rates", str(device)], timeout)
