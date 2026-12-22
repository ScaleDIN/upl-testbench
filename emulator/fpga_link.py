"""The UPL's hardware behind fpga/isa_bridge.v, for upl_emu.py --fpga. Commands and answers: fpga/README.md.

Fpga is the Pi's side of the SPI link and is what a real FPGA board would use. SimLink is the simulated FPGA (Verilog
compiled by fpga/build.sh lib) with the fake UPL hardware of uplhw.py on its ISA bus. SpiLink has never been tried."""
import ctypes, os, struct, sys

OUT16, OUT8, IN16, IN8, WR8, RD8, STATUS, CLEAR, ARM, STOP, FETCH, RESET, LEFT = 1, 2, 3, 4, 5, 7, 9, 10, 11, 12, 13, 14, 15
LINES = (3, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15)          # interrupt numbers of the status bits
PAD = 6                                                 # bytes clocked after a read: its answer usually fits


class SimLink:
    """The simulated FPGA; also plays the Digital Board."""
    def __init__(self, emu, mhz=15.6, delay=25):
        import uplhw
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fpga", "build", "bridge.dll" if os.name == "nt" else "bridge.so")
        if not os.path.exists(p): sys.exit("no %s: run  sh fpga/build.sh lib" % p)
        self.l = l = ctypes.CDLL(p); self.e = emu; self.err = None; self.half = 0
        self.vga = self.rom = None                      # --screen upl: a second display chip, on the board's side
        if emu.a.screen == "upl":
            import devices
            self.vga = devices.VGA(emu); r = emu.a.board_rom; self.rom = open(r, "rb").read() if r else b""
        self.hw = uplhw.UplHardware(self); self.lines = ctypes.c_uint32(0)
        I = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_int); O = ctypes.CFUNCTYPE(None, *[ctypes.c_int] * 3); D = ctypes.CFUNCTYPE(ctypes.c_int)
        self.keep = (I(self.b_in), O(self.b_out), D(self.b_dma))
        l.sim_time.restype = ctypes.c_double; l.sim_run.argtypes = [ctypes.c_double]
        l.sim_open.argtypes = [I, O, D, ctypes.POINTER(ctypes.c_uint32), ctypes.c_double, ctypes.c_double]
        l.sim_open(*self.keep, ctypes.byref(self.lines), mhz, delay)

    # what uplhw.py expects of its bus
    def raise_irq(self, n): pass                        # the line follows its status register, see update()
    def dma6_write(self, w): return 0                   # the FPGA fetches the words itself, see b_dma()

    def dma_queue(self):
        c = self.hw.w.get(0x1390, 0); i = c >> 5 & 1
        return self.hw.d[i].tx if c & (4 << i) else ()
    def update(self): self.lines.value = bool(self.hw.pst) | bool(self.dma_queue()) << 1

    # accesses arriving on the ISA bus. An exception can't cross the C code: keep it for xfer().
    def b_in(self, p, size):
        try:
            if self.vga:
                a = p & 0xFFFFFF
                if p >> 30: return self.vga.read(None, a - 0xA0000, 1, None) if 0xA0000 <= a < 0xB0000 else self.rom[a - 0xC0000] if 0 <= a - 0xC0000 < len(self.rom) else 0xFF
                if 0x3B0 <= p < 0x3E0: return self.vga.port_in(p)
            v = self.hw.read(p, size) if self.hw.owns(p) else 0xFFFF; self.update(); return v & (0xFFFF if size == 2 else 0xFF)
        except Exception as e: self.err = e; return 0
    def b_out(self, p, size, v):
        try:
            if self.vga:
                a = p & 0xFFFFFF
                if p >> 30: 0xA0000 <= a < 0xB0000 and self.vga.write(None, a - 0xA0000, 1, v, None); return
                if 0x3B0 <= p < 0x3E0: self.vga.port_out(p, v); return
            self.hw.owns(p) and self.hw.write(p, size, v); self.update()
        except Exception as e: self.err = e
    def b_dma(self):
        try:
            q = self.dma_queue(); self.half ^= 1
            if self.half: return q[0] & 0xFFFF
            v = q.popleft() >> 16; self.update(); return v
        except Exception as e: self.err = e; return 0

    def xfer(self, b):
        r = ctypes.create_string_buffer(len(b)); self.l.sim_xfer(bytes(b), r, len(b))
        if self.err: e, self.err = self.err, None; raise e
        return r.raw
    def attn(self): return self.l.sim_attn()
    def poll(self, t): self.hw.poll(t); self.update(); self.l.sim_run(500.0)
    def report(self): return ", simulated %.2f s, %d bus cycles, %d timing or protocol errors" % (self.l.sim_time() / 1e9, self.l.sim_cycles(), self.l.sim_fails())


