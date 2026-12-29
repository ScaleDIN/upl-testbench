"""The UPL web UI server. One instrument, so one test runs at a time.

    python -m webui                 # http://localhost:8787/
    python -m webui --port 8080 --open

Routes
  GET  /                      the page (gzipped)
  GET  /api/tests             every test: id, title, group, and its argparse spec (ok or error)
  GET  /api/runs              past runs, newest first (from results/<test>/<run>/run.json)
  GET  /api/start             the device tiles and the saved setups
  POST /api/setups/save       {name, test, sub, args, label, note, overwrite?}
  POST /api/setups/delete     {name}
  GET  /api/conn              saved connection (port/kind) + last-used label
  POST /api/conn              save connection
  POST /api/probe             upl_capture probe on the saved/posted port -> *IDN? reply
  POST /api/run               start a run {test, sub, args, label, device_name?}; 409 if one is active.
                              device_name: use that audio device whatever its number is now
  GET  /api/run/status        the active (or last) run: status, lines offset, result href
  GET  /api/run/stream        Server-Sent Events: live stdout, then a 'done' event
  POST /api/run/stop          ask the run to stop after its current reading; {force: true} kills it
  POST /api/compare           {a, b}: two runs' hrefs -> their comparison report's href
  GET  /api/updates           this version, and the newest one known from the last check (no network)
  POST /api/updates/check     ask GitHub now; {auto: true}: only if the daily check is on and due
  POST /api/updates/auto      {on}: turn the daily check on or off
  GET  /api/plugins           the installed plugins (no network)
  POST /api/plugins/list      the plugins on GitHub, each new, newer, installed or not usable here
  POST /api/plugins/install   {key, version}: fetch that one; 409 while a test is running
  POST /api/run/input         {text}: a line for a script that is waiting for Enter
  POST /api/ai/plan_prompt    {want} -> a prompt for any AI, asking for a test plan as JSON
  POST /api/ai/plan_check     {text} -> the AI's reply checked against the real scripts
  POST /api/ai/explain_prompt {href, question} -> a prompt asking an AI to explain a finished run

Every POST must be JSON from this page itself (see _allowed): the server runs scripts, so another
website open in the same browser must not be able to reach it.
  GET  /results/<path>        read-only results files (report.html, plots, csv)
  /api/live/...               the Live control page (GET /live), see live.py
  (wizard routes are added by webui/wizard/__init__.py if present)
"""
import argparse
import codecs
import json
import mimetypes
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")
STATE = os.path.join(HERE, "state.json")

sys.path.insert(0, HERE)
import introspect  # noqa: E402
import devices  # noqa: E402
import guided  # noqa: E402
import ai  # noqa: E402
import setups  # noqa: E402
import updates  # noqa: E402
import plugin_store  # noqa: E402
import plugin_host  # noqa: E402
import headline  # noqa: E402
import compare  # noqa: E402
import preflight  # noqa: E402
import live  # noqa: E402

try:
    import wizard as wizard_mod  # noqa: E402
except Exception:
    wizard_mod = None


# --------------------------------------------------------------------------- the test catalogue
# The tests come from plugins/ (plugin_host.py). These are the project's own tools. Your own single-file
# tests go in measurements/ and are picked up there; add_output_args is the marker of a real test.
CATALOG = [
    # id (relative path),                 title,                         group
    ("upl_selftest.py",                   "UPL factory selftest",        "Instrument"),
    ("upl_capture.py",                    "Capture / SCPI",              "Instrument"),
    ("tools/upl_backup.py",               "Disk / calibration backup",   "Instrument"),
    ("dcx2496.py",                        "DCX2496 control",             "DUT control"),
    ("nad_m51.py",                        "NAD M51 control",             "DUT control"),
    ("audio_tests.py",                    "Soundcard analyzer",          "Soundcard"),
    ("tools/testsignals.py",              "Test-signal generator",       "Tools"),
    ("tools/sndfile_batch.py",            "SNDFILE batch pull",          "Tools"),
    ("ser_in.py",                         "Serial receive (SNDFILE)",    "Tools"),
]
GROUP_ORDER = ["Measurements", "Instrument", "DUT control", "Soundcard", "Tools", "Custom tests"]


