"""A simulated UPL for the Live control page: understands the SCPI commands live.py sends and measures a
made-up device, so the page can be tried, and tested, without the instrument.

The device under test is a small preamp: gain 2 (channel 2 0.13 dB lower), -3 dB at 6 Hz and 70 kHz, a little
2nd and 3rd harmonic, 10 uV of noise, a trace of 100 Hz hum, clipping at 10 V peak. With the digital generator it is a
DAC giving 2 V at full scale. Everything a reading shows is worked out from the same signal, so level, THD, spectrum and
waveform agree with each other. A command it doesn't know is refused like the UPL does (-113), which catches typing errors.
"""
import math
import re
import time

import numpy as np

OPTIONS = "B1(0.01),B29(2.16),B21,B22,B4,B5(1.62),B6,0,B10,0,B23,0"
NA = "9.93000001414e+37"
FFT_SIZE = {"S512": 512, "S1K": 1024, "S2K": 2048, "S4K": 4096, "S8K": 8192}

# every setting it accepts; the value is only stored
SETTINGS = set("""CONF:DAI INST INST2 OUTP OUTP:TYPE OUTP:IMP OUTP:SEL OUTP:SAMP:MODE OUTP:AUD OUTP:DIG:CSIM SOUR:DIG:FEED
SOUR2:FUNC SOUR:FUNC SOUR:LOWD SOUR:FREQ SOUR:FREQ2 SOUR:FREQ:MEAN SOUR:FREQ:DIFF SOUR:FREQ:MODE SOUR:FREQ:STAR
SOUR:FREQ:STOP SOUR:SWE:MODE SOUR:SWE:FREQ:SPAC SOUR:SWE:FREQ:POIN SOUR:VOLT SOUR:VOLT:TOT SOUR:VOLT:RAT SOUR:RAND:DOM
INP:TYPE INP:SEL INP:LOW INP:IMP INP:COUP SENS:VOLT:RANG SENS:VOLT:RANG:AUTO SENS:FUNC SENS2:FUNC SENS3:FUNC SENS:FILT
SENS:FILT1:AWE SENS:FILT1:CARM SENS:FILT1:UFIL1 SENS:UFIL1:LPAS SENS:UFIL1:PASS SENS:FUNC:MMOD SENS:SMO:APER
SENS:WAV:DUR TRIG:LEV TRIG:SLOP FORM DISP:TRAC:FEED DISP:TRAC2:FEED DISP:TRAC:OPER DISP:TRAC:X:SPAC DISP:TRAC:IND
DISP:CONF CALC:TRAN:FREQ:FFT CALC:TRAN:FREQ:WIND CALC:TRAN:FREQ:ZOOM CALC:TRAN:FREQ:CENT CALC:TRAN:FREQ:AVER
MMEM:STOR:STAT MMEM:LOAD:STAT MMEM:DEL SYST:COMM:GTL INIT:FORC""".split())

A_CURVE = lambda f: (12194.0 ** 2 * f ** 4 / ((f ** 2 + 20.6 ** 2) * np.sqrt((f ** 2 + 107.7 ** 2) * (f ** 2 + 737.9 ** 2))
                                             * (f ** 2 + 12194.0 ** 2)) * 1.2589)


