"""
headline.py - a run's result in one line, for the results index and the web UI's run history.

Read from the CSV files in the run's folder, so it works for old runs as well as new ones and for
runs that stopped half-way: it reports whatever was measured. Covers dac_test.py, analog_test.py,
adc_test.py and the old M51 spectra; other scripts set rep.headline themselves.

Every figure is the worse channel. Where sample rates differ, a range from best to worst is given.
"""
import csv
import json
import math
import os

MAX_PARTS = 6
UPL_FLOOR = -102.0          # dB THD+N: from here down it is mostly the UPL's own residual


def _rows(d, name):
    try:
        with open(os.path.join(d, name), newline="", encoding="utf-8") as fp:
            return list(csv.DictReader(line for line in fp if not line.startswith("#")))
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def _n(v):
    """A number, or None for blanks and the UPL's 'no value' readings (9.93e37, -240 dB)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or abs(v) > 9e36 or v <= -200 else v


def _worst(rows, cols=("L", "R"), pick=max):
    """One figure per sample rate: the worse channel."""
    out = {}
    for r in rows:
        vals = [v for v in (_n(r.get(c)) for c in cols) if v is not None]
        if vals:
            k = r.get("fs", "")
            out[k] = pick(vals + ([out[k]] if k in out else []))
    return sorted(out.values())


def _span(vals, unit, spec="%.0f", tol=1.0, higher_is_better=False):
    if not vals:
        return ""
    lo, hi = vals[0], vals[-1]
    if hi - lo < tol:
        return (spec % (lo if higher_is_better else hi)) + unit
    a, b = (hi, lo) if higher_is_better else (lo, hi)
    return (spec % a) + " to " + (spec % b) + unit


def _khz(fs):
    return "%g kHz" % (float(fs) / 1000) if fs else "?"


def _volts(v):
    return "%.0f mV" % (v * 1000) if v < 0.1 else "%.3g V" % v


def _thdn(vals, where=""):
    if not vals:
        return ""
    return "THD+N " + _span(vals, " dB") + where + (" (near the UPL's own limit)" if vals[-1] <= UPL_FLOOR else "")


def response_rows(d):
    """fr.csv's readings of the tone itself (selective, RMSS), so noise and images don't count as
    response. Broadband (RMS) only where the selective filter couldn't be used."""
    sets = {}
    for r in _rows(d, "fr.csv"):
        f = _n(r.get("freq_Hz"))
        if f is None or _n(r.get("L_V")) is None:
            continue
        if r.get("mode") == "RMSS" and r.get("analyzer") == "A100" and f < 60:
            continue                     # that filter can't be installed there; older runs logged junk
        both = sets.setdefault((r.get("fs"), r.get("analyzer"), r.get("pass")), {"RMSS": [], "RMS": []})
        both.setdefault(r.get("mode"), []).append((f, r))
    out = []
    for both in sets.values():
        have = both["RMSS"]                      # the two sweeps' frequencies differ by a hair
        fill = [q for q in both["RMS"] if not any(abs(q[0] / f - 1) < 0.02 for f, _ in have)]
        out += [r for _, r in sorted(have + fill, key=lambda q: q[0])]
    return out


def _response(d):
    rows = response_rows(d)
    ref = "L_dB_re1k" if rows and "L_dB_re1k" in rows[0] else "L_dB_re997"
    devs, lr = [], []
    riaa = any(r.get("riaa_dB_re1k") for r in rows)
    for r in rows:
        f = _n(r.get("freq_Hz"))
        if f is None or not 19.9 <= f <= 20100:
            continue
        ideal = _n(r.get("riaa_dB_re1k")) or 0.0
        devs += [v - ideal for v in (_n(r.get(ref)), _n(r.get("R" + ref[1:]))) if v is not None]
        lr += [abs(v) for v in [_n(r.get("LminusR_dB"))] if v is not None]
    if not devs:
        return ""
    s = "%s %+.1f/%+.1f dB" % ("RIAA error" if riaa else "response", max(devs + [0]), min(devs + [0]))
    return s + (", channels differ by up to %.1f dB" % max(lr) if lr and max(lr) >= 0.5 else "")


