"""plugin_host.py - finds the tests in plugins/ and what each adds to the web UI and the reports.

A plugin is a folder: plugins/<key>/plugin.json, its test script(s), and optionally plugin.py with its
device tiles, guided questions, one-line result and comparison figures. plugins/README.md says how to
write one. A plugin that can't be used is listed with the reason and never stops the others.
"""
import importlib.util
import json
import os
import re
import sys
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(ROOT, "plugins")
API = 2                     # raise it when plugins need something new from the shared code (2: reset_upl, Rig.reset); older ones stay accepted
KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
SCRIPT = re.compile(r"[A-Za-z_]\w*\.py")
_modules = {}               # plugin.py path -> (mtime, module, error)


def version(v):
    """'1.10' -> (1, 10), trailing zeros dropped so that 1 equals 1.0; None if it isn't a version."""
    m = re.fullmatch(r"v?(\d{1,6}(?:\.\d{1,6}){0,3})", str(v or "").strip())
    if not m:
        return None
    n = [int(x) for x in m.group(1).split(".")]
    while n and n[-1] == 0:
        n.pop()
    return tuple(n)


def problem(key, d):
    """Why this plugin.json can't be used, or ""."""
    if not KEY.fullmatch(key):
        return "the folder name must be lower-case letters, digits and _"
    if not isinstance(d, dict):
        return "plugin.json is not an object"
    if d.get("key") != key:
        return "its key must be the same as its folder, %s" % key
    if version(d.get("version")) is None:
        return "it has no usable version number"
    if d.get("api") not in range(1, API + 1):
        return "it was written for plugin API %s, this is %d" % (d.get("api"), API)
    tests = d.get("tests")
    if not isinstance(tests, list) or not tests or not all(
            isinstance(t, dict) and SCRIPT.fullmatch(str(t.get("script"))) and t.get("title") for t in tests):
        return "it lists no tests, or one without a script and title"
    return ""


def found():
    """Every plugin, in the order they are shown: [{key, title, version, about, tests, error}]."""
    out = []
    for key in sorted(os.listdir(DIR)) if os.path.isdir(DIR) else []:
        folder = os.path.join(DIR, key)
        path = os.path.join(folder, "plugin.json")
        if key.startswith(".") or not os.path.isfile(path):      # .old, and one being installed
            continue
        try:
            with open(path, encoding="utf-8") as fp:
                d = json.load(fp)
            why = problem(key, d)
        except (OSError, ValueError) as e:
            d, why = {}, "plugin.json can't be read: %s" % e
        if not isinstance(d, dict):
            d = {}
        tests = [] if why else [
            {"id": "plugins/%s/%s" % (key, t["script"]), "title": str(t["title"]),
             "group": str(t.get("group") or "Measurements")} for t in d["tests"]]
        out.append({"key": key, "title": str(d.get("title") or key), "version": str(d.get("version") or ""),
                    "about": str(d.get("about") or ""), "tests": tests, "error": why,
                    "order": d["order"] if isinstance(d.get("order"), (int, float)) else 100})
        if not why:
            out[-1]["error"] = _load(key)[1]
    return sorted(out, key=lambda p: (p["order"], p["key"]))


def _load(key):
    """(module, "") of plugins/<key>/plugin.py; (None, why) if it fails, (None, "") if it has none."""
    path = os.path.join(DIR, key, "plugin.py")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None, ""
    if path in _modules and _modules[path][0] == mt:
        return _modules[path][1:]
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    try:
        spec = importlib.util.spec_from_file_location("upl_plugin_" + key, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        got = (mod, "")
    except (Exception, SystemExit) as e:
        traceback.print_exc()
        got = (None, "plugin.py: %s: %s" % (type(e).__name__, e))
    _modules[path] = (mt,) + got
    return got


def modules():
    """The plugin.py of every usable plugin that has one."""
    return [m for m in (_load(p["key"])[0] for p in found() if not p["error"]) if m]


def merged(name):
    """The plugins' lists or dicts called name, put together."""
    parts = [getattr(m, name) for m in modules() if hasattr(m, name)]
    if parts and isinstance(parts[0], dict):
        return {k: v for p in reversed(parts) for k, v in p.items()}
    return [x for p in parts for x in p]


def current_id(script):
    """Where a script is now. Runs and setups from before the plugins say measurements/dac_test.py."""
    script = str(script or "").replace("\\", "/")
    if os.path.isfile(os.path.join(ROOT, script)):
        return script
    name = script.split("/")[-1]
    return next((t["id"] for p in found() for t in p["tests"] if t["id"].endswith("/" + name)), script)


# --------------------------------------------------------------------------- for plugin.py: guided setup
def question(id, title, help, type, options=None, default=None):
    return {"question": {"id": id, "title": title, "help": help, "type": type,
                         "options": options, "default": default}}


def measurements(rows):
    """The usual last question; rows: [(subcommand, label, hint)]."""
    return question("measurement", "What do you want to measure?", "", "choice",
                    [{"value": v, "label": lbl, "hint": h} for v, lbl, h in rows])


def plan(test, sub, args, summary, label, wiring="", late=()):
    """The test to run. late: options that belong to the subcommand, so they go after it."""
    parts = ["python", test]
    for k, v in args.items():
        if k not in late:
            parts += ["--" + k.replace("_", "-")] + ([] if v is True else [str(v)])
    parts += [sub] if sub else []
    parts += ["--" + k.replace("_", "-") for k in late if args.get(k)]
    return {"plan": {"test": test, "sub": sub, "args": args, "summary": summary, "label": label,
                     "wiring": wiring, "command": " ".join(parts)}}
