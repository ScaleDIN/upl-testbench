"""No script may reset with the outputs on, and analog_test.py must never put more than --vin on them:  python tools/test_outputs.py

Follows the commands of a dry run the way the firmware does: each kind of signal starts at a level of its own (seen in the
firmware emulator, 2026-12-29), so the outputs have to be off until the wanted level is set.
"""
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = {"SIN": 0.5, "POL": 0.5, "MDIS": 1.0, "DFD": 1.0, "RAND": 1.0, "MULT": 1.0}
NOWAIT = ("import runpy, sys, time, upl_capture as u; time.sleep = lambda s: None; sys.argv = sys.argv[1:]; init = u.DryRunUPL.__init__; "
          "u.DryRunUPL.__init__ = lambda self, **k: init(self, **dict(k, echo=True)); "       # print every command
          "runpy.run_path(sys.argv[0], run_name='__main__')")
# the same, but the link reports an error at the first two-tone reading
BROKEN = NOWAIT.replace("runpy.run_path", """q = u.DryRunUPL.query
def fail(self, c):
    if c == 'SENS:DATA?' and any('MDIS' in x for x in self.sent) and not hasattr(self, 'failed'):
        self.failed = True
        raise SystemError('made-up fault')
    return q(self, c)
u.DryRunUPL.query = fail
import rig; rig.Rig.q = lambda self, c: self.u.query(c)
runpy.run_path""")
VIN = 0.005


def too_loud(commands, limit):
    """[(command, volts)] where the outputs give more than limit. From the reset on."""
    key, on, kind, tones, level, out = True, True, "SIN", 1, {}, []
    for c in commands:
        if c == "*RST":
            on, kind, level = True, "SIN", dict(START)
        elif c in ("OUTP ON", "OUTP OFF"):           # the OUTPUT OFF key, which *RST doesn't touch
            key = c == "OUTP ON"
        elif not level:
            continue
        elif m := re.match(r"OUTP:SEL (\w+)", c):
            on = m[1] != "OFF"
        elif m := re.match(r"SOUR:FUNC (\w+)", c):
            kind = m[1]
            if kind != "SIN":                        # a sine keeps the level it had
                level[kind] = START[kind]
        elif m := re.match(r"SOUR:MULT:COUN (\d+)", c):
            tones = int(m[1])
        elif m := re.match(r"SOUR:VOLT(1|:TOT)? ([-\d.e+]+) V", c):
            level[kind] = float(m[2]) * (tones ** 0.5 if m[1] == "1" else 1)      # rms
        if level and on and key and level[kind] > limit * 1.001:
            out.append((c, level[kind]))
    return out


def run(code, test):
    """(exit code, commands, error text) of a dry run."""
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, "plugins/analog/analog_test.py", "--dry-run", "--vin", str(VIN),
                            "--outdir", tmp, test], cwd=ROOT, capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONPATH=ROOT))
    return r.returncode, re.findall(r"^\s*->\s+(\S.*?)\s*$", r.stdout, re.M), r.stderr


RESETS = {          # everything that resets the UPL: arguments of a dry run, or code for what has none
    "dac": ["plugins/dac/dac_test.py", "--dry-run", "check"],
    "dac pc": ["plugins/dac/dac_test.py", "--dry-run", "--source", "pc", "check"],
    "analog": ["plugins/analog/analog_test.py", "--dry-run", "check"],
    "adc": ["plugins/adc/adc_test.py", "--dry-run", "check"],
    "selftest": ["upl_selftest.py", "--dry-run"],
    "thd_warmup": ["tools/thd_warmup.py", "--dry-run", "--minutes", "2"],
    "filter": "import argparse, sys; sys.path[:0] = ['plugins/filter']; import filter_test as f; f._measure(U(fft_lines=3744), argparse.Namespace(averages=1), [], {})",
    "upacd": "import argparse, sys; sys.path[:0] = ['plugins/upacd']; import upacd_test as t; t.configure_analyzer(U(), argparse.Namespace())",
    "nsweep": "import sys; sys.argv = ['x', '--dry-run', 'nsweep', '-o', '-']; u.main()",
    "nsweep 10 mV": "import sys; sys.argv = ['x', '--dry-run', 'nsweep', '--volt', '0.01', '-o', '-']; u.main()",
    "fft": "import sys; sys.argv = ['x', '--dry-run', 'fft', '-o', '-']; u.main()",
    "new test": "import sys; from webui import wizard as w; s = w.generate('x', 'x', '', [{'type': 'reset'}, {'type': 'sweep_freq'}])['source']; "
                "sys.argv = ['x', '--dry-run', '--outdir', sys.argv[1]]; exec(s, {'__name__': '__main__', '__file__': 'measurements/x.py'})",
}