def _imd(d):
    rows, out = _rows(d, "imd.csv"), []
    for name in ("SMPTE", "CCIF"):
        # not the SMPTE-vs-carrier extras: the first row per rate is the standard signal
        first = {}
        for r in rows:
            if r.get("test", "").startswith(name):
                first.setdefault(r.get("fs", ""), r)
        v = _worst(first.values(), ("L_dB", "R_dB"))
        if v:
            out.append(name + " IMD " + _span(v, " dB"))
    return out


def _common(d):
    out = [_response(d)] + _imd(d)
    x = [r for r in _rows(d, "xtalk.csv") if _n(r.get("freq_Hz")) == 1000.0]
    v = _worst(x, ("LtoR_dB", "RtoL_dB"))
    out.append("crosstalk %s" % _span(v, " dB") if v else "")
    z = _worst(_rows(d, "zout.csv"), ("Zout_ohm",))
    out.append("output %.0f ohm" % z[-1] if z else "")
    return out


def _dac(d):
    check, thdn = _rows(d, "check.csv"), _rows(d, "thdn.csv")
    bad = [_khz(r["fs"]) for r in check if r.get("locked") == "False"]
    out = ["NO LOCK at " + ", ".join(bad)] if bad else []
    v = _worst([r for r in check if r.get("locked") == "True"], ("fullscale_L_V", "fullscale_R_V"))
    if v:
        out.append((_volts(v[-1]) if v[-1] < 1.05 * v[0] else _volts(v[0]) + " to " + _volts(v[-1]))
                   + " at 0 dBFS")
    lev = [r for r in thdn if r.get("analyzer") == "A22" and r.get("sweep") == "level"
           and r.get("func") == "THDN" and _n(r.get("x")) == -1.0]
    out.append(_thdn(_worst(lev), " at -1 dBFS"))
    v = _worst([r for r in thdn if r.get("sweep") == "dynrange"], pick=min)
    out.append("dynamic range " + _span(v, " dB A", higher_is_better=True) if v else "")
    out += _common(d)
    lin = _rows(d, "linearity.csv")
    good = None
    for r in lin:
        e = [abs(x) for x in (_n(r.get("L_err_dB")), _n(r.get("R_err_dB"))) if x is not None]
        if not e or max(e) > 0.1:
            break
        good = _n(r.get("set_dBFS"))
    out.append("linear within 0.1 dB to %.0f dBFS" % good if good is not None and good < 0 else "")
    return out


def _clip_v(rows):
    """Input level where THD+N first rises through 1 % (-40 dB) on either channel, or None."""
    hits = []
    for ch in ("L", "R"):
        pts = [(_n(r["x"]), _n(r.get(ch))) for r in rows]
        pts = [p for p in pts if None not in p and p[0] > 0]
        if not pts:
            continue
        at = min(range(len(pts)), key=lambda i: pts[i][1])       # below the best point it's noise
        for (x0, y0), (x1, y1) in zip(pts[at:], pts[at + 1:]):
            if y0 <= -40 < y1:
                hits.append(x0 * (x1 / x0) ** ((-40 - y0) / (y1 - y0)))
                break
    return min(hits) if hits else None


def _analog(d):
    out = []
    for r in _rows(d, "check.csv"):
        if r.get("signal") == "False":
            out.append("NO SIGNAL")
        g = [v for v in (_n(r.get("gain_L_dB")), _n(r.get("gain_R_dB"))) if v is not None]
        out.append("gain %+.1f dB" % g[0] if g else "")
        if "INVERTED" in (r.get("polarity_L"), r.get("polarity_R")):
            out.append("polarity inverted")
    level = [r for r in _rows(d, "thdn.csv") if r.get("sweep") == "level" and r.get("func") == "THDN"]
    best = [min(v) for v in ([x for x in (_n(r.get(c)) for r in level) if x is not None] for c in "LR") if v]
    if best:
        out.append(_thdn([max(best)], " at best"))
    clip = _clip_v(level)
    out.append("clips at %s in" % _volts(clip) if clip else "")
    sn = [v for r in _rows(d, "noise.csv") if r.get("weighting") == "A" for v in [_n(r.get("SN_dB"))]
          if v is not None]
    out.append("S/N %.0f dB A" % min(sn) if sn else "")
    return out + _common(d)


