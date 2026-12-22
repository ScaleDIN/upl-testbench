"""How fast is the link between a Raspberry Pi and the FPGA?  Wiring and setting up: SPEEDTEST.md

    python3 speedtest.py                 on the Pi, with speedtest.bin in the FPGA
    python3 speedtest.py --sim           without hardware (needs  sh build.sh speedlib)

1. finds the fastest SPI clock without errors, 2. checks that no access is lost or doubled, 3. times reads, writes and a DMA of one
8k FFT, 4. works out what that means for the UPL firmware."""
import argparse, ctypes, os, random, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import fpga_link as F

# counted in the emulator, bench.py --fpga sim, 2026-12-22: start, *RST, readings, a sweep and an FFT
BENCH_READS, BENCH_WRITES = 231195, 213849


class Sim:
    def __init__(self, mhz):
        self.l = l = ctypes.CDLL(os.path.join(HERE, "build", "speed.dll" if os.name == "nt" else "speed.so"))
        l.sim_speed.argtypes = [ctypes.c_double] * 2; l.sim_time.restype = ctypes.c_double; l.sim_speed(mhz, 25); l.sim_open()
    def speed(self, mhz): self.l.sim_speed(mhz, 25)
    def xfer(self, b): r = ctypes.create_string_buffer(len(b)); self.l.sim_xfer(bytes(b), r, len(b)); return r.raw
    def clock(self): return self.l.sim_time() / 1e9
    def attn(self): return self.l.sim_attn()


class Real(F.SpiLink):
    def speed(self, mhz): self.s.max_speed_hz = int(mhz * 1e6)
    def clock(self): return time.perf_counter()


def errors(f, n, rng):
    """Random words written to the card's memory and read back. Returns how many were wrong."""
    bad = 0
    for _ in range(n // 8):
        ports = rng.sample([0x390, 0x392, 0xB90, 0xB92, 0x1B90, 0x1B92, 0x2390, 0x2B90, 0x2B92, 0x3390, 0x3B90, 0x3B92], 8); v = [rng.choice((0, 0xFFFF, 0xAAAA, 0x5555, rng.randrange(65536))) for _ in ports]
        try:
            for p, x in zip(ports, v): f.write(p, 2, x)
            bad += sum(f.read(p, 2) != x for p, x in zip(ports, v))
        except RuntimeError: bad += 8; f.i.clear(); f.o.clear(); f.link.xfer(bytes(64))
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dev", default="/dev/spidev0.1"); ap.add_argument("--sim", action="store_true"); ap.add_argument("--reads", type=int, default=0)
    a = ap.parse_args(); n = a.reads or (400 if a.sim else 20000); rng = random.Random(1)
    link = Sim(1) if a.sim else Real(a.dev, 1)
    try: f = F.Fpga(None, link)
    except RuntimeError as e: sys.exit("No sensible answer from the FPGA at 1 MHz (%s).\nIs the LED on? Check the wires, first cs (PGM1 pin 4) and ground." % e)
    print("The FPGA answers. Clock test, %d reads each:" % (n // 4)); best = 0
    for mhz in (1, 4, 8, 10, 12.5, 15.6, 20.8, 25, 31.2):
        link.speed(mhz); b = errors(f, n // 4, rng); print("  %5.1f MHz  %s" % (mhz, "ok" if not b else "%d wrong" % b), flush=True)
        if b: break
        best = mhz
    if best < 4: sys.exit("Too many errors. Shorten the wires (10 cm) and add a second ground wire.")
    use = max([m for m in (1, 4, 8, 10, 12.5, 15.6, 20.8) if m <= best * 0.81] or [1]); link.speed(use); link.xfer(bytes(64)); f.i.clear()
    print("Going on at %.1f MHz, to leave a margin." % use); ok = True

    f.write(0x3392, 2, 100); t = []
    for i in range(n):
        c = link.clock(); v = f.read(0x3392, 2); t.append(link.clock() - c)
        if v != (100 + i) & 0xFFFF: print("WRONG: read number %d gave %d, not %d: an access was lost or doubled" % (i, v, 100 + i)); ok = False; break
    t.sort(); mean = sum(t) / len(t); u = 1e6
    print("Read:  %.1f us on average, half under %.1f, 99 %% under %.1f, slowest %.0f" % (mean * u, t[len(t) // 2] * u, t[len(t) * 99 // 100] * u, t[-1] * u))
    c = link.clock()
    for i in range(n): f.write(0x390, 2, i)
    f.flush(); w = (link.clock() - c) / n; ok &= f.read(0x390, 2) == (n - 1) & 0xFFFF; print("Write: %.1f us each, sent in groups" % (w * u))

    c = link.clock(); f.o += struct.pack("<BHBH", F.ARM, 0, 0, 7488); f.write(0x1390, 2, 7488)
    while not f.status() & 0x2000 and link.clock() - c < 2: pass
    f.o += struct.pack("<BH", F.FETCH, 7488); f.flush(); d = struct.unpack("<7488H", f.answer(7488)); c = link.clock() - c; good = all(x == i * 40503 & 0xFFFF for i, x in enumerate(d)); ok &= good
    f.o.append(F.STOP); print("DMA:   one 8k FFT (7488 words) in %.1f ms, data %s" % (c * 1000, "right" if good else "WRONG"))
    f.status(); f.write(0x2392, 2, 1); f.flush(); f.link.xfer(bytes(8)); hi = f.status(); f.write(0x2392, 2, 0); f.flush(); f.link.xfer(bytes(8)); lo = f.status(); irq = bool(hi & 0x40) and not lo & 0x40; ok &= irq
    print("IRQ10: %s" % ("seen and gone again" if irq else "WRONG: %04X %04X" % (hi, lo)))

    s = BENCH_READS * mean + BENCH_WRITES * w
    print("\nThe firmware's start, a sweep and an FFT need about %d reads and %d writes: %.0f s on this link.\nThe emulator itself takes about 70 s for them on a Pi 4." % (BENCH_READS, BENCH_WRITES, s))
    print("RESULT: %s" % ("errors, see above" if not ok else "fast enough" if s < 15 else "usable, but the delay will be felt" if s < 40 else "too slow, the design has to change")); return not ok


if __name__ == "__main__":
    try: sys.exit(main())
    except RuntimeError as e: sys.exit("The link failed in the middle of the test: %s.\nRESULT: not reliable. Shorten the wires, add a second ground wire and try again." % e)
