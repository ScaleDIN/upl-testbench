"""Tests of the Live control page's engine (webui/live.py) against its simulator:  python tools/test_live.py

Besides right numbers, the safety rules: no level on the outputs unless the generator is on, outputs off while the kind of
signal changes, and no waveform without a signal. With --port it runs the same measurements on another UPL link, for example the
firmware emulator (socket://localhost:5025); then only refused commands and missing answers count as errors.
"""
import argparse
import math
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "webui")]
import live  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print("%-4s %s%s" % ("ok" if ok else "FAIL", name, "" if ok and not detail else ": %s" % (detail,)), flush=True)


class Bench:
    def __init__(self, port="sim", patience=15):
        self.e, self.patience = live.Engine(sim_speed=0), patience
        self.commands = []                      # everything sent, unlike the page's log
        note = self.e._note
        self.e._note = lambda cmd, reply="": (self.commands.append((cmd, reply)), note(cmd, reply))
        self.do("connect", port=port)
        self.wait(lambda: self.e.state != "connecting")

    def do(self, what, **body):
        return self.e.handle(what, body)

    def wait(self, cond):
        end = time.time() + self.patience
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.01)
        return False

    def idle(self):
        return self.wait(lambda: self.e.jobs.empty() and not self.e.dirty and not self.e.running and not self.e.now)

    def set(self, **s):
        r = self.do("set", **s)
        self.idle()
        return r

    def one(self, **s):
        """Change settings, measure once, give the finished frame (or None and the message)."""
        self.set(**s)
        n = self.e.fno
        self.e.msg = ""
        self.do("run", single=True)
        self.wait(lambda: self.e.msgkind == "bad" and self.e.msg or self.e.fno > n and (
            self.e.s["mode"] not in ("response", "level") or self.e.frame.get("done")))
        self.idle()
        return self.e.frame if self.e.fno > n else None

    def sim_outputs(self):
        """Replay what was sent: [(outputs on, level, function)] after every command."""
        key, on, level, fn, out = True, True, {"SIN": 0.5}, "SIN", []
        for cmd in self.e.u.sent if self.e.u else self.sent:
            if cmd == "*RST":
                on, level, fn = True, {"SIN": 0.5}, "SIN"
            m = re.match(r"SOUR:FUNC (\w+)", cmd)
            if m:
                fn = m.group(1)
                level.setdefault(fn, 1.0)
                if fn != "SIN":
                    level[fn] = 1.0
            m = re.match(r"SOUR:VOLT(:TOT)? ([-\d.e+]+)", cmd)
            if m:
                level[fn] = float(m.group(2))
            m = re.match(r"OUTP:SEL (\w+)", cmd)
            if m:
                on = m.group(1) != "OFF"
            if cmd in ("OUTP ON", "OUTP OFF"):          # the OUTPUT OFF key, which *RST doesn't touch
                key = cmd == "OUTP ON"
            out.append((cmd, on and key, level[fn], fn))
        return out


def close(a, b, tol):
    return a is not None and abs(a - b) <= tol