def _adc(d):
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []

    def every(prefix):
        rows = []
        for n in names:
            fs = n[len(prefix):-4]
            if n.startswith(prefix) and n.endswith(".csv") and fs.isdigit():
                rows += [dict(r, fs=fs) for r in _rows(d, n)]
        return rows
    out = []
    v = _worst(every("check_"), ("level_dBFS",))
    out.append("records at " + _span(v, " dBFS", "%.1f", 0.2) if v else "")
    # THD+N at the frequency nearest 1 kHz, per rate
    near = {}
    for r in every("thdn_"):
        f = _n(r.get("freq_Hz"))
        if f and (r["fs"] not in near or abs(f - 1000) < abs(_n(near[r["fs"]]["freq_Hz"]) - 1000)):
            near[r["fs"]] = r
    out.append(_thdn(_worst(near.values(), ("ch1_thdn_dB", "ch2_thdn_dB")), " at 1 kHz"))
    v = _worst(every("noise_"), ("noise_dBFS",))
    out.append("noise " + _span(v, " dBFS") if v else "")
    devs = [x for r in every("fr_") if 19.9 <= (_n(r.get("freq_Hz")) or 0) <= 20100
            for x in (_n(r.get("ch1_dB")), _n(r.get("ch2_dB"))) if x is not None]
    out.append("response %+.1f/%+.1f dB" % (max(devs + [0]), min(devs + [0])) if devs else "")
    return out


# ---- spectra. A line only counts if it stands clear of the noise around it: on a smeared tone the raised
# noise reads like harmonics and hum at -35 dBc (Apple dongle, 2026-09-27).
CLEAR = 10.0                # dB above the noise next to it


