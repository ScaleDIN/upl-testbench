"""The plugin loader, and installing from GitHub against a made-up repository, without the network.
Part of tools/checks.py."""
import hashlib
import io
import json
import os
import sys
import tempfile
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "webui")]
import plugin_host  # noqa: E402
import plugin_store  # noqa: E402

# ---- the plugins that come with the project
real = plugin_host.found()
assert real and not [p for p in real if p["error"]], real
for p in real:
    for t in p["tests"]:
        assert os.path.isfile(os.path.join(ROOT, t["id"])), t
        assert plugin_host.current_id("measurements\\" + t["id"].split("/")[-1]) == t["id"]
assert plugin_host.current_id("upl_selftest.py") == "upl_selftest.py"
assert plugin_host.current_id("measurements/gone.py") == "measurements/gone.py"


# ---- a repository
def manifest(key, version="1.0", api=1, **more):
    return json.dumps(dict({"key": key, "title": key.title(), "version": version, "api": api,
                            "tests": [{"script": key + "_test.py", "title": key}]}, **more)).encode()


def github(files, modes=None, damage=()):
    tree = {"tree": [{"path": p, "type": "commit" if (modes or {}).get(p) == "160000" else "blob",
                      "mode": (modes or {}).get(p, "100644"), "size": len(d),
                      "sha": hashlib.sha1(b"blob %d\0" % len(d) + d).hexdigest()} for p, d in files.items()]}

    def opener(req, timeout):
        url = req.full_url
        if url == plugin_store.TREE:
            return io.BytesIO(json.dumps(tree).encode())
        path = url.split("/master/")[1]
        return io.BytesIO(files[path] + (b"x" if path in damage else b""))
    return opener


def offline(req, timeout):
    raise urllib.error.URLError("offline")


def state(gh):
    return {r["key"]: (r["state"], bool(r["why"])) for r in plugin_store.available(gh)["plugins"]}


with tempfile.TemporaryDirectory() as tmp:
    plugin_host.ROOT = plugin_store.ROOT = tmp
    plugin_host.DIR = plugin_store.DIR = os.path.join(tmp, "plugins")
    P = "plugins/%s/"
    v1 = {P % "good" + "plugin.json": manifest("good"), P % "good" + "good_test.py": b"print(1)\r\n",
          P % "good" + "data/table.csv": b"1,2\n", P % "future" + "plugin.json": manifest("future", api=99),
          P % "liar" + "plugin.json": manifest("other"), P % "broken" + "plugin.json": b"{",
          "plugins/README.md": b"hi", "plugins/Bad Name/plugin.json": b"{}", "rig.py": b""}
    assert state(github(v1)) == {"good": ("new", False), "future": ("unusable", True), "liar": ("unusable", True),
                                 "broken": ("unusable", True)}, state(github(v1))
    assert not os.path.exists(plugin_host.DIR)                    # looking installs nothing
    assert "online" in plugin_store.available(offline)["error"]

    def fails(files, key="good", wanted="1.0", **kw):
        r = plugin_store.install(key, wanted, github(files, **kw))
        assert not r["ok"] and r["error"], r
        assert [n for n in (os.listdir(plugin_host.DIR) if os.path.isdir(plugin_host.DIR) else [])
                if n not in ("good", ".old")] == [], "something was left behind"
        return r["error"]
    for key in ("future", "liar", "broken", "nothere", "../good", "", "rig.py"):
        fails(v1, key)
    fails(v1, wanted="0.9")                                       # not the version that was shown
    assert "damaged" in fails(v1, damage=[P % "good" + "good_test.py"])
    for name in ("../../evil.py", ".hidden", "a b.py", "nul.py", "x.", "c:evil", "..", "a\\b.py"):
        fails(dict(v1, **{P % "good" + name: b"x"}))
    for mode in ("120000", "160000"):                             # a link, a submodule
        fails(v1, modes={P % "good" + "good_test.py": mode})
    fails(dict(v1, **{P % "good" + "f%d.py" % i: b"" for i in range(80)}))
    assert not os.path.exists(os.path.join(plugin_host.DIR, "good"))

    assert plugin_store.install("good", "1.0", github(v1)) == {"ok": True, "kept": ""}
    with open(os.path.join(plugin_host.DIR, "good", "good_test.py"), "rb") as fp:
        assert fp.read() == b"print(1)\r\n"
    assert os.path.isfile(os.path.join(plugin_host.DIR, "good", "data", "table.csv"))
    assert [(p["key"], p["error"]) for p in plugin_host.found()] == [("good", "")]
    assert state(github(v1))["good"] == ("installed", False)
    fails(v1)                                                     # already there

    v2 = dict(v1, **{P % "good" + "plugin.json": manifest("good", "1.10")})
    del v2[P % "good" + "data/table.csv"]
    assert state(github(v2))["good"] == ("newer", False)
    fails(v2, wanted="1.10", damage=[P % "good" + "good_test.py"])
    assert plugin_host.found()[0]["version"] == "1.0"             # a failed update leaves the old one
    r = plugin_store.install("good", "1.10", github(v2))
    assert r == {"ok": True, "kept": "plugins/.old/good-1.0"}, r
    assert os.path.isfile(os.path.join(tmp, r["kept"], "data", "table.csv"))
    assert [(p["key"], p["version"]) for p in plugin_host.found()] == [("good", "1.10")]

    os.mkdir(os.path.join(tmp, ".git"))                           # a git copy updates with git
    assert state(github(dict(v2, **{P % "good" + "plugin.json": manifest("good", "2")})))["good"] == ("newer", True)

    # a plugin.py that fails is reported, and the others still work
    with open(os.path.join(plugin_host.DIR, "good", "plugin.py"), "w") as fp:
        fp.write("import no_such_module")
    sys.stderr, err = io.StringIO(), sys.stderr
    p = plugin_host.found()[0]
    sys.stderr = err
    assert "no_such_module" in p["error"] and p["tests"], p
    assert plugin_host.merged("TILES") == []
print("plugins: ok")
