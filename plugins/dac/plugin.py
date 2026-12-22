"""The DAC test's part of the web UI and the reports (see plugins/README.md)."""
from headline import common, khz, number, read_csv, signal, span, thdn_text, volts, worst
from plugin_host import measurements, plan, question

RATES = [44100, 48000, 88200, 96000]

TILES = [
    {"label": "USB DAC or dongle", "hint": "this PC plays the tones into it",
     "answers": {"domain": "da", "dac_conn": "usb"}},
    {"label": "S/PDIF or AES DAC", "hint": "the UPL feeds it: coax, optical or XLR",
     "answers": {"domain": "da", "dac_conn": "spdif"}},
]

DOMAINS = [
    {"value": "da", "label": "Digital → Analog (DAC)",
     "hint": "digital in, analog out — USB DACs & interfaces, S/PDIF or AES DACs"},
]

# subcommand, label, hint
DAC = [
    ("check", "Quick check", "lock, level, L/R balance, DC offset — ~1 min"),
    ("fr", "Frequency response", ""),
    ("thdn", "THD+N (vs frequency & level)", ""),
    ("xtalk", "Stereo separation (crosstalk)", ""),
    ("zout", "Output impedance", ""),
    ("linearity", "Linearity", ""),
    ("imd", "IMD (SMPTE / CCIF)", ""),
    ("all", "Everything (full suite)", "every test above — can take ~25 min"),
]


def _label(rows, sub):
    return next((lbl for v, lbl, _h in rows if v == sub), sub)


def ask_dac(a):
    if "dac_conn" not in a:
        return question("dac_conn", "How is the DAC's digital input fed?", "", "choice", [
            {"value": "usb", "label": "USB (this PC plays the tones)",
             "hint": "USB DACs & interfaces — e.g. the Behringer UCA202"},
            {"value": "spdif", "label": "S/PDIF or AES (the UPL generates it)",
             "hint": "coax, optical (TOSLINK) or AES3 DACs"}])
    if a["dac_conn"] == "usb" and "device" not in a:
        return question("device", "Which PC output is the DAC?",
                  "Set that output's Windows volume to 100% and turn off any enhancements.",
                  "device")
    if "rates" not in a:
        return question("rates", "Which sample rates?",
                  "Basic USB devices do 44.1 and 48 kHz only.", "rates", RATES, [44100, 48000])
    if "bits" not in a:
        return question("bits", "Bit depth?", "", "choice", [
            {"value": "16", "label": "16-bit", "hint": "CD, and basic USB codecs like the UCA202"},
            {"value": "24", "label": "24-bit", "hint": "most modern DACs"}], "24")
    if "measurement" not in a:
        return measurements(DAC)
    return _plan_da(a)


def _plan_da(a):
    args = {}
    if a["dac_conn"] == "usb":
        args["source"] = "pc"
        args["device"] = str(a["device"])
        conn = "USB output #%s" % a["device"]
    else:
        args["source"] = "upl"
        conn = "the UPL's S/PDIF/AES generator"
    rates = a.get("rates") or [44100, 48000]
    args["fs"] = ",".join(str(int(r)) for r in rates)
    args["bits"] = str(a["bits"])
    sub = a["measurement"]
    summary = ("Test a DAC fed from %s: %s, at %s Hz, %s-bit." %
               (conn, _label(DAC, sub), args["fs"], args["bits"]))
    return plan("plugins/dac/dac_test.py", sub, args, summary, "dac",
                wiring="Wire the DAC's analog output to the UPL analyzer input.")


GUIDED = {"da": ask_dac}


# --------------------------------------------------------------------------- results
def headline(d):
    check, thdn = read_csv(d, "check.csv"), read_csv(d, "thdn.csv")
    bad = [khz(r["fs"]) for r in check if r.get("locked") == "False"]
    out = ["NO LOCK at " + ", ".join(bad)] if bad else []
    v = worst([r for r in check if r.get("locked") == "True"], ("fullscale_L_V", "fullscale_R_V"))
    if v:
        out.append((volts(v[-1]) if v[-1] < 1.05 * v[0] else volts(v[0]) + " to " + volts(v[-1]))
                   + " at 0 dBFS")
    lev = [r for r in thdn if r.get("analyzer") == "A22" and r.get("sweep") == "level"
           and r.get("func") == "THDN" and number(r.get("x")) == -1.0]
    out.append(thdn_text(worst(lev), " at -1 dBFS"))
    v = worst([r for r in thdn if r.get("sweep") == "dynrange"], pick=min)
    out.append("dynamic range " + span(v, " dB A", higher_is_better=True) if v else "")
    out += common(d)
    lin = read_csv(d, "linearity.csv")
    good = None
    for r in lin:
        e = [abs(x) for x in (number(r.get("L_err_dB")), number(r.get("R_err_dB"))) if x is not None]
        if not e or max(e) > 0.1:
            break
        good = number(r.get("set_dBFS"))
    out.append("linear within 0.1 dB to %.0f dBFS" % good if good is not None and good < 0 else "")
    return signal(d, out)


def compare_figures(run):
    run.common("dB_re997")
    for q in read_csv(run.dir, "check.csv"):
        if q.get("locked") == "True":
            run.fig("Full-scale output (V)", q["fs"], number(q.get("fullscale_L_V")), number(q.get("fullscale_R_V")))
    for (kind, fs, _), pts in list(run.curves.items()):
        if kind in ("THDN_level", "THD_level"):
            run.fig(("THD+N" if "N" in kind[:4] else "THD") + " at -1 dBFS (dB)", fs, *run.at(pts, -1, exact=True))
    for q in read_csv(run.dir, "thdn.csv"):
        if q.get("sweep") == "dynrange":
            run.fig("Dynamic range (dB A)", q["fs"], number(q.get("L")), number(q.get("R")))
        elif q.get("sweep") == "idle":
            run.fig("Idle noise, A-weighted (uV)", q["fs"],
                     *[None if number(q.get(c)) is None else number(q[c]) * 1e6 for c in "LR"])
    run.curve("linearity", read_csv(run.dir, "linearity.csv"), "set_dBFS", "L_err_dB", "R_err_dB")


HEADLINE = {"dac": headline}
COMPARE = {"dac": {"files": ("check", "fr", "thdn", "imd", "imdlevel", "xtalk", "zout", "linearity", "fft"),
                   "read": compare_figures}}
