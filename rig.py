"""rig.py - the measuring code the device tests share: the UPL set up and read with every command
checked, the signal sources (the UPL's digital generator, or this PC playing into a USB device), and
the spectrum analysis. dac_test.py uses it as it is; analog_test.py adds the analog generator.

Change it with care: every plugin that measures goes through it.
"""
import math
import os
import sys
import time

import numpy as np

from report import SERIES, is_na
from upl_capture import parse_values, read_fft, reset_upl

SENTINEL = 9e36

SPEC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dut_specs")
SPEC_KEYS = ("fullscale", "dc", "fr20k", "zout", "thdn", "snr", "dr", "imd", "xtalk", "linearity")


def load_spec(name):
    """--dut-spec: a JSON file of a DUT's published figures, printed under the
    matching result so the test itself stays DUT-agnostic. `name` is a path, or
    a bare name looked up as dut_specs/<name>.json. Every key is
    optional; see dut_specs/README.md for the format."""
    import json
    path = name if (os.sep in name or "/" in name or name.endswith(".json")) \
        else os.path.join(SPEC_DIR, name + ".json")
    with open(path, encoding="utf-8") as fp:
        spec = json.load(fp)
    unknown = set(spec) - set(SPEC_KEYS) - {"name", "notes"}
    if unknown:
        print(f"WARNING: {path}: unknown keys ignored: {sorted(unknown)}", file=sys.stderr)
    return spec


FS_MODES = {44100: "F44", 48000: "F48", 88200: "F88", 96000: "F96"}
BRM_MAX = 55000          # base rate mode clock limit; above it B29 needs high rate mode


# ---------------------------------------------------------------- helpers

def db(x, ref=1.0):
    if x is None or ref is None or x <= 0 or ref <= 0:
        return None
    return 20.0 * math.log10(x / ref)


def lin(dbfs):
    return 10.0 ** (dbfs / 20.0)


def fmt(x, spec="%.2f", none="  n/a"):
    return none if x is None else spec % x


def parse(reply):
    """'-106.44 DB' -> (-106.44, 'DB'). Sentinels -> (None, unit)."""
    s = reply.strip()
    if not s:
        return None, ""
    parts = s.split()
    try:
        v = float(parts[0].rstrip(","))
    except ValueError:
        return None, s
    unit = parts[1].upper() if len(parts) > 1 else ""
    if abs(v) > SENTINEL or v <= -239.0:
        return None, unit
    return v, unit


def ratio_db(v, unit):
    """THD / THD+N reply in dB whatever unit the UPL chose to display it in."""
    if v is None:
        return None
    if unit == "%":
        return db(v / 100.0)
    return v


def sinc_db(f, fs):
    x = math.pi * f / fs
    return 20.0 * math.log10(abs(math.sin(x) / x)) if x else 0.0


def geomspace(a, b, n):
    if n == 1:
        return [a]
    return [a * (b / a) ** (i / (n - 1)) for i in range(n)]


class Log:
    def __init__(self, path):
        self.fp = open(path, "a", encoding="utf-8") if path else None

    def __call__(self, *msg):
        line = " ".join(str(m) for m in msg)
        print(line)
        if self.fp:
            self.fp.write(line + "\n")
            self.fp.flush()


L_COL, R_COL = SERIES[0], SERIES[1]


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float("nan")
    return float("nan") if is_na(v) else v


def _dbv(v):
    v = _f(v)
    return 20 * math.log10(v) if v > 0 else float("nan")


def _groups(recs, *keys):
    """Records grouped by the values of `keys`, in first-seen order."""
    out = {}
    for r in recs:
        out.setdefault(tuple(r[k] for k in keys), []).append(r)
    return out


def _lr(recs, x, l, r, lab="", style=None):
    """An L (blue) and an R (orange) series from the same records."""
    style = style or {}
    xs = [_f(q[x]) for q in recs]
    return [(f"{lab}L", xs, [_f(q[l]) for q in recs], {"color": L_COL, **style}),
            (f"{lab}R", xs, [_f(q[r]) for q in recs], {"color": R_COL, **style})]


# ---------------------------------------------------------------- the rig

FILTERABLE = ("RMS", "THDN", "FFT")          # the functions that take SENS:FILT; the others refuse it (-200)


