"""The analog test's part of the web UI and the reports, the DCX2496 included (see plugins/README.md)."""
from headline import common, number, read_csv, signal, thdn_text, volts
from plugin_host import measurements, plan, question

TILES = [
    {"label": "Preamp or line stage", "hint": "analog in and out; also buffers and EQs",
     "answers": {"domain": "aa"}},
    {"label": "Phono stage", "hint": "moving magnet: 5 mV in, checked against RIAA",
     "answers": {"domain": "aa", "phono": True, "vin": "0.005"}},
    {"label": "Behringer DCX2496", "hint": "crossovers, limiter, gain and more",
     "answers": {"domain": "dd", "dd_dev": "dcx"}},
]

DOMAINS = [
    {"value": "aa", "label": "Analog → Analog",
     "hint": "a preamp, line stage, buffer, filter or EQ"},
    {"value": "dd", "label": "Digital → Digital",
     "hint": "a digital processor (e.g. the Behringer DCX2496)"},
]

# subcommand, label, hint
ANALOG = [
    ("check", "Quick check", "gain, L/R, DC, polarity"),
    ("fr", "Frequency response", ""),
    ("thdn", "THD+N (vs frequency & level)", ""),
    ("xtalk", "Stereo separation (crosstalk)", ""),
    ("zout", "Output impedance", ""),
    ("zin", "Input impedance", ""),
    ("all", "Everything (full suite)", ""),
]

DCX = [
    ("fr", "Frequency response", ""),
    ("thdn", "THD+N (vs frequency & level)", ""),
    ("xover", "Crossover slopes", ""),
    ("gainlaw", "Gain law (accuracy vs setting)", ""),
    ("limiter", "Limiter behaviour", ""),
    ("xtalk", "Stereo separation (crosstalk)", ""),
    ("all", "Everything (full suite)", ""),
]


def _label(rows, sub):
    return next((lbl for v, lbl, _h in rows if v == sub), sub)


def ask_analog(a):
    if "conn" not in a:
        return question("conn", "How is the DUT wired to the UPL?", "", "choice", [
            {"value": "xlr", "label": "Balanced (XLR)", "hint": "the UPL's XLR generator & analyzer"},
            {"value": "rca", "label": "Unbalanced (RCA / BNC)", "hint": "the BNC UNBAL output"}])
    if "vin" not in a:
        return question("vin", "Input drive level (V rms)",
                  "Level at the DUT input. Line level ≈ 0.5 V; lower for phono.", "number", None, "0.5")
    if "measurement" not in a:
        return measurements(ANALOG)
    return _plan_aa(a)


def _plan_aa(a):
    args = {"vin": str(a.get("vin", "0.5"))}
    if a.get("conn") == "rca":
        args["unbal"] = True
    sub = a["measurement"]
    if a.get("phono"):
        args["vmax"] = "0.2"                 # the clipping sweep's ceiling: ample for a phono input
        if sub == "fr":
            args["riaa"] = True
    summary = ("Test an analog DUT (%s wiring) at %s V in: %s." %
               ("RCA/BNC" if a.get("conn") == "rca" else "XLR", args["vin"], _label(ANALOG, sub)))
    return plan("plugins/analog/analog_test.py", sub, args, summary, "analog",
                wiring="Wire the UPL generator to the DUT input, and the DUT output to the UPL analyzer input.",
                late=("riaa",))


def ask_dcx(a):
    if "dd_dev" not in a:
        return question("dd_dev", "Which processor?", "Only the Behringer DCX2496 is wired up so far.",
                  "choice", [{"value": "dcx", "label": "Behringer DCX2496",
                              "hint": "analog or AES, controlled over its own serial port"}])
    if "dut_port" not in a:
        return question("dut_port", "DCX2496 serial port",
                  "The COM port the DCX's RS-232 link is on (separate from the UPL's).",
                  "text", None, "COM2")
    if "measurement" not in a:
        return measurements(DCX)
    return _plan_dd(a)


