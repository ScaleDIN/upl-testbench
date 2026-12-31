#!/usr/bin/env python3
"""Logs the UPL's own distortion while it warms up, to catch a fault that goes away by itself.

    1. Let the UPL cool down, switched off. Disconnect everything from its generator outputs.
    2. python tools/thd_warmup.py --port GPIB0::20::INSTR
    3. Switch the UPL on. The script waits for it, then measures once a minute for two hours.

Why: on 2026-12-24 the UPL read -95 dB THD at 5 V, and two hours later, left on, -121 dB (CLAUDE.md).

Two suspects: a part that needs warming up, or a relay contact that switching cleans. So for the first hour (--still)
only 5 V balanced is read and nothing is switched after the set-up; then the three points below take turns, which switches relays:
if the distortion clears in the first hour, it is warm-up; if it clears when the switching starts, a contact.

Measured in the internal loopback (INP:TYPE GEN2), 1 kHz, low distortion generator if fitted:
    bal5    5 V balanced        output amplifiers V1 and V2 at 2.5 V each
    unb2.5  2.5 V unbalanced    V1 at the same 2.5 V, but half the voltage at the relays and the analyzer
    bal2    2 V balanced        reference: was clean even while 5 V was not
Both analyzer channels are read at the same time. They share the generator's amplifiers but have separate inputs, so
distortion in one channel only comes from that channel's path, not from the amplifiers.
The outputs carry up to 5 V all the time. Ctrl-C ends the run early, between two readings, and still writes the
report. The setup on the UPL is saved first and put back at the end.
"""
import argparse
import csv
import ctypes
import math
import os
import signal
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from report import Run, add_output_args                                    # noqa: E402
from upl_capture import DryRunUPL, connect, go_local, preserve_state, reset_upl       # noqa: E402

POINTS = (("bal5", "BAL", 5.0), ("unb2.5", "UNB", 2.5), ("bal2", "BAL", 2.0))
LABEL = {"bal5": "5 V balanced", "unb2.5": "2.5 V unbalanced", "bal2": "2 V balanced"}
BAD = -105.0          # dB: between the faulty reading (-95) and the healthy ones (-118 or lower)
HEADER = ["minutes", "clock", "phase", "point", "ch1_V", "ch2_V", "ch1_THD_dB", "ch2_THD_dB"]


class FakeUPL(DryRunUPL):
    """--dry-run: a bad contact in analyzer 1's input, cured by the second change to balanced. Time is simulated, nothing is waited for."""
    now, clicks = 0.0, 0

    def __init__(self):
        super().__init__(echo=False)
        self.out, self.volt, self.func = "UNB", 0.0, "RMS"

    def write(self, cmd):
        super().write(cmd)
        for key, attr in (("OUTP:TYPE ", "out"), ("SENS1:FUNC ", "func")):
            if cmd.startswith(key):
                new = cmd[len(key):].strip("'")
                self.clicks += attr == "out" and new == "BAL" and self.out != "BAL"
                setattr(self, attr, new)
        if cmd.startswith("SOUR:VOLT "):
            self.volt = float(cmd.split()[1])

    def _reply(self, cmd):
        if cmd in ("SENS2:DATA?", "SENS2:DATA2?"):
            return f"{self.volt} V"
        if cmd == "SENS:DATA2?":
            return "-121.0 DB"
        if cmd == "SENS:DATA?":
            if self.func == "RMS":
                return f"{self.volt} V"
            return "-95.3 DB" if self.out == "BAL" and self.volt > 3 and self.clicks < 2 else "-121.5 DB"
        return super()._reply(cmd)


def value(reply):
    v = float(reply.split()[0])
    return math.nan if v > 1e30 or v <= -200 else v


def send(upl, *cmds):
    for c in cmds:
        upl.write(c)
        upl.query("*OPC?")
        e = upl.query("SYST:ERR?")
        if not e.startswith("0,"):
            print(f"  rejected: {c}  {e}", flush=True)


def read(upl):
    upl.write("INIT:CONT OFF;*WAI")
    upl.query("*OPC?")
    return value(upl.query("SENS:DATA?")), value(upl.query("SENS:DATA2?"))


def setup(upl, out, volt, settle):
    send(upl, f"OUTP:TYPE {out}", f"SOUR:VOLT {volt} V")
    time.sleep(settle)
    read(upl)                                   # the first reading after a change doesn't count