def simulated():
    t = time.time()
    fresh = live.Engine().snapshot(0, 0, 0, wait=3.0)
    check("a new page gets the settings at once", time.time() - t < 1 and fresh["s"]["mode"] == "meters")
    b = Bench()
    e = b.e
    check("connect", e.state == "on" and "B1" in e.opt, e.msg)
    b.idle()

    f = b.one(mode="meters")
    check("generator off: no tone", f and f["r"]["RMS"][0] < 1e-3 and f["r"]["FREQ"][0] is None, f and f["r"])
    b.set(gon=True, gvolt=0.5, gfreq=1000, mthd=True, mdc=True)
    r = b.one()["r"]
    check("level through the preamp", close(r["RMS"][0], 1.0, 0.001) and close(r["RMS"][1], 0.985, 0.001), r["RMS"])
    check("frequency", close(r["FREQ"][0], 1000, 0.1), r["FREQ"])
    check("THD below THD+N", r["THD"][0] < r["THDN"][0] < -90, (r["THD"], r["THDN"]))
    noisy = r["THDN"][0]
    check("A-weighting lowers THD+N", b.one(afilt="a")["r"]["THDN"][0] < noisy)
    check("a filter is routed again after THD", b.commands[-1] and sum(c == "SENS:FILT1:AWE ON" for c, _ in b.commands) >= 2)
    b.set(gfreq=100)
    check("A-weighting at 100 Hz", close(b.one(mthd=False, mdc=False)["r"]["RMS"][0], 0.11, 0.01))
    b.set(afilt="none")                         # the UPL would bring the filter back with the function
    peak = max(b.one(mode="spectrum", fsize="S8K")["y"]["1"])
    check("the spectrum isn't filtered", peak > 0.9, peak)
    r = b.one(mode="meters")["r"]
    check("a filter switched off stays off", close(r["RMS"][0], 1.0, 0.01), r["RMS"])
    b.set(gfreq=1000)
    r = b.one(ain="loop")["r"]
    check("loopback shows the generator itself", close(r["RMS"][0], 0.5, 0.0005) and r["THDN"][0] < noisy, r)
    e.msgkind = ""
    b.set(aband="A100", alow="ground")          # all of it is sent again; the loop has no ground or impedance setting
    check("nothing refused on the loop", e.msgkind != "bad", e.msg)
    b.set(ain="bal")
    check("the ground setting arrives when the inputs come back", e.u.s.get("INP:LOW") == "GRO" and e.u.s.get("INP:IMP") == "R200K",
          (e.u.s.get("INP:LOW"), e.u.s.get("INP:IMP")))
    b.set(alow="float", aband="A22")

    f = b.one(mode="spectrum", fsize="S8K", fch="both")
    y = f["y"]["1"]
    i = y.index(max(y))
    fx = f["x0"] + (f["x1"] - f["x0"]) * i / (f["nx"] - 1)
    check("spectrum: 3744 lines, tone where it belongs", f["nx"] == 3744 and close(fx, 1000, 6) and close(max(y), 1.0, 0.1), (f["nx"], fx, max(y)))
    f = b.one(fsize="S8K", fzoom=8, fcent=1000)
    check("zoomed spectrum", f["x0"] < 1000 < f["x1"] and f["x1"] - f["x0"] < 6000, (f["x0"], f["x1"]))
    b.set(fzoom=1)

    f = b.one(arange=0.3)
    check("signal above a fixed range is explained", f is None and "too high for the 0.3 V range" in e.msg, e.msg)
    b.set(arange=3)
    check("the message goes when the range is changed", e.msg == "" and b.one() is not None, e.msg)
    b.set(arange="auto")

    f = b.one(mode="scope", wdur=5)
    check("waveform starts at a rising edge", abs(f["y"]["1"][0]) < 0.02 < f["y"]["1"][2] and close(max(f["y"]["1"]), math.sqrt(2), 0.02), f["y"]["1"][:3])
    n = len(b.commands)
    b.set(gon=False)
    f = b.one()
    check("no waveform without a signal", f is None and "signal" in e.msg and not any("'WAV'" in c for c, _ in b.commands[n:]), e.msg)

    f = b.one(mode="response")
    check("no sweep with the generator off", f is None and "generator" in e.msg, e.msg)
    f = b.one(gon=True, rstart=20, rstop=20000, rpoints=11, gsig="lowdist")
    slow = f["y"]["RMS"][0]
    check("response, step by step", len(slow) == 11 and close(20 * math.log10(slow[0] / slow[5]), -0.37, 0.05), slow[:2])
    f = b.one(rfast=True)
    check("the UPL's own sweep gives the same", all(close(p, q, 0.002) for p, q in zip(slow, f["y"]["RMS"][0])) and f["y"]["THDN"][0][3] < -80)
    f = b.one(rstop=50000)
    check("the 22 kHz analyzer limits the sweep", f["x"][-1] < 22000 and "22 kHz" in f["clipped"], f["clipped"])
    b.set(rfast=False, rstop=20000)
    check("frequency put back after a sweep", "SOUR:FREQ 1000.0000 HZ" == [c for c in e.u.sent if c.startswith("SOUR:FREQ ")][-1])

    f = b.one(mode="level", lstart=0.01, lstop=5, lpoints=9)
    check("a sweep above the highest level is refused", f is None and "2 V" in e.msg, e.msg)
    f = b.one(gmax=8, lstop=6)
    check("level sweep finds the clipping", f["y"]["THDN"][0][-1] > -40 and min(f["y"]["THDN"][0]) < -85, f["y"]["THDN"][0])
    check("THD+N floor reset after clipping", "reset" in e.msg, e.msg)
    check("level put back after the sweep", [c for c in e.u.sent if c.startswith("SOUR:VOLT ")][-1] == "SOUR:VOLT 0.5 V")

    b.set(gmax=0.3)
    check("a lower limit lowers the level at once", e.s["gvolt"] == 0.3 and e.u.s["SOUR:VOLT"] == 0.3)
    b.set(gvolt=5)
    check("the level stays below the limit", e.u.s["SOUR:VOLT"] == 0.3, e.msg)
    for sig, key in (("smpte", "MDIS"), ("ccif", "DFD")):
        r = b.one(mode="meters", gsig=sig)["r"]
        check(sig + " distortion", r.get(key) and -130 < r[key][0] < -60, r)
    b.one(gsig="noise")
    b.set(ain="loop")
    b.set(gtype="digital")
    check("changing the output switches the generator off", e.s["gon"] is False)
    check("no inside connection with the digital generator", e.s["ain"] == "bal" and "XLR" in e.msg and not e.refused, (e.s["ain"], e.msg))
    b.set(ain="loop")
    check("nor afterwards", e.s["ain"] == "bal" and not e.refused, e.s["ain"])
    b.e.sent["range"], b.e.refused["range"] = "SENS:VOLT:RANG:AUTO ON", ("SENS:VOLT:RANG:AUTO ON", '-200,"Execution error"')
    b.set(gfreq=2000)
    check("a refusal stays while it holds", e.msg.startswith("The UPL refused: SENS:VOLT:RANG:AUTO ON"), e.msg)
    b.set(arange=1, gfreq=1000)
    check("and goes with its cause", e.msg == "" and not e.refused, e.msg)
    b.set(arange="auto")
    b.set(gon=True, gfs=96000, gsig="sine", gdb=0)
    r = b.one()["r"]
    check("digital generator, 0 dBFS", close(r["RMS"][0], 2.0, 0.01), r["RMS"])
    f = b.one(mode="level", dstart=-60, dstop=0, lpoints=7)
    check("level sweep in dBFS", close(f["y"]["RMS"][0][0], 0.002, 0.0002) and f["sweep"] == "dbfs", f["y"]["RMS"][0][0])

    check("a bad setting is refused", b.do("set", gsig="square")[0] == 400 and b.do("set", gvolt="nan")[0] == 400 and e.s["gsig"] == "sine")
    check("DIAG writes are refused", b.do("scpi", cmd="DIAG:DEV:DATA 5")[0] == 400)
    check("console", "UPL" in b.do("scpi", cmd="*IDN?")[1]["reply"] and "-113" in b.do("scpi", cmd="NONSENSE 1")[1]["error"])
    check("an unknown query keeps the link", "no answer" in b.do("scpi", cmd="NONSENSE?")[1]["reply"] and e.state == "on")

    b.set(mode="meters")
    b.do("run", on=True)
    h = e.hno
    check("runs on", b.wait(lambda: e.hno > h + 5))
    check("nothing refused in all this", e.msgkind != "bad" and not e.rig.rejected, e.msg)
    b.do("panic")
    b.idle()
    check("generator off", e.u.s["SOUR:VOLT"] == 0 and not e.running, e.u.s["SOUR:VOLT"])

    # nothing left that could hang: a signal that disappears between the check and the trigger
    b.set(gtype="analog", gsig="sine", mode="scope")
    b.set(gon=True)
    b.sent = e.u.sent
    e.u._wave = lambda: (_ for _ in ()).throw(TimeoutError("waiting"))
    b.do("run", single=True)
    check("a missed trigger is explained", b.wait(lambda: e.state == "stuck") and "STOP" in e.msg, e.msg)
    check("stuck: only disconnecting works", b.do("run", on=True)[0] == 409)
    b.do("disconnect")
    check("disconnect", b.wait(lambda: e.state == "off"), e.state)

    live_now, wrong = False, []
    for cmd, on, level, fn in b.sim_outputs():
        if cmd.startswith("SOUR:FUNC") and on:
            wrong.append(cmd)
    check("outputs off at every change of signal", not wrong, wrong)

    b = Bench()                                 # a clean end: muted, setup back
    b.set(gon=True, gsig="smpte")
    u = b.e.u
    b.e.close()
    end = [c for c in u.sent if c != "*OPC?" and c != "SYST:ERR?"][-7:]
    check("closing mutes and puts the setup back", b.e.state == "off" and "SOUR:VOLT 1e-20 V" in end and any("MMEM:LOAD" in c for c in end)
          and end.index("SOUR:VOLT 1e-20 V") < end.index("OUTP:SEL CH2Is1"), end)
    b.sent = u.sent
    start = u.sent.index("OUTP OFF")            # before *RST, which sets 0.5 V
    loud = [c for c, on, level, fn in b.sim_outputs()[start:] if on and level > 0.1001]
    check("never louder than set", start < u.sent.index("*RST") and not loud, loud[:3])

    a, z = u.sent.index("OUTP OFF"), u.sent.index("OUTP ON")
    alone = [c for i, c in enumerate(u.sent[a:z + 1], a) if not c.endswith("?") and u.sent[i + 1] != "*OPC?"]
    check("each step of the reset is waited for", not alone, alone)
    import simupl
    whole = simupl.SimUPL
    for name, times in (("once", 1), ("every time", 99)):       # a serial adapter that doubles a letter of the mute
        made, left = [], [times]

        class Garbling(whole):
            def __init__(self, *args):
                super().__init__(*args)
                made.append(self)

            def write(self, cmd):
                if cmd == "SOUR:VOLT 1e-20 V" and left[0]:
                    left[0] -= 1
                    cmd = "SOUR:VVOLT 1e-20 V"
                super().write(cmd)
        simupl.SimUPL = Garbling
        try:
            b = Bench()
        finally:
            simupl.SimUPL = whole
        s = made[0]
        if times == 1:
            check("a mute garbled once is sent again", b.e.state == "on" and s.out == "ON" and s.s["SOUR:VOLT"] < 1e-6, (b.e.state, b.e.msg))
            b.e.close()
        else:
            check("without the mute the outputs stay off", b.e.state == "off" and s.out == "OFF" and "left off" in b.e.msg, (b.e.state, s.out, b.e.msg))

    busy = live.Engine(busy=lambda: True)
    check("no connection while a test runs", busy.handle("connect", {"port": "COM1"})[0] == 409)