class Rig:
    """Thin layer over upl_capture's UPL: error-checked config writes, function
    switching, trigger-and-read, and the analyzer setup. Signals come from
    self.src (UPLSource or PCSource, below)."""

    def __init__(self, u, log, args, source="upl"):
        self.u, self.log, self.args = u, log, args
        self.src = (PCSource if source == "pc" else UPLSource)(self)
        self.func_cur = None
        self.analyzer = None
        self.unfiltered = set()       # (analyzer, function) known to have no filter, see func()
        self.fixed_sel = False
        self.state = None           # (fs, analyzer) currently configured
        self.rejected = []
        self.sel_fmax = None          # highest SENS:FREQ the fixed bandpass accepted after a -222
        self.latch_warned = False
        # frequency sweeps on the UPL's own sweep engine (UPL generator only)
        self.native = source == "upl" and not getattr(args, "stepped", False)

    # --- low level
    def q(self, cmd):
        try:
            return self.u.query(cmd)
        except Exception as e:      # unknown query names time out on this firmware
            self.log(f"  ! no reply to {cmd!r} ({type(e).__name__}); draining")
            self.u.drain(0.5)
            return ""

    def setc(self, cmd, slow=False, quiet=False):
        """Write, optionally sync, then SYST:ERR?. Returns True if accepted."""
        self.u.write(cmd)
        if slow:
            self.q("*OPC?")
        err = self.q("SYST:ERR?")
        ok = err.startswith("0") or err == ""
        if cmd.startswith("INST2 "):
            self.analyzer = cmd.split()[1]
        elif cmd == "SENS:FILT OFF" and ok:
            self.unfiltered.add((self.analyzer, self.func_cur))
        elif cmd.startswith("SENS:FILT") and cmd.endswith(" ON"):      # on either analyzer: they may share it
            self.unfiltered = {k for k in self.unfiltered if k[1] != self.func_cur}
        if not ok:
            self.rejected.append((cmd, err))
            if not quiet:
                self.log(f"  ! rejected: {cmd:<40s} [{err}]")
            for _ in range(10):     # drain anything else queued
                if self.q("SYST:ERR?").startswith("0"):
                    break
        return ok

    def w(self, cmd):
        self.u.write(cmd)

    def reset(self):
        """*RST with the outputs off; the generator is muted afterwards."""
        self.rejected += reset_upl(self.u)

    def trig(self):
        self.u.write("INIT:CONT OFF;*WAI")
        self.q("*OPC?")

    def unlatch(self):
        """Undo the THD+N floor latch: THD+N of a clipping 0 dBFS tone makes the A22
        analyzer step its notch gain down (floor ~-110 -> ~-103 dB) and *RST, INST2,
        CAL:ZERO, range or rate changes don't restore it. A native 31-point RMS sweep
        does, both channels, every time (4/4 live 2026-09-25; a 3-point sweep only
        cleared CH1). Then re-checks the floor at 997 Hz / -1 dBFS."""
        if not self.native:
            if not self.latch_warned:             # once per run, not twice per rate
                self.log("   (THD+N floor reset skipped: it needs the UPL's generator. If a 0 dBFS\n"
                         "    tone clipped, the analyzer's THD+N floor may sit at ~-103 dB instead of\n"
                         "    ~-110 until a native sweep or a power cycle; irrelevant for a DUT above ~-95 dB)")
                self.latch_warned = True
            return
        self.func("RMS")
        self.sweep(geomspace(10.0, 20000.0, 31), -10.0)
        self.func("THDN")
        self.tone(997, -1.0)
        time.sleep(self.args.settle)
        self.trig()
        (v1, u1), (v2, u2) = self.read12()
        l, r = ratio_db(v1, u1), ratio_db(v2, u2)
        bad = any(x is not None and x > -106 for x in (l, r))
        self.log(f"   THD+N floor reset (31-pt RMS sweep): -1 dBFS reads L {fmt(l, '%.1f')} R "
                 f"{fmt(r, '%.1f')} dB" + ("   <- STILL LATCHED? (or the DAC's own THD+N; power-cycle only if the DAC is cleaner than -106 dB)" if bad else ""))

    def sweep(self, freqs, dbfs):
        """Measure the current function at each of `freqs` (log-spaced, as from
        geomspace) at `dbfs`. Returns [(f_played, (v1, u1), (v2, u2)), ...].

        Native (UPL generator): one sweep on the UPL's own engine -- the nsweep
        sequence, SWE1 + DISP:TRAC:FEED, one command per line with *OPC? (the PL2303
        doubles bytes otherwise). Checked live 2026-09-24 against the stepped loop on
        the M51: FR within 0.02 dB, 31 points in 3 s instead of ~30 s.
        Trace units are not the SENS:DATA? ones: RMS in V, THD/THD+N in % (even with
        SENS:UNIT DB), so ratios come back tagged "%" and ratio_db() converts them.
        Stepped otherwise (--stepped, or the PC source)."""
        a = self.args
        if not self.native or len(freqs) < 2:
            out = []
            for f in freqs:
                fa = self.tone(f, dbfs)
                time.sleep(a.settle)
                self.trig()
                out.append((fa,) + tuple(self.read12()))
            return out
        self.tone(freqs[0], dbfs)
        for c in ("FORM ASC", "DISP:TRAC:OPER CURV", "DISP:TRAC:FEED 'SENS:DATA'",
                  "DISP:TRAC2:FEED 'SENS:DATA2'", "DISP:TRAC:X:SPAC LOG"):
            self.setc(c)
        self.u.set_timeout(max(a.timeout, 120))
        try:
            for c in ("SOUR:SWE:MODE AUTO", "SOUR:FREQ:MODE SWE1",
                      f"SOUR:FREQ:STAR {freqs[0]:.4f} HZ", f"SOUR:FREQ:STOP {freqs[-1]:.4f} HZ",
                      "SOUR:SWE:FREQ:SPAC LOG", f"SOUR:SWE:FREQ:POIN {len(freqs)}"):
                self.setc(c, slow=True)
            self.setc("DISP:CONF AP")
            self.u.set_timeout(max(a.timeout, 60 + 5 * len(freqs)))
            self.trig()
            self.u.set_timeout(a.timeout)
            y1 = parse_values(self.q("TRAC? TRAC1"), "TRAC? TRAC1")
            y2 = parse_values(self.q("TRAC? TRAC2"), "TRAC? TRAC2")
            x = parse_values(self.q("TRAC? LIST1"), "TRAC? LIST1")
        finally:
            self.u.set_timeout(a.timeout)
            self.setc("SOUR:FREQ:MODE FIX", slow=True)     # else plain SOUR:FREQ misbehaves
        unit = "%" if self.func_cur in ("THD", "THDN") else "V"

        def val(v):
            return None if (v <= 0 or v > SENTINEL) else v
        out = []
        for f in freqs:
            i = min(range(len(x)), key=lambda k: abs(math.log(x[k] / f)))
            out.append((x[i], (val(y1[i]), unit), (val(y2[i]), unit)))
        return out

    def func(self, name):
        """Select a measurement function; it starts without a filter. The UPL itself keeps a filter for each
        function and brings it back with it, also after SENS:FILT OFF under another one or a change of
        analyzer (live 2026-12-31): the A-weighting of the dynamic range test used to stay on for every
        later THD+N reading. So set a filter after func(), every time."""
        if name != self.func_cur:
            self.setc(f"SENS1:FUNC '{name}'", slow=True)
            self.func_cur = name
            self.fixed_sel = False                # a new function drops the selective set-up
            if name in FILTERABLE and (self.analyzer, name) not in self.unfiltered:
                self.setc("SENS:FILT OFF")

    def read12(self):
        v1, u1 = parse(self.q("SENS:DATA?"))
        v2, u2 = parse(self.q("SENS:DATA2?"))
        return (v1, u1), (v2, u2)

    def measure(self, name):
        self.func(name)
        self.trig()
        return self.read12()

    def freq(self):
        return parse(self.q("SENS3:DATA?"))[0]

    # --- setup
    def configure(self, fs, analyzer="A22"):
        if self.state == (fs, analyzer):
            return
        a = self.args
        self.log(f"\n-- configure: fs={fs} Hz, analyzer={analyzer}, {a.bits}-bit, source={self.src.name}")
        self.w("*CLS")
        self.src.configure(fs, analyzer)
        # analyzer -- nothing survives an INST2 change, so all of it every time
        self.setc("INP:TYPE BAL")
        self.setc("INP:SEL CH2Is1")          # analog analyzer: BOTH is digital-only (-222)
        self.setc(f"INP:LOW {'GRO' if a.ground else 'FLO'}")
        self.setc("INP:IMP R200K")
        self.setc("SENS:VOLT:RANG:AUTO ON")
        self.setc("SENS2:FUNC 'OFF'")
        self.setc("SENS3:FUNC 'FREQ'")
        # plain RMS first: with THD, selective RMS or POL still selected, SENS:FILT OFF
        # is rejected -200 (filters not applicable) -- harmless, but it cluttered every log
        self.func_cur = None
        self.func("RMS")
        self.setc("SENS:FILT OFF")
        self.fixed_sel = False
        self.state = (fs, analyzer)
        self.log(f"   INST? {self.q('INST?')!r}  INST2? {self.q('INST2?')!r}")
        time.sleep(a.relock)                      # let the DAC lock to the new rate

    def tone(self, f, dbfs, ch="both"):
        """Sine at f Hz, dbfs, on both channels or only "L"/"R". Returns the
        frequency actually played (the PC source snaps it to its loop length)."""
        f = self.src.tone(f, dbfs, ch)
        if self.fixed_sel:                        # selective filter can't track a PC
            self.set_sel_freq(f)
        return f

    def set_sel_freq(self, f):
        """SENS:FREQ for the fixed selective bandpass. A22 rejects 20000 Hz (-222,
        live 2026-09-25) while 19845 is fine; a rejection used to leave the previous
        point's bandpass in place. Now back off 1 % at a time (a 1/3-octave or 1 %
        band still passes the tone) and remember the limit."""
        fc = min(f, self.sel_fmax) if self.sel_fmax else f
        for _ in range(8):
            if self.setc(f"SENS:FREQ {fc:.4f} HZ", quiet=True):
                break
            self.rejected.pop()                   # handled here, not a real rejection
            fc *= 0.99
        else:
            self.log(f"  ! selective bandpass: SENS:FREQ near {f:.0f} Hz rejected, left as it was")
            return
        if fc < f and self.sel_fmax != fc:
            self.log(f"   (selective bandpass centred at {fc:.0f} Hz for a {f:.0f} Hz tone: "
                     f"the analyzer won't go higher)")
            self.sel_fmax = fc

    def lp20k(self, on):
        """Route (on) or remove (off) a 20 kHz brickwall-ish user low-pass, matching
        ASR's AES17 measurement bandwidth. For a sigma-delta DAC whose noise shaping
        rises steeply above 20 kHz (the Apple USB-C dongle, most modern USB DACs), the
        A22 analyzer alone passes that ultrasonic noise to ~22 kHz and inflates THD+N,
        so SINAD reads several dB worse than ASR's. Working order from CLAUDE.md
        (filter_test.py, live 2026-09-24): define the user filter, then assign it to a
        filter slot to engage it. Keep the cutoff <= 20 kHz -- a 22 kHz LP is accepted
        when defined but rejected when routed on A22. Call only with a function that
        accepts filters (THDN/RMS; THD/RMSS/POL reject SENS:FILT OFF)."""
        if on:
            for c in ("SENS:FILT OFF", "SENS:UFIL1:LPAS ON", "SENS:UFIL1:PASS 20000 HZ",
                      "SENS:FILT1:UFIL1 ON"):
                self.setc(c)
        else:
            self.setc("SENS:FILT OFF")

    def selective(self, band):
        """RMSS whose bandpass follows the test tone: GENTrack for the UPL's own
        generator, FIXed + SENS:FREQ per tone for an external (PC) source."""
        self.func("RMSS")
        if self.src.tracks:
            self.setc("SENS:FREQ:MODE GENT")
        else:
            self.setc("SENS:FREQ:MODE FIX")
            self.fixed_sel = True
        self.setc(f"SENS:BAND:MODE {band}")

    def aperture_follow(self):
        """Measurement time matched to the tone: GENT if the UPL generates, else AUTO."""
        if not (self.src.tracks and self.setc("SENS:VOLT:APER:MODE GENT")):
            self.setc("SENS:VOLT:APER:MODE AUTO")

    def locked(self, f, v, vmin=1e-3):
        fm = self.freq()
        ok = fm is not None and abs(fm - f) / f < 0.01 and v is not None and v > vmin
        return ok, fm

    def run_fft(self, size="S8K", avg=1):
        self.func("FFT")
        self.setc(f"CALC:TRAN:FREQ:FFT {size}")
        self.setc("CALC:TRAN:FREQ:WIND BLACkman_harris")
        self.setc("CALC:TRAN:FREQ:ZOOM 1")
        self.setc(f"CALC:TRAN:FREQ:AVER {avg}", quiet=True)
        self.setc("FORM ASC")
        # Selecting FFT does not restore the trace feed: after SENS1:FUNC 'POL'
        # it stays 'OFF' and TRAC:POIN? reads 0 (live, 2026-09-24).
        self.setc("DISP:TRAC:FEED 'SENS:DATA'")
        self.trig()
        f, y = read_fft(self.u)
        # TRAC? is in the display unit: volts if all positive, else dBV-ish
        if y and min(y) < 0:
            y = [10 ** (v / 20.0) for v in y]
        return f, y

    def upload(self, path, data):
        """PC -> UPL file: MMEM:DATA '<path>',#<n><len><bytes> (Vol.2 3.10.13), then
        verify with the UPL's own MD5 (MMEM:CHECK?, verified 2026-09-24)."""
        import hashlib
        ln = str(len(data))
        head = f"MMEM:DATA '{path}',#{len(ln)}{ln}".encode("latin1")
        if hasattr(self.u, "ser"):
            self.u.ser.write(head + data + b"\n")
            self.u.ser.flush()
        elif hasattr(self.u, "inst"):
            self.u.inst.write_raw(head + data + b"\n")
        else:                                       # dry run
            self.u.write(f"MMEM:DATA '{path}',#{len(ln)}{ln}<{len(data)} bytes>")
        self.q("*OPC?")
        theirs = self.q(f"MMEM:CHECK? '{path}'").strip().strip("'\"").lower()
        ours = hashlib.md5(data).hexdigest()
        ok = theirs == ours
        self.log(f"   uploaded {path} ({len(data)} bytes): MD5 {'OK' if ok else 'MISMATCH ' + theirs}")
        return ok

    def spec(self, key, fs=None):
        """Print the DUT's published figure for this measurement, if --dut-spec is set.
        A dict value is {"base": dB, "high": dB} -- base rate (<= 48 kHz) vs 88.2/96."""
        d = self.args.spec
        if not d or key not in d:
            return
        v = d[key]
        if isinstance(v, dict):
            v = f"{v['high' if fs and fs > BRM_MAX else 'base']:+.2f} dB at 20 kHz"
        self.log(f"   spec: {v}")

    def cleanup(self):
        self.src.cleanup()
        self.func("THDN")                            # func() takes off a filter that was left on
        self.func("RMS")                             # SENS:FILT OFF is -200 under RMSS/THD/POL
        for c in ("INP:IMP R200K", "SENS:FILT OFF"):
            self.setc(c, quiet=True)


