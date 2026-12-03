"""The UPL web UI server. One instrument, so one test runs at a time.

    python -m webui                 # http://localhost:8787/
    python -m webui --port 8080 --open

Routes
  GET  /                      the page (gzipped)
  GET  /api/tests             every test: id, title, group, and its argparse spec (ok or error)
  GET  /api/runs              past runs, newest first (from results/<test>/<run>/run.json)
  GET  /api/conn              saved connection (port/kind) + last-used label
  POST /api/conn              save connection
  POST /api/probe             upl_capture probe on the saved/posted port -> *IDN? reply
  POST /api/run               start a run {test, sub, args, label}; 409 if one is active
  GET  /api/run/status        the active (or last) run: status, lines offset, result href
  GET  /api/run/stream        Server-Sent Events: live stdout, then a 'done' event
  POST /api/run/stop          terminate the active run
  GET  /results/<path>        read-only results files (report.html, plots, csv)
  (wizard routes are added by webui/wizard/__init__.py if present)
"""
import argparse
import json
import mimetypes
import os
import queue
import subprocess
import sys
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

try:
    import wizard as wizard_mod  # noqa: E402
except Exception:
    wizard_mod = None


# --------------------------------------------------------------------------- the test catalogue
# Which scripts to show, their display title and group. Anything under measurements/ that isn't
# listed is still picked up (group "Measurements"); add_output_args is the marker of a real test.
CATALOG = [
    # id (relative path),                 title,                         group
    ("measurements/dac_test.py",          "DAC test (B29 / USB)",        "Measurements"),
    ("measurements/adc_test.py",          "ADC test (USB input)",        "Measurements"),
    ("measurements/analog_test.py",       "Analog DUT test",             "Measurements"),
    ("measurements/filter_test.py",       "Filter / bandwidth",          "Measurements"),
    ("measurements/upacd_test.py",        "UPA-CD disc tests",           "Measurements"),
    ("measurements/dcx_balanced_test.py", "DCX balanced vs single",      "Measurements"),
    ("measurements/dac_oneshot.py",       "DAC one-shot (guided)",       "Measurements"),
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


def test_id(path):
    return path.replace("\\", "/")


def _discover():
    """Any measurements/*.py NOT in CATALOG that looks like a test (uses add_output_args) -> a
    'Custom tests' entry. This is how a wizard-written or hand-dropped script appears with no edit
    to this file."""
    listed = {test_id(p) for p, _t, _g in CATALOG}
    out = []
    d = os.path.join(ROOT, "measurements")
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        rid = "measurements/" + fn
        if rid in listed:
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                head = f.read(4000)
        except OSError:
            continue
        if "add_output_args" not in head:
            continue
        out.append((rid, fn[:-3], "Custom tests"))
    return out


def catalogue():
    """[{id, title, group, spec}] in CATALOG order, then discovered custom tests."""
    out = []
    for path, title, group in list(CATALOG) + _discover():
        ap = os.path.join(ROOT, path)
        if not os.path.isfile(ap):
            continue
        out.append({"id": test_id(path), "title": title, "group": group,
                    "spec": introspect.spec_for(ap)})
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
    argv.extend([flag, str(value)])


def build_argv(cat, sub, args, conn):
    """[python, script, <globals>, <sub>, <sub opts>]. args is {dest: value} for every field the
    form sent (globals and sub mixed). conn supplies port when the form left it blank."""
    spec = cat["spec"]
    script = os.path.join(ROOT, cat["id"].replace("/", os.sep))
    argv = [sys.executable, script]
    globals_ = spec.get("options", [])
    gdests = {o["dest"]: o for o in globals_}
    # inject the saved connection into a 'port' global if the form didn't set it
    if "port" in gdests and not args.get("port") and conn.get("port"):
        args = dict(args)
        args["port"] = conn["port"]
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
    """One active run at a time. Keeps the live stdout buffer and pushes lines to SSE queues."""
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.lines = []
        self.status = "idle"      # idle | running | complete | failed | interrupted | error
        self.started = 0.0
        self.argv = []
        self.title = ""
        self.result_href = None   # results-relative path to report.html, once known
        self.subs = []            # SSE line queues

    def busy(self):
        return self.status == "running"

    def start(self, argv, title):
        with self.lock:
            if self.busy():
                return False
            self.proc = None
            self.lines = ["$ " + " ".join(_short(a) for a in argv)]
            self.status = "running"
            self.started = time.time()
            self.argv = argv
            self.title = title
            self.result_href = None
            self.subs = []
        threading.Thread(target=self._run, args=(argv,), daemon=True).start()
        return True

    def _emit(self, line):
        self.lines.append(line)
        for q in list(self.subs):
            try:
                q.put_nowait(line)
            except Exception:
                pass

    def _run(self, argv):
        try:
            p = subprocess.Popen(argv, cwd=ROOT, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1,
                                  encoding="utf-8", errors="replace")
        except Exception as e:
            self.status = "error"
            self._emit("failed to start: %s" % e)
            self._finish()
            return
        self.proc = p
        for line in p.stdout:
            line = line.rstrip("\n")
            if line.startswith("Report: "):
                self.result_href = _href_from_report_line(line)
            self._emit(line)
        code = p.wait()
        if self.status == "running":
            self.status = "complete" if code == 0 else "failed"
        if not self.result_href:
            self.result_href = _newest_result(self.started)
        self._finish()

    def _finish(self):
        for q in list(self.subs):
            try:
                q.put_nowait(None)   # sentinel: done
            except Exception:
                pass

    def stop(self):
        p = self.proc
        if p and p.poll() is None:
            self.status = "interrupted"
            try:
                p.terminate()
            except Exception:
                pass

    def snapshot(self):
        return {"status": self.status, "title": self.title, "started": self.started,
                "lines": self.lines, "result_href": self.result_href,
                "elapsed": round(time.time() - self.started, 1) if self.started else 0}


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
    return runs[:limit]


# --------------------------------------------------------------------------- HTTP
PAGE = None  # set in main()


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

    # -- GET
    def do_GET(self):
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)
        if path == "/":
            html, gz = PAGE.get()
            ae = self.headers.get("Accept-Encoding", "")
            if "gzip" in ae:
                self._send(200, gz, "text/html; charset=utf-8", {"Content-Encoding": "gzip"})
            else:
                self._send(200, html, "text/html; charset=utf-8")
            return
        if path == "/api/tests":
            self._send(200, {"tests": catalogue(), "groups": GROUP_ORDER}); return
        if path == "/api/runs":
            self._send(200, {"runs": list_runs()}); return
        if path == "/api/conn":
            self._send(200, load_state()); return
        if path == "/api/ports":
            self._send(200, devices.ports()); return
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
        if path == "/api/conn":
            self._send(200, save_state(self._body())); return
        if path == "/api/probe":
            self._probe(self._body()); return
        if path == "/api/run":
            self._start(self._body()); return
        if path == "/api/run/stop":
            RUNNER.stop(); self._send(200, {"status": RUNNER.status}); return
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
        if body.get("label"):
            save_state({"label": body["label"]})
        argv = build_argv(cat, body.get("sub"), args, conn)
        RUNNER.start(argv, cat["title"] + (" / " + body["sub"] if body.get("sub") else ""))
        self._send(200, {"ok": True})

    def _probe(self, body):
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
        snap = RUNNER.snapshot()
        with RUNNER.lock:
            for ln in RUNNER.lines:
                q.put(ln)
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
                    done = {"status": RUNNER.status, "result_href": RUNNER.result_href}
                    self.wfile.write(("event: done\ndata: %s\n\n" % json.dumps(done)).encode()); self.wfile.flush()
                    break
                self.wfile.write(("data: %s\n\n" % json.dumps(item)).encode()); self.wfile.flush()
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
    global PAGE
    import page
    p = argparse.ArgumentParser(description="R&S UPL web UI")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--open", action="store_true", help="open the page in a browser")
    a = p.parse_args()
    PAGE = page.Page()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = "http://%s:%d/" % ("localhost" if a.host in ("127.0.0.1", "0.0.0.0") else a.host, a.port)
    print("UPL web UI on", url, "  (Ctrl-C to stop)")
    if a.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
        srv.shutdown()


if __name__ == "__main__":
    main()
