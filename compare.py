"""
compare.py - two runs side by side: what was set differently, the figures with their change, and both
runs' graphs overlaid.

    python compare.py results/dac/rog14_20260925-234128 results/dac/mystery_all_20260925-220137

Give the earlier (reference) run first: every change is "second minus first". Works on any two runs of
the same kind (dac_test, analog_test, adc_test, upl_selftest), old ones included, because it reads
the CSV files they left. Writes results/compare/<first>__<second>/report.html; repeating a comparison
overwrites it. The web UI's Compare button runs this.
"""
import argparse
import bisect
import json
import math
import os
import re
import sys

from headline import _clip_v, _n, _rows, response_rows
from report import RESULTS, ROOT, Run, fmt, slug

FILES = {"dac": ("check", "fr", "thdn", "imd", "imdlevel", "xtalk", "zout", "linearity", "fft"),
         "analog": ("check", "fr", "thdn", "noise", "imd", "imdlevel", "xtalk", "zout", "zin", "fft"),
         "adc": ("check_", "fr_", "thdn_", "noise_"),
         "selftest": ("readings",)}
IGNORE = {"--port", "--baud", "--timeout", "--label", "--outdir", "--preserve", "--state-file",
          "--stay-remote", "--no-preflight", "--dut-spec", "--dut-port", "--max-time"}
A_COL, B_COL = "#4a3aa7", "#1baf7a"          # not blue/orange: those mean left/right in every report


def comparable(test, d):
    """Does this run folder hold anything that can be compared?"""
    if test not in FILES:
        return False
    try:
        names = os.listdir(d)
    except OSError:
        return False
    if test == "adc":
        return any(n.endswith(".csv") and n.startswith(FILES["adc"]) for n in names)
    return any(f + ".csv" in names for f in FILES[test])