class SimUPL:
    def __init__(self, speed=1.0, options=OPTIONS):
        """speed: 1 = about as quick as the real UPL over GPIB, 0 = no waiting."""
        self.speed, self.options = speed, options
        self.sent = []
        self.rng = np.random.default_rng(7)
        self.timeout = 10.0
        self.out = "ON"                                          # the OUTPUT OFF key; *RST leaves it alone
        self._reset()

    def _reset(self):
        self.s = {"INST": "A25", "INST2": "A22", "OUTP:SEL": "CH2IS1", "SOUR:FUNC": "SIN", "SOUR:VOLT": 0.5, "SOUR:VOLT:TOT": 1.0,
                  "SOUR:FREQ": 1000.0, "INP:TYPE": "BAL", "SENS:FUNC": "RMS", "SOUR:LOWD": "OFF", "SOUR:FREQ:MODE": "FIX",
                  "DISP:TRAC:IND": 0, "CALC:TRAN:FREQ:FFT": "S8K", "CALC:TRAN:FREQ:ZOOM": 1, "CALC:TRAN:FREQ:CENT": 1000.0,
                  "SENS:WAV:DUR": 0.005, "TRIG:SLOP": "RIS"}
        self.over = False
        self.filt = {}                                           # function -> its filter
        self.errors = []
        self.data = [None, None]
        self.unit = "V"
        self.trace = ([], [], [])
        self._cache = {}

    def _wait(self, t):
        if self.speed:
            time.sleep(t * self.speed)

    # ------------------------------------------------------------ the link, as upl_capture.UPL has it
    def set_timeout(self, seconds):
        self.timeout = seconds

    def drain(self, settle=0.0):
        pass

    def close(self):
        pass

    def write(self, cmd):
        self.sent.append(cmd)
        for part in cmd.split(";"):
            part = part.strip().lstrip(":")
            if part and part.upper() != "*WAI":
                self._set(part)

    def query(self, cmd):
        self.sent.append(cmd)
        c = _short(cmd.strip())
        head, _, arg = c.partition(" ")
        if head == "*IDN?":
            return "ROHDE & SCHWARZ, UPL, 3.06, simulated"
        if head == "*OPT?":
            return self.options
        if head == "*OPC?":
            return "1"
        if head == "STAT:QUES:COND?":
            return "2081" if self.over else "2048"
        if head == "SYST:ERR?":
            return self.errors.pop(0) if self.errors else '0,"No error"'
        if head in ("SENS:DATA?", "SENS:DATA2?"):
            v = self.data[head == "SENS:DATA2?"]
            return NA if v is None else "%.9g %s" % (v, self.unit)
        if head in ("SENS3:DATA?", "SENS3:DATA2?"):
            tones, _ = self._signal(int(head == "SENS3:DATA2?"))
            top = max(tones, key=lambda t: t[1], default=None)
            return NA if top is None or top[1] < 1e-4 else "%.9g HZ" % (top[0] * (1 + self.rng.normal(0, 2e-6)))
        if head == "TRAC?":
            i = int(self.s["DISP:TRAC:IND"]) * 1024
            y = self.trace[{"LIST1": 0, "TRAC1": 1, "TRAC2": 2}[arg]][i:i + 1024]
            self._wait(len(y) * 11 / 100e3)
            return ",".join("%.7g" % v for v in y) if len(y) else "No Values"
        if head.endswith("?") and head[:-1] in self.s:
            return str(self.s[head[:-1]])
        raise TimeoutError("no reply from UPL to %r" % cmd)      # what an unknown query does on 3.06

    def _set(self, cmd):
        c = _short(cmd)
        head, _, arg = c.partition(" ")
        if head == "*RST":
            self._reset()
            self._wait(0.5)
            return
        if head == "*CLS":
            self.errors = []
            return
        if head == "INIT:CONT" and arg == "OFF":
            self._measure()
            return
        if head not in SETTINGS:
            self.errors.append('-113,"Undefined header;%s"' % head)
            return
        m = re.match(r"([-+]?[\d.]+(?:E[-+]?\d+)?)( |$)", arg)
        val = float(m.group(1)) if m else arg.strip("'\"")
        if head in ("SOUR:VOLT", "SOUR:VOLT:TOT") and val > (1.0 if "FS" in arg else 20.0):
            self.errors.append('-222,"Data out of range"')
            return
        if head in ("INP:LOW", "INP:IMP") and self.s["INP:TYPE"] == "GEN2":
            self.errors.append('-200,"Execution error"')          # as the real UPL does (2026-12-31)
            return
        if head == "INP:TYPE" and val == "GEN2" and self.s["INST"] == "D48":
            self.errors.append('111,"Device dep error"')          # no loop for the digital generator (2026-12-31)
            return
        if head == "SENS:VOLT:RANG":
            self.s["SENS:VOLT:RANG:AUTO"] = "OFF"
        if head == "SENS:FUNC":
            self._wait(0.15)
        if head == "SOUR:FUNC" and val != self.s["SOUR:FUNC"]:
            self.s["SOUR:VOLT:TOT"] = 1.0                        # as the 3.06 firmware does
        if head.startswith("SENS:FILT"):
            if self.s["SENS:FUNC"] not in ("RMS", "THDN", "FFT"):
                self.errors.append('-200,"Execution error"')
                return
            self.filt[self.s["SENS:FUNC"]] = {"SENS:FILT1:AWE": "A", "SENS:FILT1:CARM": "CARM", "SENS:FILT1:UFIL1": "LP"}.get(head) if arg == "ON" else None
            return
        if head == "OUTP":
            self.out = val
        self.s[head] = val
        self._cache = {}

    # ------------------------------------------------------------ the signal
    def _level(self):
        s = self.s
        if s["OUTP:SEL"] == "OFF" or self.out == "OFF":
            return 0.0
        v = s["SOUR:VOLT" if s["SOUR:FUNC"] == "SIN" else "SOUR:VOLT:TOT"]
        return v * 2.0 if s["INST"] == "D48" else v              # the made-up DAC: 2 V at full scale

    def _through(self, f, a, ch, loop):
        if loop:
            return a
        g = (1.0 if self.s["INST"] == "D48" else 2.0) * (1.0 if ch == 0 else 0.985)
        return a * g / math.sqrt((1 + (6.0 / f) ** 2) * (1 + (f / 70e3) ** 2))

    @staticmethod
    def _bend(y, loop):
        if loop:
            return y + 3e-7 * y * y + 2e-7 * y ** 3
        return np.clip(y + 4e-6 * y * y + 6e-7 * y ** 3, -10, 10)

    def _signal(self, ch, f=None):
        """([(frequency, rms amplitude, phase), ...], noise density V/rtHz) at the analyzer."""
        s = self.s
        loop = s["INP:TYPE"] != "BAL"
        dens = (1.5e-6 if loop else 1e-5) / math.sqrt(22000)
        sel = s["OUTP:SEL"]
        on = sel == "CH2IS1" or sel == ("CH1", "CH2")[ch] or (loop and sel != "OFF")
        level = self._level() if on else 0.0
        kind = s["SOUR:FUNC"]
        f = f or float(s["SOUR:FREQ"])
        key = (ch, f)
        if key in self._cache:
            return self._cache[key]
        tones = [] if loop else [(100.0, 2e-6, 0.0)]
        if level > 1e-9 and kind == "SIN":
            a = self._through(f, level, ch, loop) * math.sqrt(2)
            y = self._bend(a * np.sin(2 * math.pi * np.arange(256) / 256), loop)
            tones += [t for t in _lines(y, f, 12)]
        elif level > 1e-9 and kind in ("MDIS", "DFD"):
            if kind == "MDIS":
                pair = ((float(s.get("SOUR:FREQ2", 60)), 0.8), (float(s["SOUR:FREQ"]), 0.2))
            else:
                m, d = float(s.get("SOUR:FREQ:MEAN", 19500)), float(s.get("SOUR:FREQ:DIFF", 1000))
                pair = ((m - d / 2, 0.5), (m + d / 2, 0.5))
            t = np.arange(192000) / 192000.0
            y = sum(self._through(fx, level * r, ch, loop) * math.sqrt(2) * np.sin(2 * math.pi * fx * t) for fx, r in pair)
            tones += _lines(self._bend(y, loop), 1.0, 60000)
        elif level > 1e-9 and kind == "RAND":
            dens = math.hypot(dens, self._through(1000.0, level, ch, loop) / 3 / math.sqrt(22000))
        self._cache[key] = (tones, dens)
        return self._cache[key]

    def _band(self):
        return 110e3 if self.s["INST2"] == "A100" else 22000.0

    def _filter(self):
        """The filter in use. Each function keeps its own, as on the real UPL (2026-12-31)."""
        return self.filt.get(self.s["SENS:FUNC"])

    def _weight(self, f):
        if self._filter() == "A":
            return float(A_CURVE(np.array(max(f, 1.0))))
        return 0.0 if self._filter() == "LP" and f > 20e3 else 1.0

    def _rms(self, tones, dens, skip=()):
        p = sum((a * self._weight(f)) ** 2 for f, a, _ in tones if f < self._band() and f not in skip)
        width = {"A": 13500.0, "LP": 20e3, "CARM": 8000.0}.get(self._filter(), self._band())
        return math.sqrt(p + dens ** 2 * width * (1 + self.rng.normal(0, 0.02)))

    def _value(self, fn, ch, f=None):
        tones, dens = self._signal(ch, f)
        if fn == "RMS":
            return self._rms(tones, dens) * (1 + self.rng.normal(0, 2e-6)), "V"
        if fn == "DC":
            return (0.0 if self.s["INP:TYPE"] != "BAL" else (0.4e-3, -0.7e-3)[ch]) + self.rng.normal(0, 2e-5), "V"
        top = max(tones, key=lambda t: t[1], default=None)
        if top is None or top[1] < 1e-3:
            return None, "DB"
        near = lambda x: math.sqrt(sum(a * a for g, a, _ in tones if abs(g - x) < 0.5) + dens ** 2 * 6)
        if fn == "THDN":
            r = self._rms(tones, dens, skip=(top[0],)) / self._rms(tones, dens)
        elif fn == "THD":
            r = math.sqrt(sum(near(top[0] * k) ** 2 for k in range(2, 10) if top[0] * k < self._band())) / top[1]
        elif fn == "MDIS":
            lo, hi = float(self.s.get("SOUR:FREQ2", 60)), float(self.s["SOUR:FREQ"])
            r = math.sqrt(sum(near(hi + k * lo) ** 2 for k in (-2, -1, 1, 2))) / near(hi)
        elif fn == "DFD":
            r = near(1000.0) / (2 * near(19500.0 - 500))
        else:
            return None, "DB"
        return (20 * math.log10(r) if r > 0 else None), "DB"

    # ------------------------------------------------------------ measuring
    def _measure(self):
        s, fn = self.s, self.s["SENS:FUNC"]
        self.over = False
        if fn == "FFT":
            level = max(math.sqrt(sum(a * a for _, a, _ in self._signal(ch)[0])) for ch in (0, 1))
            self.over = s.get("SENS:VOLT:RANG:AUTO") == "OFF" and level > 1.15 * float(s["SENS:VOLT:RANG"])
            if self.over:
                self.trace = ([], [], [])                         # "No Values", as the real UPL
            else:
                self._fft()
        elif fn == "WAV":
            self._wave()
        elif s["SOUR:FREQ:MODE"] == "SWE1":
            n = int(s["SOUR:SWE:FREQ:POIN"])
            x = np.geomspace(s["SOUR:FREQ:STAR"], s["SOUR:FREQ:STOP"], n)
            ys = []
            for ch in (0, 1):
                got = [self._value(fn, ch, float(f)) for f in x]
                ys.append([float(NA) if v is None else v if u == "V" else 100 * 10 ** (v / 20) for v, u in got])
            self.trace = (list(x), ys[0], ys[1])
            self._wait(0.1 * n)
        else:
            (a, self.unit), (b, _) = self._value(fn, 0), self._value(fn, 1)
            self.data = [a, b]
            self._wait(0.12)

    def _synth(self, ch, t, fs):
        tones, dens = self._signal(ch)
        y = self.rng.normal(0, dens * math.sqrt(fs / 2), len(t))
        for f, a, p in tones:
            if f < self._band():
                y += a * math.sqrt(2) * np.sin(2 * math.pi * f * t + p)
        return y

    def _fft(self):
        s = self.s
        n, zoom = FFT_SIZE[s["CALC:TRAN:FREQ:FFT"]], int(s["CALC:TRAN:FREQ:ZOOM"])
        fs = (307200.0 if s["INST2"] == "A100" else 48000.0) / zoom
        mid = float(s["CALC:TRAN:FREQ:CENT"]) if zoom > 1 else 0.0
        k = np.arange(n) - n / 2
        w = sum(c * np.cos(2 * math.pi * i * k / n) for i, c in enumerate((0.35875, 0.48829, 0.14128, 0.01168)))
        phase = self.rng.uniform(0, 6.28)
        lines = n * 117 // 256
        x = (np.arange(-lines, lines) if zoom > 1 else np.arange(lines)) * fs / n + mid
        ys = []
        for ch in (0, 1):
            tones, dens = self._signal(ch)
            z = (self.rng.normal(0, 1, n) + 1j * self.rng.normal(0, 1, n)) * dens * math.sqrt(fs / 2)
            for f, a, p in tones:
                if abs(f - mid) < fs * 0.5 or zoom == 1 and f < fs / 2:
                    z = z + a * np.exp(1j * (2 * math.pi * (f - mid) * k / fs + p + phase))
            y = np.abs(np.fft.fft(z * w)) / w.sum()
            ys.append(np.concatenate([y[-lines:], y[:lines]]) if zoom > 1 else y[:lines])
        keep = x > 0 if zoom > 1 else slice(None)
        self.trace = (list(x[keep]), list(ys[0][keep]), list(ys[1][keep]))
        self._wait(min(3.0, n / fs))

    def _wave(self):
        s = self.s
        if self._rms(*self._signal(0)) < 3e-5:
            self._wait(self.timeout)
            raise TimeoutError("waiting for a trigger")          # the real UPL waits for ever
        fs = 307200.0 if s["INST2"] == "A100" else 48000.0
        n = min(int(float(s["SENS:WAV:DUR"]) * fs) + 1, 7488)
        t = np.arange(n) / fs
        # phase 0 is a rising zero crossing of the tone; falling is half a period later
        f = max(self._signal(0)[0], key=lambda q: q[1], default=(1000.0,))[0]
        off = 0.5 / f if str(s["TRIG:SLOP"]).startswith("FALL") else 0.0
        self.trace = (list(t), list(self._synth(0, t + off, fs)), list(self._synth(1, t + off, fs)))
        self._wait(0.2)


def _short(c):
    """One spelling for the forms in use: SENS1:x = SENS:x, and capitals (file names excepted)."""
    c = " ".join(c.split()).upper()
    return c.replace("SENS1:", "SENS:", 1)


def _lines(y, f0, kmax):
    """The harmonics of one period of a signal with fundamental f0, as (frequency, rms, sine phase)."""
    z = np.fft.rfft(y) / len(y) * 2
    top = np.abs(z[1:]).max()
    return [(k * f0, abs(z[k]) / math.sqrt(2), float(np.angle(z[k])) + math.pi / 2)
            for k in np.nonzero(np.abs(z) > top * 1e-9)[0] if 1 <= k <= kmax]
