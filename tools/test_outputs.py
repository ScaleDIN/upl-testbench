"""analog_test.py must never put more than --vin on the outputs:  python tools/test_outputs.py

Follows the commands of a dry run the way the firmware does: each kind of signal starts at a level of its own (seen in the
firmware emulator, 2026-12-29), so the outputs have to be off until the wanted level is set.
"""
import os
import re
import subprocess
import sys
import tempfile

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
            level[kind] = float(m[2]) * (tones if m[1] == "1" else 1)
        if level and on and key and level[kind] > limit * 1.001:
            out.append((c, level[kind]))
    return out


def run(code, test):
    """(exit code, commands, error text) of a dry run."""
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, "plugins/analog/analog_test.py", "--dry-run", "--vin", str(VIN),
                            "--outdir", tmp, test], cwd=ROOT, capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONPATH=ROOT))
    return r.returncode, re.findall(r"^\s*->\s+(\S.*?)\s*$", r.stdout, re.M), r.stderr


def main():
    bad = 0
    for test in ("check", "imd", "multitone"):
        code, sent, err = run(NOWAIT, test)
        # the multitone is raised to the total the UPL reports, which a dry run makes up
        if test == "multitone":
            sent = sent[:next((i for i, c in enumerate(sent) if c == "SOUR:VOLT:TOT?"), len(sent))]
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
