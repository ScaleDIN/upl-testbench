"""Can this computer run the UPL firmware fast enough?  Boots it in the emulator, drives it over the virtual
COM2 with the project's own SCPI code, checks the answers and prints the times.  Made to run on a Raspberry Pi.

    python3 emulator/bench.py --disk results/DISK          (only read: it works on a temporary copy)

--slow N makes this computer behave N times slower, to find the limit.  Measured values come from a made-up
signal (the generator tone through a 10 kHz low-pass), so the right answers are known."""
import argparse, os, platform, re, shutil, socket, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import upl_capture as U


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--disk", required=True, help="file backup of the UPL's C: drive")
    ap.add_argument("--slow", type=float, default=1)
    ap.add_argument("--fpga", default="", help="as in upl_emu.py")
    ap.add_argument("--vbios", default="", help="as in upl_emu.py")
    ap.add_argument("--screen", default="", help="as in upl_emu.py; the video BIOS of --vbios is then the simulated Digital Board's")
    ap.add_argument("--basic", action="store_true", help="as in upl_emu.py")
    ap.add_argument("--keep", action="store_true", help="keep the working folder (logs, screenshots)")
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="uplbench_"); c = os.path.join(tmp, "c"); out = os.path.join(tmp, "out")
    shutil.copytree(os.path.join(a.disk, "UPL"), os.path.join(c, "UPL")); os.makedirs(os.path.join(c, "DOS")); os.makedirs(out)
    if os.path.exists(os.path.join(a.disk, "DOS", "EGA.CPI")): shutil.copy(os.path.join(a.disk, "DOS", "EGA.CPI"), os.path.join(c, "DOS"))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    print("%s, %s, Python %s, slowed %gx" % (platform.machine(), platform.system(), platform.python_version(), a.slow))
    with open(os.path.join(tmp, "console.txt"), "w") as con:
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "upl_emu.py"), "--cdrive", c, "--out", out, "--seconds", "1800",
                              "--shot", "1e9", "--tcp", str(port), "--once", "--no-port-log", "--dsp-log", "0", "--slow", str(a.slow), "--fpga", a.fpga] + ["--basic"] * a.basic + ["--board-rom" if a.screen else "--vbios", os.path.abspath(a.vbios)] * bool(a.vbios) + ["--screen", a.screen] * bool(a.screen), stdout=con, stderr=con)
    bad = 0
    try:
        t0 = time.time(); log = os.path.join(out, "emu.log")
        while True:
            time.sleep(0.3); L = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
            if "remote control ready" in L: break
            if p.poll() is not None or time.time() - t0 > 600:
                print("the firmware did not start:\n" + open(os.path.join(tmp, "console.txt")).read()[-1500:]); return 1
        print("%-24s %7.1f s" % ("boot until remote ready", time.time() - t0), flush=True)
        u = U.connect("socket://127.0.0.1:%d" % port, timeout=180); u.query("*IDN?")

        def test(name, fn):
            nonlocal bad
            t = time.time()
            try: ok, r = fn()
            except Exception as e: ok, r = False, repr(e)[:90]
            bad += not ok; print("%-24s %7.2f s  %-4s %s" % (name, time.time() - t, "ok" if ok else "FAIL", r), flush=True)
        def send(*cmds):
            for x in cmds: u.write(x); u.query("*OPC?")
        def idn(): r = [u.query("*IDN?") for _ in range(20)]; return all(x == r[0] and "UPL, 3.06" in x for x in r), r[0]
        def rst(): send("*RST"); return True, ""
        def single():
            v = []
            for _ in range(6): send("INIT:CONT OFF;*WAI"); v.append(float(u.query("SENS:DATA?").split()[0]))
            return max(v) < 1.001 * min(v) and v[0] > 0, "%.5g V, 6 equal readings" % v[0]
        def sweep():
            send("FORM ASC", "SENS1:FUNC 'RMS'", "DISP:TRAC:OPER CURV", "DISP:TRAC:FEED 'SENSe1:DATA1'", "SOUR:SWE:MODE AUTO", "SOUR:FREQ:MODE SWE1",
                 "SOUR:FREQ:STAR 20 HZ", "SOUR:FREQ:STOP 20000 HZ", "SOUR:SWE:FREQ:SPAC LOG", "SOUR:SWE:FREQ:POIN 10", "DISP:CONF AP")
            t = time.time(); send("INIT:CONT OFF;*WAI"); t = time.time() - t
            f, y = [[float(v) for v in u.query(q).split(",")] for q in ("TRAC? LIST1", "TRAC? TRAC1")]
            e = max(abs(b / y[0] - ((1 + 4e-6) / (1 + (x / 1e4) ** 2)) ** .5) for x, b in zip(f, y))
            return len(y) == 10 and e < 1e-3, "10 points in %.2f s, largest error %.5f" % (t, e)
        def fft():
            send("SOUR:FREQ:MODE FIX", "SOUR:FREQ 9000 HZ", "SENS1:FUNC 'FFT'", "CALC:TRAN:FREQ:FFT S8K", "INIT:CONT OFF;*WAI")
            f, y = U.read_fft(u); x = f[y.index(max(y))]
            return len(y) == 3744 and abs(x - 9000) < 6, "%d lines by DMA, peak at %.1f Hz (right: 9000)" % (len(y), x)
        def errors(): r = u.query("SYST:ERR?"); return r.startswith("0"), r
        for n, fn in (("20 x *IDN?", idn), ("*RST", rst), ("6 single readings", single), ("sweep", sweep), ("8k FFT", fft), ("error queue", errors)): test(n, fn)
        u.ser.close()
        try: p.wait(30)
        except subprocess.TimeoutExpired: pass
        for x in re.findall(r"(?:FPGA|screen): .*", open(log, encoding="utf-8", errors="replace").read()): print(x)
        m = re.search(r"([\d.]+) M code blocks", open(log, encoding="utf-8", errors="replace").read()); print("code blocks: %s M" % (m and m[1]))
    finally:
        if p.poll() is None: p.kill(); p.wait()
        print("working folder: " + tmp) if a.keep else shutil.rmtree(tmp, ignore_errors=True)
    print("ALL OK" if not bad else "%d FAILED" % bad); return bool(bad)


if __name__ == "__main__": sys.exit(main())