def measure(upl, volt, n):
    """[level 1, level 2, median THD 1, median THD 2]. Changes no setting, so no relay switches."""
    readings = [read(upl) for _ in range(n)]
    levels = [value(upl.query(q)) for q in ("SENS2:DATA?", "SENS2:DATA2?")]     # input level, measured along with the THD
    thd = []
    for ch, level in enumerate(levels):
        v = [x[ch] for x in readings if not math.isnan(x[ch])]
        ok = v and not math.isnan(level) and abs(level / volt - 1) < 0.05
        if not ok:
            print(f"  {volt} V: no valid reading on analyzer {ch + 1} (level {level})", flush=True)
        thd.append(statistics.median(v) if ok else math.nan)
    return levels + thd


def wait_for(port, minutes):
    """Connect, trying until the UPL answers. Returns (upl, had to wait)."""
    end, waited = time.time() + minutes * 60, False
    while True:
        try:
            return connect(port, timeout=30), waited
        except Exception as e:                          # noqa: BLE001 -- off, or still booting
            if time.time() > end:
                raise SystemExit(f"The UPL didn't answer on {port} within {minutes:g} minutes: {e}")
            if not waited:
                print(f"No answer on {port} yet. Switch the UPL on now; I'll keep trying. ({e})", flush=True)
            waited = True
            time.sleep(3)