# ---------------------------------------------------------------- signal sources
#
# Every test asks the rig's source for its signals; the analysis never knows which
# one is playing. A source provides configure(fs, analyzer), tone(f, dbfs, ch),
# silence(), twin("SMPTE"|"CCIF", dbfs), jtest(bits), noise(dbfs),
# multitone(tones, dbfs), sine() and cleanup(), plus `tracks` (can the analyzer
# GENTrack it?) and `unsupported` ({test: why it can't run it}); check_options() adds
# to the UPL source's from *OPT?.

def ccif_mean(fs):
    """CCIF mean frequency: 19.5 kHz (19 + 20 kHz), or 19 kHz (18.5 + 19.5) where the
    UPL's digital generator can't reach 20 kHz -- at 44.1k it rejected MEAN 19300
    and above with DIFF 1000 (live 2026-09-24)."""
    return 19500.0 if fs >= 48000 else 19000.0


def ccif_name(fs):
    m = ccif_mean(fs) / 1000
    return f"{m - 0.5:g}+{m + 0.5:g}"


class UPLSource:
    """The UPL's digital generator (B29, or B2 at 44.1/48 kHz) into the DAC's S/PDIF/AES input."""
    name = "upl"
    tracks = True
    CH_SEL = {"both": "CH2Is1", "L": "CH1", "R": "CH2"}

    def __init__(self, rig):
        self.rig = rig
        self.ch = "both"
        self.twin_cur = None
        self.unsupported = {}

    def configure(self, fs, analyzer):
        r, a = self.rig, self.rig.args
        r.setc(f"CONF:DAI {'HRM' if fs > BRM_MAX else 'BRM'}", slow=True)
        r.setc("INST D48", slow=True)
        r.setc(f"INST2 {analyzer}", slow=True)
        r.setc("SOUR:DIG:FEED ADAT")
        r.setc(f"OUTP:SAMP:MODE {FS_MODES[fs]}", slow=True)
        r.setc(f"OUTP:AUD {a.bits}")
        r.setc("OUTP:DIG:CSIM OFF")
        r.setc("SOUR2:FUNC OFF", slow=True)
        r.setc("OUTP:SEL CH2Is1")              # both channels, in phase
        r.setc("SOUR:FUNC SIN", slow=True)
        self.ch, self.twin_cur = "both", None
        self.fs = fs

    def tone(self, f, dbfs, ch="both"):
        r = self.rig
        if ch != self.ch:
            r.setc(f"OUTP:SEL {self.CH_SEL[ch]}")
            self.ch = ch
        r.setc(f"SOUR:FREQ {f:.4f} HZ", quiet=True)
        r.setc(f"SOUR:VOLT {lin(dbfs):.6g} FS", quiet=True)
        return f

    def silence(self):
        self.rig.setc("SOUR:VOLT 0 FS", quiet=True)

    def twin(self, kind, dbfs):
        r = self.rig
        if kind != self.twin_cur:
            # SMPTE: SOUR:FREQ = upper (7 kHz), SOUR:FREQ2 = lower (60 Hz), ratio LF:UF 4
            # (Vol.2 3.10.1.5.5). CCIF 19 + 20 kHz as DFD mean/diff.
            setup = (("SOUR:FUNC MDIS", "SOUR:FREQ 7000 HZ", "SOUR:FREQ2 60 HZ", "SOUR:VOLT:RAT 4")
                     if kind == "SMPTE" else
                     # DIFF before MEAN; at 44.1k the upper tone must stay below ~19.8 kHz
                     # (MEAN 19500 -> -222 live), so 18.5 + 19.5 kHz there
                     ("SOUR:FUNC DFD", "SOUR:FREQ:DIFF 1000 HZ",
                      f"SOUR:FREQ:MEAN {ccif_mean(self.fs):.0f} HZ"))
            for c in setup:
                r.setc(c, slow=c.startswith("SOUR:FUNC"))
            self.twin_cur = kind
        r.setc(f"SOUR:VOLT:TOT {lin(dbfs):.6g} FS", quiet=True)

    def jtest(self, bits):
        r = self.rig
        samples, peak = jtest_samples(bits)
        body = "# J-test, 192 samples, fs/4 tone + 1 LSB square at fs/192, %d-bit\nTIMETAB_FILE\n" % bits
        body += "\n".join("%.12f" % s for s in samples) + "\n"
        path = f"C:\\UPL\\USER\\JTEST{bits}.TTF"
        r.upload(path, body.encode("ascii"))
        r.setc(f"OUTP:AUD {bits}")
        r.setc("SOUR:FUNC ARB", slow=True)
        r.setc(f"MMEM:LOAD:LIST ARB,'{path}'", slow=True)
        r.setc(f"SOUR:VOLT:TOT {peak:.12f} FS")
        self.twin_cur = None

    def impulse(self, period, dbfs):
        """One sample at dbfs, then period-1 zeros, looped: an ARB time-table file
        (the ARB normalizes the file's largest value to SOUR:VOLT:TOT, so 1.0 = the
        set peak). Like the J-test, sample-exact playback is from Vol.1 2.5.4.10
        ("samples are output at the selected sampling rate"), not yet seen live."""
        r = self.rig
        body = "# impulse: 1 sample, then %d zeros\nTIMETAB_FILE\n1.0\n" % (period - 1)
        body += "0\n" * (period - 1)
        path = f"C:\\UPL\\USER\\IMP{period}.TTF"
        r.upload(path, body.encode("ascii"))
        r.setc(f"OUTP:AUD {r.args.bits}")
        r.setc("SOUR:FUNC ARB", slow=True)
        r.setc(f"MMEM:LOAD:LIST ARB,'{path}'", slow=True)
        r.setc(f"SOUR:VOLT:TOT {lin(dbfs):.6g} FS")
        self.twin_cur = None

    def noise(self, dbfs):
        r = self.rig
        r.setc("SOUR:FUNC RAND", slow=True)
        r.setc("SOUR:RAND:DOM TIME")
        r.setc(f"SOUR:VOLT:TOT {lin(dbfs):.6g} FS")
        self.twin_cur = None

    def multitone(self, tones, dbfs):
        r = self.rig
        r.setc("SOUR:FUNC MULT", slow=True)
        r.setc("SOUR:MULT:MODE EQU")
        r.setc(f"SOUR:MULT:COUN {len(tones)}")
        r.setc("SOUR:RAND:SPAC:MODE ATR")      # tones snapped to FFT bins
        r.setc("SOUR:VOLT:CRES:MODE MIN", slow=True)
        for i, f in enumerate(tones, 1):
            r.setc(f"SOUR:FREQ{i} {f:.2f} HZ", quiet=True)
        amp = 0.05
        for _ in range(3):                     # scale per-tone level to the total peak
            r.setc(f"SOUR:VOLT1 {amp:.6g} FS", quiet=True)
            tot = parse(r.q("SOUR:VOLT:TOT?"))[0]
            if not tot or tot <= 0:
                break
            amp = min(amp * lin(dbfs) / tot, 1.0 / len(tones))
        self.twin_cur = None
        return tones

    def sine(self):
        r = self.rig
        r.setc(f"OUTP:AUD {r.args.bits}")
        r.setc("SOUR:FUNC SIN", slow=True)
        self.twin_cur = None

    def cleanup(self):
        self.rig.log("\n-- cleanup: generator muted, jitter/cable sim off, base rate mode")
        for c in ("SOUR:VOLT 0 FS", "SOUR2:FUNC OFF", "OUTP:DIG:CSIM OFF",
                  "OUTP:SEL CH2Is1", "CONF:DAI BRM"):
            self.rig.setc(c, quiet=True)


