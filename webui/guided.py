"""The guided "easy test builder": a question-led flow that asks what you want to test in plain
terms and resolves it to a real script + subcommand + options, which the UI then runs through the
ordinary /api/run path (so the result is a normal run with a normal report).

Server-driven: the frontend POSTs the answers it has so far to /api/guided/next and gets back either
the next question or the final plan. All the mapping lives here, in one place, so it's easy to read
and extend.

Signal-path domains:
  da  Digital -> Analog (DAC)      -> dac_test.py        (USB: --source pc; S/PDIF/AES: --source upl)
  aa  Analog  -> Analog            -> analog_test.py
  dd  Digital -> Digital           -> analog_test.py --dut dcx   (only the DCX2496 so far)
  ad  Analog  -> Digital (ADC)     -> no script yet (needs PC recording) -- offered, not run
"""

# The start page's tiles: each opens the flow with the answers that device implies.
TILES = [
    {"label": "USB DAC or dongle", "hint": "this PC plays the tones into it",
     "answers": {"domain": "da", "dac_conn": "usb"}},
    {"label": "S/PDIF or AES DAC", "hint": "the UPL feeds it: coax, optical or XLR",
     "answers": {"domain": "da", "dac_conn": "spdif"}},
    {"label": "Preamp or line stage", "hint": "analog in and out; also buffers and EQs",
     "answers": {"domain": "aa"}},
    {"label": "Phono stage", "hint": "moving magnet: 5 mV in, checked against RIAA",
     "answers": {"domain": "aa", "phono": True, "vin": "0.005"}},
    {"label": "ADC or audio interface input", "hint": "this PC records what the UPL sends",
     "answers": {"domain": "ad"}},
    {"label": "Behringer DCX2496", "hint": "crossovers, limiter, gain and more",
     "answers": {"domain": "dd", "dd_dev": "dcx"}},
    {"label": "The UPL itself", "hint": "R&S factory selftest, a few minutes",
     "answers": {"domain": "self"}},
]

RATES = [44100, 48000, 88200, 96000]

DOMAINS = [
    {"value": "da", "label": "Digital → Analog (DAC)",
     "hint": "digital in, analog out — USB DACs & interfaces, S/PDIF or AES DACs"},
    {"value": "aa", "label": "Analog → Analog",
     "hint": "a preamp, line stage, buffer, filter or EQ"},
    {"value": "dd", "label": "Digital → Digital",
     "hint": "a digital processor (e.g. the Behringer DCX2496)"},
    {"value": "ad", "label": "Analog → Digital (ADC)",
     "hint": "an ADC, or an audio-interface input like the UCA202's"},
]

# friendly measurement -> subcommand, per domain
MEAS = {
    "da": [
        ("check", "Quick check", "lock, level, L/R balance, DC offset — ~1 min"),
        ("fr", "Frequency response", ""),
        ("thdn", "THD+N (vs frequency & level)", ""),
        ("xtalk", "Stereo separation (crosstalk)", ""),
        ("zout", "Output impedance", ""),
        ("linearity", "Linearity", ""),
        ("imd", "IMD (SMPTE / CCIF)", ""),
        ("all", "Everything (full suite)", "every test above — can take ~25 min"),
    ],
    "aa": [
        ("check", "Quick check", "gain, L/R, DC, polarity"),
        ("fr", "Frequency response", ""),
        ("thdn", "THD+N (vs frequency & level)", ""),
        ("xtalk", "Stereo separation (crosstalk)", ""),
        ("zout", "Output impedance", ""),
        ("zin", "Input impedance", ""),
        ("all", "Everything (full suite)", ""),
    ],
    "dd": [
        ("fr", "Frequency response", ""),
        ("thdn", "THD+N (vs frequency & level)", ""),
        ("xover", "Crossover slopes", ""),
        ("gainlaw", "Gain law (accuracy vs setting)", ""),
        ("limiter", "Limiter behaviour", ""),
        ("xtalk", "Stereo separation (crosstalk)", ""),
        ("all", "Everything (full suite)", ""),
    ],
    "ad": [
        ("check", "Quick check", "level, L/R balance, frequency — ~1 min"),
        ("fr", "Frequency response", ""),
        ("thdn", "THD+N (vs frequency)", ""),
        ("noise", "Noise floor / dynamic range", ""),
        ("xtalk", "Stereo separation (crosstalk)", ""),
        ("all", "Everything (full suite)", ""),
    ],
}


def _q(id, title, help, type, options=None, default=None):
    return {"question": {"id": id, "title": title, "help": help, "type": type,
                         "options": options, "default": default}}


def _meas_q(domain):
    opts = [{"value": v, "label": lbl, "hint": h} for v, lbl, h in MEAS[domain]]
    return _q("measurement", "What do you want to measure?", "", "choice", opts)