def _discover():
    """Any measurements/*.py that looks like a test (uses add_output_args) -> a 'Custom tests' entry.
    This is how a wizard-written or hand-dropped script appears with no edit to this file."""
    out = []
    d = os.path.join(ROOT, "measurements")
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                head = f.read()
        except OSError:
            continue
        if "add_output_args" not in head:
            continue
        out.append(("measurements/" + fn, fn[:-3], "Custom tests"))
    return out


def catalogue():
    """[{id, title, group, spec}]: the plugins' tests, then CATALOG, then your own tests."""
    out, rows = [], []
    for p in plugin_host.found():
        rows += [(t["id"], t["title"], t["group"]) for t in p["tests"]]
        if p["error"]:
            out.append({"id": "plugins/" + p["key"], "title": "Plugin " + p["title"], "group": "Measurements",
                        "spec": {"ok": False, "error": p["error"]}})
    for path, title, group in rows + CATALOG + _discover():
        ap = os.path.join(ROOT, path)
        if not os.path.isfile(ap):
            if path.startswith("plugins/"):
                out.append({"id": path, "title": title, "group": group,
                            "spec": {"ok": False, "error": "its script is missing"}})
            continue
        out.append({"id": path, "title": title, "group": group, "spec": introspect.spec_for(ap)})
    return out


def _catalog_index():
    return {c["id"]: c for c in catalogue()}


# --------------------------------------------------------------------------- saved state
_state_lock = threading.Lock()


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"port": "GPIB0::20::INSTR", "kind": "gpib", "label": ""}


def save_state(d):
    with _state_lock:
        s = load_state()
        s.update({k: v for k, v in d.items() if v is not None})
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
        return s


# --------------------------------------------------------------------------- building the argv
def _fmt_option(desc, value, argv):
    """Append this option to argv given the form value."""
    if value is None or value == "":
        if not desc.get("positional"):
            return
    if desc["is_flag"]:
        if value in (True, "true", "1", "on"):
            argv.append(desc["flags"][0] if desc["flags"] else "--" + desc["dest"])
        return
    if desc.get("positional"):
        nargs = desc.get("nargs")
        if nargs in ("*", "+") and isinstance(value, str):
            argv.extend(value.split())
        elif value != "":
            argv.append(str(value))
        return
    flag = desc["flags"][-1] if desc["flags"] else "--" + desc["dest"]
    # --flag=value, so a value starting with '-' (a level of -10,-20) isn't taken for an option
    argv.extend(["%s=%s" % (flag, value)] if flag.startswith("--") else [flag, str(value)])


def build_argv(cat, sub, args, conn):
    """[python, script, <globals>, <sub>, <sub opts>]. args is {dest: value} for every field the
    form sent (globals and sub mixed). conn supplies port when the form left it blank."""
    spec = cat["spec"]
    script = os.path.join(ROOT, cat["id"].replace("/", os.sep))
    argv = [sys.executable, script]
    globals_ = spec.get("options", [])
    gdests = {o["dest"]: o for o in globals_}
    # inject the saved connection into the UPL port global if the form didn't set it
    for d in ("port", "upl_port"):
        if d in gdests and not args.get(d) and conn.get("port") and cat["group"] != "DUT control":
            args = dict(args)
            args[d] = conn["port"]
    for o in globals_:
        if o["dest"] in args:
            _fmt_option(o, args.get(o["dest"]), argv)
    subs = spec.get("subcommands")
    if subs and sub:
        argv.append(sub)
        for o in subs["choices"].get(sub, {}).get("options", []):
            if o["dest"] in args:
                _fmt_option(o, args.get(o["dest"]), argv)
    return argv