class _Spectrum:
    """One FFT trace: levels in dB relative to its strongest line, the test tone."""
    def __init__(self, rows):
        pts = [(f, v) for f, v in ((_n(r.get("freq_Hz")), _n(r.get("level_V"))) for r in rows)
               if f is not None and v is not None]
        self.ok = len(pts) > 100
        if not self.ok:
            return
        self.f, v = [p[0] for p in pts], [max(p[1], 1e-12) for p in pts]
        self.res = self.f[1] - self.f[0]
        at = max(range(5, len(v)), key=v.__getitem__)       # not the DC bins
        self.y = [20 * math.log10(x / v[at]) for x in v]
        self.ok = sorted(self.y)[len(v) // 2] < -30 and at < len(v) - 1
        if not self.ok:
            return                                          # no tone in this spectrum
        a, b, c = self.y[at - 1:at + 2]                     # between bins: x9 for H9 needs the fraction
        self.f0 = self.f[at] + self.res * (0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0)
        rest = sum(x * x for i, x in enumerate(v) if abs(i - at) > 8 and self.f[i] >= 20)
        tone = sum(x * x for x in v[max(0, at - 8):at + 9])
        self.rest = 10 * math.log10(max(rest, 1e-30) / tone)

    def line(self, f, tol):
        """(level at f, does it stand clear of its surroundings)."""
        i, k = round((f - self.f[0]) / self.res), max(1, round(tol / self.res))
        near = self.y[max(0, i - k):i + k + 1]
        around = self.y[max(5, i - k - 25):max(5, i - k)] + self.y[i + k + 1:i + k + 26]
        if i < 0 or i >= len(self.y) or not near or not around:
            return None, False
        return max(near), max(near) > sorted(around)[len(around) // 2] + CLEAR


def _spectra(d, name, *keys):
    groups = {}
    for r in _rows(d, name):
        groups.setdefault(tuple(r.get(k, "") for k in keys), []).append(r)
    return [(k, s) for k, s in ((k, _Spectrum(g)) for k, g in groups.items()) if s.ok]


def _fft(d):
    spec = [s for _, s in _spectra(d, "fft.csv", "fs", "analyzer")]
    if not spec:
        return []
    dirty = max(s.rest for s in spec)
    if dirty > -40:
        return ["TONE NOT CLEAN: everything else adds up to %.0f dB" % dirty]
    out, harm, hum = [], [], []
    for s in spec:
        tol = max(3 * s.res, 1e-3 * s.f0)
        for k in range(2, 10):
            v, clear = s.line(k * s.f0, tol)
            if clear:
                harm.append((v, k))
        for m in (50, 60, 100, 120, 150, 180) if s.res <= 10 and s.f0 > 400 else ():
            v, clear = s.line(m, s.res)
            if clear:
                hum.append(v)
    out.append("strongest harmonic H%d %.0f dBc" % max(harm)[::-1] if harm else "no harmonics above the noise")
    out.append("hum %.0f dBc" % max(hum) if hum else "")
    return out


def _images(d):
    seen, any_ = [], False
    for (fs,), s in _spectra(d, "images.csv", "fs"):
        fs, any_ = _n(fs), True
        for f in (k * fs + q * s.f0 for k in (1, 2, 3) for q in (-1, 1)) if fs else ():
            v, clear = s.line(f, 3 * s.res)
            if clear:
                seen.append((v, f))
    if not any_:
        return []
    return ["strongest image %.0f dBc at %.0f kHz" % (max(seen)[0], max(seen)[1] / 1000) if seen
            else "no images above the noise"]


def _jtest(d):
    """Strongest thing within 3 kHz of the J-test's tone, 24-bit where there is one (the 16-bit signal
    has lines of its own there). Closer than 16 bins is the FFT window's skirt."""
    spec = _spectra(d, "jtest.csv", "fs", "bits")
    bits = max((k[1] for k, _ in spec), default="")
    lines, noise = [], []
    for (_fs, b), s in spec:
        if b != bits:
            continue
        near = [(y, f) for f, y in zip(s.f, s.y) if 16 * s.res < abs(f - s.f0) < 3000]
        if near:
            y, f = max(near)
            noise.append(y)
            if s.line(f, 2 * s.res)[1]:
                lines.append((y, abs(f - s.f0)))
    if not noise:
        return []
    if max(noise) > -80:
        return ["J-test NOT CLEAN: up to %.0f dBc next to the tone" % max(noise)]
    if lines and max(lines)[0] > -120:
        return ["J-test: strongest line %.0f dBc, %.0f Hz from the tone" % max(lines)]
    return ["J-test clean, nothing above %.0f dBc" % max(noise)]


def _jitter(d):
    rows = [r for r in _rows(d, "jitter.csv") if _n(r.get("sideband_dBc")) is not None]
    seen = [(_n(r["rejection_dB"]), _n(r["fj_Hz"])) for r in rows if _n(r.get("rejection_dB")) is not None]
    if seen:
        return ["jitter on the input reduced by only %.0f dB at %.0f Hz" % min(seen) if min(seen)[0] < 10 else
                "jitter on the input reduced by %.0f dB or more (least at %.0f Hz)" % min(seen)]
    hidden = [_n(r.get("predicted_dBc")) - _n(r.get("floor_dBc")) for r in rows
              if None not in (_n(r.get("predicted_dBc")), _n(r.get("floor_dBc")))]
    return ["no jitter sidebands, input jitter reduced by at least %.0f dB" % min(hidden)] if hidden else []


def _impulse(d):
    """From the summary rows. Not the ringing frequency or the step's pre-shoot: those are unreliable."""
    s = {}
    for r in _rows(d, "impulse.csv"):
        if r.get("kind") == "summary":
            s.setdefault(r.get("x"), []).append((r.get("fs"), r.get("L"), r.get("R")))
    kinds = {}
    for fs, *lr in s.get("type", ()):
        for v in lr:
            if v:
                kinds.setdefault(v.split(" (")[0], []).append(_khz(fs))
    if not kinds:
        return []
    out = [next(iter(kinds)) + ("" if "ringing" in next(iter(kinds)) else " filter") if len(kinds) == 1 else "filter " + ", ".join(
        "%s at %s" % (k, "/".join(dict.fromkeys(f))) for k, f in kinds.items())]
    if any("INVERTED" in str(v).upper() for q in s.get("polarity", ()) for v in q[1:]):
        out.append("polarity inverted")
    ends = [v for q in s.get("ring_end_us", ()) for v in map(_n, q[1:]) if v is not None]
    # how far down it could be followed: the script's own limit, 4x the noise but at most -60 dB
    floor = [v for q in s.get("floor_dB", ()) for v in map(_n, q[1:]) if v is not None]
    out.append("rings for %.2f ms%s" % (max(ends) / 1000, " (to %.0f dB)" % max(-60, max(floor) + 12)
                                        if floor else "") if ends else "")
    fr = [v for q in s.get("fr20k_dB", ()) for v in map(_n, q[1:]) if v is not None]
    out.append("%+.1f dB at 20 kHz" % max(fr, key=abs) if fr else "")
    return out


def _traces(d, name):
    """{fs: [(Hz, V), ...]} of a spectrum file; fs is "" for the analog suite."""
    out = {}
    for r in _rows(d, name):
        f, v = _n(r.get("freq_Hz")), _n(r.get("level_V"))
        if f is not None and v is not None and v > 0:
            out.setdefault(r.get("fs", ""), []).append((f, v))
    return out


def _filter(d):
    """White noise through the DAC: what is left just above half the sample rate, and further up."""
    above, far, peak = [], [], []
    for fs, pts in _traces(d, "filter.csv").items():
        fs = _n(fs)

        def band(lo, hi):
            v = [x * x for f, x in pts if lo <= f <= hi]
            return 10 * math.log10(sum(v) / len(v)) if v else None
        ref = band(500, 5000)
        if ref is None or not fs:
            continue
        for lo, hi, out in ((0.50, 0.51, above), (0.55, 0.60, far), (0.45, 0.46, peak)):
            v = band(lo * fs, hi * fs)
            if v is not None:
                out.append(v - ref)
    if not above or not far:
        return []
    if max(peak, default=0) > 6:
        return ["FILTER TEST NOT CLEAN: %+.0f dB peak below fs/2" % max(peak)]
    if min(far) > -10:
        return ["no filter to speak of (%s at 0.55 fs)" % _span(sorted(far), " dB")]
    return ["filter %s just above fs/2, %s at 0.55 fs" % (_span(sorted(above), " dB"), _span(sorted(far), " dB"))]


def _multitone(d):
    """Strongest thing between the 17 tones, relative to the strongest tone. Same rules as the scripts:
    a tone from the PC isn't on an FFT bin, so its skirt needs more room (16 bins, not 4)."""
    try:
        with open(os.path.join(d, "run.json"), encoding="utf-8") as fp:
            words = " ".join(str(v) for k, v in json.load(fp).get("meta") or [] if k == "Command").split()
    except (OSError, ValueError):
        words = []
    room = 16 if "pc" in words or "--source=pc" in words else 4
    worst = []
    for fs, pts in _traces(d, "multitone.csv").items():
        if len(pts) < 100:
            continue
        res, top = pts[1][0] - pts[0][0], min(20000.0, 0.45 * (_n(fs) or 1e9))
        tones = []
        for i in range(17):
            f = 20.0 * (top / 20.0) ** (i / 16)
            near = [(v, x) for x, v in pts if abs(x - f) <= 3 * res]
            if near:
                tones.append(max(near))
        rest = [(v, x) for x, v in pts if 20 <= x <= 20000 and all(abs(x - t) > room * res for _, t in tones)]
        if tones and rest:
            v, x = max(rest)
            worst.append((20 * math.log10(v / max(tones)[0]), x))
    if not worst:
        return []
    if max(worst)[0] > -40:
        return ["MULTITONE NOT CLEAN: up to %.0f dBc between the tones" % max(worst)[0]]
    return ["multitone products up to %.0f dBc (%.0f Hz)" % max(worst)]


def _signal(d, parts):
    """The tests on the signal's fine structure, only as far as there is room in the line."""
    out = [p for p in parts if p]
    for test in (_impulse, _jitter, _jtest, _fft, _images, _filter, _multitone):
        if len(out) < MAX_PARTS:
            out += [p for p in test(d) if p]
    return out


KINDS = {"dac": lambda d: _signal(d, _dac(d)), "analog": lambda d: _signal(d, _analog(d)), "adc": _adc,
         "m51_jitter_fft": _fft}


def from_dir(test, d, command=""):
    """One line about the run in folder d, or "" if there is nothing to say."""
    if test not in KINDS:
        return ""
    if "--dry-run" in command.split():
        return "Dry run: nothing was measured"
    return "; ".join([p for p in KINDS[test](d) if p][:MAX_PARTS])


def of_run(run, d):
    """The headline of a finished run: its own, else worked out from its files. run: run.json."""
    if run.get("headline"):
        return run["headline"]
    cmd = next((str(v) for k, v in run.get("meta") or [] if k == "Command"), "")
    try:
        return from_dir(run.get("test"), d, cmd)
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
        return ""                                  # an odd old file must not hide the run


if __name__ == "__main__":                          # list them all: python headline.py
    import report
    for base, _dirs, files in sorted(os.walk(report.RESULTS)):
        if "run.json" in files:
            with open(os.path.join(base, "run.json"), encoding="utf-8") as fp:
                print(os.path.relpath(base, report.RESULTS), "|", of_run(json.load(fp), base))
