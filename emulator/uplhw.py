"""Fake UPL measurement hardware behind the ISA interface: SERPA D1 (390h), PERIF2 (4390h), the two
DSPs, the setup RAM and the serial EEPROM.  Register map: SERPA_PERIF.md.  DSP command set: read from
the loader inside DSP/LOADER.OUT (the table at F4h), so it is the real protocol.

The DSPs do NOT run their code.  Each one is a memory that the firmware loads, peeks and pokes, plus
the few "I'm finished" flags in on_start().  Measured values are therefore meaningless."""
import collections, math, struct


def to_ti(v):
    """IEEE single bits -> TMS320C3x single bits."""
    f, = struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))
    if f == 0 or math.isnan(f) or math.isinf(f): return 0x80000000
    m, e = math.frexp(abs(f)); e -= 1; frac = int((m * 2 - 1) * (1 << 23) + .5)
    if frac == 1 << 23: frac = 0; e += 1
    if f < 0:
        if frac == 0: e -= 1; frac = 0
        else: frac = (1 << 23) - frac
        return (e & 255) << 24 | 1 << 23 | frac
    return (e & 255) << 24 | frac


def from_ti(w):
    e = w >> 24; e -= (e & 128) << 1
    if e == -128: return 0
    fr = (w & 0x7FFFFF) / (1 << 23)
    v = (-2 + fr) if w & 0x800000 else (1 + fr)
    try: return struct.unpack("<I", struct.pack("<f", v * 2.0 ** e))[0]
    except OverflowError: return 0x7F7FFFFF