# --------------------------------------------------------------------------- reading a run
class Loaded:
    def __init__(self, d):
        self.dir = os.path.abspath(d)
        with open(os.path.join(self.dir, "run.json"), encoding="utf-8") as fp:
            self.run = json.load(fp)
        self.test = self.run.get("test")
        self.meta = {k: str(v) for k, v in self.run.get("meta") or []}
        self.name = self.run.get("label") or os.path.basename(self.dir)
        self.curves = {}        # (kind, fs, detail) -> [(x, left, right)]
        self.figures = {}       # (figure, fs) -> (left, right)
        getattr(self, "_" + self.test)()

    def curve(self, kind, rows, x, l, r, fs="fs", detail=lambda q: ""):
        for q in rows:
            xv = _n(q.get(x))
            if xv is not None:
                self.curves.setdefault((kind, q.get(fs, ""), detail(q)), []).append(
                    (xv, _n(q.get(l)), _n(q.get(r))))

    def fig(self, name, fs, left, right=None):
        if left is not None or right is not None:
            self.figures[(name, fs)] = (left, right)

    def _common(self, ref):
        d = self.dir
        fr = [q for q in response_rows(d) if q.get("pass", "1") == "1"]
        self.curve("fr", fr, "freq_Hz", "L_" + ref, "R_" + ref)
        th = _rows(d, "thdn.csv")
        for func in ("THDN", "THD"):
            for sweep in ("freq", "level"):
                self.curve("%s_%s" % (func, sweep),
                           [q for q in th if q.get("func") == func and q.get("sweep") == sweep
                            and q.get("analyzer") == "A22"], "x", "L", "R")
        self.curve("xtalk", _rows(d, "xtalk.csv"), "freq_Hz", "LtoR_dB", "RtoL_dB")
        self.curve("imdlevel", _rows(d, "imdlevel.csv"), "level_dBFS" if self.test == "dac" else "vin_V",
                   "L_dB", "R_dB", detail=lambda q: q.get("test", ""))
        seen = set()
        for q in _rows(d, "imd.csv"):
            name = q.get("test", "").split("_")[0]
            if name in ("SMPTE", "CCIF") and (name, q.get("fs", "")) not in seen:   # first = standard signal
                seen.add((name, q.get("fs", "")))
                self.fig(name + " IMD (dB)", q.get("fs", ""), _n(q.get("L_dB")), _n(q.get("R_dB")))
        z = {q.get("channel"): q for q in _rows(d, "zout.csv")}
        if z:
            fs = next(iter(z.values())).get("fs", "")
            self.fig("Output impedance (ohm)", fs, *[_n(z.get(c, {}).get("Zout_ohm")) for c in "LR"])
        for (kind, fs, _), pts in list(self.curves.items()):
            for f, lab in ((20, "20 Hz"), (20000, "20 kHz")) if kind == "fr" else ():
                self.fig("Response at %s (dB re 1 kHz)" % lab, fs, *at(pts, f))
            if kind == "xtalk":
                self.fig("Crosstalk at 1 kHz (dB)", fs, *at(pts, 1000, exact=True))
        # spectra, one trace each
        spec = {}
        for q in _rows(d, "fft.csv"):
            f, v = _n(q.get("freq_Hz")), _n(q.get("level_V"))
            if f and v and v > 0:
                spec.setdefault(q.get("fs", ""), []).append((f, 20 * math.log10(v), None))
        for fs, pts in spec.items():
            top = max(p[1] for p in pts)
            self.curves[("fft", fs, "")] = [(f, y - top, None) for f, y, _ in pts]

    def _dac(self):
        self._common("dB_re997")
        for q in _rows(self.dir, "check.csv"):
            if q.get("locked") == "True":
                self.fig("Full-scale output (V)", q["fs"], _n(q.get("fullscale_L_V")), _n(q.get("fullscale_R_V")))
        for (kind, fs, _), pts in list(self.curves.items()):
            if kind in ("THDN_level", "THD_level"):
                self.fig(("THD+N" if "N" in kind[:4] else "THD") + " at -1 dBFS (dB)", fs, *at(pts, -1, exact=True))
        for q in _rows(self.dir, "thdn.csv"):
            if q.get("sweep") == "dynrange":
                self.fig("Dynamic range (dB A)", q["fs"], _n(q.get("L")), _n(q.get("R")))
            elif q.get("sweep") == "idle":
                self.fig("Idle noise, A-weighted (uV)", q["fs"],
                         *[None if _n(q.get(c)) is None else _n(q[c]) * 1e6 for c in "LR"])
        self.curve("linearity", _rows(self.dir, "linearity.csv"), "set_dBFS", "L_err_dB", "R_err_dB")

    def _analog(self):
        self._common("dB_re1k")
        for q in _rows(self.dir, "check.csv"):
            self.fig("Gain (dB)", "", _n(q.get("gain_L_dB")), _n(q.get("gain_R_dB")))
        level = [q for q in _rows(self.dir, "thdn.csv") if q.get("sweep") == "level" and q.get("func") == "THDN"]
        if level:
            self.fig("Best THD+N (dB)", "", *[min((v for v in (_n(q.get(c)) for q in level) if v is not None),
                                                  default=None) for c in "LR"])
            self.fig("Input at 1 % THD+N (V)", "", _clip_v(level))
        noise = {(q.get("weighting"), q.get("channel")): q for q in _rows(self.dir, "noise.csv")}
        for col, name in (("SN_dB", "S/N (dB A)"), ("EIN_dBu", "Input noise (dBu A)")):
            self.fig(name, "", *[_n(noise.get(("A", c), {}).get(col)) for c in "LR"])
        zin = {q.get("channel"): q for q in _rows(self.dir, "zin.csv") if _n(q.get("freq_Hz")) == 1000}
        self.fig("Input impedance (kohm)", "", *[None if _n(zin.get(c, {}).get("Zin_ohm")) is None
                                                 else _n(zin[c]["Zin_ohm"]) / 1000 for c in "LR"])

    def _adc(self):
        for n in sorted(os.listdir(self.dir)):
            m = re.fullmatch(r"(check|fr|thdn|noise)_(\d+)\.csv", n)
            if not m:
                continue
            kind, fs = m.groups()
            rows = [dict(q, fs=fs) for q in _rows(self.dir, n)]
            if kind == "fr":
                self.curve("fr", rows, "freq_Hz", "ch1_dB", "ch2_dB")
                for f, lab in ((20, "20 Hz"), (20000, "20 kHz")):
                    self.fig("Response at %s (dB re 1 kHz)" % lab, fs, *at(self.curves[("fr", fs, "")], f))
            elif kind == "thdn":
                self.curve("THDN_freq", rows, "freq_Hz", "ch1_thdn_dB", "ch2_thdn_dB")
                self.fig("THD+N at 1 kHz (dB)", fs, *at(self.curves[("THDN_freq", fs, "")], 1000))
            else:
                col, name = (("level_dBFS", "Recorded level (dBFS)") if kind == "check"
                             else ("noise_dBFS", "Noise (dBFS)"))
                v = [_n(q.get(col)) for q in rows] + [None, None]
                self.fig(name, fs, v[0], v[1])

    def _selftest(self):
        self.readings, count = {}, {}
        for q in _rows(self.dir, "readings.csv"):
            k = (q.get("section"), q.get("set"), q.get("channel"))
            count[k] = count.get(k, 0) + 1                  # the same point on several ranges
            self.readings[k + (count[k],)] = q


