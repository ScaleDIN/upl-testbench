"""The two AI prompts. Copy and paste into any assistant: no API key, nothing sent from here.

  plan_prompt()     the user's question + every test and option this project has -> asks for a test
                    plan as JSON. check_plan() then checks the reply against the real scripts, so a
                    made-up test, option or value is reported instead of run.
  explain_prompt()  a finished run's own summary + what limits the UPL -> asks what it means.

The tests and options come from the scripts' argparse (introspect.py), so they can't go stale. Only
what argparse can't say is written down here: what each subcommand measures, and the pitfalls
(both from CLAUDE.md).
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")

SELFTEST = "upl_selftest.py"
SKIP_TESTS = {"measurements/dac_oneshot.py"}         # asks its own questions; dac_test does the work
# set by the UI, or plumbing an AI has no business choosing
SKIP_OPTS = {"port", "upl_port", "baud", "timeout", "outdir", "label", "output", "state_file",
             "stay_remote", "dry_run", "no_preflight", "zip", "dut_spec", "no_reset"}
MAX_STEPS = 10
MAX_SUMMARY = 30000

SUB_HELP = {
    "check": "quick look: level, left/right balance, DC offset; run this first",
    "setlevel": "plays full scale while the user sets a manual volume control; needs the user there",
    "fr": "frequency response", "thdn": "THD+N against frequency and level (plus SINAD and dynamic range on a DAC)",
    "noise": "noise floor and signal-to-noise", "fft": "spectrum of a tone: harmonics, hum, spurs",
    "imd": "intermodulation, SMPTE and CCIF", "imdlevel": "intermodulation against level",
    "xtalk": "crosstalk / channel separation", "zout": "output impedance", "zin": "input impedance",
    "polarity": "absolute polarity", "linearity": "level accuracy down to very low levels",
    "interface": "how far off-nominal and how poor an S/PDIF signal the DAC still locks to",
    "stability": "level drift over time", "jtest": "J-test for jitter", "jitter": "rejection of injected jitter",
    "multitone": "many tones at once: response and distortion in one go",
    "filter": "the DAC's reconstruction filter, from noise", "tracking": "volume-control channel tracking; guided",
    "cmrr": "common-mode rejection; guided, needs a special cable", "all": "the whole suite, about 25 minutes for a DAC",
}
NEEDS_DUT = {"gainlaw", "xover", "limiter", "volsweep"}
UPL_ONLY = {"jitter", "interface", "polarity"}       # dac_test: not with source=pc

PITFALLS = """\
- USB DAC: source "pc" and its device number. This PC plays the tones. Its Windows volume must be 100 % and
  enhancements off, or noise and THD+N read up to 20 dB too poor. S/PDIF or AES DAC: source "upl", no device.
- Only ask for sample rates the device supports (fs). Basic USB codecs do 44100 and 48000 only.
- To compare a DAC's THD+N/SINAD with Audio Science Review, set aes17 (20 kHz bandwidth).
- The UPL's own THD+N floor is about -104 to -110 dB, so a better device can't be told apart from that.
  Output impedance below a few ohms can't be resolved either.
- A digital volume control below maximum costs dynamic range; at maximum some DACs clip at 0 dBFS.
- 0 dBFS or a clipping test can be loud: nothing but the UPL may be on the device's output.
- Analog devices: vin is volts rms at the device's input. 0.5 is line level; a phono stage needs about 0.005.
- Hum, or sidebands 50 Hz apart, usually means a ground loop between a USB device and the UPL.
- Start with "check". Prefer a few short tests that answer the question over "all"."""

UPL_LIMITS = """\
- UPL's own THD+N: about -104 to -110 dB (22 kHz analyzer), -98 dB (100 kHz analyzer). Readings near these are
  the analyzer's limit, not the device's. THD (harmonics only): about -115 to -122 dB.
- UPL's own noise: about 1.5 uV (22 kHz), 4-5 uV (100 kHz).
- After measuring a clipping tone, the UPL's THD+N floor can stick at -103 dB until it is reset.
- THD+N in the 22 kHz band includes a DAC's shaped noise above 20 kHz, unless --aes17 was used.
- Output impedance is measured with 200 kohm and 600 ohm loads, so values below a few ohms are not reliable.
- Hum or sidebands 50 Hz apart point at a ground loop (mains here is 50 Hz)."""


# --------------------------------------------------------------------------- the plan prompt
def _usable(tests):
    return [t for t in tests if t["spec"].get("ok") and t["id"] not in SKIP_TESTS
            and (t["group"] in ("Measurements", "Custom tests") or t["id"] == SELFTEST)]


def _opts(options):
    return [o for o in options or [] if o["dest"] not in SKIP_OPTS]


def _opt_line(o):
    kind = "true/false" if o["is_flag"] else "one of " + "|".join(o["choices"]) if o["choices"] else \
        {"int": "whole number", "float": "number"}.get(o["type"], "text")
    d = "" if o["is_flag"] or o["default"] is None else ", default %s" % o["default"]
    text = " ".join((o["help"] or "").split())
    return "  - %s (%s%s)%s" % (o["dest"], kind, d, ": " + text if text else "")


def _describe(t):
    s = t["spec"]
    out = ['TEST "%s": %s' % (t["id"], t["title"])]
    lines = [" ".join(p.split()) for p in (s.get("description") or "").strip().split("\n\n")]
    if lines:
        out.append("  " + " ".join(lines[:2])[:500])
    subs = (s.get("subcommands") or {}).get("choices") or {}
    if subs:
        out.append('  "sub" is required, one of:')
        for n, c in subs.items():
            out.append("  * %s: %s" % (n, c.get("help") or SUB_HELP.get(n, "")))
            out += ["  " + _opt_line(o) for o in _opts(c.get("options"))]
    o = _opts(s.get("options"))
    if o:
        out.append('  "args" for any sub:' if subs else '  "args":')
        out += [_opt_line(x) for x in o]
    return "\n".join(out)


def _devs(rows):
    return "\n".join("  - %s: %s" % (r[0], r[1]) for r in rows or []) or "  (none found)"


def plan_prompt(want, tests, outs, ins):
    return """You plan audio measurements for the owner of a Rohde & Schwarz UPL audio analyzer. Their web page runs the