class Dsp:
    def __init__(self, hw, n):
        self.hw = hw; self.n = n; self.name = "AB"[n]
        self.mem = {}; self.boot = []; self.tx = collections.deque(); self.st = None; self.run = False; self.regs = [0] * 32; self.log = hw.dsplog
        self.sym = hw.syms[n]; self.adr = {v: k for k, v in self.sym.items()}
        self.due = None; self.starts = collections.Counter(); self.gets = collections.Counter()

    def nm(self, a): return self.sym.get(a, "%06X" % a)
    def say(self, *x): self.log.write("%8.3f %s %s\n" % (self.hw.bus.e.now(), self.name, " ".join(map(str, x))))
    def put(self, v): self.tx.append(v & 0xFFFFFFFF)

    def reset(self, boot):
        self.tx.clear(); self.st = None
        if boot and 0 in self.mem:
            self.run = True; self.put(0xAFFE); self.say("reset: running from RAM, says AFFE")
        else:
            self.run = False; self.boot = []; self.say("reset: serial bootloader waits")

    def word(self, w):
        if not self.run:
            b = self.boot; b.append(w)
            if len(b) > 2 and len(b) == b[0] + 2:
                for i, x in enumerate(b[2:]): self.mem[b[1] + i & 0xFFFFF if b[1] == 0x100000 else b[1] + i] = x
                self.say("bootloader took %d words to %06X" % (b[0], b[1])); self.boot = []
            return
        if self.st:
            self.st(w); return
        op, a = w >> 24 & 31, w & 0xFFFFFF; m = self.mem; g = lambda: m.get(a, 0)
        if op not in (4, 6, 0xF, 0x10, 0x18, 2): self.say("cmd %02X" % op, self.nm(a))
        if op == 1: self.coff = []; self.st = self.do_coff; self.coff_left = None
        elif op == 2: self.starts[self.nm(a)] += 1; self.say("START", self.nm(a)); self.put(a); self.on_start(self.nm(a))
        elif op in (3, 5, 0x1B, 0x1C):
            def f(v):
                m[a] = to_ti(v) if op in (5, 0x1C) else v; self.st = None
                self.say("  put", self.nm(a), "%08X" % v if op in (3, 0x1B) else "%g" % struct.unpack("<f", struct.pack("<I", v)))
                if op > 5: self.put(v)
            self.st = f
        elif op == 4: self.got(a); self.put(g())
        elif op == 6: self.got(a); self.put(from_ti(g()))
        elif op == 0xF: self.got(a); self.put(g()); m[a] = 0
        elif op == 0x10: self.got(a); self.put(from_ti(g())); m[a] = 0x80000000
        elif op == 0x18: self.got(a); self.put(g()); m[a] = 1
        elif op in (7, 9):
            c = []
            def f(v):
                c.append(v)
                if len(c) == c[0] + 1:
                    for i, x in enumerate(c[1:]): m[a + i] = to_ti(x) if op == 9 else x
                    self.st = None; self.say("  block put %d words" % c[0])
            self.st = f
        elif op in (8, 0xA, 0xB):
            def f(n):
                self.st = None; self.say("  block get %d words" % n)
                for i in range(n):
                    v = m.get(a + i, 0)
                    self.put(v if op == 8 else from_ti(v) if op == 0xA else int.from_bytes(v.to_bytes(4, "little"), "big"))
            self.st = f
        elif op == 0x1D: v = g(); self.put(int.from_bytes(v.to_bytes(4, "little"), "big"))
        elif op == 0x0C: self.put(0xAFFE)
        elif op == 0x0D:
            def f(v): self.regs[a & 31] = v; self.st = None
            self.st = f
        elif op in (0xE, 0x12): self.put(self.regs[a & 31])
        elif op in (0x15, 0x16): self.put(a)
        elif op == 0x1E: self.put(0x000F000F)
        elif op == 0x1F:
            n = m.get(0x59, 128); k = [0]; self.put(a)
            def f(v):
                m[a + k[0]] = v; k[0] += 1; self.put(k[0])
                if k[0] >= n: self.st = None
            self.st = f
        elif op == 0x17: pass
        elif op in (0, 0x11, 0x13, 0x14, 0x19, 0x1A): pass

    def got(self, a):
        n = self.nm(a); self.gets[n] += 1
        if self.gets[n] < self.hw.bus.e.a.dsp_log: self.say("get", n, "%08X" % self.mem.get(a, 0))

    def do_coff(self, w):
        """The loader accepts a whole COFF file as 32-bit words; count them off, then keep the sections."""
        c = self.coff; c.append(w)
        if self.coff_left is None:
            d = struct.pack("<%dI" % len(c), *c)
            if len(d) < 20: return
            ns, = struct.unpack_from("<H", d, 2); sp, nsy = struct.unpack_from("<II", d, 8); oh, = struct.unpack_from("<H", d, 16)
            if len(d) < 20 + oh + 40 * ns: return
            end = 20 + oh + 40 * ns; self.sec = []
            for i in range(ns):
                n, pa, va, sz, sc, rl, ln, nr, nl = struct.unpack_from("<8sIIIIIIHH", d, 20 + oh + 40 * i)
                fl = d[20 + oh + 40 * i + 36]
                if sc: self.sec.append((pa, sz, sc)); end = max(end, sc + 4 * sz)
                end += 0
            self.coff_ns, self.coff_nsy, self.coff_sp, self.coff_end, self.coff_left = ns, nsy, sp, end, 1
        # after the symbols comes a string table that starts with its own byte length
        n = len(c) * 4; se = max(self.coff_end, self.coff_sp + 18 * self.coff_nsy) if self.coff_nsy else self.coff_end
        if n < se + 4: return
        d = struct.pack("<%dI" % len(c), *c); ln, = struct.unpack_from("<I", d, se)
        if n < se + (ln & ~3): return
        for pa, sz, sc in self.sec:
            for k in range(sz): self.mem[pa + k if pa & 0xF00000 != 0x100000 else pa + k & 0xFFFFF] = struct.unpack_from("<I", d, sc + 4 * k)[0]
        self.st = None; self.mem[0x55] = 0; self.say("COFF loaded, %d words, %d sections" % (len(c), len(self.sec)))

    def ti(self, x): return to_ti(struct.unpack("<I", struct.pack("<f", x))[0])

    def finish(self, name):
        """A measurement started with START `name` has run its time: leave results as the DSP code would."""
        n, f, a = self.hw.signal()                        # sample rate, tone frequency, amplitude (1 = full scale)
        T = self.mem.get(self.adr["RMS_TIME"], 2000) or 2000; nd = max(1, int(2 * f * T / n))
        for c in ("C0_", "C1_"):
            for k, v in dict(MEASURE_VAL=a * a / 2 * T, MEASURE_LIN=0.0, READY_P_VAL=a, READY_N_VAL=-a, PEAK_P_VAL=a, PEAK_N_VAL=-a,
                             FREQ_PRE_VAL=0.5, FREQ_POST_VAL=0.5).items():
                if c + k in self.adr: self.mem[self.adr[c + k]] = self.ti(v)
            for k, v in dict(MEASURE_TIME=T, FREQ_ND=nd, NUM_OF_ND=nd, FREQ_SAMPLES=int(nd * n / f / 2), RMS_STATUS=0, READY_2_POST=1, RMS_READY=1).items():
                if c + k in self.adr: self.mem[self.adr[c + k]] = v

    def spectrum(self):
        """START REVERS_LOG: put the FFT's power spectrum where the real DSP would. A result vector is
        count, data address, 0 = even spacing, X step, X start, minimum, maximum."""
        import numpy as np
        N = 1 << self.mem.get(self.adr["LOG2FFTSIZ"], 13); fs, f, a = self.hw.signal(); g = lambda i: struct.unpack("<f", struct.pack("<I", from_ti(self.mem.get(0x2350 + i, 0))))[0]
        k = np.arange(N) * 2 * np.pi / N; w = sum(g(i) * np.cos(i * k) for i in range(5))
        x = a * np.sin(2 * np.pi * f / fs * np.arange(N)) + np.random.default_rng(1).normal(0, a * 1e-5, N)
        p = np.abs(np.fft.rfft(x * w)[:N * 117 // 256] / (w.sum() / 2)) ** 2 / 2
        v = self.mem[self.adr["D_VEC_PTR"]]; d = self.mem[v + 1]
        for i, y in enumerate(p): self.mem[d + i] = self.ti(float(y))
        for i, y in ((0, len(p)), (2, 0), (3, self.ti(fs / N)), (5, self.ti(float(p.min()))), (6, self.ti(float(p.max())))): self.mem[v + i] = y
        self.mem[self.adr["FFT_RMS_2"]] = self.ti(float(np.mean(x * x))); self.say("  spectrum: %d lines at %06X" % (len(p), d))

    def level(self):
        """START GET_LEVEL with a negative QUERY_X: find the highest point."""
        fl = lambda q: struct.unpack("<f", struct.pack("<I", from_ti(self.mem.get(q, 0))))[0]
        v = self.mem[self.adr["D_VEC_PTR"]]; n = self.mem.get(v, 0); d = self.mem.get(v + 1, 0)
        if fl(self.adr["QUERY_X"]) >= 0 or not n or self.mem.get(v + 2): return
        y = [fl(d + i) for i in range(n)]; i = y.index(max(y)); x = lambda j: self.ti(fl(v + 4) + fl(v + 3) * j)
        for k, q in dict(QUERY_X=x(i), QUERY_Y=self.ti(y[i]), QUERY_X_INDEX=i, QUERY_XM1=x(max(i - 1, 0)), QUERY_YM1=self.ti(y[max(i - 1, 0)]),
                         QUERY_XP1=x(min(i + 1, n - 1)), QUERY_YP1=self.ti(y[min(i + 1, n - 1)])).items(): self.mem[self.adr[k]] = q

    def on_start(self, name):
        if self.n == 1 and name in ("REVERS_LOG", "ZREVERS_LOG"): self.spectrum()
        if self.n == 1 and name == "GET_LEVEL": self.level()
        if self.n == 1 and name in ("VEC_SQRT", "VEC_QUAD"):      # power -> level for the readout, and back
            v = self.mem[self.adr["D_VEC_PTR"]]; d = self.mem.get(v + 1, 0)
            for q in [*range(d, d + self.mem.get(v, 0)), v + 5, v + 6]:
                y, = struct.unpack("<f", struct.pack("<I", from_ti(self.mem.get(q, 0))))
                self.mem[q] = self.ti(math.sqrt(max(y, 0)) if name == "VEC_SQRT" else y * y)
        if self.n == 1 and name in ("DUAL_RMS", "DUAL_SAMPLE", "FLOAT_DUAL_RMS"):
            for k in ("C0_RMS_READY", "C1_RMS_READY", "C0_READY_2_POST"): self.mem[self.adr[k]] = 0
            self.due = (self.hw.bus.e.now() + self.mem.get(self.adr["RMS_TIME"], 2000) / 48000, name)
        for f in ("READY", "RMS_READY"):
            if f in self.adr: self.mem[self.adr[f]] = 1


class Eeprom:
    """X24164 on the bit-banged I2C lines (blank unless given a file)."""
    def __init__(self, data): self.d = data; self.scl = self.sda = 1; self.act = False; self.out = 1; self.reads = self.wr = 0
    def pins(self, scl, sda):
        if self.scl and scl and self.sda and not sda: self.act = True; self.bits = -1; self.sh = 0; self.phase = "dev"; self.out = 1
        elif self.scl and scl and not self.sda and sda: self.act = False; self.out = 1
        elif self.act and scl and not self.scl and self.bits < 8 and self.phase != "rd": self.sh = self.sh << 1 & 255 | sda
        elif self.act and self.scl and not scl:
            self.bits += 1
            if self.bits == 8: self.out = 0 if self.phase != "rd" else 1; self.byte() if self.phase != "rd" else None
            elif self.bits == 9:
                self.bits = 0; self.out = 1
                if self.phase == "devr": self.phase = "rd"; self.next()
                elif self.phase == "rd": self.next()
            elif self.phase == "rd" and self.bits < 8: self.out = self.cur >> 7 - self.bits & 1
        self.scl, self.sda = scl, sda
    def next(self):
        self.rl.append(self.ptr & 2047)
        self.cur = self.d[self.ptr & 2047]; self.ptr = self.ptr + 1; self.reads += 1; self.out = self.cur >> 7
    ptr = 0; rl = []
    def byte(self):
        if self.phase == "dev":
            if self.sh & 1: self.phase = "devr"
            else: self.ptr = (self.sh >> 1 & 7) << 8; self.phase = "adr"
        elif self.phase == "adr": self.ptr = self.ptr & 0x700 | self.sh; self.phase = "wr"
        elif self.phase == "wr": self.wr += 1; self.d[self.ptr & 2047] = self.sh; self.ptr += 1


class UplHardware:
    def __init__(self, bus):
        import os
        from c3xdis import syms
        self.bus = bus; e = bus.e
        self.dsplog = open(os.path.join(e.out, "dsp.log"), "w")
        u = os.path.join(e.a.cdrive, "UPL"); L = syms(u + "/LOADER.H", "DSP_")
        self.syms = [{**L, **syms(u + "/A.H", "DSPA_")}, {**L, **syms(u + "/B.H", "DSPB_")}]
        self.d = [Dsp(self, 0), Dsp(self, 1)]
        self.ctl = 0x30; self.w = {}; self.lo = [0, 0]; self.ram = [0] * 32768; self.ra = 0
        self.ee = Eeprom(bytearray(b"\xff" * 2048)); self.iai = 0; self.pq = collections.deque(sorted((float(k.split(":")[0]), int(k.split(":")[1], 16)) for k in bus.e.a.panel))
        self.kq = collections.deque(sorted((float(k.split(":")[0]), int(k.split(":")[1])) for k in bus.e.a.knob)); self.knob = 0; self.pst = 0
        self.iailog = []
        self.mux = int(e.a.mux, 16)          # status pins, SERPA_PERIF.md 2.5

    def signal(self):
        """The pretend input: sample rate, tone frequency and amplitude in converter counts. It is the generator's
        frequency (phase step of a 4096-point table: 80990Bh . O0_GENTAB) through a made-up 10 kHz low-pass."""
        a = self.d[0]; f = (a.mem.get(0x80990B, 85) + a.mem.get(a.adr["O0_GENTAB"], 0) / 2 ** 32) * 48000 / 4096 or 1000.0
        return 48000.0, f, 2.0 ** 30 / math.sqrt(1 + (f / 1e4) ** 2)

    def owns(self, p): return p & 0x7F0 == 0x390 and p >= 0x390 and p != 0x3F8 or (p & 0x7FF) in (0x390, 0x392)

    def read(self, p, size):
        if p & 0x4000: return self.perif_read(p)
        n, hi = p >> 11 & 7, p >> 1 & 1
        if n < 2:
            q = self.d[n].tx
            if not hi: return (q[0] if q else 0) & 0xFFFF
            return (q.popleft() if q else 0) >> 16
        if n == 2:   # bits 0/1: DSP A/B can take a word, bits 2/3: DSP A/B has sent one, bit 4: IAI bus done
            # bits 8-10: SERPA inputs INT0 (SDA), INT1 (GINT, generator board alarm, active low), INT2 (PERIF2 event)
            return 0x313 | bool(self.d[0].tx) << 2 | bool(self.d[1].tx) << 3 | bool(self.pst) << 10
        if n == 3 and hi: return self.iai
        if n == 5 and hi: return self.mux | self.ee.out << 7
        if n == 6 and hi: v = self.ram[self.ra & 32767]; self.ra += 1; return v
        return self.w.get(p, 0)

    def write(self, p, size, v):
        if p & 0x4000: return self.perif_write(p, v)
        self.w[p] = v; n, hi = p >> 11 & 7, p >> 1 & 1
        if n < 2:
            if not hi: self.lo[n] = v
            elif self.ctl & (0x20, 0x10)[n]: self.d[n].word(v << 16 | self.lo[n]); self.dma()   # else: held in reset
        elif n == 3 and hi: self.iai = v; self.iailog.append((self.ctl >> 8 & 3, v))
        elif n == 5 and hi:
            old, self.ctl = self.ctl, v
            for i, b in ((0, 0x20), (1, 0x10)):
                if v & b and not old & b: self.d[i].reset(v & 8)
            self.ee.pins(v & 1, 1 if v & 4 else v >> 1 & 1)
        elif n == 6 and hi:
            if self.ctl & 0x40: self.ra = v
            else: self.ram[self.ra & 32767] = v; self.ra += 1

    def dma(self):
        c = self.w.get(0x1390, 0); i = c >> 5 & 1; q = self.d[i].tx
        if not q or not c & (4 << i): return
        w = [x for v in q for x in (v & 0xFFFF, v >> 16)]
        for _ in range(self.bus.dma6_write(w) // 2): q.popleft()

    def poll(self, t):
        self.dma(); d = self.d[1]
        if d.due and t >= d.due[0]: n, d.due = d.due[1], None; d.finish(n)
        if self.pq and not self.pst & 1 and t >= self.pq[0][0]: self.key = self.pq.popleft()[1]; self.pst |= 1; self.bus.raise_irq(10); self.bus.e.log("panel button %02X pressed, IRQ10 raised" % self.key); self.kn = 4

        if self.kq and t >= self.kq[0][0]:
            n = self.kq.popleft()[1]; self.knob += 2 * n; self.pst |= 8; self.bus.raise_irq(10); self.bus.e.log("knob turned %+d" % n)

    # PERIF2: register n at 4390h + 800h*(n>>1) + 2*(n&1)
    def perif_read(self, p):
        if p == 0x5B92: v = self.pst; self.pst = 0; return v
        if p == 0x4392: return self.knob & 0xFF             # knob count is biased: 8000h = not moved. 2 counts per step
        if p == 0x4B90: v = (self.knob >> 8 & 0xFF) ^ 0x80; self.knob = 0; return v
        if p == 0x4390:
            if getattr(self, "kn", 0): self.bus.e.log("firmware read the button code"); self.kn = 0
            return getattr(self, "key", 0)
        return 0
    def perif_write(self, p, v): self.w[p] = v