def at(pts, x, exact=False):
    """(left, right) at x: the point there, or interpolated along log frequency between neighbours."""
    pts = sorted(pts, key=lambda p: p[0])
    for p in pts:
        if abs(p[0] - x) <= 0.02 * abs(x):
            return p[1], p[2]
    i = bisect.bisect([p[0] for p in pts], x)
    if exact or not 0 < i < len(pts) or pts[i - 1][0] <= 0:
        return None, None
    a, b = pts[i - 1], pts[i]
    t = math.log(x / a[0]) / math.log(b[0] / a[0])
    return tuple(None if a[c] is None or b[c] is None else a[c] + t * (b[c] - a[c]) for c in (1, 2))


# --------------------------------------------------------------------------- settings
def options(run):
    """{option: value} from the command a run recorded; "yes" for a switch. The test itself is 'test'."""
    words = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', run.meta.get("Command", ""))]
    if not words:
        return {}
    switches = set()
    for base in (ROOT, os.path.join(ROOT, "measurements")):
        try:
            with open(os.path.join(base, os.path.basename(words[0].replace("\\", "/"))), encoding="utf-8") as fp:
                switches |= set(re.findall(r'"(--[\w-]+)",(?:\s*dest="\w+",)?\s*action="store_', fp.read()))
        except OSError:
            pass
    out, i = {}, 1
    while i < len(words):
        w, eq, val = words[i].partition("=")
        i += 1
        if not w.startswith("--"):
            out["test"] = w
        elif w in switches:
            out[w] = "yes"
        else:
            if not eq and i < len(words):
                val = words[i]
                i += 1
            out[w] = val
    if "--fs" in out:
        out["--fs"] += " Hz"
    return {k: v for k, v in out.items() if k not in IGNORE}


def _settings(a, b):
    """[(what, first, second)] for everything set differently, and whether it can shift the readings."""
    oa, ob = options(a), options(b)
    rows = [(k.lstrip("-"), oa.get(k, "(default)"), ob.get(k, "(default)"))
            for k in sorted(set(oa) | set(ob)) if oa.get(k) != ob.get(k)]
    matters = [r[0] for r in rows if r[0] not in ("test", "fs", "device", "settle", "relock", "target",
                                                  "set-level", "dut", "dut-out", "with-impulse")]
    for k in ("UPL", "Source", "Generator", "Input level", "DUT", "DUT settings", "DUT volume setting",
              "Serial number"):
        va, vb = a.meta.get(k), b.meta.get(k)
        if va != vb and (va or vb):
            rows.append((k, va or "(not recorded)", vb or "(not recorded)"))
    da, db = a.run.get("device_name"), b.run.get("device_name")
    if da != db:
        rows.append(("Audio device", da or "(not recorded)", db or "(not recorded)"))
    return rows, matters


