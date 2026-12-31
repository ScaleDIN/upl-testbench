"""Live control: the UPL as a hands-on instrument, for the page /live.

One thread owns the instrument. It keeps the link open, sends only the settings that changed, and measures round after
round: meters, spectrum, waveform, frequency response or level sweep. The page asks for news with a long poll.

  GET  /api/live/poll?v=&f=&h=   waits up to 10 s for something newer than version v, frame f, reading h
  POST /api/live/connect         {port, keep}   port "sim" = the simulator (simupl.py)
  POST /api/live/disconnect
  POST /api/live/set             {setting: value, ...}
  POST /api/live/run             {on} or {single: true}
  POST /api/live/panic           generator off, measuring off
  POST /api/live/reset           send every setting again (after using the console or the front panel)
  POST /api/live/unlatch         reset the analyzer's THD+N floor
  POST /api/live/scpi            {cmd}
  POST /api/live/save            {label}: the data on the screen as a normal results folder

Safety: the outputs are off during the reset, and the generator is muted before they come on, and stays so until it is switched on here; its level is held below
`gmax`; the outputs are off while the kind of signal changes, because the firmware then goes to 1 V by itself; the waveform
is only triggered when there is a signal, since the UPL would otherwise wait for ever and stop answering.
"""
import collections
import math
import os
import queue
import sys
import threading
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MUTE = {"analog": "1e-20 V", "digital": "0 FS"}
STATE_FILE = "C:\\UPL\\USER\\UPLLIVE.SCO"
RANGES = (0.018, 0.03, 0.06, 0.1, 0.18, 0.3, 0.6, 1, 1.8, 3, 6, 10, 18, 30, 60, 100)
UNWATCHED_S = 120                # measuring stops when no page has asked for news this long

# name: (default, choices) or (default, lowest, highest)
SPEC = {
    "mode": ("meters", ("meters", "spectrum", "scope", "response", "level")),
    # generator
    "gon": (False, (False, True)),
    "gtype": ("analog", ("analog", "digital")),
    "gsig": ("sine", ("sine", "lowdist", "smpte", "ccif", "noise")),
    "gfreq": (1000.0, 2.0, 110000.0),
    "gvolt": (0.1, 0.0, 20.0),
    "gmax": (2.0, 0.001, 20.0),
    "gdb": (-20.0, -140.0, 0.0),
    "gout": ("bal", ("bal", "unb")),
    "gimp": ("R200", ("R10", "R200", "R600")),
    "gch": ("both", ("both", "1", "2")),
    "gfs": (48000, (44100, 48000, 88200, 96000)),
    "gbits": (24, (16, 20, 24)),
    # analyzer
    "ain": ("bal", ("bal", "loop")),
    "aband": ("A22", ("A22", "A100")),
    "aimp": ("R200K", ("R200K", "R600", "R300")),
    "alow": ("float", ("float", "ground")),
    "arange": ("auto", ("auto",) + RANGES),
    "afilt": ("none", ("none", "a", "carm", "lp20")),
    # pages
    "mthdn": (True, (False, True)),
    "mthd": (False, (False, True)),
    "mdc": (False, (False, True)),
    "fsize": ("S4K", ("S512", "S1K", "S2K", "S4K", "S8K")),
    "fwin": ("BLAC", ("BLAC", "HANN", "FLAT", "RECT")),
    "fzoom": (1, (1, 2, 4, 8, 16)),
    "fcent": (1000.0, 10.0, 100000.0),
    "fch": ("both", ("1", "2", "both")),
    "wdur": (5.0, 0.1, 150.0),
    "wslope": ("RIS", ("RIS", "FALL")),
    "rstart": (20.0, 2.0, 100000.0),
    "rstop": (20000.0, 3.0, 110000.0),
    "rpoints": (31, 2, 200),
    "rfast": (False, (False, True)),
    "rthdn": (True, (False, True)),
    "lstart": (0.01, 1e-5, 20.0),
    "lstop": (1.0, 1e-5, 20.0),
    "dstart": (-60.0, -140.0, 0.0),
    "dstop": (0.0, -140.0, 0.0),
    "lpoints": (15, 2, 100),
}
NAMES = {"RMS": "level", "THDN": "THD+N", "THD": "THD", "MDIS": "SMPTE", "DFD": "CCIF d2", "DC": "DC"}
FILTERABLE = ("RMS", "THDN")


def clean(patch):
    """The settings in patch that make sense -> (good ones, complaints)."""
    good, bad = {}, []
    for k, v in patch.items():
        spec = SPEC.get(k)
        if not spec:
            bad.append("unknown setting %s" % k)
            continue
        if isinstance(spec[1], tuple):
            hit = [c for c in spec[1] if c == v and isinstance(c, bool) == isinstance(v, bool)]
            if hit:
                good[k] = hit[0]
            else:
                bad.append("%s can't be %r" % (k, v))
            continue
        try:
            v = float(v)
            if not math.isfinite(v):
                raise ValueError
        except (TypeError, ValueError):
            bad.append("%s must be a number" % k)
            continue
        v = min(max(v, spec[1]), spec[2])
        good[k] = int(round(v)) if isinstance(spec[0], int) else v
    return good, bad


