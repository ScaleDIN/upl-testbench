"""The "new test" wizard, server side.

Two ways to make a test, both producing an ordinary, committable measurements/<name>.py built on
upl_capture.connect() + report.Run (the same connect/Run the hand-written scripts use), so a
generated test shows up in the catalogue like any other and can be edited by hand afterwards:

  1. Blocks: the UI arranges ordered building blocks (reset, source, sweep, measure, raw SCPI, ...)
     and POSTs them here; generate() turns them into the script. Covers the common shapes.
  2. AI assist: for anything the blocks don't cover, ai_prompt() returns a PORTABLE prompt -- the
     user's description plus a fixed contract (the connect/Run/num API and a skeleton). The user
     pastes it into whatever AI assistant they have (Claude, ChatGPT, a local model -- nothing here
     is Anthropic-specific and no key is needed), then pastes the returned script back to save().

Routes (wired by server.py):
  GET  /api/wizard/blocks           the palette
  POST /api/wizard/generate         {name,title,desc,blocks} -> {ok, source, filename}
  POST /api/wizard/ai_prompt        {name,title,desc,blocks?} -> {prompt, filename}
  POST /api/wizard/save             {name, source, overwrite?} -> {ok, id} (writes measurements/<name>.py;
                                    never over a script that came with the project)
"""
import ast
import importlib.util
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MEAS = os.path.join(ROOT, "measurements")
PROTECTED = set()      # names of the built-in scripts; set by server.py


# --------------------------------------------------------------------------- block vocabulary
# Each block: a generator of body lines. 'params' describe the form fields the UI shows.
def _p(name, label, type="str", default="", choices=None, help=""):
    return {"name": name, "label": label, "type": type, "default": default,
            "choices": choices, "help": help}


BLOCKS = [
    {"type": "reset", "label": "Reset (*RST)", "params": [],
     "help": "Known analog start state. The generator is silent afterwards: add 'Set generator tone' if you need it."},
    {"type": "loopback", "label": "Internal loopback", "params": [],
     "help": "INP:TYPE GEN2 -- the UPL generator feeds its own analyzer (no DUT); a known-flat check."},
    {"type": "input", "label": "Analyzer input", "params": [
        _p("itype", "Input type", "choice", "BAL", ["BAL", "GEN2", "INT"]),
        _p("sel", "Channel select", "choice", "CH2I", ["CH2I", "BOTH", "CH1"]),
     ], "help": "INP:TYPE / INP:SEL. BAL = the balanced XLR input; CH2I is the usual analog pick."},
    {"type": "source", "label": "Set generator tone", "params": [
        _p("freq", "Frequency (Hz)", "float", "1000"),
        _p("level", "Level (V)", "float", "1.0"),
     ], "help": "SOUR:FUNC SIN; SOUR:FREQ; SOUR:VOLT."},
    {"type": "function", "label": "Analyzer function", "params": [
        _p("fn", "Function", "choice", "RMS", ["RMS", "THD", "THDN", "DFD"]),
     ], "help": "SENS1:FUNC. Select the function BEFORE routing a filter."},
    {"type": "measure", "label": "Measure one point", "params": [
        _p("name", "Reading name", "str", "level"),
     ], "help": "Trigger a measurement and record both channels as a named reading."},
    {"type": "sweep_freq", "label": "Sweep frequency", "params": [
        _p("fn", "Function", "choice", "RMS", ["RMS", "THD", "THDN"]),
        _p("start", "Start (Hz)", "float", "20"),
        _p("stop", "Stop (Hz)", "float", "20000"),
        _p("points", "Points", "int", "30"),
        _p("logx", "Log frequency axis", "flag", True),
     ], "help": "Host-stepped sweep: set freq, settle, trigger, read both channels; CSV + table + plot."},
    {"type": "delay", "label": "Wait", "params": [_p("seconds", "Seconds", "float", "0.3")],
     "help": "time.sleep -- let the DUT settle."},
    {"type": "raw", "label": "Raw SCPI", "params": [
        _p("cmd", "Command", "str", ""),
        _p("read", "Read a reply (ends with ?)", "flag", False),
     ], "help": "Send one SCPI line. Tick 'read' to record its reply (for a query)."},
]
BLOCK_BY_TYPE = {b["type"]: b for b in BLOCKS}


# --------------------------------------------------------------------------- code generation
def _f(params, name, default=None):
    v = params.get(name, default)
    return v if v not in (None, "") else default


def _num(params, name, default):
    try:
        return float(_f(params, name, default))
    except (TypeError, ValueError):
        return float(default)