class PCSource:
    """This PC plays the test signal into a USB (or any) DAC through WASAPI
    exclusive mode, so Windows neither resamples nor mixes. Every signal is a
    loop of exactly quantized integer samples with PortAudio's dither off, so it
    reaches the DAC bit-exact, as the UPL's generator does -- apart from anything
    the DAC itself does to USB audio. Tone frequencies are snapped so a whole
    number of cycles fits the loop: 1 Hz steps (0.1 Hz below 100 Hz).

    The UPL's own generator stays in its *RST (analog) state, unused and
    unconnected. The analyzer can't GENTrack a PC, so selective RMS uses a FIXed
    frequency set per tone, and the aperture uses AUTO."""
    name = "pc"
    tracks = False
    unsupported = {t: "needs the UPL's digital generator (--source upl)"
                   for t in ("jitter", "interface", "polarity")}

    def __init__(self, rig):
        import threading
        self.rig = rig
        self.a = rig.args
        self.fs = None
        self.stream = None
        self.buf = None
        self.pos = 0
        self.ref_cur = None                          # twin tone the UPL generator mirrors
        self.lock = threading.Lock()

    # --- audio plumbing
    def configure(self, fs, analyzer):
        r = self.rig
        r.setc(f"INST2 {analyzer}", slow=True)
        if fs == self.fs:
            return
        self.close()
        self.fs = fs
        self.buf = np.zeros((fs, 2), dtype=np.int32)
        self.pos = 0
        if self.a.dry_run:
            r.log(f"   (dry run: would open device {self.a.device} at {fs} Hz, "
                  f"{'shared' if self.a.shared else 'WASAPI exclusive'})")
            return
        import sounddevice as sd
        api = sd.query_hostapis(sd.query_devices(self.a.device)["hostapi"])["name"]
        if not self.a.shared and "WASAPI" not in api:
            raise SystemExit(f"--device {self.a.device} is a {api} device; exclusive mode needs a "
                             f"'Windows WASAPI' one (python plugins/upacd/upacd_test.py devices)")
        extra = None if self.a.shared else sd.WasapiSettings(exclusive=True)
        # Some drivers (the laptop's Realtek, 2026-09-25) refuse a callback stream in
        # exclusive mode at 44.1/88.2k unless the buffer size suits them, and PortAudio
        # reports that as "Invalid device". 50 ms opened at all four rates; latency is
        # irrelevant for steady tones, so fall back to it.
        for lat in (None, 0.05):
            try:
                self.stream = sd.OutputStream(samplerate=fs, device=self.a.device, channels=2,
                                              dtype="int32", callback=self._cb, dither_off=True,
                                              extra_settings=extra,
                                              **({} if lat is None else {"latency": lat}))
                break
            except sd.PortAudioError:
                if lat is not None:
                    raise
        self.stream.start()
        r.log(f"   PC output: device {self.a.device}, {fs} Hz, {self.a.bits}-bit words, "
              f"{'shared (resampled!)' if self.a.shared else 'WASAPI exclusive'}, "
              f"latency {self.stream.latency * 1000:.0f} ms")

    def _cb(self, out, frames, time_info, status):
        with self.lock:
            buf, n = self.buf, len(self.buf)
            i = 0
            while i < frames:
                k = min(frames - i, n - self.pos)
                out[i:i + k] = buf[self.pos:self.pos + k]
                i += k
                self.pos = (self.pos + k) % n

    def play(self, x, desc):
        """x: floats, 1.0 = full-scale peak, shape (n,) or (n, 2); looped."""
        if x.ndim == 1:
            x = np.column_stack([x, x])
        top = 2 ** (self.a.bits - 1) - 1
        self.set_codes(np.clip(np.round(x * top), -top - 1, top).astype(np.int64), desc)

    def set_codes(self, codes, desc, bits=None):
        """Integer codes at `bits` (default --bits), MSB-aligned into the int32 stream."""
        bits = bits or self.a.bits
        shifted = (np.asarray(codes, dtype=np.int64) << (32 - bits)).astype(np.int32)
        with self.lock:
            self.buf, self.pos = shifted, 0
        if self.a.dry_run:
            self.rig.log(f"   [pc] {desc}")

    def close(self):
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def _t(self, seconds):
        return np.arange(int(round(seconds * self.fs))) / self.fs

    # --- signals
    def tone(self, f, dbfs, ch="both"):
        per = 10.0 if f < 100 else 1.0              # loop length, s
        f = round(f * per) / per
        x = lin(dbfs) * np.sin(2 * math.pi * f * self._t(per))
        z = np.zeros_like(x)
        self.play(np.column_stack([x if ch != "R" else z, x if ch != "L" else z]),
                  f"tone {f:g} Hz {dbfs:+.1f} dBFS {ch}")
        return f

    def silence(self):
        self.set_codes(np.zeros((self.fs, 2), dtype=np.int64), "digital silence")

    def twin(self, kind, dbfs):
        t, pk = self._t(1.0), lin(dbfs)
        if kind == "SMPTE":                          # 60 Hz + 7 kHz, 4:1
            x = pk * (0.8 * np.sin(2 * math.pi * 60 * t) + 0.2 * np.sin(2 * math.pi * 7000 * t))
        else:                                        # CCIF 19 + 20 kHz, 1:1
            x = pk * 0.5 * (np.sin(2 * math.pi * 19000 * t) + np.sin(2 * math.pi * 20000 * t))
        self.play(x, f"{kind} twin tone {dbfs:+.1f} dBFS")
        if kind != self.ref_cur:
            # The DFD/MDIS analyzers take their frequencies from the UPL
            # generator's settings (found with m51_imd.py), so set the matching
            # function there too -- muted: its output isn't connected anyway.
            r = self.rig
            setup = (("SOUR:FUNC MDIS", "SOUR:FREQ 7000 HZ", "SOUR:FREQ2 60 HZ", "SOUR:VOLT:RAT 4")
                     if kind == "SMPTE" else
                     ("SOUR:FUNC DFD", "SOUR:FREQ:MEAN 19500 HZ", "SOUR:FREQ:DIFF 1000 HZ"))
            for c in setup:
                r.setc(c, slow=c.startswith("SOUR:FUNC"))
            r.setc("SOUR:VOLT:TOT 1e-20 V", quiet=True)
            self.ref_cur = kind

    def jtest(self, bits):
        """The samples of jtest_samples(), as exact codes: tone at +/-0.5 FS (45 deg,
        so -3 dBFS peak) plus 1 LSB for the first 96 of every 192 samples."""
        half = 2 ** (bits - 2)
        tone = np.array([half, half, -half, -half] * 48, dtype=np.int64)
        tone[:96] += 1
        self.set_codes(np.column_stack([tone, tone]), f"J-test {bits}-bit", bits=bits)

    def impulse(self, period, dbfs):
        top = 2 ** (self.a.bits - 1) - 1
        codes = np.zeros((period, 2), dtype=np.int64)
        codes[0] = round(lin(dbfs) * top)
        self.set_codes(codes, f"impulse {dbfs:+.1f} dBFS every {period} samples")

    def noise(self, dbfs):
        x = np.random.default_rng(1).standard_normal((2 * self.fs, 2))
        self.play(lin(dbfs) * x / np.abs(x).max(), f"white noise, peak {dbfs:+.1f} dBFS")

    def multitone(self, tones, dbfs):
        """Integer-Hz tones in a 1 s loop, Schroeder phases for a low crest factor.
        Unlike the UPL's ATRack spacing they aren't on FFT bins, so the
        Blackman-Harris window's skirts set the floor between tones."""
        tones = sorted({max(1, round(f)) for f in tones})
        t, n = self._t(1.0), len(tones)
        x = sum(np.sin(2 * math.pi * f * t - math.pi * k * (k - 1) / n) for k, f in enumerate(tones))
        self.play(lin(dbfs) * x / np.abs(x).max(), f"{n}-tone multisine, peak {dbfs:+.1f} dBFS")
        return tones

    def sine(self):
        if self.ref_cur:                             # undo twin()'s analyzer reference
            self.rig.setc("SOUR:FUNC SIN", slow=True)
            self.ref_cur = None

    def cleanup(self):
        self.rig.log("\n-- cleanup: PC output stopped")
        self.close()


