"""
headline.py - a run's result in one line, for the results index and the web UI's run history.

Read from the CSV files in the run's folder, so it works for old runs as well as new ones and for
runs that stopped half-way: it reports whatever was measured. Covers dac_test.py, analog_test.py and
adc_test.py; other scripts set rep.headline themselves.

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


KINDS = {"dac": _dac, "analog": _analog, "adc": _adc}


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
    except (KeyError, TypeError, ValueError):      # an odd old file must not hide the run
        return ""


if __name__ == "__main__":                          # list them all: python headline.py
    import report
    for base, _dirs, files in sorted(os.walk(report.RESULTS)):
        if "run.json" in files:
            with open(os.path.join(base, "run.json"), encoding="utf-8") as fp:
                print(os.path.relpath(base, report.RESULTS), "|", of_run(json.load(fp), base))