def _body_for(block, params):
    t = block["type"]
    L = []
    if t == "reset":
        L += ["reset_upl(upl)", "time.sleep(0.5)"]
    elif t == "loopback":
        L += ['upl.write("INP:TYPE GEN2")']
    elif t == "input":
        L += ['upl.write("INP:TYPE %s")' % _f(params, "itype", "BAL"),
              'upl.write("INP:SEL %s")' % _f(params, "sel", "CH2I")]
    elif t == "source":
        L += ['upl.write("SOUR:FUNC SIN")',
              'upl.write("SOUR:FREQ %g HZ")' % _num(params, "freq", 1000),
              'upl.write("SOUR:VOLT %g V")' % _num(params, "level", 1)]
    elif t == "function":
        L += ["upl.write(\"SENS1:FUNC '%s'\")" % _f(params, "fn", "RMS")]
    elif t == "measure":
        nm = _slug(_f(params, "name", "level"))
        rd = 'rep.info("%s CH{0}", num(upl, "SENS:DATA{1}?"))' % nm
        L += ['upl.write("INIT:CONT OFF;*WAI")',
              rd.format(1, ""), rd.format(2, 2)]
    elif t == "sweep_freq":
        fn = _f(params, "fn", "RMS")
        start, stop = _num(params, "start", 20), _num(params, "stop", 20000)
        pts = int(_num(params, "points", 30))
        logx = bool(params.get("logx", True))
        space = "np.geomspace" if logx else "np.linspace"
        L += [
            "upl.write(\"SENS1:FUNC '%s'\")" % fn,
            "freqs = %s(%g, %g, %d)" % (space, start, stop, pts),
            "xs, c1, c2 = [], [], []",
            "for fHz in freqs:",
            '    upl.write("SOUR:FREQ %g HZ" % fHz)',
            "    time.sleep(SETTLE)",
            '    upl.write("INIT:CONT OFF;*WAI")',
            '    xs.append(fHz); c1.append(num(upl, "SENS:DATA?")); c2.append(num(upl, "SENS:DATA2?"))',
            '    print("  %8.1f Hz  CH1=%s  CH2=%s" % (fHz, c1[-1], c2[-1]))',
            'rep.csv("%s_sweep.csv", ["freq_Hz", "ch1_%s", "ch2_%s"], list(zip(xs, c1, c2)))' % (fn.lower(), fn.lower(), fn.lower()),
            'rep.table(["Frequency (Hz)", "CH1", "CH2"], list(zip(xs, c1, c2)), title="%s vs frequency")' % fn,
            'rep.plot("%s_vs_freq", [("CH1", xs, c1), ("CH2", xs, c2)], xlabel="Frequency (Hz)", ylabel="%s", logx=%s)' % (fn.lower(), fn, str(logx)),
        ]
    elif t == "delay":
        L += ["time.sleep(%g)" % _num(params, "seconds", 0.3)]
    elif t == "raw":
        cmd = str(_f(params, "cmd", "")).strip()
        if params.get("read"):
            L += ['rep.info("%s", upl.query(%s))' % (_slug(cmd)[:20] or "reply", json.dumps(cmd))]
        else:
            L += ['upl.write(%s)' % json.dumps(cmd)]
    return L


def _slug(s):
    return re.sub(r"[^A-Za-z0-9_]+", "_", str(s)).strip("_") or "x"


SKELETON = '''#!/usr/bin/env python3
"""{title} -- generated by the UPL web UI wizard ({date}).

{desc}

It's an ordinary measurement script: edit it freely. It connects with upl_capture.connect()
(or DryRunUPL for --dry-run) and writes a results/ folder with report.py's Run.
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from upl_capture import connect, DryRunUPL, reset_upl  # noqa: E402
from report import Run, add_output_args, is_na  # noqa: E402

SETTLE = 0.3  # seconds after each generator change


def num(upl, q):
    """One numeric reply, unit stripped; None for the UPL 'not available' sentinels."""
    try:
        v = float(upl.query(q).split()[0])
    except (ValueError, IndexError, AttributeError):
        return None
    return None if is_na(v) else v


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="GPIB0::20::INSTR",
                   help="UPL port: a VISA GPIB resource or a COM port")
    p.add_argument("--dry-run", action="store_true", help="no instrument; print the SCPI")
    add_output_args(p, default_label="{name}")
    a = p.parse_args()
    upl = DryRunUPL() if a.dry_run else connect(a.port)
    with Run("{name}", label=a.label, outdir=a.outdir, title={title_lit}) as rep:
{body}


if __name__ == "__main__":
    main()
'''


def generate(name, title, desc, blocks):
    name = _slug(name)
    body_lines, silent = [], False        # silent: reset, and no level set since
    for b in blocks:
        bl = BLOCK_BY_TYPE.get(b.get("type"))
        if not bl:
            continue
        kind = bl["type"]
        if kind == "sweep_freq" and silent:
            body_lines.append('        upl.write("SOUR:VOLT 0.5 V")      # no level chosen: the UPL\'s own after a reset')
        if kind in ("source", "sweep_freq") or "SOUR:VOLT" in str(b.get("params", {}).get("cmd", "")).upper():
            silent = False
        elif kind == "reset":
            silent = True
        for ln in _body_for(bl, b.get("params", {})):
            body_lines.append("        " + ln)
    if not body_lines:
        body_lines = ['        print("empty test -- add some blocks")']
    doc = lambda s: s.replace("\\", "/").replace('"', "'").strip()      # safe inside the docstring
    src = SKELETON.format(name=name, title=doc(title or name), title_lit=json.dumps(title or name),
                          desc=doc(desc or "") or "(no description)",
                          date=time.strftime("%Y-%m-%d"), body="\n".join(body_lines))
    return {"ok": True, "source": src, "filename": "measurements/%s.py" % name}