def lock():
    """The test runner leaves the UPL alone while live control has it. Nothing is started: the runner is a stand-in."""
    import server
    started, said = [], []

    class Runner:
        busy = staticmethod(lambda: False)
        start = staticmethod(lambda *a, **k: started.append(a) or True)

    class Page(server.Handler):
        def __init__(self):
            pass

        def _send(self, code, body, *a, **k):
            said.append((code, body))

    server.RUNNER, server._catalog_index = Runner, lambda: {"x": {"id": "x.py", "title": "x", "group": "", "spec": {"ok": True, "options": []}}}
    server.subprocess = None                    # a probe that got through would fail loudly
    page = Page()
    server.LIVE.state, server.LIVE.sim = "on", False
    page._start({"test": "x", "args": {}})
    page._probe({})
    check("tests and Probe wait while live control has the UPL", not started and said[0][0] == 409 and said[1][1]["ok"] is False, said)
    page._start({"test": "x", "args": {"dry_run": True}})
    check("a dry run may start", len(started) == 1)
    server.LIVE.sim = True
    page._start({"test": "x", "args": {}})
    check("the simulator doesn't hold the UPL", len(started) == 2)
    server.LIVE.state = "off"


def linked(port):
    """The same measurements over a real link; nothing here judges the values."""
    b = Bench(port, patience=30)
    e = b.e
    check("connect", e.state == "on", e.msg or e.idn)
    if e.state != "on":
        return
    b.idle()
    b.set(gon=True, gvolt=0.1)
    for name, s in (("meters", dict(mode="meters", mthdn=False)), ("meters, all", dict(mthdn=True, mthd=True, mdc=True, afilt="a")),
                    ("spectrum", dict(mode="spectrum", afilt="none", fsize="S2K")), ("zoom", dict(fzoom=4, fcent=2000)),
                    ("response", dict(mode="response", rpoints=4, rthdn=False)), ("own sweep", dict(rfast=True, rpoints=5)),
                    ("level", dict(mode="level", lpoints=3, lstop=0.5)), ("smpte", dict(mode="meters", gsig="smpte", mdc=False)),
                    ("ccif", dict(gsig="ccif")), ("noise", dict(gsig="noise")), ("loop, 100 kHz", dict(gsig="sine", ain="loop", aband="A100", mthdn=False, mthd=False))):
        t = time.time()
        e.msgkind = ""
        f = b.one(**s)
        got = "" if not f else str(f.get("r") or f.get("y"))[:110]
        check(name, f is not None and e.msgkind != "bad", "%.1f s  %s %s" % (time.time() - t, e.msg, got))
    b.do("disconnect")
    check("disconnect", b.wait(lambda: e.state == "off"), e.msg)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--port", help="a real link instead of the simulator")
    a = p.parse_args()
    if a.port:
        linked(a.port)
    else:
        simulated()
        lock()
    print("%d failed" % failed if failed else "All passed")
    sys.exit(bool(failed))
