"""The ADC test's part of the web UI and the reports (see plugins/README.md)."""
import os
import re

from headline import number, read_csv, span, thdn_text, worst
from plugin_host import measurements, plan, question

RATES = [44100, 48000, 88200, 96000]

TILES = [
    {"label": "ADC or audio interface input", "hint": "this PC records what the UPL sends",
     "answers": {"domain": "ad"}},
]

DOMAINS = [
    {"value": "ad", "label": "Analog → Digital (ADC)",
     "hint": "an ADC, or an audio-interface input like the UCA202's"},
]

# subcommand, label, hint
ADC = [
    ("check", "Quick check", "level, L/R balance, frequency — ~1 min"),
    ("fr", "Frequency response", ""),
    ("thdn", "THD+N (vs frequency)", ""),
    ("noise", "Noise floor / dynamic range", ""),
    ("xtalk", "Stereo separation (crosstalk)", ""),
    ("all", "Everything (full suite)", ""),
]


def _label(rows, sub):
    return next((lbl for v, lbl, _h in rows if v == sub), sub)


def ask_adc(a):
    if "device" not in a:
        return question("device_in", "Which PC input is the ADC?",
                  "The device's recording input (WASAPI). The UPL drives its analog input.",
                  "device_in")
    if "conn" not in a:
        return question("conn", "What kind of input is it?", "", "choice", [
            {"value": "rca", "label": "Unbalanced (RCA or jack)", "hint": "XLR→RCA adapters on the UPL are fine"},
            {"value": "xlr", "label": "Balanced (XLR or TRS)", "hint": "most studio interfaces"}])
    if "rates" not in a:
        return question("rates", "Which sample rates?", "Basic USB devices do 44.1 and 48 kHz only.",
                  "rates", RATES, [44100, 48000])
    if "bits" not in a:
        return question("bits", "Record bit depth?", "", "choice", [
            {"value": "16", "label": "16-bit", "hint": "basic USB codecs like the UCA202"},
            {"value": "24", "label": "24-bit", "hint": "most interfaces"}], "24")
    if "measurement" not in a:
        return measurements(ADC)
    return _plan_ad(a)


def _plan_ad(a):
    args = {"device": str(a["device"])}
    rates = a.get("rates") or [44100, 48000]
    args["fs"] = ",".join(str(int(r)) for r in rates)
    args["bits"] = str(a["bits"])
    if a.get("conn") == "rca":
        args["unbal"] = True                 # balanced into RCA adapters leaks one channel into the other
    sub = a["measurement"]
    summary = ("Test an ADC on input #%s: %s, at %s Hz, %s-bit." %
               (a["device"], _label(ADC, sub), args["fs"], args["bits"]))
    return plan("plugins/adc/adc_test.py", sub, args, summary, "adc",
                wiring="Wire the UPL generator output to the device's analog input (XLR→RCA adapters for an RCA input like the UCA202's). "
                       "In Windows, set the recording device to 2 channels.")


GUIDED = {"ad": ask_adc}


# --------------------------------------------------------------------------- results
def headline(d):
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []

    def every(prefix):
        rows = []
        for n in names:
            fs = n[len(prefix):-4]
            if n.startswith(prefix) and n.endswith(".csv") and fs.isdigit():
                rows += [dict(r, fs=fs) for r in read_csv(d, n)]
        return rows
    out = []
    v = worst(every("check_"), ("level_dBFS",))
    out.append("records at " + span(v, " dBFS", "%.1f", 0.2) if v else "")
    # THD+N at the frequency nearest 1 kHz, per rate
    near = {}
    for r in every("thdn_"):
        f = number(r.get("freq_Hz"))
        if f and (r["fs"] not in near or abs(f - 1000) < abs(number(near[r["fs"]]["freq_Hz"]) - 1000)):
            near[r["fs"]] = r
    out.append(thdn_text(worst(near.values(), ("ch1_thdn_dB", "ch2_thdn_dB")), " at 1 kHz"))
    v = worst(every("noise_"), ("noise_dBFS",))
    out.append("noise " + span(v, " dBFS") if v else "")
    devs = [x for r in every("fr_") if 19.9 <= (number(r.get("freq_Hz")) or 0) <= 20100
            for x in (number(r.get("ch1_dB")), number(r.get("ch2_dB"))) if x is not None]
    out.append("response %+.1f/%+.1f dB" % (max(devs + [0]), min(devs + [0])) if devs else "")
    return out


def compare_figures(run):
    for n in sorted(os.listdir(run.dir)):
        m = re.fullmatch(r"(check|fr|thdn|noise)_(\d+)\.csv", n)
        if not m:
            continue
        kind, fs = m.groups()
        rows = [dict(q, fs=fs) for q in read_csv(run.dir, n)]
        if kind == "fr":
            run.curve("fr", rows, "freq_Hz", "ch1_dB", "ch2_dB")
            for f, lab in ((20, "20 Hz"), (20000, "20 kHz")):
                run.fig("Response at %s (dB re 1 kHz)" % lab, fs, *run.at(run.curves[("fr", fs, "")], f))
        elif kind == "thdn":
            run.curve("THDN_freq", rows, "freq_Hz", "ch1_thdn_dB", "ch2_thdn_dB")
            run.fig("THD+N at 1 kHz (dB)", fs, *run.at(run.curves[("THDN_freq", fs, "")], 1000))
        else:
            col, name = (("level_dBFS", "Recorded level (dBFS)") if kind == "check"
                         else ("noise_dBFS", "Noise (dBFS)"))
            v = [number(q.get(col)) for q in rows] + [None, None]
            run.fig(name, fs, v[0], v[1])


HEADLINE = {"adc": headline}
COMPARE = {"adc": {"files": ("check_", "fr_", "thdn_", "noise_"),
                   "read": compare_figures}}
