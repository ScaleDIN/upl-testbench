"""Read a measurement script's argparse tree without editing the script, by running
_introspect_boot.py in a subprocess and parsing the JSON it prints between markers. Cached by
the script's mtime, so re-reading the list of tests is cheap.

Returns a spec dict:
    {"ok": True, "description", "prog", "options": [...], "subcommands": {dest, required, choices}}
or {"ok": False, "error": "<why>"} when the script could not even be imported (e.g. a missing
optional dependency like sounddevice) -- the UI shows that instead of a form.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOOT = os.path.join(HERE, "_introspect_boot.py")
MARK_A, MARK_B = "<<<UPLSPEC>>>", "<<<ENDUPLSPEC>>>"

_cache = {}  # abs script path -> (mtime, spec)


def spec_for(script_path, timeout=40):
    ap = os.path.abspath(script_path)
    try:
        mt = os.path.getmtime(ap)
    except OSError:
        return {"ok": False, "error": "file not found"}
    hit = _cache.get(ap)
    if hit and hit[0] == mt:
        return hit[1]
    spec = _run(ap, timeout)
    _cache[ap] = (mt, spec)
    return spec


def _run(ap, timeout):
    try:
        r = subprocess.run([sys.executable, BOOT, ap], cwd=ROOT, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timed out importing the script"}
    out = r.stdout or ""
    i, j = out.find(MARK_A), out.find(MARK_B)
    if i == -1 or j == -1:
        err = (r.stderr or "").strip().splitlines()
        why = err[-1] if err else "no spec emitted"
        return {"ok": False, "error": why}
    try:
        spec = json.loads(out[i + len(MARK_A):j].strip())
    except json.JSONDecodeError as e:
        return {"ok": False, "error": "bad spec JSON: %s" % e}
    spec["ok"] = True
    return spec


if __name__ == "__main__":  # quick manual check: python webui/introspect.py measurements/dac_test.py
    print(json.dumps(spec_for(sys.argv[1]), indent=2))