class SpiLink:
    """A real board on the Pi's SPI. Never tried. Asks for the status each time instead of using the attn pin."""
    def __init__(self, dev, mhz=15.6):
        import spidev
        n = dev.replace("/dev/spidev", "").split("."); self.s = spidev.SpiDev(); self.s.open(int(n[0]), int(n[1])); self.s.mode = 0; self.s.max_speed_hz = int(mhz * 1e6)
    def xfer(self, b): return bytes(self.s.xfer3(list(b)))
    def attn(self): return True
    def poll(self, t): pass
    def report(self): return ""


class Fpga:
    def __init__(self, bus, where):
        self.bus = bus; self.o = bytearray(); self.i = bytearray(); self.dma = None; self.irqs = {10}
        self.skip = 0                                   # answers to come that nobody needs
        self.n = dict(mem_writes=0, mem_reads=0, reads=0, writes=0, transfers=0, bytes=0, dmas=0, dma_words=0, extra=0)
        self.link = SimLink(bus.e) if where == "sim" else SpiLink(where) if isinstance(where, str) else where
        self.o += bytes((RESET, 0)); self.flush(); s = self.status()
        if s & 0x3000: raise RuntimeError("FPGA not idle: status %04X" % s)

    def owns(self, p): return p & 0x7F0 == 0x390 and p >= 0x390 or (p & 0x7FF) in (0x390, 0x392)

    # ---- the link
    def flush(self, pad=0):
        self.o += bytes(pad)
        while self.o:                                   # Linux takes 4096 bytes at a time
            b = self.o[:4096]; del self.o[:4096]; self.i += self.link.xfer(b); self.n["transfers"] += 1; self.n["bytes"] += len(b)
    def answer(self, words=1):
        """The next answer that is needed."""
        while self.skip: self.skip -= 1; self.answer1(1)
        return self.answer1(words)
    def answer1(self, words):
        """The next answer: 00s, A5, then the data."""
        for _ in range(200):
            k = 0
            while k < len(self.i) and self.i[k] == 0: k += 1
            del self.i[:k]
            if self.i and self.i[0] != 0xA5: raise RuntimeError("FPGA link out of step: got %02X" % self.i[0])
            if len(self.i) >= 1 + 2 * words:
                r = bytes(self.i[1:1 + 2 * words]); del self.i[:1 + 2 * words]; return r
            self.n["extra"] += 1; self.flush(max(4, 1 + 2 * words - len(self.i)))
        raise RuntimeError("the FPGA does not answer")
    def ask(self, *b): self.o += bytes(b); self.flush(PAD); return int.from_bytes(self.answer(), "little")
    def status(self):
        s = self.ask(STATUS)
        if s & 0xC000: raise RuntimeError("FPGA: " + ("a card held the bus" if s & 0x8000 else "command queue overflowed"))
        return s

    # ---- what devices.py uses. Writes wait for the next read or poll.
    def read(self, p, size): self.n["reads"] += 1; return self.ask(IN16 if size == 2 else IN8, p & 255, p >> 8)
    def write(self, p, size, v):
        self.n["writes"] += 1; self.o += struct.pack("<BHH", OUT16, p, v & 0xFFFF) if size == 2 else struct.pack("<BHB", OUT8, p, v & 255)
        if len(self.o) > 400: self.flush()              # its queue holds 245 commands
    # the display's memory. Our own copy knows what is in it, so a read only has to load the chip's latches: its answer is dropped
    def mem_write(self, a, size, v):
        for i in range(size): self.o += struct.pack("<BHBB", WR8, a + i & 0xFFFF, a + i >> 16, v >> 8 * i & 255)
        self.n["mem_writes"] += size
        if len(self.o) > 400: self.flush()
    def mem_touch(self, a, size):
        for i in range(size): self.o += struct.pack("<BHB", RD8, a + i & 0xFFFF, a + i >> 16)
        self.n["mem_reads"] += size; self.skip += size
        if len(self.o) > 400: self.flush()
    def read_rom(self, a, n):
        r = bytearray()
        for i in range(0, n, 64):
            for k in range(64): self.o += struct.pack("<BHB", RD8, a + i + k & 0xFFFF, a + i + k >> 16)
            self.flush(PAD); r += bytes(self.answer()[0] for _ in range(64))
        return bytes(r)

    def poll(self, t):
        self.flush(); self.link.poll(t); s = self.status() if self.link.attn() else 0
        for k, n in enumerate(LINES):                   # a request lives in the FPGA until taken: it may go away again
            if n in self.irqs:
                c, b = self.bus.irr, 1 << (n & 7); c[n >> 3] = c[n >> 3] | b if s >> k & 1 else c[n >> 3] & ~b
    def taken(self, n):
        if n in self.irqs: self.o += struct.pack("<BH", CLEAR, 1 << LINES.index(n))

    # ---- DMA channel 6. devices.py keeps the 8237's registers, the FPGA does the work.
    def dma_mask(self, off):
        if off:
            if self.dma: self.o.append(STOP); self.dma = None
            return
        c = self.bus.dma[2]; a = (self.bus.page.get(0x89, 0) & 0xFE) << 16 | c[2] << 1; n = c[3] + 1; self.dma = a, n, c[2]
        self.o += struct.pack("<BHBH", ARM, a & 0xFFFF, a >> 16, n & 0xFFFF); self.n["dmas"] += 1; self.n["odd"] = self.n.get("odd", 0) + bool(a & 2)
    def dma_sync(self):
        if not self.dma: return
        a, n, w = self.dma; c = self.bus.dma[2]; done = self.status() & 0x2000; left = 0 if done else self.ask(LEFT) or (0 if n < 65536 else n)
        c[2] = w + n - left & 0xFFFF; c[3] = left - 1 & 0xFFFF
        if done:
            self.o += struct.pack("<BH", FETCH, n & 0xFFFF); self.flush(PAD); self.bus.e.uc.mem_write(a, self.answer(n)); self.o.append(STOP)
            self.bus.dtc |= 4; self.bus.dmask |= 4; self.dma = None; self.n["dma_words"] += n
    def report(self):
        n = self.n; self.flush(16); v = getattr(self.link, "vga", None); m = ""
        if v:
            a = self.bus.e.vga; same = (a.p == v.p).all() and a.pal == v.pal and a.dac == v.dac and a.crt[:25] == v.crt[:25]
            v.png(os.path.join(self.bus.e.out, "screen_upl.png")); m = " | screen: %d memory writes, %d reads, both screens %s" % (n["mem_writes"], n["mem_reads"], "identical" if same else "DIFFERENT")
        return m[3:] + "\n" * bool(m) + "FPGA: %d reads, %d writes, %d DMAs (%d words, %d at an address not divisible by 4), %d SPI transfers (%d extra), %.1f MB%s" % (
            n["reads"], n["writes"], n["dmas"], n["dma_words"], n.get("odd", 0), n["transfers"], n["extra"], n["bytes"] / 1e6, self.link.report())
