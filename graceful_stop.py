"""Let the web UI stop a running script without cutting an instrument transfer in half.

Killing a script mid-reply over GPIB has hung the UPL before (only a power cycle helped), and a
killed script never mutes the generator or writes its report. So the web UI starts scripts with
UPL_STOP_FILE set to a path; creating that file asks the script to stop. The request is held back
while a call marked @guarded (UPL.query, read_block, ...) is in progress, then raised as a
KeyboardInterrupt, exactly like Ctrl-C at a safe moment: `finally` blocks run and report.Run writes
an "interrupted" report. If the script had touched the generator, it is muted first.

Without UPL_STOP_FILE (scripts run by hand) nothing is installed and Ctrl-C works as always.
"""
import _thread
import functools
import os
import signal
import sys
import threading
import time

ENV = "UPL_STOP_FILE"
ARMED = ".armed"          # <stop file>.armed exists once this process will honour a request

_depth = 0
_pending = False
_link = None              # the last UPL object used
_touched = False          # has a SOUR... command been sent?


def guarded(fn):
    """Mark an instrument-I/O method: a stop request waits until the outermost one returns."""
    @functools.wraps(fn)
    def wrap(self, *a, **k):
        global _depth, _link, _touched
        if threading.current_thread() is not threading.main_thread():
            return fn(self, *a, **k)
        _link = self
        if a and isinstance(a[0], str) and "SOUR" in a[0].upper():
            _touched = True
        _depth += 1
        try:
            return fn(self, *a, **k)
        finally:
            _depth -= 1
            if _pending and _depth == 0:
                _deliver()
    return wrap


def _deliver():
    global _pending, _touched
    _pending = False
    if _touched and _link is not None:
        _touched = False
        print("\n# stop requested: muting the generator", flush=True)
        # volts for the analog generator, FS for the digital one; the UPL just rejects the other
        for c in ("SOUR:FUNC SIN", "SOUR:VOLT 1e-20 V", "SOUR:VOLT 0 FS"):
            try:
                _link.write(c)
            except Exception as e:
                print(f"#   {c}: {e}", flush=True)
                break
    raise KeyboardInterrupt


def _on_signal(_sig, _frame):
    global _pending
    if _depth:
        _pending = True
    else:
        _deliver()


def _watch(path):
    while not os.path.exists(path):
        time.sleep(0.2)
    _thread.interrupt_main()


def _hook(et, ev, tb):
    if et is KeyboardInterrupt:
        print("# stopped on request", flush=True)
    else:
        sys.__excepthook__(et, ev, tb)


def install():
    path = os.environ.get(ENV)
    if not path or threading.current_thread() is not threading.main_thread():
        return
    signal.signal(signal.SIGINT, _on_signal)
    sys.excepthook = _hook
    threading.Thread(target=_watch, args=(path,), daemon=True).start()
    try:
        with open(path + ARMED, "w"):
            pass
    except OSError:
        pass
