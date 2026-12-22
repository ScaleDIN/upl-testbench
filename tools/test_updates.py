"""The update check against made-up answers from GitHub, without the network. Part of tools/checks.py."""
import io
import json
import os
import sys
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "webui")]
import updates  # noqa: E402


def answers(x):
    def opener(_req, timeout):
        if isinstance(x, Exception):
            raise x
        return io.BytesIO(x if isinstance(x, bytes) else json.dumps(x).encode())
    return opener


def http(code):
    return urllib.error.HTTPError(updates.API, code, "", {}, None)


assert updates.number(updates.current()), "VERSION is missing or not a version number"
updates.current = lambda: "1.9"

for tag, newer in (("v1.10", True), ("2", True), ("1.9", False), ("v1.9.0", False), ("1.8.5", False)):
    keep, said = updates.check({"auto": True}, answers({"tag_name": tag, "body": "x"}))
    assert said["newer"] is newer and not said["error"], (tag, said)
    assert keep["auto"] and keep["checked"], keep

for bad in (http(404), http(403), http(500), urllib.error.URLError("offline"), TimeoutError(), b"<html>",
            b"[]", {"tag_name": "nightly"}, {}):
    keep, said = updates.check({"latest": "1.10"}, answers(bad))
    assert said["error"] and said["newer"], (bad, said)     # an update found earlier isn't forgotten

assert not updates.due({}, 1e9)                                          # off by default
assert updates.due({"auto": True}, 1e9)
assert not updates.due({"auto": True, "checked": 1e9 - 3600}, 1e9)
assert updates.due({"auto": True, "checked": 1e9 - 90000}, 1e9)
assert updates.due({"auto": True, "checked": 2e9}, 1e9)                  # the clock was set back
print("update check: ok")
