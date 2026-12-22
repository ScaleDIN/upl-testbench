"""Is there a newer version on GitHub? Compares the VERSION file with the latest release there.

It only looks; it never downloads or changes anything. The request is a plain public one: nothing
about this PC, the UPL or the results is sent. The page never contacts GitHub itself, this does.
The automatic check is off until the user turns it on, and then runs at most once a day.
"""
import http.client
import json
import os
import time
import urllib.error
import urllib.request

from plugin_host import version as number

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "https://github.com/ScaleDIN/upl-testbench"
API = "https://api.github.com/repos/ScaleDIN/upl-testbench/releases/latest"
DAY = 24 * 3600


def current():
    try:
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def get(url, opener=None, limit=2000000):
    """The bytes at url. Any failure is raised as OSError with words for the user."""
    req = urllib.request.Request(url, headers={"User-Agent": "upl-testbench"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=8) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise FileNotFoundError("GitHub has nothing at that address") from e
        if e.code in (403, 429):
            raise OSError("GitHub is limiting requests from this network; try again in an hour") from e
        raise OSError("GitHub answered with error %d" % e.code) from e
    except (OSError, http.client.HTTPException) as e:    # no network, DNS, a timeout, a certificate problem
        raise OSError("GitHub can't be reached; is this PC online?") from e
    if len(data) > limit:
        raise OSError("GitHub's answer is too large")
    return data


def fetch(opener=None):
    """{'latest', 'notes'} from GitHub, or {'error'} in words for the user."""
    try:
        d = json.loads(get(API, opener).decode("utf-8"))
        tag = str(d["tag_name"]).strip()
    except FileNotFoundError:
        return {"error": "no version has been released on GitHub yet"}
    except OSError as e:
        return {"error": str(e)}
    except (KeyError, TypeError, ValueError):
        return {"error": "GitHub's answer couldn't be read"}
    if number(tag) is None:
        return {"error": "the latest release on GitHub has no usable version number"}
    return {"latest": tag.lstrip("v"), "notes": str(d.get("body") or "").strip()[:3000]}


def status(saved):
    """What the page shows, from the last answer kept in state.json. No network."""
    have, latest = current(), saved.get("latest") or ""
    a, b = number(have), number(latest)
    return {"version": have, "auto": bool(saved.get("auto")), "latest": latest,
            "newer": bool(b is not None and (a is None or b > a)),
            "notes": saved.get("notes") or "", "url": REPO + "/releases/latest",
            "git": os.path.exists(os.path.join(ROOT, ".git"))}


def due(saved, now=None):
    now = time.time() if now is None else now
    last = saved.get("checked") or 0
    return bool(saved.get("auto")) and not 0 <= now - last < DAY


def check(saved, opener=None):
    """Ask GitHub. Returns (what to keep in state.json, what to tell the page)."""
    got = fetch(opener)
    keep = dict(saved, checked=time.time())
    keep.update({k: got[k] for k in ("latest", "notes") if k in got})
    return keep, dict(status(keep), error=got.get("error", ""))