# --------------------------------------------------------------------------- the runner
class Runner:
    """One active run at a time. Keeps the live stdout buffer and pushes it to SSE queues as
    ("line", text) and ("partial", text) -- a line with no newline yet, i.e. a script's prompt."""
    def __init__(self):
        self.lock = threading.RLock()
        self.proc = None
        self.lines = []
        self.partial = ""
        self.status = "idle"      # idle | running | complete | failed | interrupted | error |
                                  # stopped (by the script's own pre-flight check)
        self.stopping = False
        self.started = 0.0
        self.ended = 0.0
        self.argv = []
        self.title = ""
        self.result_href = None   # results-relative path to report.html, once known
        self.subs = []            # SSE queues
        self.stop_file = ""
        self.device_name = ""
        self.request = None       # what was asked for, to run it again anyway

    def busy(self):
        return self.status == "running"

    def start(self, argv, title, device_name="", request=None):
        with self.lock:
            if self.busy():
                return False
            self.proc = None
            self.lines = ["$ " + " ".join(_short(a) for a in argv)]
            self.partial = ""
            self.status = "running"
            self.stopping = False
            self.started = time.time()
            self.argv = argv
            self.title = title
            self.device_name = device_name
            self.request = request
            self.result_href = None
            self.subs = []
            self.stop_file = os.path.join(tempfile.gettempdir(),
                                          "upl_stop_%d_%d" % (os.getpid(), int(self.started * 1000)))
        threading.Thread(target=self._run, args=(argv,), daemon=True).start()
        return True

    def _push(self, kind, text):
        with self.lock:
            if kind == "line":
                self.lines.append(text)
                self.partial = ""
            else:
                self.partial = text
            for q in self.subs:
                q.put((kind, text))

    def _run(self, argv):
        # Unbuffered, so output arrives as it happens; UTF-8, since that's how it's decoded here.
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8",
                   UPL_STOP_FILE=self.stop_file)
        code = None
        try:
            p = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, env=env)
            self.proc = p
            self._read(p.stdout)
            code = p.wait()
        except Exception as e:
            self._push("line", "failed to run: %s" % e)
        for f in (self.stop_file, self.stop_file + ".armed"):
            try:
                os.remove(f)
            except OSError:
                pass
        with self.lock:
            if not self.result_href:
                self.result_href = _newest_result(self.started)
            if self.device_name and self.result_href:
                _record_device(self.result_href, self.device_name)
            self.status = ("interrupted" if self.stopping and code != 0 else "error" if code is None
                           else "complete" if code == 0 else "stopped" if code == preflight.EXIT
                           else "failed")
            self.ended = time.time()
            for q in self.subs:
                q.put(None)       # sentinel: done

    def _read(self, pipe):
        """The unfinished last line lives in self.partial, so send() can close it off."""
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            chunk = pipe.read1(8192)
            with self.lock:
                *whole, rest = (self.partial + dec.decode(chunk, final=not chunk)).split("\n")
                for line in whole:
                    line = line.rstrip("\r")
                    if line.startswith("Report: "):
                        self.result_href = _href_from_report_line(line) or self.result_href
                    self._push("line", line)
                if rest:
                    self._push("partial" if chunk else "line", rest)
            if not chunk:
                return

    def send(self, text):
        """One line to the script's stdin (it asked for Enter, a volume reading, ...)."""
        p = self.proc
        if not (self.busy() and p and p.stdin) or self.stopping:
            return False
        with self.lock:
            self._push("line", self.partial + text)       # the question and its answer, on one line
        try:
            p.stdin.write((text.replace("\n", " ") + "\n").encode("utf-8"))
            p.stdin.flush()
        except (OSError, ValueError):
            return False
        return True

    def stop(self, force=False):
        """Ask the script to stop at the next safe moment (graceful_stop.py). Scripts that never
        talk to the UPL don't arm that, and are simply ended. force: kill whatever it is doing."""
        with self.lock:
            p = self.proc
            if not (self.busy() and p and p.poll() is None):
                return
            again, self.stopping = self.stopping, True
        if force or not os.path.exists(self.stop_file + ".armed"):
            self._push("line", "# stopped (process ended)")
            _kill_tree(p)
            return
        if again:
            return
        open(self.stop_file, "w").close()
        self._push("line", "# stop requested: waiting for the current reading to finish")
        # then end its input, in case it is sitting at a prompt
        threading.Timer(1.0, lambda: _close_quietly(p.stdin)).start()

    def outcome(self):
        """What the page needs once a run is over."""
        r = {"status": self.status, "result_href": self.result_href, "headline": ""}
        if self.result_href:
            d = os.path.join(RESULTS, os.path.dirname(self.result_href))
            try:
                with open(os.path.join(d, "run.json"), encoding="utf-8") as f:
                    r["headline"] = headline.of_run(json.load(f), d)
            except (OSError, ValueError):
                pass
        if self.status == "stopped":
            r["request"] = self.request
        return r

    def snapshot(self):
        with self.lock:
            end = time.time() if self.busy() else self.ended
            return {"status": self.status, "stopping": self.stopping, "title": self.title,
                    "started": self.started, "lines": list(self.lines), "partial": self.partial,
                    "result_href": self.result_href,
                    "elapsed": round(end - self.started, 1) if self.started else 0}


