"""Every check that needs no instrument, side by side. GitHub runs it on each push
(.github/workflows/checks.yml); run it yourself with:  python tools/checks.py

A dry run answers every query with made-up values, so this shows that the scripts run through and
write their reports, not that a measurement is right. The waits for the instrument are skipped.
"""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# runs a script as if from the command line, without its waits
NOWAIT = ("import os, runpy, sys, time; time.sleep = lambda s: None; sys.argv = sys.argv[1:]; "
          "sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0]))); "
          "runpy.run_path(sys.argv[0], run_name='__main__')")

CATALOGUE = ("import sys; from webui import page, server; c = server.catalogue(); "
             "bad = [(t['id'], t['spec'].get('error')) for t in c if not t['spec'].get('ok')]; "
             "print(len(c), 'forms;', bad or 'all built'); sys.exit(bool(bad) or not c)")

# name, arguments, exit codes that are fine
PLAIN = [
    ("compile", ["-m", "compileall", "-q", "-f", "-x", r"[\\/](external|results|\.git)[\\/]", "."], (0,)),
    ("SCPI sequences", ["upl_capture.py", "seqcheck"], (0,)),
    ("analyzer maths", ["audio_tests.py", "selftest"], (0,)),
    ("update check", ["tools/test_updates.py"], (0,)),
    ("plugins", ["tools/test_plugins.py"], (0,)),
    ("live control", ["tools/test_live.py"], (0,)),
    ("analog levels", ["tools/test_outputs.py"], (0,)),
    ("filters", ["tools/test_filters.py"], (0,)),
    ("web UI forms", ["-c", CATALOGUE], (0,)),
]
DRY = [
    ("DAC, UPL source", ["plugins/dac/dac_test.py", "--dry-run", "all", "--with-impulse"], (0,)),
    ("DAC, PC source", ["plugins/dac/dac_test.py", "--dry-run", "--source", "pc", "all"], (0,)),
    ("analog", ["plugins/analog/analog_test.py", "--dry-run", "all"], (0,)),
    ("DCX2496", ["plugins/analog/analog_test.py", "--dry-run", "--dut", "dcx", "all"], (0,)),
    ("ADC", ["plugins/adc/adc_test.py", "--dry-run", "all"], (0,)),
    # the made-up readings are out of tolerance, which this script reports with exit code 1
    ("THD warm-up log", ["tools/thd_warmup.py", "--dry-run", "--minutes", "90", "--every", "600"], (0,)),
    ("UPL selftest", ["upl_selftest.py", "--dry-run"], (1,)),
]


def run(job):
    name, args, fine, out = job
    if out:
        at = args.index("--dry-run") + 1
        args = ["-c", NOWAIT] + args[:at] + ["--outdir", out] + args[at:]
    t = time.time()
    try:
        r = subprocess.run([sys.executable, "-X", "utf8"] + args, cwd=ROOT, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300,
                           encoding="utf-8", errors="replace")
        text, why = r.stdout, "" if r.returncode in fine else "exit code %d" % r.returncode
    except subprocess.TimeoutExpired as e:
        text, why = (e.stdout or b"").decode("utf-8", "replace"), "still running after 300 s"
    if not why and "Traceback (most recent call last)" in text:
        why = "error in the output"
    if not why and out and not os.path.isfile(os.path.join(out, "report.html")):
        why = "no report written"
    return name, why, time.time() - t, text


def main():
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        jobs = [(n, a, f, os.path.join(tmp, str(i))) for i, (n, a, f) in enumerate(DRY)]
        jobs += [(n, a, f, None) for n, a, f in PLAIN]
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            for name, why, secs, text in pool.map(run, jobs):
                print("%-5s %-16s %4.0f s  %s" % ("FAIL" if why else "ok", name, secs, why), flush=True)
                if why:
                    failed += 1
                    print("\n".join("      " + x for x in text.splitlines()[-40:]), flush=True)
    print("\n%s" % ("%d check(s) failed" % failed if failed else "All checks passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