tests listed below. Pick the tests that answer their question, and reply with ONLY a JSON object, no explanation:

{"title": "short name for the plan",
 "steps": [{"test": "<TEST id exactly as below>", "sub": "<sub, if the test has them>",
            "args": {"<option>": <value>}, "label": "short_name_for_the_results",
            "wiring": "what to connect, in one sentence",
            "why": "what this step answers, in one sentence"}],
 "look_for": "which numbers will answer the question, and what would count as good"}

Rules: at most %d steps, shortest useful plan first. Use only the tests, subs and options listed; leave out any
option whose default is right. Lists such as sample rates are text: "44100,48000". If something you need is
unknown (how the device is connected, for example), choose the likeliest and say so in "why".

Good to know:
%s

This PC's audio outputs (dac_test / upacd_test "device"):
%s
This PC's audio inputs (adc_test "device"):
%s

%s

What I want to find out:
%s""" % (MAX_STEPS, PITFALLS, _devs(outs.get("outputs")), _devs(ins.get("inputs")),
         "\n\n".join(_describe(t) for t in _usable(tests)), want.strip() or "(describe it here)")


# --------------------------------------------------------------------------- checking the reply
def _find_json(text):
    """The first JSON object in the reply that has steps; assistants wrap it in prose or ``` anyway."""
    dec, err = json.JSONDecoder(), None
    for m in re.finditer(r"\{", text):
        try:
            v, _ = dec.raw_decode(text[m.start():])
        except json.JSONDecodeError as e:
            err = err or e
            continue
        if isinstance(v, dict) and "steps" in v:
            return v
    raise ValueError("no test plan found in that text" + (" (the JSON is broken: %s)" % err if err else ""))


def _value(o, v):
    """The option's value as the form would send it; ValueError with a readable reason."""
    if o["is_flag"]:
        if isinstance(v, bool):
            return v
        if str(v).lower() in ("true", "false"):
            return str(v).lower() == "true"
        raise ValueError("%s must be true or false" % o["dest"])
    if isinstance(v, list):
        v = ",".join(str(x) for x in v)
    if isinstance(v, (dict, bool)) or v is None:
        raise ValueError("%s has an unusable value" % o["dest"])
    if o["choices"]:
        if str(v) not in o["choices"]:
            raise ValueError("%s must be one of %s, not %s" % (o["dest"], ", ".join(o["choices"]), v))
    elif o["type"] in ("int", "float"):
        try:
            f = float(v)
        except ValueError:
            raise ValueError("%s must be a number, not %s" % (o["dest"], v))
        if f != f or f in (float("inf"), float("-inf")) or (o["type"] == "int" and f != int(f)):
            raise ValueError("%s must be a %s number, not %s"
                             % (o["dest"], "whole" if o["type"] == "int" else "finite", v))
        v = int(f) if o["type"] == "int" else f
    return str(v)


def _check_step(raw, tests, outs, ins):
    st = {"test": "", "sub": None, "args": {}, "label": "", "wiring": "", "why": "", "title": "",
          "errors": [], "warnings": []}
    if not isinstance(raw, dict):
        st["errors"].append("not a test step")
        return st
    for k in ("label", "wiring", "why"):
        st[k] = str(raw.get(k) or "")[:400]
    st["label"] = re.sub(r"[^\w.-]+", "_", st["label"]).strip("_")[:40]
    st["test"] = str(raw.get("test") or "")
    t = tests.get(st["test"])
    if not t:
        st["title"] = st["test"] or "(no test named)"
        st["errors"].append("there is no such test")
        return st
    spec = t["spec"]
    subs = (spec.get("subcommands") or {}).get("choices") or {}
    sub = raw.get("sub") or None
    st["sub"], st["title"] = sub, t["title"] + (" / %s" % sub if sub else "")
    if subs and sub not in subs:
        st["errors"].append("%s has no '%s' measurement" % (t["title"], sub) if sub
                            else "it doesn't say which measurement to run")
        return st
    if sub and not subs:
        st["sub"], st["title"] = None, t["title"]
    allowed = {o["dest"]: o for o in _opts(spec.get("options"))}
    allowed.update({o["dest"]: o for o in _opts((subs.get(sub) or {}).get("options"))})
    args = raw.get("args") or {}
    if not isinstance(args, dict):
        st["errors"].append("its options aren't readable")
        args = {}
    for k, v in args.items():
        dest = str(k).lstrip("-").replace("-", "_")
        if dest not in allowed:
            st["errors"].append("%s isn't an option here" % k)
            continue
        try:
            st["args"][dest] = _value(allowed[dest], v)
        except ValueError as e:
            st["errors"].append(str(e))
    _sense(st, allowed, outs, ins)
    return st


def _sense(st, allowed, outs, ins):
    """What the scripts would refuse, or what the user should notice before pressing Run."""
    a, sub, err, warn = st["args"], st["sub"], st["errors"], st["warnings"]
    dac = st["test"].endswith("/dac_test.py")
    if dac and a.get("source") == "pc":
        if "device" not in a:
            err.append("a USB DAC needs its device number")
        if sub in UPL_ONLY:
            err.append("%s needs the UPL's digital generator, so it can't be done over USB" % sub)
    if sub in NEEDS_DUT and not a.get("dut"):
        err.append("%s needs dut to be set" % sub)
    if st["test"].endswith("/adc_test.py") and "device" not in a:
        err.append("the ADC's input device number is missing")
    if "device" in a:
        rows = ins.get("inputs") if st["test"].endswith("/adc_test.py") else outs.get("outputs")
        name = {str(r[0]): r[1] for r in rows or []}.get(a["device"])
        if name:
            st["device_name"] = name
        else:
            err.append("device %s isn't in the PC's device list" % a["device"])
    for k in ("vin", "vmax"):
        if k in a and k in allowed and float(a[k]) > (2 if k == "vin" else float(allowed[k]["default"])):
            warn.append("%s = %s V: check the device can take that" % (k, a[k]))
    if a.get("dut") and not a.get("dut_asis"):
        warn.append("changes settings on the %s itself" % a["dut"].upper())
    if sub in ("setlevel", "tracking", "cmrr") or a.get("set_level"):
        warn.append("you need to be at the bench: it asks you to do things as it runs")


def check_plan(text, tests, outs, ins):
    try:
        p = _find_json(text)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    steps = p["steps"]
    if not isinstance(steps, list) or not steps:
        return {"ok": False, "error": "the plan has no steps"}
    by_id = {t["id"]: t for t in _usable(tests)}
    return {"ok": True, "title": str(p.get("title") or "Test plan")[:120],
            "look_for": str(p.get("look_for") or "")[:1000], "dropped": max(0, len(steps) - MAX_STEPS),
            "steps": [_check_step(s, by_id, outs, ins) for s in steps[:MAX_STEPS]]}


# --------------------------------------------------------------------------- explain a run
def _private(s):
    """No folder names (they hold the user's name) or instrument serial number in a prompt."""
    for p in (ROOT, os.path.expanduser("~")):
        for v in (p, p.replace("\\", "/"), p.replace("\\", "\\\\")):
            s = re.sub(re.escape(v), "...", s, flags=re.I)
    return re.sub(r"(?i)(serial[^\n\d]{0,20})\d{4,}(?:\s*/\s*\d+)?", r"\1(removed)", s)


def explain_prompt(href, question):
    d = os.path.normpath(os.path.join(RESULTS, os.path.dirname(href)))
    if not d.startswith(os.path.abspath(RESULTS) + os.sep):
        return {"ok": False, "error": "no such run"}
    try:
        with open(os.path.join(d, "run.json"), encoding="utf-8") as f:
            run = json.load(f)
        with open(os.path.join(d, "summary.txt"), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except (OSError, ValueError):
        return {"ok": False, "error": "this run has no saved summary to explain"}
    if len(text) > MAX_SUMMARY:
        text = text[:MAX_SUMMARY // 4] + "\n[... middle left out ...]\n" + text[-MAX_SUMMARY * 3 // 4:]
    meta = "\n".join("- %s: %s" % (k, v) for k, v in run.get("meta") or [])
    note = ""
    if str(run.get("label", "")).startswith("dryrun") or "--dry-run" in meta:
        note = "\nThis was a DRY RUN: the numbers are made up, not measured. Say so first.\n"
    if run.get("status") != "complete":
        note += "\nThe run did not finish (%s), so some results are missing.\n" % run.get("status")
    return {"ok": True, "prompt": _private("""Explain this audio measurement to its owner in plain language. Start with the verdict in one or two sentences,
then the few numbers that matter and how good they are. Point out anything that looks like a measurement
problem (wrong level, hum, no lock, analyzer limit) rather than the device. End with the one next test worth
running, if any. Don't invent figures that aren't below.

Measured with a Rohde & Schwarz UPL. Its limits:
%s
%s
My question: %s

Run details:
%s

What the test printed:
%s""" % (UPL_LIMITS, note, question.strip() or "Is this a good result, and is anything wrong?", meta, text))}