def _record_device(href, name):
    """Add the audio device's name to run.json: its number alone doesn't identify it later."""
    p = os.path.join(RESULTS, os.path.dirname(href), "run.json")
    try:
        with open(p, encoding="utf-8") as f:
            r = json.load(f)
        r["device_name"] = name
        with open(p, "w", encoding="utf-8") as f:
            json.dump(r, f, indent=2)
    except (OSError, ValueError):
        pass


def _close_quietly(f):
    try:
        f.close()
    except (OSError, ValueError):
        pass


def _kill_tree(p):
    """dac_oneshot runs dac_test as its own child; terminate() alone would leave that running."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        p.terminate()


RUNNER = Runner()


def _short(a):
    a = str(a)
    if a == sys.executable:
        return "python"
    if os.path.isabs(a) and a.startswith(ROOT):
        return os.path.relpath(a, ROOT).replace(os.sep, "/")
    return a if " " not in a else '"%s"' % a


def _href_from_report_line(line):
    path = line[len("Report: "):].strip()
    try:
        rel = os.path.relpath(os.path.abspath(path), RESULTS).replace(os.sep, "/")
        if not rel.startswith(".."):
            return rel
    except Exception:
        pass
    return None


def _newest_result(since):
    """Fallback: the newest run.json written after the run started -> its report.html href."""
    best, best_mt = None, since - 2
    if not os.path.isdir(RESULTS):
        return None
    for test in os.listdir(RESULTS):
        d = os.path.join(RESULTS, test)
        if not os.path.isdir(d):
            continue
        for run in os.listdir(d):
            rj = os.path.join(d, run, "run.json")
            try:
                mt = os.path.getmtime(rj)
            except OSError:
                continue
            if mt >= best_mt:
                best_mt, best = mt, "%s/%s/report.html" % (test, run)
    return best


def list_runs(limit=200):
    runs = []
    if not os.path.isdir(RESULTS):
        return runs
    for dirpath, _dirs, files in os.walk(RESULTS):
        if "run.json" not in files:
            continue
        try:
            with open(os.path.join(dirpath, "run.json"), encoding="utf-8") as f:
                r = json.load(f)
        except Exception:
            continue
        rel = os.path.relpath(dirpath, RESULTS).replace(os.sep, "/")
        r["href"] = rel + "/report.html"
        r["mtime"] = os.path.getmtime(os.path.join(dirpath, "run.json"))
        runs.append(r)
    runs.sort(key=lambda r: r.get("mtime", 0), reverse=True)
    runs = runs[:limit]
    specs = {c["id"]: c["spec"] for c in catalogue() if c["spec"].get("ok")}
    for r in runs:
        r["again"] = setups.from_run(r, specs)
        d = os.path.join(RESULTS, os.path.dirname(r["href"]))
        r["headline"] = headline.of_run(r, d)
        r["comparable"] = compare.comparable(r.get("test"), d) and not r["headline"].startswith("Dry run")
    return runs


# --------------------------------------------------------------------------- HTTP
def compare_runs(a, b):
    """compare.py on two runs, the older one first. In its own process: it draws a lot of graphs."""
    dirs = []
    for href in (a, b):
        d = os.path.normpath(os.path.join(RESULTS, os.path.dirname(str(href))))
        if not d.startswith(os.path.abspath(RESULTS) + os.sep) or not os.path.isfile(os.path.join(d, "run.json")):
            return {"ok": False, "error": "no such run"}
        with open(os.path.join(d, "run.json"), encoding="utf-8") as f:
            dirs.append((json.load(f).get("started", ""), d))
    dirs.sort(key=lambda q: q[0])
    try:
        p = subprocess.run([sys.executable, "compare.py"] + [os.path.relpath(d, ROOT) for _, d in dirs], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "the comparison took too long"}
    href = next((_href_from_report_line(x) for x in p.stdout.splitlines() if x.startswith("Report: ")), None)
    if p.returncode or not href:
        why = (p.stderr.strip().splitlines() or ["it failed"])[-1]
        return {"ok": False, "error": why.split("error: ")[-1]}
    return {"ok": True, "href": href, "headline": p.stdout.splitlines()[0]}


def _device_rows(test):
    """The audio devices a test's --device counts: inputs for the ADC test, else outputs."""
    if test.endswith("/adc_test.py"):
        return devices.audio_in().get("inputs")
    return devices.audio().get("outputs")