def reset_faults(sent):
    """What is wrong with the resets in a list of commands. The first level after one must be the mute."""
    key, muted, resets, bad = True, True, 0, []
    for c in sent:
        if c in ("OUTP ON", "OUTP OFF"):
            key = c == "OUTP ON"
            if key and not muted:
                bad.append("outputs on before the mute")
        elif c.startswith("*RST"):
            resets, muted = resets + 1, False
            if key:
                bad.append("reset with the outputs on")
        elif c.startswith("SOUR:VOLT ") and not key:
            muted = float(c.split()[1]) < 1e-9
    return bad + ["no reset seen"] * (not resets) + ["outputs left off"] * (not key)


def resets():
    """[(name, faults)] of every script in RESETS, and of a bare *RST anywhere in the source."""
    def one(item):
        name, how = item
        with tempfile.TemporaryDirectory() as tmp:
            if isinstance(how, list):
                at = how.index("--dry-run") + 1
                args = [NOWAIT] + how[:at] + ["--outdir", tmp] + how[at:]
            else:
                args = [NOWAIT.split("runpy.run_path(")[0].replace("sys.argv = sys.argv[1:]; ", "") + "U = u.DryRunUPL; " + how, tmp]
            r = subprocess.run([sys.executable, "-X", "utf8", "-c"] + args, cwd=ROOT, capture_output=True, encoding="utf-8",
                               env=dict(os.environ, PYTHONPATH=ROOT))
        sent = re.findall(r"^\s*->\s+(\S.*?)\s*$", r.stdout + r.stderr, re.M)
        return name, reset_faults(sent) + (["error: " + r.stderr[-300:]] if "Traceback" in r.stderr else [])
    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(one, RESETS.items()))
    files = subprocess.run(["git", "grep", "-lE", r"(write|send|setc|w|_w|cmd)\(.*[\"']\*RST", "--", "*.py", ":!emulator"], cwd=ROOT,
                           capture_output=True, encoding="utf-8").stdout.split()
    return out + [("no bare *RST", [f for f in files if f != "webui/live.py"])]        # live.py does the same by its own means


def multitone_level(vin, vmax):
    """(rms, highest peak on the way) of analog_test's 17 tones, on a stand-in that peaks at 3.1 x rms like the real one."""
    sys.path[:0] = [ROOT, os.path.join(ROOT, "plugins", "analog")]
    import types
    import analog_test
    v1, on, peaks = [0.0], [True], []

    class Rig:
        args = types.SimpleNamespace(vmax=vmax, lowd=False)
        log = staticmethod(lambda *a: None)

        def setc(self, c, **k):
            if c.startswith("OUTP:SEL"):
                on[0] = "OFF" not in c
            if c.startswith("SOUR:VOLT1 "):
                v1[0] = float(c.split()[1])
            if on[0]:
                peaks.append(v1[0] * 17 ** 0.5 * 3.1)
            return True

        def q(self, c):
            return "%.6g V" % (v1[0] * 17 ** 0.5 * 3.1 if on[0] else 0)
    analog_test.AnalogSource(Rig()).multitone([100.0 * k for k in range(1, 18)], vin)
    return v1[0] * 17 ** 0.5, max(peaks)


def main():
    bad = 0
    for vin, vmax, want in ((0.5, 8, 0.5), (0.005, 8, 0.005), (5, 8, 8 * 2 ** 0.5 / 3.1), (2, 2, 2 * 2 ** 0.5 / 3.1)):
        rms, peak = multitone_level(vin, vmax)
        ok = abs(rms / want - 1) < 1e-3 and peak <= vmax * 2 ** 0.5 * 1.001
        bad += not ok
        print("%-4s multitone  --vin %g --vmax %g: %.4g V rms, peak %.4g V" % ("ok" if ok else "FAIL", vin, vmax, rms, peak))
    for name, faults in resets():
        bad += bool(faults)
        print("%-4s reset, %-13s %s" % ("FAIL" if faults else "ok", name, faults or ""))
    for test in ("check", "imd", "multitone"):
        code, sent, err = run(NOWAIT, test)
        kinds = {c for c in sent if c.startswith("SOUR:FUNC") and "SIN" not in c}
        loud = too_loud(sent, VIN)
        ok = code == 0 and kinds and not loud
        bad += not ok
        print("%-4s %-10s %s %s" % ("ok" if ok else "FAIL", test, ", ".join(sorted(kinds)), loud[:3] or err[-300:]))
    code, sent, err = run(BROKEN, "imd")        # a crash with two tones on: the UPL then refuses SOUR:VOLT
    end = [c for c in sent if c != "*OPC?"][-7:]
    ok = code != 0 and "made-up fault" in err and end[:5] == ["OUTP:SEL OFF", "SOUR:FUNC SIN", "SOUR:VOLT 1e-20 V", "OUTP:SEL CH2Is1", "OUTP ON"]
    bad += not ok
    print("%-4s %-10s %s" % ("ok" if ok else "FAIL", "crash", "muted" if ok else (code, end, err[-300:])))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