def generator_plan(s, b1):
    """The generator's commands for settings s, in order: [(key, command, slow)]. A command is only sent when it differs
    from the last one sent under its key; HARD keys switch the outputs off first and make everything after them due again."""
    dig, on = s["gtype"] == "digital", s["gon"]
    sig = s["gsig"] if on else "sine"
    out = []
    if dig:
        out += [("dai", "CONF:DAI " + ("HRM" if s["gfs"] > 55000 else "BRM"), True), ("inst", "INST D48", True),
                ("feed", "SOUR:DIG:FEED ADAT", False), ("fs", "OUTP:SAMP:MODE F%d" % (s["gfs"] // 1000), True),
                ("bits", "OUTP:AUD %d" % s["gbits"], False), ("sour2", "SOUR2:FUNC OFF", True)]
    else:
        out += [("inst", "INST A25", True), ("otype", "OUTP:TYPE " + ("UNB" if s["gout"] == "unb" else "BAL"), True)]
        if s["gout"] == "bal":
            out.append(("oimp", "OUTP:IMP " + s["gimp"], True))
    fn = {"smpte": "MDIS", "ccif": "DFD", "noise": "RAND"}.get(sig, "SIN")
    out.append(("func", "SOUR:FUNC " + fn, True))
    if fn == "SIN":
        if b1 and not dig:
            out.append(("lowd", "SOUR:LOWD " + ("ON" if sig == "lowdist" else "OFF"), True))
        out.append(("freq", "SOUR:FREQ %.4f HZ" % s["gfreq"], False))
    elif fn == "MDIS":
        out += [("freq", "SOUR:FREQ 7000 HZ", False), ("freq2", "SOUR:FREQ2 60 HZ", False), ("ratio", "SOUR:VOLT:RAT 4", False)]
    elif fn == "DFD":
        mean = 19000 if dig and s["gfs"] < 48000 else 19500        # the digital generator refuses 20 kHz at 44.1k
        out += [("diff", "SOUR:FREQ:DIFF 1000 HZ", False), ("mean", "SOUR:FREQ:MEAN %d HZ" % mean, False)]
    else:
        out.append(("dom", "SOUR:RAND:DOM TIME", False))
    out.append(("volt", "SOUR:VOLT%s %s" % ("" if fn == "SIN" else ":TOT", level_text(s) if on else MUTE[s["gtype"]]), False))
    out.append(("osel", "OUTP:SEL " + {"both": "CH2Is1", "1": "CH1", "2": "CH2"}[s["gch"]], False))
    return out


HARD = ("dai", "inst", "fs", "otype", "func")


def level_text(s):
    if s["gtype"] == "digital":
        return "%.6g FS" % 10 ** (s["gdb"] / 20)
    return "%.6g V" % min(s["gvolt"], s["gmax"])


def analyzer_plan(s):
    r = s["arange"]
    # the internal loop has no ground or impedance setting: the UPL refuses them there (-200, live 2026-12-31)
    front = [] if s["ain"] == "loop" else [("ilow", "INP:LOW " + ("GRO" if s["alow"] == "ground" else "FLO"), False),
                                           ("iimp", "INP:IMP " + s["aimp"], False)]
    return [("inst2", "INST2 " + s["aband"], True), ("itype", "INP:TYPE " + ("GEN2" if s["ain"] == "loop" else "BAL"), True),
            ("isel", "INP:SEL CH2Is1", True)] + front + [
            ("range", "SENS:VOLT:RANG:AUTO ON" if r == "auto" else "SENS:VOLT:RANG %g V" % r, False),
            ("s2", "SENS2:FUNC 'OFF'", False), ("s3", "SENS3:FUNC 'FREQ'", False)]


class Refused(Exception):
    """Something to tell the user; the link is fine."""


class Changed(Exception):
    """A setting changed in the middle of a sweep, or it was stopped."""


class Engine:
    def __init__(self, busy=lambda: False, sim_speed=1.0):
        self.busy, self.sim_speed = busy, sim_speed    # busy(): a test script is using the UPL
        self.cv = threading.Condition(threading.RLock())
        self.s = {k: v[0] for k, v in SPEC.items()}
        self.port, self.sim, self.idn, self.opt = "", False, "", []
        self.state = "off"                             # off | connecting | on | closing | stuck
        self.running = False
        self.now = ""                                  # what it is doing
        self.msg, self.msgkind = "", ""
        self.v, self.fno, self.hno = 1, 0, 0           # a page starts at version 0, so the first poll is answered at once
        self.frame, self.frames = None, {}             # the newest, and the newest of each kind
        self.hist = collections.deque(maxlen=1800)
        self.log = collections.deque(maxlen=300)
        self.jobs = queue.Queue()
        self.dirty = self.stop = False
        self.seen = time.time()
        self.u = self.rig = None
        self.sent = {}                                 # key -> the command last sent, see generator_plan
        self.refused = {}                              # key -> (command, error) of settings the UPL doesn't take
        self.filt = self.fed = None                    # the filter routed now (None: not known); what the trace pages were set to
        self.axis = None
        self.thread = None
        self.dark = False

    # ------------------------------------------------------------ called by the web server
    def holds_upl(self):
        return self.state != "off" and not self.sim

    def snapshot(self, v, f, h, wait=10.0):
        """News for a page that has seen version v, frame f and reading h."""
        end = time.time() + wait
        with self.cv:
            self.seen = time.time()
            if v > self.v:                             # from before a restart of the server
                v = f = h = 0
            while self.v <= v and time.time() < end:
                self.cv.wait(max(0.01, end - time.time()))
            self.seen = time.time()
            return {"v": self.v, "f": self.fno, "h": self.hno, "state": self.state, "sim": self.sim, "port": self.port,
                    "idn": self.idn, "opt": self.opt, "running": self.running, "now": self.now, "msg": self.msg,
                    "msgkind": self.msgkind, "s": dict(self.s), "log": list(self.log)[-60:],
                    "frame": self.frame if self.fno > f else None,
                    "hist": [r for r in self.hist if r["n"] > h]}

    def handle(self, what, body):
        """One POST -> (status, answer)."""
        if what == "connect":
            return self._connect(str(body.get("port") or ""), body.get("keep") is not False)
        if what == "set":
            good, bad = clean(body)
            self._fresh()
            self._change(good)
            return (400, {"error": "; ".join(bad)}) if bad else (200, {"ok": True})
        if what == "save":
            return self.save(str(body.get("label") or "live"))
        if self.state not in ("on", "stuck"):
            return 409, {"error": "not connected"}
        if what == "disconnect":
            self.running = False
            self.jobs.put(("close", None))
        elif self.state == "stuck":
            return 409, {"error": "the UPL doesn't answer; disconnect, then connect again"}
        elif what == "run":
            self._fresh()
            if body.get("single"):
                self.running = False
                self.jobs.put(("single", None))
            else:
                self.running = body.get("on") is True
                self.stop = not self.running
        elif what == "panic":
            self.running = False
            self._change({"gon": False})
        elif what in ("reset", "unlatch"):
            self.jobs.put((what, None))
        elif what == "scpi":
            return self._console(str(body.get("cmd") or "").strip())
        else:
            return 404, {"error": "not found"}
        self._news()
        return 200, {"ok": True}

    def close(self, wait=20.0):
        """The server stops: mute the generator, put the setup back, let go of the UPL."""
        t = self.thread
        if t and t.is_alive():
            self.running = False
            self.jobs.put(("close", None))
            t.join(wait)

    def _news(self):
        with self.cv:
            self.v += 1
            self.cv.notify_all()

    def say(self, text, kind=""):
        self.msg, self.msgkind = text, kind
        self._news()

    def _fresh(self):
        """An error from before doesn't stay when something is changed or started, unless it still holds."""
        if self.state == "on" and self.msgkind == "bad" and not self.refused:
            self.msg, self.msgkind = "", ""

    def doing(self, text):
        if text != self.now:
            self.now = text
            self._news()

    def _change(self, new):
        with self.cv:
            s = dict(self.s, **new)
            limited = ""
            if "gvolt" in new and s["gvolt"] > s["gmax"]:
                s["gvolt"] = s["gmax"]
                limited = "Level held at the highest allowed level, %g V" % s["gmax"]
            elif "gmax" in new:
                s["gvolt"] = min(s["gvolt"], s["gmax"])
            if new.get("gtype") and new["gtype"] != self.s["gtype"]:
                s["gon"] = False                       # another connector: never switch on by itself
            if new.get("gtype") == "digital" and s["gsig"] == "lowdist":
                s["gsig"] = "sine"
            if s["gtype"] == "digital" and s["ain"] == "loop":
                s["ain"] = "bal"                       # the UPL has no inside connection for it (111, live 2026-12-31)
                limited = "The inside connection only works with the analog generator: the input is now the XLR sockets"
            if s != self.s:
                self.s, self.dirty = s, True
            if limited:
                self.msg, self.msgkind = limited, "warn"
        self._news()

    def _connect(self, port, keep):
        with self.cv:
            if self.state != "off":
                return 409, {"error": "already connected"}
            sim = port == "sim"
            if not port:
                return 400, {"error": "choose a connection first"}
            if not sim and self.busy():
                return 409, {"error": "a test is running; wait until it has finished"}
            self.state, self.port, self.sim, self.keep = "connecting", port, sim, keep
            self.running = self.stop = False
            self.s["gon"] = False
            self.idn, self.opt, self.msg, self.msgkind = "", [], "", ""
            self.refused = {}
            self.hist.clear()
            self.frame, self.frames = None, {}
            self.jobs = queue.Queue()
            self.thread = threading.Thread(target=self._main, daemon=True)
        self._news()
        self.thread.start()
        return 200, {"ok": True}

    def _console(self, cmd):
        if not cmd:
            return 400, {"error": "empty"}
        up = cmd.upper()
        if "DIAG" in up and not ("?" in up or "SERN" in up):
            return 400, {"error": "DIAG commands can change the calibration, so only queries are sent"}
        box = queue.Queue()
        self.jobs.put(("scpi", (cmd, box)))
        self._news()
        try:
            return 200, box.get(timeout=60)
        except queue.Empty:
            return 504, {"error": "the UPL is still busy with a measurement"}

    # ------------------------------------------------------------ the instrument thread
    def _main(self):
        try:
            self._open()
        except Exception as e:                         # noqa: BLE001 -- shown on the page
            self._drop("Can't connect: %s%s" % (e, ". The UPL's outputs were left off (its OUTPUT OFF key)" if self.dark else ""))
            return
        while True:
            try:
                if self._turn():
                    return
            except Changed:
                pass
            except Refused as e:
                self.running = False
                self.say(str(e), "bad")
            except Exception as e:                     # noqa: BLE001 -- a lost link, or a reply that makes no sense
                self.running = False
                self._recover(e)

    def _turn(self):
        """One job, or one measurement. True when the link is closed."""
        try:
            what, arg = self.jobs.get(timeout=0 if (self.running or self.dirty) else 0.25)
        except queue.Empty:
            what, arg = None, None
        if what == "close":
            self._close()
            return True
        if self.state == "stuck":
            return False
        if what == "scpi":
            self._scpi(*arg)
            return False
        if what == "reset":
            self.sent, self.rig.func_cur, self.dirty = {}, None, True
            self.say("Every setting was sent again")
        if self.dirty:
            self._apply()
        if what == "unlatch":
            self._unlatch()
        elif what == "single":
            self._measure()
        elif self.running:
            if time.time() - self.seen > UNWATCHED_S:
                self.running = False
                self.say("Measuring stopped: no page was open", "warn")
            else:
                self._measure()
        if not self.running:
            self.doing("")
        return False

    def _open(self):
        import rig as rig_mod
        import upl_capture
        self.doing("Connecting")
        if self.sim:
            from simupl import SimUPL
            u = SimUPL(self.sim_speed)
        else:
            u = upl_capture.connect(self.port, timeout=10.0)
        self.u, self.go_local = u, upl_capture.go_local
        self.rig = _rig_class(rig_mod)(self, u)
        self.sent, self.filt, self.fed, self.axis = {}, None, None, None
        self.dark = False                              # True while the outputs are held off
        q, w = self.rig.q, self.rig.w
        idn = q("*IDN?")
        if "UPL" not in idn:
            raise ValueError("this doesn't look like a UPL: %r" % idn)
        self.idn = idn
        self.opt = [o.split("(")[0] for o in q("*OPT?").replace(" ", "").split(",") if o.startswith("B")]
        w("*CLS")
        self.saved = False
        if self.keep:
            self.doing("Saving the UPL's own setup")
            self.saved = self.rig.setc("MMEM:STOR:STAT 2,'%s'" % STATE_FILE, slow=True)
            if not self.saved:
                self.say("The UPL's own setup could not be saved, so it won't come back when you disconnect", "warn")
        self.doing("Setting up")
        # *RST sets the generator to 0.5 V but leaves the OUTPUT OFF key alone, so the outputs only come on again when the
        # UPL itself says that it is muted. One command at a time: some USB serial adapters garble what is sent while the UPL is busy
        self._sure("OUTP OFF", "OUTP?", lambda r: r.strip().upper() in ("OFF", "0"))
        self.dark = True
        self._sure("*RST")
        self._sure("SOUR:VOLT 1e-20 V", "SOUR:VOLT?", lambda r: (_number(r) if _number(r) is not None else 1) < 1e-6)
        self._sure("OUTP ON")
        self.dark = False
        self.sent = {}
        self.rig.setc("FORM ASC")
        try:
            self._apply()
        except Refused as e:                           # muted, and usable with other settings
            self.say(str(e), "bad")
        self.state = "on"
        self.now = ""
        self._news()

    def _sure(self, cmd, ask=None, good=None):
        """A command that has to arrive: checked, read back when `ask` is given, and sent once more if need be."""
        for _ in range(2):
            if self.rig.setc(cmd, slow=True, quiet=True):
                if not ask or good(self.rig.q(ask)):
                    return
            else:
                self.rig.rejected.pop()
        raise ValueError("the UPL didn't take %s" % cmd)

    def _apply(self):
        """Send what changed. The outputs are off while the kind of signal changes."""
        with self.cv:
            s, self.dirty = dict(self.s), False
        self.doing("Setting up")
        if s["gtype"] == "digital" and "B29" not in self.opt and not ("B2" in self.opt and s["gfs"] <= 55000):
            raise Refused("The digital generator needs option UPL-B2 (up to 48 kHz) or UPL-B29 (up to 96 kHz)")
        gen, ana = generator_plan(s, "B1" in self.opt), analyzer_plan(s)
        if s["gsig"] == "lowdist" and "B1" not in self.opt:
            self.say("This UPL has no low distortion generator (UPL-B1): the standard one is used", "warn")
        hard = [k for k, c, _ in gen if k in HARD and self.sent.get(k) != c]
        if s["gtype"] == "analog" and str(self.sent.get("dai", "")).endswith("HRM"):
            gen.insert(0, ("dai", "CONF:DAI BRM", True))
        if hard:
            self.rig.setc("OUTP:SEL OFF", slow=True)
            for k in [k for k, _, _ in generator_plan(s, True)] + ["osel", "volt", "freq", "lowd"]:
                if k not in HARD:
                    self.sent.pop(k, None)
        self._send(gen)
        if "inst" in hard or "dai" in hard or self.sent.get("inst2") != ana[0][1]:
            for k, _, _ in ana:                        # nothing survives a change of instrument
                self.sent.pop(k, None)
            self.rig.func_cur = None
        if s["ain"] == "loop":
            for k in ("ilow", "iimp"):                 # sent again when the front inputs come back
                self.sent.pop(k, None)
        self._send(ana)
        now = {k: c for k, c, _ in gen + ana}
        self.refused = {k: v for k, v in self.refused.items() if now.get(k) == v[0]}
        if self.refused:
            self.say("The UPL refused: " + "; ".join("%s (%s)" % (c, e.replace('"', "").split(";")[0])
                                                     for c, e in list(self.refused.values())[:3]), "bad")
        elif self.msg.startswith("The UPL refused:"):
            self.say("")
        self._news()

    def _send(self, plan):
        for k, c, slow in plan:
            if self.sent.get(k) == c:
                continue
            if self.rig.setc(c, slow=slow, quiet=True):
                self.refused.pop(k, None)
            else:
                self.refused[k] = self.rig.rejected.pop()
            self.sent[k] = c                           # a refused one isn't sent again until it changes

    def _func(self, name):
        """Select a measurement function, with the filter. The UPL keeps a filter for each function (seen live
        2026-12-31), so after a change it is always set again, also to none."""
        new = name != self.rig.func_cur
        self.rig.func(name)
        self._ok()
        if name not in FILTERABLE:
            self.filt = None
            return
        want = self.s["afilt"]
        if new:
            self.filt = None
        if self.filt == want:
            return
        self.rig.setc("SENS:FILT OFF")
        for c in {"a": ("SENS:FILT1:AWE ON",), "carm": ("SENS:FILT1:CARM ON",),
                  "lp20": ("SENS:UFIL1:LPAS ON", "SENS:UFIL1:PASS 20000 HZ", "SENS:FILT1:UFIL1 ON")}.get(want, ()):
            if not self.rig.setc(c, quiet=True):
                self.rig.rejected.pop()
                self.say("The UPL refused this filter with these settings", "warn")
        self.filt = want

    def _check(self):
        """Called between the steps of a sweep."""
        if self.dirty or self.stop or not self.jobs.empty():
            raise Changed

    def _ok(self):
        """A refused setting would give a reading of something else, so stop there."""
        bad, self.rig.rejected[:] = list(self.rig.rejected), []
        if bad:
            self.rig.func_cur = self.fed = None
            raise Refused("The UPL refused " + "; ".join("%s (%s)" % x for x in bad[:2]))

    def _trig(self, seconds=None):
        """Measure once and wait for the end."""
        self.rig.u.set_timeout(max(10.0, seconds or 0))
        try:
            self.rig.w("INIT:CONT OFF;*WAI")
            self.rig.q("*OPC?")
        finally:
            self.rig.u.set_timeout(10.0)

    def _read(self, name):
        """One function's reading on both channels: volts, or dB."""
        from rig import ratio_db
        self._func(name)
        self._trig(30)
        (a, ua), (b, ub) = self.rig.read12()
        return [a, b] if name in ("RMS", "DC") else [ratio_db(a, ua), ratio_db(b, ub)]

    def _measure(self):
        self.stop = False
        t = time.time()
        frame = getattr(self, "_do_" + self.s["mode"])()
        if frame:
            self._show(frame, time.time() - t)
        if self.s["mode"] in ("response", "level"):
            self.running = False                       # one sweep; a changed setting starts it again

    def _show(self, frame, took=None):
        with self.cv:
            self.fno += 1
            frame = dict(frame, kind=self.s["mode"], n=self.fno, t=time.time(), took=took,
                         set={k: self.s[k] for k in ("gon", "gtype", "gsig", "gfreq", "gvolt", "gdb", "gfs", "aband", "afilt", "ain")})
            self.frame = self.frames[frame["kind"]] = frame
        self._news()

    # ------------------------------------------------------------ the pages
    def _do_meters(self):
        s = self.s
        self.doing("Reading the meters")
        r = {"RMS": self._read("RMS")}
        r["FREQ"] = [_number(self.rig.q("SENS3:DATA?")), _number(self.rig.q("SENS3:DATA2?"))]
        fns = [f for f, on in (("THDN", s["mthdn"]), ("THD", s["mthd"]), ("DC", s["mdc"])) if on]
        if s["gon"] and s["gsig"] in ("smpte", "ccif"):
            fns = ["MDIS" if s["gsig"] == "smpte" else "DFD"] + [f for f in fns if f == "DC"]
        elif s["gon"] and s["gsig"] == "noise":
            fns = [f for f in fns if f == "DC"]
        for f in fns:
            self._check()
            r[f] = self._read(f)
        with self.cv:
            self.hno += 1
            self.hist.append(dict(r, n=self.hno, t=time.time()))
        return {"r": r}

    def _pages(self, sel, axis=None):
        """A trace of more than 1024 values comes in blocks. Without the *OPC? the next TRAC? can still give the old block."""
        from upl_capture import parse_values
        x, y = [], []
        for blk in range(8):
            self.rig.w("DISP:TRAC:IND %d" % blk)
            self.rig.q("*OPC?")
            try:
                got = parse_values(self.rig.q("TRAC? " + sel), sel)
                if axis is None:
                    x += parse_values(self.rig.q("TRAC? LIST1"), "LIST1")
            except ValueError:
                break
            y += got
            if len(got) < 1024:
                break
        self.rig.w("DISP:TRAC:IND 0")
        if not y:
            raise Refused(self._why_empty())
        x = axis or x
        n = min(len(x), len(y))
        return x[:n], y[:n]

    def _why_empty(self):
        """No values in a trace. Too much signal for a fixed range does that, and sets the voltage bit (live 2026-12-31)."""
        r, status = self.s["arange"], _number(self.rig.q("STAT:QUES:COND?"))
        if r != "auto" and status is not None and int(status) & 1:
            return "The signal is too high for the %g V range. Choose a higher range, or Automatic" % r
        return "The UPL gave an empty trace"

    def _traces(self, key, channels):
        """The channels of the last measurement on one x axis, which is only read again when `key` changed."""
        axis = self.axis[1] if self.axis and self.axis[0] == key else None
        ys = {}
        for ch in channels:
            try:
                axis2, ys[ch] = self._pages("TRAC" + ch, axis)
            except Refused:
                if not ys:
                    raise
                self.say("The UPL gave no trace for channel %s, so only channel %s is shown" % (ch, "".join(ys)), "warn")
                continue
            if axis is None:
                axis = axis2
                self.axis = (key, axis)
        n = min(len(axis), *(len(y) for y in ys.values()))
        return axis[:n], {c: [float("%.5g" % v) for v in y[:n]] for c, y in ys.items()}

    def _feeds(self, extra):
        """Commands of the spectrum and waveform pages, sent when they changed or the function did."""
        key = (self.rig.func_cur,) + tuple(extra)
        if self.fed != key:
            for c in extra + ["DISP:TRAC:FEED 'SENS:DATA'", "DISP:TRAC2:FEED 'SENS:DATA2'"]:
                self.rig.setc(c)
            self._ok()
            self.fed = key

    def _do_spectrum(self):
        s = self.s
        if self.rig.func_cur != "FFT":
            self.fed = None
        self.rig.func("FFT")
        self._ok()
        self.filt = None
        cmds = ["SENS:FILT OFF", "CALC:TRAN:FREQ:FFT " + s["fsize"], "CALC:TRAN:FREQ:WIND " + s["fwin"], "CALC:TRAN:FREQ:ZOOM %d" % s["fzoom"]]
        if s["fzoom"] > 1:
            cmds.append("CALC:TRAN:FREQ:CENT %g HZ" % s["fcent"])
        self._feeds(cmds)
        self.doing("Measuring the spectrum")
        self._trig(60)
        self.doing("Reading the spectrum")
        x, ys = self._traces(("fft", s["aband"]) + tuple(cmds), ("1", "2") if s["fch"] == "both" else (s["fch"],))
        return {"x0": x[0], "x1": x[-1], "nx": len(x), "y": ys, "size": s["fsize"], "zoom": s["fzoom"], "win": s["fwin"]}

    def _do_scope(self):
        s = self.s
        level = self._read("RMS")[0]                   # no signal = no trigger, and then the UPL waits for ever
        if not level or level < 1e-3:
            raise Refused("The waveform needs a signal of at least 1 mV on input 1 to start: %s now"
                          % ("nothing" if not level else "%.3g mV" % (level * 1000)))
        fs = 307200.0 if s["aband"] == "A100" else 48000.0
        dur = min(s["wdur"] / 1000, 7400 / fs)
        self.fed = None
        self.rig.func("WAV")
        self._ok()
        self.filt = None
        self._feeds(["SENS:FUNC:MMOD STAN", "SENS:SMO:APER N1", "SENS:WAV:DUR %.6f S" % dur, "TRIG:LEV 0 V", "TRIG:SLOP " + s["wslope"]])
        self.doing("Waiting for the trigger")
        try:
            self._trig(10 + 2 * dur)
        except TimeoutError:
            self._stuck("The signal went away while the UPL waited for its trigger, and now it doesn't answer. Press STOP on its "
                        "front panel, then disconnect and connect again")
            raise Changed
        x, ys = self._traces(("wav", s["aband"], dur), ("1", "2"))
        return {"x0": x[0], "x1": x[-1], "nx": len(x), "y": ys}

    def _need_tone(self):
        s = self.s
        if not s["gon"]:
            raise Refused("Switch the generator on first: this measurement steps its frequency or level")
        if s["gsig"] not in ("sine", "lowdist"):
            raise Refused("This measurement needs a sine: choose it at Signal")

    def _step(self, key, cmd):
        """One step of the generator, remembered so that _apply() puts the user's setting back."""
        self.sent.pop(key, None)
        ok = self.rig.setc(cmd, quiet=True)
        if not ok:
            self.rig.rejected.pop()
        return ok

    def _do_response(self):
        s = dict(self.s)
        self._need_tone()
        dig = s["gtype"] == "digital"
        low = 10.0 if s["gsig"] == "lowdist" and "B1" in self.opt else 2.0
        top = 110000.0 if low == 10.0 and not dig else 0.45 * s["gfs"] if dig else 21750.0
        top = min(top, 110000.0 if s["aband"] == "A100" else 21900.0)
        a, b = max(low, min(s["rstart"], s["rstop"])), min(top, max(s["rstart"], s["rstop"]))
        if a >= b:
            raise Refused("With these settings the range is %g Hz to %g Hz" % (low, top))
        n = s["rpoints"]
        xs = [a * (b / a) ** (i / (n - 1)) for i in range(n)]
        fns = ["RMS"] + (["THDN"] if s["rthdn"] else [])
        d = {"x": [], "y": {f: [[], []] for f in fns}, "total": n, "sweep": "freq",
             "clipped": "" if b >= max(s["rstart"], s["rstop"]) - 1 else "stops at %g Hz: the %s goes no higher" % (
                 b, "digital generator" if dig else "22 kHz analyzer" if s["aband"] == "A22" and low == 10.0 else "generator or analyzer")}
        try:
            if s["rfast"]:
                self._native(xs, fns, d)
            else:
                for i, f in enumerate(xs):
                    self._check()
                    self.doing("Response: point %d of %d, %s" % (i + 1, n, _hz(f)))
                    if not self._step("freq", "SOUR:FREQ %.4f HZ" % f):
                        continue
                    self._settle(f)
                    got = [self._read(fn) for fn in fns]
                    d["x"].append(f)
                    for fn, v in zip(fns, got):
                        for ch in (0, 1):
                            d["y"][fn][ch].append(v[ch])
                    if i + 1 < n:
                        self._show(d)
        finally:
            self._restore("freq")
        return dict(d, done=True)

    def _native(self, xs, fns, d):
        from rig import ratio_db
        for fn in fns:
            self._check()
            self.doing("The UPL sweeps by itself (%s); this can't be interrupted" % NAMES[fn])
            self._func(fn)
            self.fed = None
            out = self.rig.sweep(xs, None)
            self._ok()
            self.sent.pop("freq", None)
            d["x"] = [r[0] for r in out]
            d["y"][fn] = [[v if fn == "RMS" else ratio_db(v, u) for v, u in (r[ch] for r in out)] for ch in (1, 2)]
            self._show(d)

    def _do_level(self):
        s = dict(self.s)
        self._need_tone()
        dig = s["gtype"] == "digital"
        n = s["lpoints"]
        if dig:
            a, b = sorted((s["dstart"], s["dstop"]))
            xs = [a + (b - a) * i / (n - 1) for i in range(n)]
        else:
            a, b = sorted((s["lstart"], s["lstop"]))
            if b > s["gmax"]:
                raise Refused("The sweep goes to %g V, above the highest allowed level of %g V" % (b, s["gmax"]))
            xs = [a * (b / a) ** (i / (n - 1)) for i in range(n)] if b > a else [a]
        d = {"x": [], "y": {"RMS": [[], []], "THDN": [[], []]}, "total": n, "sweep": "dbfs" if dig else "volt", "clipped": ""}
        try:
            for i, v in enumerate(xs):
                self._check()
                self.doing("Level sweep: point %d of %d, %s" % (i + 1, n, "%.1f dBFS" % v if dig else "%.4g V" % v))
                if not self._step("volt", "SOUR:VOLT " + ("%.6g FS" % 10 ** (v / 20) if dig else "%.6g V" % v)):
                    raise Refused("The UPL refused %.4g %s" % (v, "dBFS" if dig else "V"))
                self._settle(s["gfreq"])
                got = {fn: self._read(fn) for fn in ("RMS", "THDN")}
                d["x"].append(v)
                for fn in got:
                    for ch in (0, 1):
                        d["y"][fn][ch].append(got[fn][ch])
                if i + 1 < n:
                    self._show(d)
        finally:
            self._restore("volt")
        if max((t for ch in d["y"]["THDN"] for t in ch[-3:] if t is not None), default=-200) > -40:
            self._unlatch()                            # it clipped, which spoils later THD+N readings
        return dict(d, done=True)

    def _restore(self, key):
        """The user's own frequency or level again after a sweep (or mute, if the generator was switched off)."""
        if self.state == "on" and not self.dirty:
            self._send([p for p in generator_plan(self.s, "B1" in self.opt) if p[0] == key])
        else:
            self.sent.pop(key, None)

    def _settle(self, f):
        if not self.sim:
            time.sleep(0.15 + min(0.5, 3 / f))

    def _unlatch(self):
        """A clipped signal can leave the analyzer's THD+N floor 6 dB too high, also after *RST. A 31-point frequency
        sweep puts it right (rig.Rig.unlatch, found live 2026-09-25)."""
        s = self.s
        if not s["gon"] or s["gsig"] not in ("sine", "lowdist"):
            raise Refused("Resetting the THD+N floor needs the generator on, with a sine")
        self.doing("Resetting the THD+N floor of the analyzer")
        self._step("volt", "SOUR:VOLT " + ("0.3 FS" if s["gtype"] == "digital" and s["gdb"] > -10 else
                                           level_text(s) if s["gtype"] == "digital" else "%.6g V" % min(s["gvolt"], s["gmax"], 0.1)))
        try:
            self._func("RMS")
            self.fed = None
            self.rig.sweep([20.0 * 1000 ** (i / 30) for i in range(31)], None)
            self.sent.pop("freq", None)
        finally:
            self._restore("volt")
            self._restore("freq")
        self.say("THD+N floor of the analyzer reset")

    def _scpi(self, cmd, box):
        try:
            if "?" in cmd:
                try:
                    reply = self.u.query(cmd)
                except TimeoutError:
                    self.u.drain(0.5)
                    reply = "(no answer: the UPL doesn't know this query)"
            else:
                self.u.write(cmd)
                self.rig.q("*OPC?")
                reply = ""
            err = self.rig.q("SYST:ERR?")
            self._note(cmd, reply)
            self.fed, self.rig.func_cur = None, None
            box.put({"reply": reply, "error": "" if err.startswith("0") else err})
        except Exception as e:
            box.put({"reply": "", "error": str(e)})
            raise

    def _note(self, cmd, reply=""):
        self.log.append([time.time(), cmd, reply if len(reply) < 200 else reply[:80] + " ... (%d characters)" % len(reply)])

    # ------------------------------------------------------------ the end
    def _recover(self, e):
        """After an error: is the UPL still there?"""
        for _ in range(2):
            try:
                self.u.drain(1.0)
                if "UPL" in self.u.query("*IDN?"):
                    self.sent, self.rig.func_cur, self.fed, self.filt, self.dirty = {}, None, None, None, True
                    self.say("Measuring stopped: %s" % e, "bad")
                    return
            except Exception:                          # noqa: BLE001
                pass
        self._stuck("The UPL doesn't answer any more (%s). Check the cable and the UPL's screen, then disconnect and connect again. "
                    "The generator may still be on" % e)

    def _stuck(self, text):
        self.running, self.state, self.now = False, "stuck", ""
        self.say(text, "bad")

    def _close(self):
        stuck, self.state = self.state == "stuck", "closing"
        self.doing("Disconnecting")
        kept = ""
        try:
            if not stuck:
                self.rig.setc("OUTP:SEL OFF", slow=True)
                self.rig.setc("SOUR:FUNC SIN", slow=True)
                self.rig.setc("SOUR:VOLT " + MUTE[self.s["gtype"]])
                if str(self.sent.get("dai", "")).endswith("HRM"):
                    self.rig.setc("CONF:DAI BRM", slow=True)
                self.rig.setc("OUTP:SEL CH2Is1")
                if self.saved:
                    self.doing("Putting the UPL's own setup back")
                    self.u.set_timeout(30)
                    ok = self.rig.setc("MMEM:LOAD:STAT 2,'%s'" % STATE_FILE, slow=True)
                    if ok:
                        self.rig.setc("MMEM:DEL '%s'" % STATE_FILE, slow=True)
                    kept = "; the UPL has its own setup back" if ok else "; its setup is still in " + STATE_FILE
                else:
                    kept = "; the generator is off"
                self.go_local(self.u)
        except Exception as e:                         # noqa: BLE001
            kept = ", but the last commands failed (%s): look at the UPL's screen" % e
        self._drop("Disconnected" + kept, "bad" if "failed" in kept else "")

    def _drop(self, text, kind="bad"):
        try:
            self.u.close()
        except Exception:                              # noqa: BLE001 -- maybe never opened
            pass
        self.u = self.rig = None
        self.running, self.s["gon"], self.now = False, False, ""
        self.state = "off"
        self.say(text, kind)

    # ------------------------------------------------------------ saving
    def save(self, label):
        """The data of the open page as a results folder, like a test makes."""
        with self.cv:
            mode, f, hist, idn, sim = self.s["mode"], self.frames.get(self.s["mode"]), list(self.hist), self.idn, self.sim
        if not f or (mode == "meters" and not hist):
            return 409, {"error": "there is nothing measured on this page yet"}
        from report import Run
        run = Run("live", label=("simulated_" if sim else "") + label, title="Live control: " + mode, argv=[], console=False)
        with SAVE_LOCK, run:
            g = f["set"]
            run.info("Instrument", idn)
            run.info("Generator", "off" if not g["gon"] else "%s, %s, %s" % (
                g["gtype"], g["gsig"], "%g V" % g["gvolt"] if g["gtype"] == "analog" else "%g dBFS at %d Hz" % (g["gdb"], g["gfs"])))
            run.info("Analyzer", "%s, filter %s%s" % ("22 kHz" if g["aband"] == "A22" else "100 kHz", g["afilt"],
                                                      ", internal loopback" if g["ain"] == "loop" else ""))
            if sim:
                run.note("Made with the simulator: these are not measurements.", warn=True)
            line = _write(run, mode, f, hist)
            run.headline = ("Simulated: " if sim else "") + line
        rel = os.path.relpath(run.dir, os.path.join(ROOT, "results")).replace(os.sep, "/")
        return 200, {"ok": True, "href": rel + "/report.html", "headline": run.headline}


SAVE_LOCK = threading.Lock()                           # matplotlib draws one report at a time


def _db(v):
    return 20 * math.log10(v) if v and v > 0 else float("nan")


def _hz(f):
    return "%.4g kHz" % (f / 1000) if f >= 1000 else "%.4g Hz" % f


def _write(run, mode, f, hist):
    """Fill the report -> its one-line result."""
    both = lambda v, spec: "/".join("n/a" if x is None or x != x else spec % x for x in v)
    if mode == "meters":
        keys = [k for k in ("RMS", "FREQ", "THDN", "THD", "MDIS", "DFD", "DC") if any(k in r for r in hist)]
        t0 = hist[0]["t"]
        rows = [[round(r["t"] - t0, 3)] + [r.get(k, [None, None])[c] for k in keys for c in (0, 1)] for r in hist]
        run.csv("meters.csv", ["time_s"] + ["%s_ch%d" % (k, c) for k in keys for c in (1, 2)], rows)
        xs = [r[0] for r in rows]
        for k in keys:
            i = 1 + 2 * keys.index(k)
            ys = [[_db(r[i + c]) if k == "RMS" else r[i + c] for r in rows] for c in (0, 1)]
            ys = [[float("nan") if v is None else v for v in y] for y in ys]
            unit = {"RMS": "dBV", "FREQ": "Hz", "DC": "V"}.get(k, "dB")
            run.plot(k.lower(), [("channel 1", xs, ys[0]), ("channel 2", xs, ys[1])], title=NAMES.get(k, "frequency"),
                     xlabel="Time (s)", ylabel=unit, markers=len(rows) < 60)
        last = hist[-1]
        out = "%s V" % both(last["RMS"], "%.4g")
        for k in ("THDN", "THD", "MDIS", "DFD"):
            if k in last:
                out += ", %s %s dB" % (NAMES[k], both(last[k], "%.1f"))
        return out + ", %d readings" % len(hist)
    if mode in ("spectrum", "scope"):
        n = f["nx"]
        xs = [f["x0"] + (f["x1"] - f["x0"]) * i / max(1, n - 1) for i in range(n)]
        chans = sorted(f["y"])
        spec = mode == "spectrum"
        run.csv(mode + ".csv", ["frequency_Hz" if spec else "time_s"] + ["ch%s_V" % c for c in chans], list(zip(xs, *(f["y"][c] for c in chans))))
        run.plot(mode, [("channel " + c, xs if spec else [x * 1000 for x in xs], [_db(v) for v in f["y"][c]] if spec else f["y"][c]) for c in chans],
                 xlabel="Frequency (Hz)" if spec else "Time (ms)", ylabel="Level (dBV)" if spec else "Volts", logx=spec and f["zoom"] == 1, markers=False)
        if spec:
            i = max(range(1, n), key=lambda i: f["y"][chans[0]][i])
            return "Spectrum, %d lines, highest %s at %.1f dBV" % (n, _hz(xs[i]), _db(f["y"][chans[0]][i]))
        return "Waveform, %.4g ms, %s V peak" % ((f["x1"] - f["x0"]) * 1000, both([max(map(abs, f["y"][c])) for c in chans], "%.4g"))
    unit = {"freq": "frequency_Hz", "volt": "generator_V", "dbfs": "generator_dBFS"}[f["sweep"]]
    fns = [k for k in f["y"] if f["y"][k][0]]
    run.csv(mode + ".csv", [unit] + ["%s_ch%d_%s" % (k, c, "V" if k == "RMS" else "dB") for k in fns for c in (1, 2)],
            list(zip(f["x"], *(f["y"][k][c] for k in fns for c in (0, 1)))))
    lab = {"freq": "Frequency (Hz)", "volt": "Generator (V)", "dbfs": "Generator (dBFS)"}[f["sweep"]]
    for k in fns:
        ys = [[_db(v) if k == "RMS" else float("nan") if v is None else v for v in f["y"][k][c]] for c in (0, 1)]
        run.plot(k.lower(), [("channel 1", f["x"], ys[0]), ("channel 2", f["x"], ys[1])], title=NAMES[k], xlabel=lab,
                 ylabel="dBV" if k == "RMS" else "dB", logx=f["sweep"] == "freq")
    lv = [_db(v) for v in f["y"]["RMS"][0] if v]
    th = [v for v in f["y"].get("THDN", [[]])[0] if v is not None]
    part = "" if f.get("done") else "unfinished, "
    if mode == "response":
        return "Response %s to %s, %sspread %.2f dB" % (_hz(f["x"][0]), _hz(f["x"][-1]), part, max(lv) - min(lv) if lv else 0) + (
            ", worst THD+N %.1f dB (channel 1)" % max(th) if th else "")
    return "Level sweep, %s%d points" % (part, len(f["x"])) + (", best THD+N %.1f dB (channel 1)" % min(th) if th else "")


def _number(reply):
    from rig import parse
    return parse(reply)[0]


def _rig_class(rig_mod):
    class LiveRig(rig_mod.Rig):
        """rig.py's Rig (checked settings, function changes, the UPL's own sweep) for the engine: a missing reply is an error
        here instead of an empty answer, and every command goes to the log on the page."""

        def __init__(self, eng, u):
            super().__init__(u, lambda *m: None, SimpleNamespace(settle=0.2, timeout=10.0, stepped=False))
            self.eng = eng
            self.src = SimpleNamespace(tone=lambda f, level, ch: f, name="live", tracks=True)   # the engine sets the level

        def q(self, cmd):
            r = self.u.query(cmd)
            if cmd not in ("*OPC?", "SYST:ERR?") or (cmd == "SYST:ERR?" and not r.startswith("0")):
                self.eng._note(cmd, r)
            return r

        def w(self, cmd):
            self.eng._note(cmd)
            self.u.write(cmd)

        def setc(self, cmd, slow=False, quiet=False):
            self.eng._note(cmd)
            return super().setc(cmd, slow, quiet)
    return LiveRig