def _plan_dd(a):
    sub = a["measurement"]
    args = {"dut": "dcx", "dut_port": a.get("dut_port", "COM2")}
    if sub == "xtalk":
        args["dut_out"] = "out1,out2"
    summary = "Test a DCX2496 (serial on %s): %s." % (args["dut_port"], _label(DCX, sub))
    return plan("plugins/analog/analog_test.py", sub, args, summary, "dcx",
                wiring="Wire the UPL generator to the DCX input, and the DCX output(s) to the UPL analyzer.")


GUIDED = {"aa": ask_analog, "dd": ask_dcx}


# --------------------------------------------------------------------------- results
def _clip_v(rows):
    """Input level where THD+N first rises through 1 % (-40 dB) on either channel, or None."""
    hits = []
    for ch in ("L", "R"):
        pts = [(number(r["x"]), number(r.get(ch))) for r in rows]
        pts = [p for p in pts if None not in p and p[0] > 0]
        if not pts:
            continue
        at = min(range(len(pts)), key=lambda i: pts[i][1])       # below the best point it's noise
        for (x0, y0), (x1, y1) in zip(pts[at:], pts[at + 1:]):
            if y0 <= -40 < y1:
                hits.append(x0 * (x1 / x0) ** ((-40 - y0) / (y1 - y0)))
                break
    return min(hits) if hits else None


def headline(d):
    out = []
    for r in read_csv(d, "check.csv"):
        if r.get("signal") == "False":
            out.append("NO SIGNAL")
        g = [v for v in (number(r.get("gain_L_dB")), number(r.get("gain_R_dB"))) if v is not None]
        out.append("gain %+.1f dB" % g[0] if g else "")
        if "INVERTED" in (r.get("polarity_L"), r.get("polarity_R")):
            out.append("polarity inverted")
    level = [r for r in read_csv(d, "thdn.csv") if r.get("sweep") == "level" and r.get("func") == "THDN"]
    best = [min(v) for v in ([x for x in (number(r.get(c)) for r in level) if x is not None] for c in "LR") if v]
    if best:
        out.append(thdn_text([max(best)], " at best"))
    clip = _clip_v(level)
    out.append("clips at %s in" % volts(clip) if clip else "")
    sn = [v for r in read_csv(d, "noise.csv") if r.get("weighting") == "A" for v in [number(r.get("SN_dB"))]
          if v is not None]
    out.append("S/N %.0f dB A" % min(sn) if sn else "")
    return signal(d, out + common(d))


def compare_figures(run):
    run.common("dB_re1k")
    for q in read_csv(run.dir, "check.csv"):
        run.fig("Gain (dB)", "", number(q.get("gain_L_dB")), number(q.get("gain_R_dB")))
    level = [q for q in read_csv(run.dir, "thdn.csv") if q.get("sweep") == "level" and q.get("func") == "THDN"]
    if level:
        run.fig("Best THD+N (dB)", "", *[min((v for v in (number(q.get(c)) for q in level) if v is not None),
                                              default=None) for c in "LR"])
        run.fig("Input at 1 % THD+N (V)", "", _clip_v(level))
    noise = {(q.get("weighting"), q.get("channel")): q for q in read_csv(run.dir, "noise.csv")}
    for col, name in (("SN_dB", "S/N (dB A)"), ("EIN_dBu", "Input noise (dBu A)")):
        run.fig(name, "", *[number(noise.get(("A", c), {}).get(col)) for c in "LR"])
    zin = {q.get("channel"): q for q in read_csv(run.dir, "zin.csv") if number(q.get("freq_Hz")) == 1000}
    run.fig("Input impedance (kohm)", "", *[None if number(zin.get(c, {}).get("Zin_ohm")) is None
                                             else number(zin[c]["Zin_ohm"]) / 1000 for c in "LR"])


HEADLINE = {"analog": headline}
COMPARE = {"analog": {"files": ("check", "fr", "thdn", "noise", "imd", "imdlevel", "xtalk", "zout", "zin", "fft"),
                      "volts": True,
                      "read": compare_figures}}