# --------------------------------------------------------------------------- the report
# figure -> (smallest change worth a mention, +1 if higher is better / -1 lower / 0 neither, unit)
NOTABLE = [("THD+N", 1.0, -1, "dB"), ("Best THD+N", 1.0, -1, "dB"), ("Dynamic range", 1.0, 1, "dB"),
           ("S/N", 1.0, 1, "dB"), ("Noise", 1.0, -1, "dB"), ("Response at 20 kHz", 0.2, 0, "dB"),
           ("Response at 20 Hz", 0.2, 0, "dB"), ("SMPTE IMD", 2.0, -1, "dB"), ("CCIF IMD", 2.0, -1, "dB"),
           ("Crosstalk", 3.0, -1, "dB"), ("Gain", 0.1, 0, "dB")]

ORDER = ["Full-scale", "Gain", "Recorded", "THD+N", "Best THD+N", "THD ", "Input at 1", "Dynamic", "Idle",
         "S/N", "Input noise", "Noise", "Response", "SMPTE", "CCIF", "Crosstalk", "Output imp", "Input imp"]


def _change(name, x, y):
    if x is None or y is None:
        return None
    if name.endswith("(V)") and x > 0 and y > 0:
        return 20 * math.log10(y / x)               # a ratio says more than a voltage difference
    return y - x


def _headline(shared, a, b):
    parts = []
    for prefix, least, better, unit in NOTABLE:
        ch = [c for (name, fs) in shared if name.startswith(prefix)
              for c in [_change(name, u, v) for u, v in zip(a.figures[(name, fs)], b.figures[(name, fs)])]
              if c is not None]
        if not ch:
            continue
        big = max(ch, key=abs)
        if abs(big) < least:
            continue
        word = ("better" if big * better > 0 else "worse") if better else ("higher" if big > 0 else "lower")
        full = next(n for n, _ in shared if n.startswith(prefix)).split(" (")[0]
        mixed = any(c * big < 0 and abs(c) >= least for c in ch)
        parts.append((abs(big) / least, "%s %s%.1f %s %s" % (full, "up to " if max(ch) - min(ch) > least else "", abs(big), unit, word)
                     + (" (but the other way elsewhere)" if mixed else "")))
    parts = [text for _, text in sorted(parts, key=lambda q: -q[0])]        # biggest news first
    v = [abs(_change(n, u, w) or 0) for (n, fs) in shared if n.endswith("(V)") and n.startswith("Full")
         for u, w in zip(a.figures[(n, fs)], b.figures[(n, fs)])]
    if v and max(v) >= 0.2:
        parts.insert(0, "output level %.1f dB different" % max(v))
    return "%s compared with %s: %s" % (b.name, a.name, "; ".join(parts[:5]) or "no meaningful difference")


CURVES = [("fr", "Frequency response", "Frequency (Hz)", "dB re 1 kHz", True),
          ("THDN_freq", "THD+N vs frequency", "Frequency (Hz)", "THD+N (dB)", True),
          ("THDN_level", "THD+N vs level", None, "THD+N (dB)", False),
          ("THD_level", "THD vs level", None, "THD (dB)", False),
          ("xtalk", "Crosstalk", "Frequency (Hz)", "dB", True),
          ("imdlevel", "IMD vs level", None, "IMD (dB)", False),
          ("linearity", "Linearity error", "Set level (dBFS)", "Error (dB)", False),
          ("fft", "Spectrum of the test tone", "Frequency (Hz)", "dB re the tone", True)]


