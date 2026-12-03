"""Run a measurement script far enough to capture its argparse tree, then stop before it does
any work. Invoked as a subprocess by introspect.py:  python webui/_introspect_boot.py <script.py>

How: every script builds its full parser (options + subcommands) and then calls parse_args().
We monkeypatch ArgumentParser.parse_args / parse_known_args so the first call serialises the
fully-built parser to stdout (between markers) and exits 0 -- before sys.argv is validated, so a
required subcommand never trips it, and before any port is opened. The script's own top-level
imports still run, which is why this lives in a subprocess (heavy/optional deps, isolation).
"""
import argparse
import json
import os
import runpy
import sys

TARGET = sys.argv[1]
MARK_A, MARK_B = "<<<UPLSPEC>>>", "<<<ENDUPLSPEC>>>"


def _jsonsafe(v):
    try:
        json.dumps(v)
        return v
    except Exception:
        return None


def _typename(a, is_flag):
    if is_flag:
        return "bool"
    t = a.type
    if t is int:
        return "int"
    if t is float:
        return "float"
    return "str"


def _describe(a):
    is_flag = (isinstance(a, (argparse._StoreTrueAction, argparse._StoreFalseAction,
                              argparse._StoreConstAction)) or a.nargs == 0)
    return {
        "dest": a.dest,
        "flags": list(a.option_strings),
        "positional": not a.option_strings,
        "metavar": a.metavar if isinstance(a.metavar, (str, type(None))) else None,
        "help": a.help,
        "required": bool(getattr(a, "required", False)),
        "default": _jsonsafe(a.default),
        "choices": [str(c) for c in a.choices] if a.choices else None,
        "type": _typename(a, is_flag),
        "nargs": a.nargs if isinstance(a.nargs, (int, str, type(None))) else None,
        "is_flag": is_flag,
    }


def _serialize(parser):
    opts, subs = [], None
    for a in parser._actions:
        if a.dest == "help" or isinstance(a, argparse._HelpAction):
            continue
        if isinstance(a, argparse._SubParsersAction):
            helps = {ca.dest: ca.help for ca in getattr(a, "_choices_actions", [])}
            seen, choices = {}, {}
            for name, sp in a.choices.items():
                # aliases point at the same parser object; keep one entry per parser
                key = id(sp)
                if key in seen:
                    continue
                seen[key] = name
                choices[name] = {"help": helps.get(name), "options": _serialize(sp)["options"]}
            subs = {"dest": a.dest, "required": bool(a.required), "choices": choices}
            continue
        opts.append(_describe(a))
    return {"options": opts, "subcommands": subs}


def _patched(self, *a, **k):
    out = {"description": self.description or "", "prog": self.prog, **_serialize(self)}
    sys.stdout.write("\n" + MARK_A + "\n" + json.dumps(out) + "\n" + MARK_B + "\n")
    sys.stdout.flush()
    raise SystemExit(0)


argparse.ArgumentParser.parse_args = _patched
argparse.ArgumentParser.parse_known_args = _patched
# Make imports resolve the way a normal invocation would: the script's own directory (so a
# root-level script finds report.py / upl_capture.py) and the cwd (the project root).
_abs = os.path.abspath(TARGET)
for _p in (os.path.dirname(_abs), os.getcwd()):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.argv = [_abs]
try:
    runpy.run_path(os.path.abspath(TARGET), run_name="__main__")
except SystemExit:
    pass