# ---------------------------------------------------------------- spectrum analysis

def peak_near(freqs, lin_y, f, tol):
    best = None
    for fx, y in zip(freqs, lin_y):
        if abs(fx - f) <= tol and (best is None or y > best):
            best = y
    return best


def find_tone(freqs, y, f0, tol):
    """The tone's real frequency: the strongest bin within tol of f0, refined between bins (parabola
    through the dB values). f0 itself if nothing there stands out. In two live runs the UPL played
    1000 Hz with 997 set (cause unknown); 3 Hz off is 27 Hz at H9, which missed the harmonic."""
    near = [i for i, f in enumerate(freqs) if abs(f - f0) <= tol and 0 < i < len(freqs) - 1]
    if not near:
        return f0
    i = max(near, key=lambda k: y[k])
    if y[i] <= 10 * sorted(y)[len(y) // 2] or min(y[i - 1:i + 2]) <= 0:
        return f0
    a, b, c = (math.log(v) for v in y[i - 1:i + 2])
    bend = a - 2 * b + c
    shift = 0.5 * (a - c) / bend if bend < 0 else 0.0
    return freqs[i] + max(-0.5, min(0.5, shift)) * (freqs[1] - freqs[0])


def analyze_spectrum(freqs, y, f0, fs, log, tag):
    if len(freqs) < 2:
        log("   (spectrum empty)")
        return {}
    res = freqs[1] - freqs[0]
    tol = max(3 * res, 1e-3 * f0)
    fund = peak_near(freqs, y, f0, max(tol, 0.01 * f0))
    real = find_tone(freqs, y, f0, max(tol, 0.01 * f0))
    if abs(real - f0) > max(1.0, 0.1 * res):
        log(f"   {tag}: NOTE the tone is at {real:.1f} Hz, not the {f0:g} Hz that was set")
        f0 = real
    fmax = freqs[-1]
    out = {"fund_V": fund}
    log(f"   {tag}: fundamental {fmt(fund, '%.4g')} V at {f0:.0f} Hz, "
        f"span {freqs[0]:.0f}-{fmax:.0f} Hz, res {res:.2f} Hz")
    if not fund:
        return out
    hs = []
    for k in range(2, 10):
        if k * f0 < fmax:
            h = db(peak_near(freqs, y, k * f0, tol), fund)
            out[f"H{k}_dBc"] = h
            hs.append(f"H{k} {fmt(h, '%.1f')}")
    if hs:
        log("     harmonics (dBc): " + ", ".join(hs))
    mains = []
    # only with bins fine enough to tell 50 from 60 Hz: at A100's 37.5 Hz they
    # share bins and read the window's skirt around DC (both -82.1 dBc, live)
    for m in ((50, 60, 100, 120, 150, 180) if res <= 10 else ()):
        if m < fmax:
            v = db(peak_near(freqs, y, m, max(2 * res, 2.0)), fund)
            out[f"mains{m}_dBc"] = v
            mains.append(f"{m}Hz {fmt(v, '%.1f')}")
    log("     hum (dBc):       " + (", ".join(mains) if mains else
                                    f"n/a at {res:.1f} Hz resolution (see the A22 fft test)"))
    imgs = []
    for k in (1, 2, 3):
        for s in (-1, 1):
            fi = k * fs + s * f0
            if 0 < fi < fmax:
                v = db(peak_near(freqs, y, fi, tol), fund)
                out[f"img_{fi:.0f}_dBc"] = v
                imgs.append(f"{fi/1000:.1f}k {fmt(v, '%.1f')}")
    if imgs:
        log("     images (dBc):    " + ", ".join(imgs))
    floor = sorted(y)[len(y) // 2]
    out["median_floor_dBc"] = db(floor, fund)
    log(f"     median bin (dBc): {fmt(out['median_floor_dBc'], '%.1f')}")
    return out


A100_SEL_MIN = 60.0     # Hz, lowest selective-RMS frequency on the 100 kHz analyzer


def jtest_samples(bits):
    """One period (192 samples) of the Dunn J-test: an fs/4 tone whose samples are
    exactly +/-0.5 FS (-3 dBFS peak, 45 deg phase) plus a 1-LSB square wave at
    fs/192. Every sample is exactly representable at `bits`, and the file's
    largest magnitude is 0.5 + 1 LSB, so with SOUR:VOLT:TOT set to that value the
    ARB generator's peak normalization is a scale of exactly 1."""
    lsb = 2.0 ** -(bits - 1)
    tone = (0.5, 0.5, -0.5, -0.5)
    return [tone[n % 4] + (lsb if n < 96 else 0.0) for n in range(192)], 0.5 + lsb


CLIP_JUMP_DB = 10.0     # setlevel: THD this far above the best seen = clipping