def nxt(answers):
    """Return the next question, or the final plan, given the answers so far."""
    a = answers or {}
    if "domain" not in a:
        return _q("domain", "What do you want to test?", "Pick the DUT's signal path.", "choice", DOMAINS)
    d = a["domain"]

    if d == "self":
        return _plan("upl_selftest.py", None, {"preserve": True},
                     "UPL factory selftest: every reading against R&S's limits. Your current setup is "
                     "put back afterwards.", "selftest",
                     wiring="Remove all cables from the UPL's front-panel generator and analyzer connectors.")

    if d == "ad":
        if "device" not in a:
            return _q("device_in", "Which PC input is the ADC?",
                      "The device's recording input (WASAPI). The UPL drives its analog input.",
                      "device_in")
        if "rates" not in a:
            return _q("rates", "Which sample rates?", "Basic USB devices do 44.1 and 48 kHz only.",
                      "rates", RATES, [44100, 48000])
        if "bits" not in a:
            return _q("bits", "Record bit depth?", "", "choice", [
                {"value": "16", "label": "16-bit", "hint": "basic USB codecs like the UCA202"},
                {"value": "24", "label": "24-bit", "hint": "most interfaces"}], "24")
        if "measurement" not in a:
            return _meas_q("ad")
        return _plan_ad(a)

    if d == "da":
        if "dac_conn" not in a:
            return _q("dac_conn", "How is the DAC's digital input fed?", "", "choice", [
                {"value": "usb", "label": "USB (this PC plays the tones)",
                 "hint": "USB DACs & interfaces — e.g. the Behringer UCA202"},
                {"value": "spdif", "label": "S/PDIF or AES (the UPL generates it)",
                 "hint": "coax, optical (TOSLINK) or AES3 DACs"}])
        if a["dac_conn"] == "usb" and "device" not in a:
            return _q("device", "Which PC output is the DAC?",
                      "Set that output's Windows volume to 100% and turn off any enhancements.",
                      "device")
        if "rates" not in a:
            return _q("rates", "Which sample rates?",
                      "Basic USB devices do 44.1 and 48 kHz only.", "rates", RATES, [44100, 48000])
        if "bits" not in a:
            return _q("bits", "Bit depth?", "", "choice", [
                {"value": "16", "label": "16-bit", "hint": "CD, and basic USB codecs like the UCA202"},
                {"value": "24", "label": "24-bit", "hint": "most modern DACs"}], "24")
        if "measurement" not in a:
            return _meas_q("da")
        return _plan_da(a)

    if d == "aa":
        if "conn" not in a:
            return _q("conn", "How is the DUT wired to the UPL?", "", "choice", [
                {"value": "xlr", "label": "Balanced (XLR)", "hint": "the UPL's XLR generator & analyzer"},
                {"value": "rca", "label": "Unbalanced (RCA / BNC)", "hint": "the BNC UNBAL output"}])
        if "vin" not in a:
            return _q("vin", "Input drive level (V rms)",
                      "Level at the DUT input. Line level ≈ 0.5 V; lower for phono.", "number", None, "0.5")
        if "measurement" not in a:
            return _meas_q("aa")
        return _plan_aa(a)

    if d == "dd":
        if "dd_dev" not in a:
            return _q("dd_dev", "Which processor?", "Only the Behringer DCX2496 is wired up so far.",
                      "choice", [{"value": "dcx", "label": "Behringer DCX2496",
                                  "hint": "analog or AES, controlled over its own serial port"}])
        if "dut_port" not in a:
            return _q("dut_port", "DCX2496 serial port",
                      "The COM port the DCX's RS-232 link is on (separate from the UPL's).",
                      "text", None, "COM2")
        if "measurement" not in a:
            return _meas_q("dd")
        return _plan_dd(a)

    return _q("domain", "What do you want to test?", "", "choice", DOMAINS)


def _mlabel(domain, sub):
    for v, lbl, _h in MEAS[domain]:
        if v == sub:
            return lbl
    return sub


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
               (conn, _mlabel("da", sub), args["fs"], args["bits"]))
    return _plan("measurements/dac_test.py", sub, args, summary, "dac",
                 wiring="Wire the DAC's analog output to the UPL analyzer input.")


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
               ("RCA/BNC" if a.get("conn") == "rca" else "XLR", args["vin"], _mlabel("aa", sub)))
    return _plan("measurements/analog_test.py", sub, args, summary, "analog",
                 wiring="Wire the UPL generator to the DUT input, and the DUT output to the UPL analyzer input.")


def _plan_ad(a):
    args = {"device": str(a["device"])}
    rates = a.get("rates") or [44100, 48000]
    args["fs"] = ",".join(str(int(r)) for r in rates)
    args["bits"] = str(a["bits"])
    sub = a["measurement"]
    summary = ("Test an ADC on input #%s: %s, at %s Hz, %s-bit." %
               (a["device"], _mlabel("ad", sub), args["fs"], args["bits"]))
    return _plan("measurements/adc_test.py", sub, args, summary, "adc",
                 wiring="Wire the UPL generator output to the device's analog input (XLR→RCA adapters for an RCA input like the UCA202's).")


def _plan_dd(a):
    sub = a["measurement"]
    args = {"dut": "dcx", "dut_port": a.get("dut_port", "COM2")}
    if sub == "xtalk":
        args["dut_out"] = "out1,out2"
    summary = "Test a DCX2496 (serial on %s): %s." % (args["dut_port"], _mlabel("dd", sub))
    return _plan("measurements/analog_test.py", sub, args, summary, "dcx",
                 wiring="Wire the UPL generator to the DCX input, and the DCX output(s) to the UPL analyzer.")


def _plan(test, sub, args, summary, label, wiring=""):
    return {"plan": {"test": test, "sub": sub, "args": args, "summary": summary,
                     "label": label, "wiring": wiring,
                     "command": _preview(test, sub, args)}}


def _preview(test, sub, args):
    parts = ["python", test]
    late = ["--riaa"] if args.get("riaa") else []        # an option of `fr`, so it goes after it
    for k, v in args.items():
        if k == "riaa":
            continue
        flag = "--" + k.replace("_", "-")
        if v is True:
            parts.append(flag)
        else:
            parts += [flag, str(v)]
    if sub:
        parts.append(sub)
    return " ".join(parts + late)


def handle_post(h, path, body):
    if path == "/api/guided/next":
        h._send(200, nxt(body.get("answers") or {}))
        return True
    return False