def _curves(rep, a, b, na, nb):
    volts = a.test == "analog"
    for kind, title, xl, yl, logx in CURVES:
        keys = [k for k in a.curves if k[0] == kind and k in b.curves]
        if keys:
            rep.heading(title)
        for k in keys:
            _, fs, detail = k
            tag = ", ".join(t for t in (detail, "%g kHz" % (int(fs) / 1000) if fs else "") if t)
            mono = kind == "fft"
            series = []
            for run, name, col in ((a, na, A_COL), (b, nb, B_COL)):
                pts = sorted(run.curves[k])
                for c, side, ls in ((1, "left", "-"), (2, "right", "--")):
                    if any(p[c] is not None for p in pts):
                        lab = name if mono else "%s, %s" % (name, side if kind != "xtalk" else
                                                            {"left": "L to R", "right": "R to L"}[side])
                        series.append((lab, [p[0] for p in pts], [p[c] if p[c] is not None else math.nan
                                                                  for p in pts],
                                       {"color": col, "linestyle": ls, "linewidth": 0.8 if mono else 1.6,
                                        "alpha": 0.75 if mono else 1.0}))
            fname = "_".join(x for x in (kind, detail, fs) if x)
            rep.plot(fname, series, title=title + (", " + tag if tag else ""),
                     xlabel=xl or ("Input (V)" if volts else "Level (dBFS)"), ylabel=yl,
                     logx=logx or (volts and xl is None), markers=False)
            if kind == "fr":
                diff = [(x, *[None if None in (p, q) else q - p for p, q in zip(at(a.curves[k], x), (l, r))])
                        for x, l, r in sorted(b.curves[k])]
                s = [(side, [p[0] for p in diff], [p[c] if p[c] is not None else math.nan for p in diff],
                      {"color": col}) for c, side, col in ((1, "left", "#2a78d6"), (2, "right", "#eb6834"))
                     if any(p[c] is not None for p in diff)]
                if s:
                    rep.plot(fname + "_change", s, title="Change in response (%s minus %s)%s" % (
                        nb, na, ", " + tag if tag else ""), xlabel=xl, ylabel="dB", logx=True, height=3.0,
                        hlines=[(0, None)])


def _selftest(rep, a, b, na, nb):
    rows = []
    for k, qa in a.readings.items():
        qb = b.readings.get(k)
        x, y = _n(qa.get("measured")), _n(qb.get("measured")) if qb else None
        if x is None or y is None:
            continue
        nominal, tol = _n(qa.get("set")), _n(qa.get("tolerance"))
        da, db = _n(qa.get("deviation")), _n(qb.get("deviation"))
        if nominal is not None and None not in (da, db, tol) and tol > 0:
            moved = (db - da) / tol                         # share of the allowed deviation
        else:
            moved = None
        rows.append((k[0], k[2], qa.get("set") or "limit", x, y, y - x, moved,
                     qb.get("ok") == "True", qa.get("ok") == "True"))
    if not rows:
        return None, []
    lim = [r for r in rows if r[6] is None]
    acc = sorted((r for r in rows if r[6] is not None), key=lambda r: -abs(r[6]))
    if lim:
        rep.table(["Check", "Channel", na, nb, "Change"], [(r[0], r[1], r[3], r[4], r[5]) for r in lim],
                  title="Noise and distortion checks")
    if acc:
        rep.table(["Check", "Channel", "Set to", na, nb, "Moved (% of tolerance)"],
                  [(r[0], r[1], r[2], r[3], r[4], 100 * r[6]) for r in acc[:20]],
                  title="Accuracy: the 20 readings that moved most", formats=[None] * 5 + ["+.1f"])
    worst = max((abs(r[6]) for r in acc), default=0)
    now_bad = [r for r in rows if not r[7] and r[8]]
    head = "%s compared with %s: %d readings, largest move %.0f %% of its tolerance" % (
        b.name, a.name, len(rows), 100 * worst)
    return head + ("; %d newly out of tolerance" % len(now_bad) if now_bad else "; none newly out of tolerance"), rows


def _cell(v):
    return "" if v is None else fmt(float(v), ".2f" if abs(v) < 1000 else ".0f")


