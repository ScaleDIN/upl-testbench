"""A filter may only act on the readings it was set for:  python tools/test_filters.py

The UPL keeps a filter for each measurement function and brings it back with the function (live 2026-12-31). This follows the
commands of dry runs the same way and looks at the filter in use at every reading.
"""
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from test_outputs import NOWAIT  # noqa: E402

DAC, ANALOG = "plugins/dac/dac_test.py", "plugins/analog/analog_test.py"
# name, script, arguments, {(function, filter): readings allowed with it}; every other reading must be unfiltered
CASES = [
    ("thdn, two rates", DAC, ["--fs", "44100,48000", "thdn"], {("THDN", "AWE"): 2, ("RMS", "AWE"): 2}),
    ("thdn, PC source", DAC, ["--source", "pc", "--fs", "44100,48000", "thdn"], {("THDN", "AWE"): 2, ("RMS", "AWE"): 2}),
    ("thdn, A22 + A100", DAC, ["--fs", "48000", "thdn", "--analyzer", "A22,A100"], {("THDN", "AWE"): 1, ("RMS", "AWE"): 1}),
    ("thdn --aes17", DAC, ["--aes17", "--fs", "44100,48000", "thdn"], {("THDN", "AWE"): 2, ("RMS", "AWE"): 2, ("THDN", "UFIL1"): None}),
    ("word length", DAC, ["--fs", "44100,48000", "interface"], {("THDN", "AWE"): 6}),
    ("analog noise", ANALOG, ["noise"], {("RMS", "AWE"): 1, ("RMS", "CARM"): 1}),
]


def readings(commands):
    """[(function, filter)] at every trigger, and the filters left on at the end."""
    fn, filt, out = "RMS", {}, []
    for c in commands:
        if m := re.match(r"SENS1?:FUNC '(\w+)'", c):
            fn = m[1]
        elif c == "*RST":
            fn, filt = "RMS", {"THDN": "left from before", "RMS": "left from before"}     # what *RST does to them isn't known
        elif c == "SENS:FILT OFF":
            filt.pop(fn, None)
        elif m := re.match(r"SENS:FILT\d:(\w+) ON", c):
            filt[fn] = m[1]
        elif c.startswith("INIT:CONT OFF"):
            out.append((fn, filt.get(fn)))
    return out, filt


def one(case):
    name, script, args, allowed = case
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", NOWAIT, script, "--dry-run", "--outdir", tmp] + args, cwd=ROOT,
                           capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONPATH=ROOT))
    got, left = readings(re.findall(r"^\s*->\s+(\S.*?)\s*$", r.stdout, re.M))
    count = {k: got.count(k) for k in set(got) if k[1]}
    wrong = ["%s with %s: %d readings, %s expected" % (*k, n, allowed.get(k, 0)) for k, n in count.items() if allowed.get(k, 0) not in (n, None)]
    wrong += ["%s with %s: none" % k for k in allowed if k not in count]
    if "--aes17" in args and got.count(("THDN", None)) != 6:      # per rate: the pre-flight reading and two of the floor reset
        wrong.append("THD+N without the 20 kHz filter: %d readings, 6 expected" % got.count(("THDN", None)))
    if left:
        wrong.append("left on at the end: %s" % left)
    if r.returncode or not got:
        wrong.append("exit code %d %s" % (r.returncode, r.stderr[-300:]))
    return name, len(got), wrong


def main():
    bad = 0
    with ThreadPoolExecutor(4) as pool:
        for name, n, wrong in pool.map(one, CASES):
            bad += bool(wrong)
            print("%-4s %-17s %3d readings  %s" % ("FAIL" if wrong else "ok", name, n, "; ".join(wrong)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
