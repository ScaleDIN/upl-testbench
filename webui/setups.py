"""Saved setups (one click to run a test the way you had it) and "run again" for past runs.

A setup is {name, test, sub, args, label, note, device_name}, kept in webui/setups.json (git-ignored).
The UPL port and results folder are never stored: a setup uses whatever connection is set now.

Windows renumbers audio devices when something is plugged in, so a device number saved today may be
another output tomorrow, and the test would play full-scale tones into it. So the device's NAME is
stored, and turned back into a number just before each run (resolve_device).
"""
import json
import os
import re
import threading

import plugin_host

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "setups.json")
NOT_STORED = {"port", "upl_port", "outdir"}
_lock = threading.Lock()


def load():
    """Raises ValueError if the file is damaged, so a save can't replace it with an empty list."""
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return []
    if not isinstance(d, list):
        raise ValueError("setups.json is not a list")
    for r in d:
        r["test"] = plugin_host.current_id(r.get("test"))
    return d


def _store(rows):
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    os.replace(tmp, FILE)


def save(cfg, overwrite=False):
    name = " ".join(str(cfg.get("name") or "").split())[:80]
    if not name:
        return {"ok": False, "error": "it needs a name"}
    args = {k: v for k, v in (cfg.get("args") or {}).items() if k not in NOT_STORED}
    row = {"name": name, "test": cfg["test"], "sub": cfg.get("sub") or None, "args": args,
           "label": str(cfg.get("label") or "")[:80], "note": str(cfg.get("note") or "")[:400],
           "device_name": cfg.get("device_name") or ""}
    with _lock:
        try:
            rows = load()
        except ValueError:
            return {"ok": False, "error": "webui/setups.json is damaged; fix or rename it first"}
        at = next((i for i, r in enumerate(rows) if r["name"].lower() == name.lower()), None)
        if at is None:
            rows.append(row)
        elif overwrite:
            if not row["note"] and rows[at]["test"] == row["test"]:
                row["note"] = rows[at].get("note", "")      # the form has no note to send back
            rows[at] = row
        else:
            return {"ok": False, "exists": True, "error": "There is already a setup called %s." % name}
        _store(rows)
    return {"ok": True}


def delete(name):
    with _lock:
        try:
            rows = load()
        except ValueError:
            return {"ok": False, "error": "webui/setups.json is damaged"}
        keep = [r for r in rows if r["name"] != name]
        if len(keep) != len(rows):
            _store(keep)
    return {"ok": True}


# --------------------------------------------------------------------------- audio devices by name
def device_name(index, rows):
    return next((r[1] for r in rows or [] if str(r[0]) == str(index)), "")


def resolve_device(index, name, rows):
    """The current number of the device called name; ValueError if that isn't certain."""
    hits = [str(r[0]) for r in rows or [] if r[1] == name]
    if not hits:
        raise ValueError("%s isn't connected" % name)
    if len(hits) > 1 and str(index) not in hits:
        raise ValueError("there are %d devices called %s; pick one in the form" % (len(hits), name))
    return str(index) if str(index) in hits else hits[0]


# --------------------------------------------------------------------------- run again
def from_run(run, specs):
    """The settings of a past run, from the command it recorded (report.py's "Command" line), or
    None when the script or an option no longer exists. specs: {test id: argparse spec}."""
    cmd = next((v for k, v in run.get("meta") or [] if k == "Command"), "")
    words = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', cmd)]
    if not words:
        return None
    script = plugin_host.current_id(words.pop(0))
    test = next((t for t in specs if t == script or t.endswith("/" + script)
                 or script.endswith("/" + t)), None)
    if not test:
        return None
    spec, args, sub = specs[test], {}, None
    subs = (spec.get("subcommands") or {}).get("choices") or {}
    opts = list(spec.get("options") or [])
    while words:
        w = words.pop(0)
        flag, eq, val = w.partition("=")
        o = next((o for o in opts if flag in o["flags"]), None) if w.startswith("-") else None
        if o:
            if not o["is_flag"] and not eq:
                if not words:
                    return None
                val = words.pop(0)
            args[o["dest"]] = True if o["is_flag"] else val
        elif w in subs and sub is None:
            sub = w
            opts += subs[w].get("options") or []
        else:
            return None                       # positional or unknown: don't guess
    if subs and sub is None:
        return None
    label = args.pop("label", "")
    return {"test": test, "sub": sub, "label": label, "device_name": run.get("device_name") or "",
            "args": {k: v for k, v in args.items() if k not in NOT_STORED}}
