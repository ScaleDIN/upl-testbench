"""Tests the logic analyzer in simulation: analyzer.v and analyzer.py listen to the bus of ../tb.cpp, and every record is compared with
what was on the bus. `sh build.sh` builds the library and runs this.

    python test.py [--trace ports.log] [--lines 6000]     also replays and compares the start of an emulator log"""
import argparse, concurrent.futures, ctypes, os, random, struct, subprocess, sys, tempfile
import analyzer as A
from signals import BIT, LINES, STROBES
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = {**{"SD%d" % i: i for i in range(16)}, **{"SA%d" % i: 16 + i for i in range(20)}, **{"LA%d" % i: 16 + i for i in range(17, 24)},
       **{n: 40 + i for i, n in enumerate("IOR# IOW# SMEMR# SMEMW# IOCS16# MEMCS16# IOCHRDY AEN BALE TC BCLK SBHE# REFRESH# RESETDRV DACK6# DRQ6 IRQ3 IRQ9".split())}}
class Cyc(ctypes.Structure): _fields_ = [("t0", ctypes.c_double), ("t1", ctypes.c_double), ("lines", ctypes.c_uint32), ("pad", ctypes.c_uint32)]
class Ev(ctypes.Structure): _fields_ = [("t", ctypes.c_double), ("lines", ctypes.c_uint32), ("pad", ctypes.c_uint32)]
PERIOD = 10.0007                                        # sim.cpp: the analyzer's crystal is not the bus's


class Sim:
    """The same interface as analyzer.Spi. Bits can be damaged on purpose."""
    def __init__(self, header, args=(), mhz=15.6, delay=20, skew=5, glitch=0, watch=()):
        self.l = l = ctypes.CDLL(os.path.join(HERE, "..", "build", "analyzer.dll" if os.name == "nt" else "analyzer.so")); d = ctypes.c_double
        l.ana_open.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint32, ctypes.c_uint32, d, d, d, d, ctypes.c_char_p]; l.ana_wait.argtypes = [d]; l.ana_time.restype = l.ana_late.restype = d
        l.ana_cycles.argtypes = [ctypes.POINTER(ctypes.POINTER(Cyc))]; l.ana_events.argtypes = [ctypes.POINTER(ctypes.POINTER(Ev))]
        s = 3 if header == "A" else 15; self.strobes = sum(1 << c for i, c in enumerate(STROBES) if s >> i & 1); w = sum(1 << BIT[header][n] for n in watch)
        l.ana_open((ctypes.c_int * 28)(*[SRC[LINES[header][c]] for c in range(28)]), self.strobes, w, mhz, delay, skew, glitch, "\n".join(args).encode()); self.damage = 0; self.rng = random.Random(3); self.frames = 0
    def xfer(self, b):
        b = bytearray(b); self.frames += 1
        if self.damage and self.rng.random() < self.damage: b[self.rng.randrange(len(b))] ^= 1 << self.rng.randrange(8)
        r = ctypes.create_string_buffer(len(b)); self.l.ana_xfer(bytes(b), r, len(b)); r = bytearray(r.raw)
        if self.damage and self.rng.random() < self.damage: r[self.rng.randrange(len(r))] ^= 1 << self.rng.randrange(8)
        return bytes(r)
    def pause(self, s): self.l.ana_wait(s * 1e9)
    def clock(self): return self.l.ana_time() / 1e9
    def done(self): return bool(self.l.ana_finished())
    def go(self): self.l.ana_go()
    def cycles(self): p = ctypes.POINTER(Cyc)(); n = self.l.ana_cycles(ctypes.byref(p)); return [(p[i].t0, p[i].t1, p[i].lines) for i in range(n)]
    def events(self): p = ctypes.POINTER(Ev)(); n = self.l.ana_events(ctypes.byref(p)); return [(p[i].t, p[i].lines) for i in range(n)]


fails = 0
def expect(ok, what):
    global fails
    print("  %-5s %s" % ("ok" if ok else "FAIL", what), flush=True); fails += not ok


def match(recs, truth, strobes):
    """Recorded strobes against the real ones: every one there, once, in order, right bits, right length, right time."""
    got = list(A.strobes(recs)); bad = {"bits": 0, "length": 0, "time": 0}; i = k = 0; missing = 0; off = None; first = []
    for r in got:
        if r.gap:                                       # after a gap: find the place again by time
            i = min(range(i, len(truth)), key=lambda j: abs(truth[j][1] - r.t * PERIOD / 10 - off) if off is not None else j, default=i)
        if i >= len(truth): break
        t0, t1, v = truth[i]; i += 1; k += 1; w = t1 - t0
        e = t1 - r.t * PERIOD / 10
        if off is None: off = e
        if (r.lines ^ v) & A.ALL: bad["bits"] += 1; first.append("%s: %07X not %07X" % (r.t, r.lines, v))
        if abs(r.width - min(w, 20470)) > 21: bad["length"] += 1; first.append("%s: %d ns not %.0f" % (r.t, r.width, w))
        if abs(e - off) > 25: bad["time"] += 1; first.append("%s: %.0f ns off" % (r.t, e - off))
    return len(got), len(truth), bad, first[:4]