PAGE = LIVE_PAGE = None  # set in main()
LIVE = live.Engine(busy=RUNNER.busy)
LIVE_HOLDS = "Live control is using the UPL: press Disconnect there first"
LOCAL_ONLY = True  # set in main(): bound to loopback
_PORTS = None  # the last port scan


def _hostname(netloc):
    return urlparse("//" + netloc).hostname or ""


class Handler(BaseHTTPRequestHandler):
    server_version = "UPLWeb/0.1"

    def log_message(self, *a):
        pass

    # -- helpers
    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            return {}

    def _allowed(self, post):
        """Only this page may use the API. JSON content type: a browser won't send it cross-site
        without asking first (and this server never agrees). Origin: must be this server. Host: on
        a loopback-only server must be a loopback name, against DNS rebinding."""
        host = self.headers.get("Host", "")
        if LOCAL_ONLY and _hostname(host) not in ("localhost", "127.0.0.1", "::1"):
            return False
        if not post:
            return True
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != host:
            return False
        return self.headers.get("Content-Type", "").split(";")[0].strip() == "application/json"

    # -- GET
    def do_GET(self):
        if not self._allowed(False):
            self._send(403, {"error": "refused"}); return
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)
        if path in ("/", "/live"):
            html, gz = (PAGE if path == "/" else LIVE_PAGE).get()
            ae = self.headers.get("Accept-Encoding", "")
            if "gzip" in ae:
                self._send(200, gz, "text/html; charset=utf-8", {"Content-Encoding": "gzip"})
            else:
                self._send(200, html, "text/html; charset=utf-8")
            return
        if path == "/api/live/poll":
            n = lambda k: int(qs[k][0]) if qs.get(k, [""])[0].isdigit() else 0
            self._send(200, LIVE.snapshot(n("v"), n("f"), n("h"))); return
        if path == "/api/tests":
            self._send(200, {"tests": catalogue(), "groups": GROUP_ORDER}); return
        if path == "/api/runs":
            self._send(200, {"runs": list_runs()}); return
        if path == "/api/start":
            try:
                rows, err = setups.load(), ""
            except ValueError:
                rows, err = [], "webui/setups.json is damaged, so your setups can't be shown"
            self._send(200, {"tiles": guided.tiles(), "setups": rows, "error": err}); return
        if path == "/api/conn":
            self._send(200, load_state()); return
        if path == "/api/updates":
            self._send(200, updates.status(load_state().get("updates") or {})); return
        if path == "/api/plugins":
            self._send(200, {"plugins": plugin_store.installed()}); return
        if path == "/api/ports":
            self._ports(); return
        if path == "/api/audio":
            self._send(200, devices.audio()); return
        if path == "/api/audio-in":
            self._send(200, devices.audio_in()); return
        if path == "/api/run/status":
            self._send(200, RUNNER.snapshot()); return
        if path == "/api/run/stream":
            self._stream(); return
        if path.startswith("/results/"):
            self._static(path[len("/results/"):]); return
        if wizard_mod and path.startswith("/api/wizard/"):
            if wizard_mod.handle_get(self, path, qs):
                return
        self._send(404, {"error": "not found"})

    # -- POST
    def do_POST(self):
        path = urlparse(self.path).path
        if not self._allowed(True):
            self._send(403, {"error": "refused: not from this page"}); return
        if path.startswith("/api/live/"):
            code, said = LIVE.handle(path[len("/api/live/"):], self._body())
            self._send(code, said); return
        if path == "/api/conn":
            self._send(200, save_state(self._body())); return
        if path == "/api/probe":
            self._probe(self._body()); return
        if path == "/api/run":
            self._start(self._body()); return
        if path == "/api/run/stop":
            RUNNER.stop(bool(self._body().get("force")))
            self._send(200, {"status": RUNNER.status, "stopping": RUNNER.stopping}); return
        if path == "/api/run/input":
            ok = RUNNER.send(str(self._body().get("text", "")))
            self._send(200 if ok else 409, {"ok": ok}); return
        if path == "/api/updates/check":
            saved = load_state().get("updates") or {}
            if self._body().get("auto") and not updates.due(saved):
                self._send(200, updates.status(saved)); return
            keep, said = updates.check(saved)
            save_state({"updates": keep})
            self._send(200, said); return
        if path == "/api/updates/auto":
            saved = dict(load_state().get("updates") or {}, auto=self._body().get("on") is True)
            save_state({"updates": saved})
            self._send(200, updates.status(saved)); return
        if path == "/api/plugins/list":
            self._send(200, plugin_store.available()); return
        if path == "/api/plugins/install":
            if RUNNER.busy():
                self._send(409, {"ok": False, "error": "wait until the test has finished"}); return
            body = self._body()
            self._send(200, plugin_store.install(str(body.get("key")), str(body.get("version")))); return
        if path == "/api/compare":
            body = self._body()
            self._send(200, compare_runs(body.get("a", ""), body.get("b", ""))); return
        if path == "/api/setups/save":
            self._save_setup(self._body()); return
        if path == "/api/setups/delete":
            self._send(200, setups.delete(self._body().get("name"))); return
        if path.startswith("/api/ai/"):
            self._ai(path, self._body()); return
        if path.startswith("/api/guided/"):
            if guided.handle_post(self, path, self._body()):
                return
        if wizard_mod and path.startswith("/api/wizard/"):
            if wizard_mod.handle_post(self, path, self._body()):
                return
        self._send(404, {"error": "not found"})

    # -- actions
    def _start(self, body):
        cat = _catalog_index().get(body.get("test"))
        if not cat:
            self._send(404, {"error": "unknown test"}); return
        if not cat["spec"].get("ok"):
            self._send(400, {"error": "test can't be introspected: " + cat["spec"].get("error", "")}); return
        if RUNNER.busy():
            self._send(409, {"error": "a run is already in progress"}); return
        conn = load_state()
        args = dict(body.get("args") or {})
        if LIVE.holds_upl() and not args.get("dry_run"):
            self._send(409, {"error": LIVE_HOLDS}); return
        name = body.get("device_name") or ""
        if args.get("device") not in (None, ""):
            rows = _device_rows(cat["id"])
            if name:
                try:
                    args["device"] = setups.resolve_device(args["device"], name, rows)
                except ValueError as e:
                    if not args.get("dry_run"):
                        self._send(409, {"error": str(e)}); return
            else:
                name = setups.device_name(args["device"], rows)
        else:
            name = ""
        if body.get("label"):
            save_state({"label": body["label"]})
            if any(o["dest"] == "label" for o in cat["spec"].get("options", [])):
                args["label"] = body["label"]
        argv = build_argv(cat, body.get("sub"), args, conn)
        request = {"test": cat["id"], "sub": body.get("sub"), "args": body.get("args") or {},
                   "label": body.get("label") or "", "device_name": name}
        if not RUNNER.start(argv, cat["title"] + (" / " + body["sub"] if body.get("sub") else ""), name,
                            request):
            self._send(409, {"error": "a run is already in progress"}); return
        self._send(200, {"ok": True})

    def _save_setup(self, body):
        cat = _catalog_index().get(body.get("test"))
        subs = ((cat or {"spec": {}})["spec"].get("subcommands") or {}).get("choices") or {}
        if not cat or (subs and body.get("sub") not in subs):
            self._send(200, {"ok": False, "error": "that test no longer exists"}); return
        dev = (body.get("args") or {}).get("device")
        if dev not in (None, "") and not body.get("device_name"):
            body["device_name"] = setups.device_name(dev, _device_rows(cat["id"]))
            if not body["device_name"]:
                self._send(200, {"ok": False, "error": "that audio device isn't connected"}); return
        self._send(200, setups.save(body, body.get("overwrite") is True))

    def _ports(self):
        """Don't scan the bus under a running test: answer with the last scan."""
        global _PORTS
        if not RUNNER.busy() and not LIVE.holds_upl():
            _PORTS = devices.ports()
        self._send(200, _PORTS or {})

    def _ai(self, path, body):
        if path == "/api/ai/plan_prompt":
            self._send(200, {"prompt": ai.plan_prompt(str(body.get("want", "")), catalogue(),
                                                      devices.audio(), devices.audio_in())})
        elif path == "/api/ai/plan_check":
            self._send(200, ai.check_plan(str(body.get("text", "")), catalogue(),
                                          devices.audio(), devices.audio_in()))
        elif path == "/api/ai/explain_prompt":
            self._send(200, ai.explain_prompt(str(body.get("href", "")),
                                              str(body.get("question", ""))))
        else:
            self._send(404, {"error": "not found"})

    def _probe(self, body):
        if RUNNER.busy():
            self._send(200, {"ok": False, "reply": "a test is running"}); return
        if LIVE.holds_upl():
            self._send(200, {"ok": False, "reply": LIVE_HOLDS}); return
        conn = save_state({"port": body.get("port")}) if body.get("port") else load_state()
        port = conn.get("port")
        if not port:
            self._send(400, {"error": "no port set"}); return
        try:
            r = subprocess.run([sys.executable, os.path.join(ROOT, "upl_capture.py"),
                                "--port", port, "probe"], cwd=ROOT, capture_output=True,
                               text=True, timeout=20)
            ok = "UPL" in (r.stdout or "")
            self._send(200, {"ok": ok, "reply": (r.stdout or r.stderr or "").strip()})
        except subprocess.TimeoutExpired:
            self._send(200, {"ok": False, "reply": "timed out (no reply on %s)" % port})
        except Exception as e:
            self._send(200, {"ok": False, "reply": str(e)})

    def _stream(self):
        q = queue.Queue()
        with RUNNER.lock:
            for ln in RUNNER.lines:
                q.put(("line", ln))
            if RUNNER.partial:
                q.put(("partial", RUNNER.partial))
            if RUNNER.status == "running":
                RUNNER.subs.append(q)
            else:
                q.put(None)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            while True:
                try:
                    item = q.get(timeout=20)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n"); self.wfile.flush(); continue
                if item is None:
                    self.wfile.write(("event: done\ndata: %s\n\n" % json.dumps(RUNNER.outcome())).encode()); self.wfile.flush()
                    break
                ev = "" if item[0] == "line" else "event: partial\n"
                self.wfile.write(("%sdata: %s\n\n" % (ev, json.dumps(item[1]))).encode()); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            try:
                RUNNER.subs.remove(q)
            except ValueError:
                pass

    def _static(self, rel):
        rel = rel.split("?")[0]
        full = os.path.normpath(os.path.join(RESULTS, rel))
        if not full.startswith(os.path.abspath(RESULTS)) or not os.path.isfile(full):
            self._send(404, {"error": "not found"}); return
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        self._send(200, data, ctype)


def main():
    global PAGE, LIVE_PAGE, LOCAL_ONLY
    import page
    p = argparse.ArgumentParser(description="R&S UPL web UI")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--open", action="store_true", help="open the page in a browser")
    a = p.parse_args()
    PAGE = page.Page()
    LIVE_PAGE = page.Page("UPL live control", "live.html", ("plot.js", "live.js"), "live.css")
    LOCAL_ONLY = a.host in ("127.0.0.1", "localhost", "::1")
    if wizard_mod:
        wizard_mod.PROTECTED = {
            os.path.basename(i)[:-3].lower() for i in
            [p for p, _t, _g in CATALOG] + [t["id"] for p in plugin_host.found() for t in p["tests"]]}
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = "http://%s:%d/" % ("localhost" if a.host in ("127.0.0.1", "0.0.0.0") else a.host, a.port)
    print("UPL web UI on", url, "  (Ctrl-C to stop)")
    if a.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        LIVE.close()              # mutes the generator and lets go of the UPL
        srv.server_close()


if __name__ == "__main__":
    main()