def verdict(rows):
    """What the log says, in plain sentences."""
    out, bad = [], {}
    for name, *_ in POINTS:
        for ch in (1, 2):
            s = [(r[0], r[5 + ch]) for r in rows if r[3] == name and not math.isnan(r[5 + ch])]
            what = f"{LABEL[name]}, analyzer {ch}"
            if not s:
                out.append(f"{what}: no valid readings.")
                continue
            b, worst = [t for t, v in s if v > BAD], max(v for _, v in s)
            bad[name, ch] = bool(b)
            if not b:
                out.append(f"{what}: clean throughout (worst {worst:.1f} dB).")
                continue
            flips = sum((s[i][1] > BAD) != (s[i - 1][1] > BAD) for i in range(1, len(s)))
            how = ("the whole time" if len(b) == len(s) else
                   f"until {b[-1]:.0f} min, clean after that" if s[0][1] > BAD and flips == 1 else
                   f"in {len(b)} of {len(s)} readings, first at {b[0]:.0f} min and last at {b[-1]:.0f} min: comes and goes")
            out.append(f"{what}: DISTORTED {how} (worst {worst:.1f} dB).")
    if bad and not any(bad.values()):
        return out + ["The fault didn't appear in this run."]
    one, two = bad.get(("bal5", 1)), bad.get(("bal5", 2))
    if one and two:
        out.append("Both analyzer channels see it: that points to the generator (amplifiers V1/V2 or relays K101 to K105), which they share.")
    elif (one or two) and None not in (one, two):
        out.append(f"Only analyzer {1 if one else 2} sees it: that points to its own path (its input relays, or the relays of the generator output feeding it), "
                   "not to the generator's amplifiers.")
    worst = lambda r: max((v for v in r[6:8] if not math.isnan(v)), default=math.nan)
    still, moved = ([worst(r) > BAD for r in rows if r[3] == "bal5" and r[2] == ph and not math.isnan(worst(r))] for ph in ("still", "switching"))
    if any(still) and not still[-1]:
        out.append("It cleared while nothing was switched: that points to warm-up, not to a relay contact.")
    elif still and still[-1] and len(moved) > 1:
        out.append("It stayed when the relays started switching, so switching them once didn't cure it." if any(moved[1:]) else     # moved[0]: before the first change
                   "It was there until the relays started switching, and gone after that: that points to a relay contact.")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="COM7", help="GPIB0::20::INSTR or a COM port (default COM7)")
    p.add_argument("--minutes", type=float, default=120, help="how long to log (default 120)")
    p.add_argument("--still", type=float, default=60, help="minutes at the start without switching anything (default 60)")
    p.add_argument("--every", type=float, default=60, help="seconds from one round to the next (default 60; a round takes about 15)")
    p.add_argument("--readings", type=int, default=3, help="THD readings per point, the median counts (default 3)")
    p.add_argument("--wait", type=float, default=720, help="minutes to wait for the UPL to be switched on (default 720)")
    p.add_argument("--dry-run", action="store_true", help="no UPL: simulated fault, simulated time")
    add_output_args(p, "coldstart")
    a = p.parse_args()

    stop = []
    if not os.environ.get("UPL_STOP_FILE"):            # the web page stops scripts its own way (graceful_stop.py)
        def on_ctrl_c(*_):
            if stop:
                raise KeyboardInterrupt
            stop.append(1)
            print("\nStopping after this reading (Ctrl-C again to stop at once, which can hang the UPL)...", flush=True)
    if a.dry_run:
        upl, waited = FakeUPL(), True
    else:
        if os.name == "nt":                             # keep the PC from going to sleep during the run
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
        upl, waited = wait_for(a.port, a.wait)
    if not os.environ.get("UPL_STOP_FILE"):
        signal.signal(signal.SIGINT, on_ctrl_c)

    t0, rows, misses = time.time(), [], 0
    clock = (lambda: upl.now) if a.dry_run else (lambda: time.time() - t0)
    label = "dryrun_" + a.label if a.dry_run else a.label
    try:
        with Run("thd_warmup", label=label, outdir=a.outdir, title="UPL distortion while warming up") as rep:
            rep.info("Instrument", upl.query("*IDN?"))
            rep.info("Minute 0", time.strftime("%Y-%m-%d %H:%M:%S") + (", the UPL's first answer after switching on" if waited else
                     ", but the UPL WAS ALREADY ON: this is not a cold start"))
            if not waited:
                print("NOTE: the UPL was already on, so this is not a cold start.", flush=True)
            live = open(rep.path("readings.csv"), "w", newline="", encoding="utf8")     # written as it goes: a crash loses nothing
            log = csv.writer(live)
            log.writerow(HEADER)
            rep.add_file("readings.csv", "every point, with its time since minute 0")
            with preserve_state(upl):
                reset_upl(upl)
                send(upl, "INST2 A22", "INP:SEL CH2I", "INP:TYPE GEN2", "SOUR:FUNC SIN", "SOUR:FREQ 1000 HZ",
                     "SENS1:FUNC 'THD'", "SENS:FUNC:MMOD DALL", "SENS:FUNC:DMOD PREC", "SENS:UNIT DB",
                     "SENS2:FUNC 'RMS'")                     # after *RST it is the peak value
                b1 = "B1" in upl.query("*OPT?").split("(")[0]
                if b1:
                    send(upl, "SOUR:LOWD ON")
                setup(upl, "BAL", 5.0, 0 if a.dry_run else 1)
                now_at = "bal5"
                rep.info("No switching until", f"minute {min(a.still, a.minutes):g}")
                rep.info("Generator", "low distortion generator (B1)" if b1 else "standard generator")
                try:
                    while clock() < a.minutes * 60 and not stop:
                        start = clock()
                        phase = "still" if start < a.still * 60 else "switching"
                        if phase == "switching" and (not rows or rows[-1][2] == "still"):
                            print("Now switching between the three points.", flush=True)
                        try:
                            line = []
                            for name, out, volt in POINTS[:1] if phase == "still" else POINTS:
                                t = clock()
                                if name != now_at:
                                    now_at = None
                                    setup(upl, out, volt, 0 if a.dry_run else 0.5)
                                    now_at = name
                                got = measure(upl, volt, a.readings)
                                rows.append([round(t / 60, 2), time.strftime("%H:%M:%S"), phase, name, *got])
                                log.writerow(rows[-1])
                                live.flush()
                                line.append(f"{LABEL[name]} {got[2]:7.1f} /{got[3]:7.1f}{' !' if any(v > BAD for v in got[2:]) else '  '}")
                                if stop:
                                    break
                            print(f"{start / 60:6.1f} min   " + "   ".join(line), flush=True)
                            misses = 0
                        except TimeoutError as e:
                            misses += 1
                            print(f"{clock() / 60:6.1f} min   no reply ({e}), miss {misses} of 3", flush=True)
                            if misses == 3:
                                raise
                            upl.drain(2)
                        if a.dry_run:
                            upl.now += a.every
                        while not a.dry_run and not stop and clock() < start + a.every:
                            time.sleep(0.2)
                finally:
                    live.close()
                    lines = verdict(rows)
                    print("\n" + "\n".join(lines), flush=True)
                    rep.text("\n".join(lines), title="Result")
                    rep.plot("thd_vs_time", [(f"{LABEL[n]}, analyzer {c}", [r[0] for r in rows if r[3] == n], [r[5 + c] for r in rows if r[3] == n])
                                             for n, *_ in POINTS for c in (1, 2)],
                             title="THD while warming up", xlabel="Minutes since the UPL answered", ylabel="THD (dB)", hlines=[(BAD, "above this: distorted")])
                    rep.table(HEADER, rows, title="Readings", max_rows=400)
                    if clock() < a.minutes * 60:
                        rep.note(f"Ended after {clock() / 60:.0f} of {a.minutes:g} minutes.")
                    if misses < 3:
                        send(upl, "SOUR:VOLT 1e-20 V")
            go_local(upl)
    finally:
        upl.close()


if __name__ == "__main__":
    main()
