"""The plugins in the project's GitHub repository, and installing one the user picks.

Only that repository is looked at, because a plugin is a program that runs on this PC and controls the
UPL. Nothing is fetched until the user asks for the list, and nothing is installed without a click.
Each file is checked against the hash GitHub lists for it, and the plugin is only put in place once all
of it is there. An updated plugin's old folder is kept in plugins/.old/.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

import plugin_host
from plugin_host import DIR, ROOT, version
from updates import get

REPO = "ScaleDIN/upl-testbench"
TREE = "https://api.github.com/repos/%s/git/trees/master?recursive=1" % REPO
RAW = "https://raw.githubusercontent.com/%s/%s/%s"
PAGE = "https://github.com/%s/tree/master/plugins/%s"
MAX_FILES, MAX_BYTES = 60, 5000000
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*(?<!\.)")            # no .., hidden files or odd characters
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.I)   # not usable as names on Windows
_lock = threading.Lock()


def installed():
    return [{k: p[k] for k in ("key", "title", "version", "about", "error")} for p in plugin_host.found()]


def _tree(opener):
    """{key: [its files]} of plugins/ on GitHub."""
    d = json.loads(get(TREE, opener).decode("utf-8"))
    out = {}
    for e in d["tree"]:
        parts = e["path"].split("/")
        if len(parts) > 2 and parts[0] == "plugins" and plugin_host.KEY.fullmatch(parts[1]) and e["type"] != "tree":
            out.setdefault(parts[1], []).append(e)
    return {k: v for k, v in out.items() if any(e["path"] == "plugins/%s/plugin.json" % k for e in v)}


def _file(e, opener):
    """One file, checked against its git hash. That also catches a push between the list and the fetch."""
    data = get(RAW % (REPO, "master", e["path"]), opener, MAX_BYTES)
    if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != e["sha"]:
        raise OSError("a file on GitHub changed or arrived damaged; try again")
    return data


def _describe(key, entries, have, opener):
    e = next(e for e in entries if e["path"] == "plugins/%s/plugin.json" % key)
    row = {"key": key, "title": key, "version": "", "about": "", "state": "unusable", "why": "",
           "url": PAGE % (REPO, key)}
    try:
        d = json.loads(_file(e, opener).decode("utf-8"))
        why = plugin_host.problem(key, d)
    except ValueError:
        d, why = {}, "its plugin.json can't be read"
    if isinstance(d, dict):
        row.update({k: str(d.get(k) or row[k])[:300] for k in ("title", "version", "about")})
    mine = have.get(key)
    if why:
        row["why"] = why
    elif mine is None:
        row["state"] = "new" if not os.path.exists(os.path.join(DIR, key)) else "unusable"
        row["why"] = "" if row["state"] == "new" else "plugins/%s exists here but isn't a plugin" % key
    elif (version(d["version"]) or ()) > (version(mine["version"]) or ()):
        row["state"] = "newer"
        row["have"] = mine["version"]
        if os.path.exists(os.path.join(ROOT, ".git")):
            row["why"] = 'this copy is kept by git: run "git pull" to update it'
    else:
        row["state"] = "installed"
    return row


def available(opener=None):
    """{"plugins": [rows]} or {"error": words}. state: new, newer, installed or unusable (why)."""
    try:
        tree = _tree(opener)
        have = {p["key"]: p for p in plugin_host.found()}
        with ThreadPoolExecutor(6) as pool:
            rows = list(pool.map(lambda k: _describe(k, tree[k], have, opener), sorted(tree)))
    except (OSError, KeyError, TypeError, ValueError) as e:
        return {"error": str(e) if isinstance(e, OSError) else "GitHub's answer couldn't be read"}
    order = ("new", "newer", "unusable", "installed")
    return {"plugins": sorted(rows, key=lambda r: (order.index(r["state"]), r["title"]))}


def install(key, wanted, opener=None):
    """Put plugin key in plugins/. wanted: the version the user saw, so nothing else gets installed."""
    if not plugin_host.KEY.fullmatch(key):
        return {"ok": False, "error": "that isn't a plugin's name"}
    if not _lock.acquire(blocking=False):
        return {"ok": False, "error": "another plugin is being installed"}
    tmp = None
    try:
        entries = _tree(opener).get(key)
        if not entries:
            return {"ok": False, "error": "it is no longer on GitHub"}
        row = _describe(key, entries, {p["key"]: p for p in plugin_host.found()}, opener)
        if row["why"] or row["state"] not in ("new", "newer"):
            return {"ok": False, "error": row["why"] or "it is already installed"}
        if row["version"] != wanted:
            return {"ok": False, "error": "version %s is on GitHub now; look again" % row["version"]}
        if len(entries) > MAX_FILES or sum(e.get("size", 0) for e in entries) > MAX_BYTES:
            return {"ok": False, "error": "it is too large"}
        for e in entries:                               # ordinary files only: no links, no odd names
            parts = e["path"].split("/")[2:]
            if e["type"] != "blob" or e["mode"] not in ("100644", "100755") or not all(
                    PART.fullmatch(p) and not RESERVED.fullmatch(p) for p in parts):
                return {"ok": False, "error": "it has a file that can't be installed: %s" % e["path"]}
        with ThreadPoolExecutor(6) as pool:
            files = list(pool.map(lambda e: _file(e, opener), entries))
        os.makedirs(DIR, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".new-", dir=DIR)     # same disk, so putting it in place is one rename
        for e, data in zip(entries, files):
            path = os.path.join(tmp, *e["path"].split("/")[2:])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fp:
                fp.write(data)
        dest, old = os.path.join(DIR, key), None
        if os.path.exists(dest):
            old = os.path.join(DIR, ".old", "%s-%s" % (key, row["have"]))
            n = 1
            while os.path.exists(old):
                n += 1
                old = os.path.join(DIR, ".old", "%s-%s-%d" % (key, row["have"], n))
            os.makedirs(os.path.dirname(old), exist_ok=True)
            os.rename(dest, old)
        try:
            os.rename(tmp, dest)
        except OSError:
            if old:
                os.rename(old, dest)
            raise
        tmp = None
        return {"ok": True, "kept": os.path.relpath(old, ROOT).replace(os.sep, "/") if old else ""}
    except PermissionError:
        return {"ok": False, "error": "Windows wouldn't let its folder be changed; close anything that has it open"}
    except (OSError, KeyError, TypeError, ValueError) as e:
        return {"ok": False, "error": str(e) if isinstance(e, OSError) else "GitHub's answer couldn't be read"}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        _lock.release()