# --------------------------------------------------------------------------- AI prompt (portable)
CONTRACT = '''You are writing a Python measurement script for a Rohde & Schwarz UPL audio analyzer,
to live in this project's measurements/ folder. It must be a standalone, runnable script with this
exact shape (do not invent other imports or frameworks):

  - argparse with:  --port (default "GPIB0::20::INSTR"), --dry-run (store_true),
    and add_output_args(p, default_label="<name>") from report.py (adds --label/--outdir).
  - Connect:  upl = DryRunUPL() if a.dry_run else connect(a.port)
      from upl_capture import connect, DryRunUPL, reset_upl
    The UPL object has: upl.write(scpi)  and  upl.query(scpi) -> str reply (value + unit, e.g.
    "-106.44 DB").  Strip the unit: float(reply.split()[0]).
  - Results:  with Run("<name>", label=a.label, outdir=a.outdir, title="<title>") as rep:
      from report import Run, add_output_args, is_na
    rep.info(key, value) records a single reading; rep.csv(name, header, rows);
    rep.table(header, rows, title=...); rep.plot(id, [(series, xs, ys), ...], xlabel=, ylabel=, logx=).
    Guard every numeric read with is_na(v) (UPL "no value" sentinels: 9.93e37 and -240 dB).
  - Reset with  reset_upl(upl)  (from upl_capture), never with a bare *RST: that puts 0.5 V on the
    generator outputs. The generator is silent afterwards, so set the level you need.
  - Trigger a measurement with  upl.write("INIT:CONT OFF;*WAI")  before reading SENS:DATA?.
    SENS:DATA? = CH1, SENS:DATA2? = CH2.  Select the analyzer function with SENS1:FUNC '<RMS|THD|THDN|DFD>'.
    Set the generator with SOUR:FUNC SIN; SOUR:FREQ <Hz> HZ; SOUR:VOLT <V> V.
  - Everything must also work under --dry-run (DryRunUPL answers queries with canned values), so never
    crash on a None reading.

Reply with ONLY the complete Python file, no explanation, no markdown fences.'''


def ai_prompt(name, title, desc, blocks=None):
    name = _slug(name)
    parts = ["# Task", desc or "(describe the measurement here)", "",
             "Name the test %r, title %r." % (name, title or name), ""]
    if blocks:
        parts += ["# A rough outline the user sketched with blocks (use as a guide, improve freely):"]
        for b in blocks:
            bl = BLOCK_BY_TYPE.get(b.get("type"))
            if bl:
                ps = ", ".join("%s=%s" % (k, v) for k, v in (b.get("params") or {}).items())
                parts.append("- %s%s" % (bl["label"], (" (%s)" % ps if ps else "")))
        parts.append("")
    parts += ["# Contract", CONTRACT]
    return {"prompt": "\n".join(parts), "filename": "measurements/%s.py" % name}


# --------------------------------------------------------------------------- save
def _name_taken(name):
    """A new measurements/<name>.py would hide a module of that name from every script there."""
    if name.lower() in PROTECTED or os.path.exists(os.path.join(ROOT, name + ".py")):
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def save(name, source, overwrite=False):
    name = _slug(name)
    source = re.sub(r"\A\s*```\w*\n|\n```\s*\Z", "", source or "")      # AIs add fences regardless
    if "def main" not in source or "add_output_args" not in source:
        return {"ok": False, "error": "that doesn't look like a complete test script"}
    try:
        ast.parse(source)
    except (SyntaxError, ValueError) as e:
        return {"ok": False, "error": "the script has a syntax error: %s" % e}
    if _name_taken(name):
        return {"ok": False, "error": "%s is the name of a built-in script; pick another" % name}
    os.makedirs(MEAS, exist_ok=True)
    path = os.path.join(MEAS, name + ".py")
    if os.path.exists(path) and not overwrite:
        return {"ok": False, "exists": True, "error": "There is already a test called %s." % name}
    rel = "measurements/%s.py" % name
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(source)
    return {"ok": True, "id": rel, "path": path}


# --------------------------------------------------------------------------- HTTP glue
def handle_get(h, path, qs):
    if path == "/api/wizard/blocks":
        h._send(200, {"blocks": BLOCKS})
        return True
    return False


def handle_post(h, path, body):
    if path == "/api/wizard/generate":
        h._send(200, generate(body.get("name", ""), body.get("title", ""),
                              body.get("desc", ""), body.get("blocks", [])))
        return True
    if path == "/api/wizard/ai_prompt":
        h._send(200, ai_prompt(body.get("name", ""), body.get("title", ""),
                              body.get("desc", ""), body.get("blocks")))
        return True
    if path == "/api/wizard/save":
        h._send(200, save(body.get("name", ""), body.get("source", ""),
                         body.get("overwrite") is True))
        return True
    return False