def cycles_test(name, args, damage=0, mhz=15.6, glitch=0, slow=0, trace=None, header="A"):
    watch = ("DRQ6", "DACK6#") if header == "A" else ("IRQ3", "IRQ9", "DRQ6", "DACK6#", "RESETDRV"); print(name, flush=True)
    s = Sim(header, args, mhz=mhz, glitch=glitch, watch=watch); an = A.Analyzer(s); s.damage = damage; end = [0]
    if slow:                                            # a Pi that is busy with something else for a while
        take = an.take
        def late():
            if end[0] == 0 and s.clock() > slow[0]: end[0] = 1; s.pause(slow[1])
            return take()
        an.take = late
    h, d = A.record(an, header, A.CYCLES, sum(1 << BIT[header][n] for n in watch), None, 0, lambda x: print("       ", x), s.done, s.go)
    recs = list(A.decode(h, d)); n, m, bad, first = match(recs, s.cycles(), s.strobes); gaps = sum(r.gap for r in recs)
    if slow: expect(gaps >= 1 and n < m and h["lost"], "loss is reported: %d of %d strobes, %d gap(s)" % (n, m, gaps))
    else: expect(n == m and m > 100 and not gaps, "every strobe recorded once: %d of %d" % (n, m))
    expect(not any(bad.values()), "bits, length and time of each: %s %s" % (bad, first or ""))
    if not slow:
        ev = [r for r in recs if not r.width][1:]; w = sum(1 << BIT[header][n_] for n_ in watch); te = s.events(); last = recs[0].lines & w; chg = 0
        for r in ev: chg += (r.lines & w) != last; last = r.lines & w
        expect(chg == len(ev) or glitch, "each change record is a change"); expect(abs(len(ev) - len(te)) <= len(te) * 0.02, "changes of the watched lines: %d, on the bus %d (some at the same moment)" % (len(ev), len(te)))
    expect(s.l.ana_result() == 0, "the bus's own checks and the SRAM's timing")
    if damage: expect(an.retries > 5, "%d damaged transfers repeated" % an.retries)
    print("        fullest: %d %% of the SRAM; %d transfers" % (h["fullest_words"] * 100 >> 18, s.frames)); s.l.ana_close(); return h, recs


def wave_test(name, header, trigger, args, ignore=""):
    print(name, flush=True); s = Sim(header, args, watch=()); an = A.Analyzer(s); watch = A.ALL & ~A.names_arg(ignore, header)
    trig = A.trigger_arg(trigger, header) if trigger else None
    h, d = A.record(an, header, A.CHANGES, watch, trig, 0, lambda x: print("       ", x), s.done, s.go); recs = list(A.decode(h, d)); truth = s.cycles()
    # strobes found in the changes, against the real ones
    st, t0, got = s.strobes, None, []
    for a, b in zip(recs, recs[1:]):
        if (~b.lines & st) and not (~a.lines & st): t0 = b.t
        if (~a.lines & st) and not (~b.lines & st) and t0 is not None: got.append((t0, b.t, a.lines)); t0 = None
    expect(len(recs) > 20000 or s.done(), "%d records, %.2f ms, %d strobes" % (len(recs), recs[-1].t / 1e6, len(got)))
    k = 0; off = None; best = 0
    for start in range(min(len(truth), 4000)):          # where in the truth does it begin
        if all(abs((truth[start + j][1] - truth[start][1]) - (got[j][1] - got[0][1]) * PERIOD / 10) < 40 for j in range(min(600, len(got), len(truth) - start))): off = start; break
    expect(off is not None and len(got) > 12, "found on the bus from strobe %s on" % off)
    if off is not None:
        wrong = sum(abs((t[1] - t[0]) - (g[1] - g[0])) > 21 or abs(t[1] - truth[off][1] - (g[1] - got[0][1]) * PERIOD / 10) > 40 for t, g in zip(truth[off:], got)); expect(wrong == 0, "length and time of each: %d wrong" % wrong)
    if trig: expect(recs[0].lines >> trig[0] & 1 == trig[1], "starts at the trigger")
    expect(s.l.ana_result() % 1000 == 0, "the SRAM's timing"); s.l.ana_close(); return h, recs


