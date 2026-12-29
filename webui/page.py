"""Assemble the single-page UI from webui/ui (body.html, app.js, app.css) plus the vendored
device-web-ui kit in webui/kit (base.css, core.js, chart.js, template.html).

This is the same assembly the alpaca-hub does in hub/core/page.py, trimmed to one page: the page
is built once, kept gzipped in memory, and rebuilt when any source file changes (handy while
editing). The kit (base.css/core.js/chart.js/template.html) is copied verbatim from alpaca-hub
(MIT) so it can be refreshed by re-copying; app.js/app.css/body.html are this project's own.
"""
import gzip
import os
import re
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(HERE, "kit")
UI = os.path.join(HERE, "ui")
KIT_JS = ("core.js", "chart.js")


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _strip_css(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return "\n".join(line.strip() for line in s.splitlines() if line.strip())


def _strip_js(s):
    """Drop whole-line comments and indentation only; strings are left alone."""
    out, block = [], False
    for line in s.splitlines():
        t = line.strip()
        if block:
            block = "*/" not in t
            continue
        if t.startswith("/*") and "*/" not in t:
            block = True
            continue
        if not t or t.startswith("//") or (t.startswith("/*") and t.endswith("*/")):
            continue
        out.append(t)
    return "\n".join(out)


MAIN_JS = ("app.js", "guided.js", "wizard.js", "ai.js", "updates.js", "plugins.js")


def build(title="R&S UPL", body_file="body.html", scripts=MAIN_JS, css_file="app.css"):
    body = re.sub(r"<!--.*?-->", "", _read(os.path.join(UI, body_file)), flags=re.S)
    m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
    if m:
        title = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    css = _strip_css(_read(os.path.join(KIT, "base.css")))
    app_css = os.path.join(UI, css_file)
    if os.path.isfile(app_css):
        css += "\n" + _strip_css(_read(app_css))
    page = _read(os.path.join(KIT, "template.html"))
    kit_js = "\n".join(_strip_js(_read(os.path.join(KIT, f))) for f in KIT_JS)
    # app.js first (defines the page + window.startRun), then the modal scripts that use it.
    dev_js = [_strip_js(_read(os.path.join(UI, scripts[0])))]
    for extra in scripts[1:]:
        p = os.path.join(UI, extra)
        if os.path.isfile(p):
            dev_js.append(_strip_js(_read(p)))
    for k, v in (("__TITLE__", title), ("__CSS__", css), ("__BODY__", body.strip()),
                 ("__KIT_JS__", kit_js),
                 ("__DEVICE_JS__", "\n".join(dev_js))):
        page = page.replace(k, v)
    return page


class Page:
    def __init__(self, title="R&S UPL", *files):
        """files: the page's own body, scripts and css (build's arguments), else the main page's."""
        self.title, self.files = title, files
        self._lock = threading.Lock()
        self._stamp = None
        self.html = b""
        self.gz = b""

    def _mtime(self):
        newest = 0.0
        for base in (UI, KIT):
            for fn in os.listdir(base):
                try:
                    newest = max(newest, os.path.getmtime(os.path.join(base, fn)))
                except OSError:
                    pass
        return newest

    def get(self):
        with self._lock:
            stamp = self._mtime()
            if stamp != self._stamp:
                self.html = build(self.title, *self.files).encode("utf-8")
                self.gz = gzip.compress(self.html, 9, mtime=0)
                self._stamp = stamp
            return self.html, self.gz