def compare(dir_a, dir_b, outdir=None):
    a, b = Loaded(dir_a), Loaded(dir_b)
    if a.test != b.test:
        raise SystemExit("These are different kinds of run (%s and %s)." % (a.test, b.test))
    if a.name == b.name:                                    # tell them apart by time
        a.name, b.name = ["%s (%s)" % (r.name, r.run.get("started", "")[5:16]) for r in (a, b)]
        if a.name == b.name:
            a.name, b.name = os.path.basename(a.dir), os.path.basename(b.dir)
    shared = [k for k in a.figures if k in b.figures]
    if a.test != "selftest" and not shared and not any(k in b.curves for k in a.curves):
        raise SystemExit("These two runs have no measurement in common: they ran different tests, or at "
                         "different sample rates.")
    out = outdir or os.path.join(RESULTS, "compare", "%s__%s" % (slug(os.path.basename(a.dir)),
                                                                slug(os.path.basename(b.dir))))
    # not a "with": nothing may be printed over an earlier comparison's summary.txt by accident
    rep = Run("compare", label="%s vs %s" % (a.name, b.name), outdir=out, title="Comparison", console=False)
    lines = []
    for word, r in (("First run", a), ("Second run", b)):
        rep.info(word, "%s, %s, %s" % (r.name, r.run.get("started", ""), r.run.get("status", "")))
        lines.append("%s: %s (%s). %s" % (word, r.name, r.run.get("started", ""),
                                          "" if r.run.get("status") == "complete" else "NOT COMPLETE"))
        if "--dry-run" in r.meta.get("Command", "").split():
            rep.note("%s was a dry run: its numbers are made up." % r.name, warn=True)
            lines.append("%s was a DRY RUN, its numbers are made up." % r.name)
    diffs, matters = _settings(a, b)
    if diffs:
        rep.table(["Setting", a.name, b.name], diffs, title="Set differently")
        lines += ["Set differently: %s: %s / %s" % d for d in diffs]
    if matters:
        msg = "The runs used different settings (%s), so part of the change may come from those." % ", ".join(matters)
        rep.note(msg, warn=True)
        lines.append(msg)
    if a.test == "selftest":
        head, rows = _selftest(rep, a, b, a.name, b.name)
        if head is None:
            raise SystemExit("These selftests have no readings in common.")
        rep.headline = head
        lines += ["%s %s set %s: %.6g -> %.6g" % r[:5] for r in rows]
    else:
        rep.headline = _headline(shared, a, b)
        rates = lambda r: {k[1] for k in list(r.figures) + list(r.curves) if k[1]}
        only = sorted(rates(a) ^ rates(b), key=int)
        if only:
            rep.note("Only one of the runs covers %s, so that is left out."
                     % ", ".join("%g kHz" % (int(f) / 1000) for f in only))
        many = any(fs for _, fs in shared)
        order = {n: next((i for i, p in enumerate(ORDER) if n.startswith(p)), len(ORDER)) for n, _ in shared}
        table = []
        for name, fs in sorted(shared, key=lambda k: (order[k[0]], k[0], int(k[1] or 0))):
            (al, ar), (bl, br) = a.figures[(name, fs)], b.figures[(name, fs)]
            ch = [_change(name, al, bl), _change(name, ar, br)]
            unit = " dB" if name.endswith("(V)") else ""
            table.append((name,) + (("%g kHz" % (int(fs) / 1000) if fs else "",) if many else ())
                         + tuple(_cell(v) for v in (al, ar, bl, br))
                         + tuple("" if c is None else "%+.2f%s" % (c, unit) for c in ch))
        if table:
            rep.table(["Figure"] + (["Rate"] if many else [])
                      + [a.name + " L", a.name + " R", b.name + " L", b.name + " R", "Change L", "Change R"],
                      table, title="Figures")
            lines += ["Figures (first L, first R, second L, second R, change L, change R):"]
            lines += ["  " + " | ".join(str(c) for c in t) for t in table]
        rep.note("Noise and distortion usually repeat within about 1 dB, response within 0.05 dB; smaller "
                 "changes than that mean nothing. THD+N below about -102 dB is mostly the UPL itself.")
        _curves(rep, a, b, a.name, b.name)
    with open(rep.path("summary.txt"), "w", encoding="utf-8") as fp:
        fp.write(rep.headline + "\n\n" + "\n".join(lines) + "\n")
    print(rep.headline)
    rep.finish()
    return rep


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("first", help="the earlier or reference run's folder")
    p.add_argument("second", help="the run to compare with it")
    p.add_argument("--outdir", help="write the report here instead of results/compare/")
    a = p.parse_args()
    for d in (a.first, a.second):
        if not os.path.isfile(os.path.join(d, "run.json")):
            p.error("%s is not a run folder (no run.json)" % d)
        with open(os.path.join(d, "run.json"), encoding="utf-8") as fp:
            if not comparable(json.load(fp).get("test"), d):
                p.error("%s has nothing that can be compared" % d)
    if os.path.abspath(a.first) == os.path.abspath(a.second):
        p.error("that is the same run twice")
    compare(a.first, a.second, a.outdir)


if __name__ == "__main__":
    sys.exit(main())