def command_line(tmp, h, recs):
    """The commands that work on a file, as a user calls them."""
    p, v = os.path.join(tmp, "x.ana"), os.path.join(tmp, "x.vcd"); w = bytearray(); t = 0
    for r in recs[:3000]:
        d = r.t // 10 - t; t += d; w += struct.pack("<HH", r.lines & 0xFFFF, r.lines >> 16 | min(d, 15) << 12) + (struct.pack("<H", d) if d >= 15 else b"")
    A.save(p, h, bytes(w)); expect(list(A.decode(*A.load(p))) == recs[:3000], "a file reads back the same")
    for c in (["show", p, "--limit", "5"], ["report", p], ["vcd", p, v]):
        r = subprocess.run([sys.executable, os.path.join(HERE, "analyzer.py")] + c, capture_output=True, text=True); expect(r.returncode == 0 and not r.stderr, "analyzer.py %s %s" % (c[0], r.stderr[-200:]))
        print("\n".join("        | " + x[:150] for x in r.stdout.splitlines()[:7]))
    expect(os.path.getsize(v) > 1e4, "VCD file written")


def check_test():
    print("8. The command 'check', on a bus where nothing happens", flush=True); s = Sim("A"); an = A.Analyzer(s); o = []; ok = A.check(an, "A", o.append)
    print("\n".join("        | " + x for x in o[:6])); expect(ok and len(o) == 30 and all("moves" not in x for x in o), "28 lines listed, none moves"); s.l.ana_close()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--trace", default=""); ap.add_argument("--lines", type=int, default=6000); ap.add_argument("--one", default=""); a = ap.parse_args()
    if not a.one:                                       # each in a process of its own: the library holds one world
        run = lambda one: subprocess.run([sys.executable, os.path.abspath(__file__), "--one", one, "--trace", a.trace, "--lines", str(a.lines)], capture_output=True, text=True)
        r = 0                                           # side by side, but never on all processor cores
        with concurrent.futures.ThreadPoolExecutor(max(1, min(7, (os.cpu_count() or 2) - 2))) as ex:
            for p in ex.map(run, ["all", "damage", "slow", "header_b", "wave_a", "wave_b", "check"] + (["trace"] if a.trace else [])): print(p.stdout + p.stderr, flush=True); r |= p.returncode
        print("\nFAILED" if r else "\nALL RIGHT"); return r
    tmp = tempfile.mkdtemp()
    if a.one == "all":
        h, recs = cycles_test("1. Everything the test bench does, seen from header A", ["--skip", "64K"])
        p = os.path.join(tmp, "x.ana"); A.save(p, h, b""); A.report(h, recs, lambda x: print("        | " + x)); A.show(h, recs[:6], lambda x: print("        | " + x))
    if a.one == "damage": cycles_test("2. One transfer in ten damaged, and false short pulses on the strobes", ["--skip", "64K"], damage=0.05, glitch=30)
    if a.one == "slow": cycles_test("3. Too much: 64K words of DMA at once, and a Pi that stops reading for 90 ms", [], slow=(0.03, 0.09))
    if a.one == "header_b": cycles_test("4. Header B: strobes and interrupt lines", ["--skip", "64K"], header="B")
    if a.one == "wave_a":
        h, recs = wave_test("5. Every change, header A, from the first DMA request on", "A", "DACK6=0", []); command_line(tmp, h, recs)
    if a.one == "wave_b": wave_test("6. Every change with the bus clock, header B, from the first screen write on", "B", "SMEMW=0", [])
    if a.one == "check": check_test()
    if a.one == "trace":
        cut = os.path.join(tmp, "ports.log"); open(cut, "w").writelines(l for i, l in enumerate(open(a.trace)) if i < a.lines)
        h, recs = cycles_test("7. The firmware's own start, and the comparison with its log", ["--only-trace", "--trace", cut])
        # the bus replays at most 20 of a long repetition
        expect(A.compare(h, recs, cut, lambda x: print("        | " + x)), "compare says: the same")
        t = open(cut).read().splitlines(); i = next(i for i, l in enumerate(t) if " W 0B90 2" in l and i > len(t) // 2); t[i] = t[i].replace(" W 0B90 2 ", " W 0B90 2 F"); open(cut, "w").write("\n".join(t))
        expect(not A.compare(h, recs, cut, lambda x: print("        | " + x)), "and finds one changed value")
    return fails != 0


if __name__ == "__main__": sys.exit(main())
