"""Port-level devices for upl_emu.py: PC chipset, VGA, and the port logger."""
import collections, os, struct, time
import numpy as np


class VGA:
    """16-colour planar VGA (write modes 0-3), enough to draw and photograph the UPL's screen."""
    def __init__(self, emu):
        self.e = emu; self.mode = 3
        self.p = np.zeros((4, 0x10000), np.uint8); self.lat = [0] * 4
        self.seq = [3, 0, 15, 0, 6] + [0] * 60; self.gc = [0, 0, 0, 0, 0, 0, 5, 15, 255] + [0] * 60
        self.crt = [0] * 256; self.att = [0] * 32; self.si = self.gi = self.ci = self.ai = 0; self.ff = 0
        self.pal = list(range(16)); self.dac = [[0, 0, 0] for _ in range(256)]; self.dw = self.dr = self.dc = 0
        self.misc = 0xE3; self.writes = 0; cpi = os.path.join(emu.a.cdrive, "DOS", "EGA.CPI")
        self.font = self.dos_font(cpi) if os.path.exists(cpi) else None
        if self.font is None: self.font = self.make_font()
        for i in range(16):
            h = 63 if i & 8 else 42
            self.dac[i] = [h if i & 4 else (21 if i & 8 else 0), h if i & 2 else (21 if i & 8 else 0), h if i & 1 else (21 if i & 8 else 0)]
        self.dac[6] = [42, 21, 0]

    @staticmethod
    def dos_font(path):
        """8x16 code page 437 glyphs from MS-DOS's own EGA.CPI, or None."""
        d = open(path, "rb").read()
        if d[:5] != b"\xffFONT": return None
        u16 = lambda a: int.from_bytes(d[a:a + 2], "little")
        a = int.from_bytes(d[0x13:0x17], "little"); n = u16(a); a += 2
        for _ in range(n):
            nxt, cp, off = int.from_bytes(d[a + 2:a + 6], "little"), u16(a + 16), int.from_bytes(d[a + 24:a + 28], "little")
            if cp == 437:
                k = u16(off + 2); off += 6
                for _ in range(k):
                    h, w, cnt = d[off], d[off + 1], u16(off + 4); off += 6
                    if (h, w) == (16, 8): return np.frombuffer(d[off:off + 4096], np.uint8).reshape(256, 16).copy()
                    off += cnt * h * ((w + 7) // 8)
            a = nxt
        return None

    @staticmethod
    def make_font():
        """Fallback without EGA.CPI: glyphs drawn from a Windows font. Shading and some symbols are approximate."""
        from PIL import Image, ImageDraw, ImageFont
        f = np.zeros((256, 16), np.uint8); t = ImageFont.truetype("C:/Windows/Fonts/lucon.ttf", 13)
        for c in range(1, 256):
            im = Image.new("1", (8, 16)); ch = bytes([c]).decode("cp437")
            if c >= 32: ImageDraw.Draw(im).text((0, 2), ch, 1, font=t)
            f[c] = np.packbits(np.array(im), axis=1)[:, 0]
        a = np.zeros((16, 8), bool)          # box-drawing, blocks: exact cells
        def put(c, *cells):
            b = a.copy()
            for ys, xs in cells: b[ys, xs] = True
            f[c] = np.packbits(b, axis=1)[:, 0]
        A, U, D, L, R = slice(None), slice(0, 8), slice(7, 16), slice(0, 5), slice(4, 8)
        for c, k in {0xB3: "UD", 0xC4: "LR", 0xDA: "DR", 0xBF: "DL", 0xC0: "UR", 0xD9: "UL", 0xC3: "UDR", 0xB4: "UDL", 0xC2: "LRD", 0xC1: "LRU", 0xC5: "UDLR"}.items():
            put(c, *[{"U": (U, 4), "D": (D, 4), "L": (7, L), "R": (7, R)}[x] for x in k])
        put(0xDB, (A, A)); put(0xDC, (slice(8, 16), A)); put(0xDF, (U, A)); put(0xDD, (A, slice(0, 4))); put(0xDE, (A, R))
        return f

    def char(self, c, x, y, col):
        """BIOS text in a graphics mode: solid cell (background colour 0), or XOR when bit 7 is set."""
        if self.mode < 0x0D or x > 79 or y > 29: return
        o = np.arange(16) * 80 + y * 1280 + x; g = self.font[c]; self.writes += 1
        for k in range(4):
            v = g if col >> k & 1 else np.zeros(16, np.uint8)
            self.p[k][o] = self.p[k][o] ^ v if col & 0x80 else v

    def scroll(self, n, x0, y0, x1, y1, col):
        if self.mode < 0x0D: return
        for k in range(4):
            a = self.p[k][:480 * 80].reshape(480, 80)[y0 * 16:y1 * 16 + 16, x0:x1 + 1]; h = len(a); d = n * 16; f = 255 if col >> k & 1 else 0
            if n == 0 or abs(d) >= h: a[:] = f
            elif d > 0: a[:-d] = a[d:].copy(); a[-d:] = f
            else: a[-d:] = a[:d].copy(); a[:-d] = f

    def set_mode(self, m, keep=False):
        if m >= 0x10:      # BIOS defaults: palette registers point into the 64 EGA colours
            self.pal[:] = [0, 1, 2, 3, 4, 5, 20, 7, 56, 57, 58, 59, 60, 61, 62, 63]
            for i in range(64): self.dac[i] = [(i >> s & 1) * 42 + (i >> s + 3 & 1) * 21 for s in (2, 1, 0)]
        self.mode = m
        if not keep: self.p[:] = 0
        self.gc[:9] = [0, 0, 0, 0, 0, 0, 5, 15, 255]; self.seq[2] = 15
        self.crt[0x13] = 40; self.crt[0x0C] = self.crt[0x0D] = 0

    def read(self, uc, off, size, _):
        if self.far: self.far.mem_touch(0xA0000 + off, size)
        v = 0
        for i in range(size):
            o = off + i & 0xFFFF; self.lat = l = [int(self.p[k][o]) for k in range(4)]
            if self.gc[5] & 8:
                b = 255
                for k in range(4):
                    if self.gc[7] >> k & 1: b &= ~(l[k] ^ (255 if self.gc[2] >> k & 1 else 0)) & 255
            else: b = l[self.gc[4] & 3]
            v |= b << 8 * i
        return v

    def write(self, uc, off, size, val, _):
        self.writes += 1
        if self.far: self.far.mem_write(0xA0000 + off, size, val)
        g = self.gc; wm = g[5] & 3; mask = self.seq[2]; rot = g[3] & 7; fn = g[3] >> 3 & 3; l = self.lat
        for i in range(size):
            o = off + i & 0xFFFF; b = val >> 8 * i & 255; bm = g[8]
            if wm != 1 and rot and wm != 2: b = (b >> rot | b << 8 - rot) & 255
            if wm == 3: bm &= b
            for k in range(4):
                if not mask >> k & 1: continue
                if wm == 1: self.p[k][o] = l[k]; continue
                if wm == 0: d = (255 if g[0] >> k & 1 else 0) if g[1] >> k & 1 else b
                elif wm == 2: d = 255 if b >> k & 1 else 0
                else: d = 255 if g[0] >> k & 1 else 0
                if fn == 1: d &= l[k]
                elif fn == 2: d |= l[k]
                elif fn == 3: d ^= l[k]
                self.p[k][o] = d & bm | l[k] & ~bm & 255

    far = None              # --screen upl: the UPL's own display chip, behind the FPGA. It gets every access too.
    def moved(self, p):
        """The CRTC and status ports are at 3Dx (bit 0 of the misc register = 1, colour) or 3Bx, never at both. Returns 3Dx, or 0."""
        if p & 0x3F0 == 0x3C0: return p
        if p & 15 not in (4, 5, 10): return 0
        return p & 15 | 0x3D0 if (p & 0x3F0 == 0x3D0) == bool(self.misc & 1) else 0

    def port_in(self, p):
        v = self.port_in2(p)                            # also keeps our copy in step
        return self.far.read(p, 1) if self.far else v

    def port_in2(self, p):
        p = self.moved(p)
        if p == 0x3C2: return 0x10                      # colour screen connected
        if p == 0x3C3: return 3
        if p == 0x3C5: return self.seq[self.si & 63]
        if p == 0x3C4: return self.si
        if p == 0x3CE: return self.gi
        if p == 0x3CF: return self.gc[self.gi & 63]
        if p == 0x3D4: return self.ci
        if p == 0x3D5: return self.crt[self.ci]
        if p == 0x3CC: return self.misc
        if p == 0x3C1: return self.pal[self.ai & 15] if self.ai & 31 < 16 else self.att[self.ai & 31]
        if p == 0x3C0: return self.ai
        if p == 0x3C9:
            v = self.dac[self.dr][self.dc]; self.dc += 1
            if self.dc == 3: self.dc = 0; self.dr = self.dr + 1 & 255
            return v
        if p == 0x3DA:
            self.ff = 0; t = time.perf_counter(); return (9 if t * 60 % 1 > .93 else int(t * 31500 % 1 > .8))
        return 0xFF

    def port_out(self, p, v):
        if self.far: self.far.write(p, 1, v)
        p = self.moved(p)
        if p == 0x3C4: self.si = v
        elif p == 0x3C5: self.seq[self.si & 63] = v
        elif p == 0x3CE: self.gi = v
        elif p == 0x3CF: self.gc[self.gi & 63] = v
        elif p == 0x3D4: self.ci = v
        elif p == 0x3D5: self.crt[self.ci] = v
        elif p == 0x3C2: self.misc = v
        elif p == 0x3C0:
            if not self.ff: self.ai = v
            elif self.ai & 31 < 16: self.pal[self.ai & 15] = v
            else: self.att[self.ai & 31] = v
            self.ff ^= 1
        elif p == 0x3C7: self.dr = v; self.dc = 0
        elif p == 0x3C8: self.dw = v; self.dc = 0
        elif p == 0x3C9:
            self.dac[self.dw][self.dc] = v & 63; self.dc += 1
            if self.dc == 3: self.dc = 0; self.dw = self.dw + 1 & 255

    def png(self, path):
        self.e.log("vga: mode %02X, %d writes, pixels set %s, palette %s, start %04X pitch %d" % (self.mode, self.writes, [int(np.count_nonzero(x)) for x in self.p], self.pal, self.crt[12] << 8 | self.crt[13], self.crt[0x13]))
        if not self.writes: return
        from PIL import Image
        w, h = {0x0D: (320, 200), 0x0E: (640, 200), 0x10: (640, 350)}.get(self.mode, (640, 480))
        st = (self.crt[0x0C] << 8 | self.crt[0x0D]); pitch = (self.crt[0x13] or 40) * 2
        idx = (st + np.arange(h)[:, None] * pitch + np.arange(w // 8)[None, :]) & 0xFFFF
        im = sum(np.unpackbits(self.p[k][idx], axis=1).astype(int) << k for k in range(4))
        lut = np.array([[c * 255 // 63 for c in self.dac[self.pal[i] & 63]] for i in range(16)], np.uint8)
        Image.fromarray(lut[im]).save(path)


class Uart:
    """COM2 (2F8h, IRQ3) as the firmware's own interrupt driver uses it; the far end is a TCP client."""
    def __init__(self, bus, port):
        import socket
        self.bus = bus; self.rx = collections.deque(); self.tx = bytearray(); self.ier = self.lcr = self.mcr = 0; self.dl = [1, 0]
        self.thre = False; self.conn = None; self.nin = self.nout = 0
        self.s = socket.create_server(("127.0.0.1", port)); self.s.setblocking(False)

    def ready(self): return bool(self.rx) and bool(self.mcr & 2)       # the firmware drops RTS when its buffer fills
    def poll(self):
        if self.conn is None:
            try: self.conn, a = self.s.accept(); self.conn.setblocking(False); self.conn.setsockopt(6, 1, 1); self.rx.clear(); self.bus.e.log("COM2: client connected")
            except BlockingIOError: return
        try:
            d = self.conn.recv(4096)
            if d: self.rx.extend(d); self.nin += len(d)
            else: self.close()
        except BlockingIOError: pass
        except OSError: self.close()
        if self.tx and self.conn:
            try: n = self.conn.send(self.tx); del self.tx[:n]
            except BlockingIOError: pass
            except OSError: self.close()
        self.irq()
    def close(self):
        if self.conn: self.conn.close(); self.conn = None; self.bus.e.log("COM2: client gone")
        if self.bus.e.a.once: self.bus.e.a.seconds = 0
    def irq(self):
        if self.ier & 1 and self.ready() or self.ier & 2 and self.thre: self.bus.raise_irq(3)

    def rd(self, r):
        if self.lcr & 0x80 and r < 2: return self.dl[r]
        if r == 0: return self.rx.popleft() if self.rx else 0
        if r == 1: return self.ier
        if r == 2:
            if self.ier & 1 and self.ready(): return 4
            if self.ier & 2 and self.thre: self.thre = False; return 2
            return 1
        if r == 5: return 0x60 | self.ready()
        if r == 6: return 0xB0                                          # CTS, DSR, CD on
        return {3: self.lcr, 4: self.mcr}.get(r, 0)
    def wr(self, r, v):
        if self.lcr & 0x80 and r < 2: self.dl[r] = v
        elif r == 0:
            self.nout += 1; self.thre = True
            if self.conn: self.tx.append(v)
        elif r == 1:
            if v & 2 and not self.ier & 2: self.thre = True
            self.ier = v; self.irq()
        elif r == 3: self.lcr = v
        elif r == 4: self.mcr = v


class Bus:
    PIT = 1193182
    def __init__(self, emu):
        self.e = emu; self.fault = None
        self.log = open(os.path.join(emu.out, "ports.log"), "w")
        self.stats = {}; self.last = None; self.rep = 0
        self.imr = [0xB8, 0xFF]; self.irr = [0, 0]; self.isr = [0, 0]; self.rdisr = [0, 0]
        self.pit = [[65536, 0, 0, None, 0] for _ in range(3)]; self.tick = 0
        self.kb = collections.deque(); self.kblast = 0; self.p61 = 0; self.cmos = 0
        self.dma = [[0, 0, 0, 0] for _ in range(4)]; self.dff = 0; self.dtc = 0; self.dmask = 15; self.dmode = [0] * 4; self.page = {}
        self.keys = sorted((float(k.split(":")[0]), int(k.split(":")[1], 16), int(k.split(":")[2], 16)) for k in emu.a.key)
        self.lines = 0
        if emu.a.no_port_log: self.note = lambda *x: None
        self.uart = Uart(self, emu.a.tcp) if emu.a.tcp else None
        self.hw = None
        if not emu.a.no_hw:
            if emu.a.fpga:
                import fpga_link
                self.hw = fpga_link.Fpga(self, emu.a.fpga)
            else:
                import uplhw
                self.hw = uplhw.UplHardware(self)
        self.fpga = self.hw if emu.a.fpga else None      # runs DMA channel 6 and holds IRQ10 itself

    # ---- interrupts
    def raise_irq(self, n): self.irr[n >> 3] |= 1 << (n & 7)
    def eoi(self, c):
        if self.isr[c]: self.isr[c] &= self.isr[c] - 1
    def irq(self):
        for i in (0, 1, 2, 3, 4, 5, 6, 7):
            b = 1 << i
            if self.isr[0] & b and i != 2: return None
            if i == 2:
                if self.imr[0] & 4: continue
                for j in range(8):
                    if self.isr[1] >> j & 1: break
                    if self.irr[1] & ~self.imr[1] & 1 << j:
                        self.irr[1] &= ~(1 << j); self.isr[1] |= 1 << j; self.isr[0] |= 4
                        if self.fpga: self.fpga.taken(8 + j)
                        return 0x70 + j
                if self.isr[0] & 4: return None
            elif self.irr[0] & ~self.imr[0] & b:
                self.irr[0] &= ~b; self.isr[0] |= b
                return 8 + i
        return None

    def poll(self, t):
        d = self.pit[0][0] / self.PIT
        if t - self.tick >= d:
            self.tick = self.tick + d if t - self.tick < 0.2 else t
            self.raise_irq(0)
        while self.keys and self.keys[0][0] <= t:
            _, sc, ch = self.keys.pop(0); self.e.keys.append(sc << 8 | ch); self.kb += [sc, sc | 0x80]; self.raise_irq(1)
            self.e.log("key", hex(sc))
        if self.hw: self.hw.poll(t)
        if self.uart: self.uart.poll()

    beep = None
    def speaker(self, on):
        """The PC speaker: timer 2 gives the pitch, bits 0 and 1 of port 61h switch it on. Only logged so far."""
        t = self.e.now()
        if on and not self.beep: self.beep = t, self.PIT / self.pit[2][0]
        elif not on and self.beep: self.e.log("BEEP %.0f Hz, %.0f ms" % (self.beep[1], (t - self.beep[0]) * 1000)); self.beep = None

    def kbd_read(self):
        if self.kb: self.kblast = self.kb.popleft()
        if self.kb: self.raise_irq(1)
        return self.kblast

    # ---- port hooks
    def note(self, d, port, size, v):
        ip = self.e.where(); k = (d, port, size)
        s = self.stats.setdefault(k, [0, collections.Counter(), collections.Counter()]); s[0] += 1
        if len(s[1]) < 64 or ip in s[1]: s[1][ip] += 1
        if len(s[2]) < 64 or v in s[2]: s[2][v] += 1
        if port < 0x100 or 0x3C0 <= port < 0x3E0: return
        x = (d, port, size, v, ip)
        if x == self.last: self.rep += 1; return
        if self.rep: self.log.write("            ... repeated %d more\n" % self.rep)
        self.last = x; self.rep = 0; self.lines += 1
        if self.lines < 400000: self.log.write("%9.4f %s %04X %d %0*X @%s\n" % (self.e.now(), d, port, size, size * 2, v, ip))

    def on_in(self, uc, port, size, _):
        try: v = self.rd(port, size)
        except Exception as e: self.fault = e; uc.emu_stop(); v = 0
        self.note("R", port, size, v)
        return v

    def on_out(self, uc, port, size, v, _):
        self.note("W", port, size, v)
        try: self.wr(port, size, v)
        except Exception as e: self.fault = e; uc.emu_stop()

    def rd(self, p, size):
        if self.hw and self.hw.owns(p): return self.hw.read(p, size)
        if size > 1: return self.rd(p, 1) | self.rd(p + 1, 1) << 8
        if 0x3B0 <= p < 0x3E0 and p != 0x3BC: return self.e.vga.port_in(p)
        if p in (0x21, 0xA1): return self.imr[p >> 7]
        if p in (0x20, 0xA0): c = p >> 7; return self.isr[c] if self.rdisr[c] else self.irr[c]
        if 0x40 <= p <= 0x42:
            c = self.pit[p - 0x40]
            if c[3] is None or c[3] == []:
                n = c[0] - int(time.perf_counter() * self.PIT * (2 if c[4] in (3, 7) else 1)) % c[0]
                c[3] = [n & 255, n >> 8 & 255] if c[1] != 1 and c[1] != 2 else [n >> (8 if c[1] == 2 else 0) & 255]
            return c[3].pop(0)
        if p == 0x60: return self.kbd_read()
        if p == 0x64: return 0x14 | bool(self.kb)
        if p == 0x61: self.p61 ^= 0x10; return self.p61 | (0x20 if time.perf_counter() * 1000 % 2 > 1 else 0)
        if p == 0x71:
            t = time.localtime(); b = lambda v: v // 10 * 16 + v % 10
            return {0: b(t.tm_sec), 2: b(t.tm_min), 4: b(t.tm_hour), 7: b(t.tm_mday), 8: b(t.tm_mon), 9: b(t.tm_year % 100), 0x0A: 0x26, 0x0B: 2, 0x0D: 0x80, 0x10: 0x40, 0x14: 0x21}.get(self.cmos, 0)
        if self.fpga and p in (0xC8, 0xCA, 0xD0): self.fpga.dma_sync()
        if p == 0xD0: v = self.dtc; self.dtc = 0; return v
        if p in (0xC0, 0xC2, 0xC4, 0xC6, 0xC8, 0xCA, 0xCC, 0xCE):
            c = self.dma[(p - 0xC0) >> 2]; i = (p >> 1 & 1); v = c[2 + i] >> (8 if self.dff else 0) & 255; self.dff ^= 1; return v
        if self.uart and 0x2F8 <= p < 0x300: return self.uart.rd(p & 7)
        if p in (0x3FD, 0x2FD): return 0x60
        if p in (0x3FE, 0x2FE): return 0xB0
        if p in (0x3FA, 0x2FA): return 1
        if 0x3F8 <= p < 0x400 or 0x2F8 <= p < 0x300: return 0
        return 0xFF

    def wr(self, p, size, v):
        if self.hw and self.hw.owns(p): return self.hw.write(p, size, v)
        if size > 1: self.wr(p, 1, v & 255); return self.wr(p + 1, 1, v >> 8 & 255)
        if 0x3B0 <= p < 0x3E0 and p != 0x3BC: self.e.vga.port_out(p, v)
        elif p in (0x20, 0xA0):
            c = p >> 7
            if v & 0x18 == 8: self.rdisr[c] = v & 1 if v & 2 else self.rdisr[c]
            elif v & 0xF8 == 0x20: self.eoi(c)
            elif v & 0xF8 == 0x60: self.isr[c] &= ~(1 << (v & 7))
        elif p in (0x21, 0xA1): self.imr[p >> 7] = v
        elif self.uart and 0x2F8 <= p < 0x300: self.uart.wr(p & 7, v)
        elif p == 0x43:
            if v >> 6 == 3: return
            c = self.pit[v >> 6]
            if v >> 4 & 3: c[1] = v >> 4 & 3; c[4] = v >> 1 & 7; c[2] = 0
            c[3] = None
        elif 0x40 <= p <= 0x42:
            c = self.pit[p - 0x40]
            if c[1] == 3:
                if c[2] == 0: self.lo = v; c[2] = 1
                else: c[0] = (v << 8 | self.lo) or 65536; c[2] = 0; self.e.log("PIT%d reload %d" % (p & 3, c[0])) if p == 0x40 else None
            else: c[0] = (v << 8 if c[1] == 2 else v) or 65536
        elif p == 0x60: self.kb.append(0xFA)          # keyboard acknowledges every command byte
        elif p == 0x61: self.speaker(v & 3 == 3); self.p61 = v & 15
        elif p == 0x70: self.cmos = v & 127
        elif p == 0xD8: self.dff = 0
        elif p == 0xD4: self.dmask = self.dmask & ~(1 << (v & 3)) | (v >> 2 & 1) << (v & 3); self.fpga and v & 3 == 2 and self.fpga.dma_mask(v >> 2 & 1)
        elif p == 0xD6: self.dmode[v & 3] = v
        elif p in (0x89, 0x8A, 0x8B, 0x8F): self.page[p] = v
        elif 0xC0 <= p <= 0xCE and not p & 1:
            c = self.dma[(p - 0xC0) >> 2]; i = p >> 1 & 1
            c[i] = c[i] & 0xFF | v << 8 if self.dff else c[i] & 0xFF00 | v
            c[2 + i] = c[i]; self.dff ^= 1

    def dma6_write(self, words16):
        """Device -> memory on channel 6; returns how many words were taken."""
        if self.dmask & 4: return 0
        c = self.dma[2]; n = min(len(words16), c[3] + 1)
        a = (self.page.get(0x89, 0) & 0xFE) << 16 | c[2] << 1
        self.e.uc.mem_write(a, struct.pack("<%dH" % n, *words16[:n]))
        c[2] = c[2] + n & 0xFFFF; c[3] -= n
        if c[3] < 0: c[3] = 0xFFFF; self.dtc |= 4; self.dmask |= 4
        return n

    def report(self):
        if self.rep: self.log.write("            ... repeated %d more\n" % self.rep)
        self.log.close()
        with open(os.path.join(self.e.out, "ports_summary.txt"), "w") as f:
            for k in sorted(self.stats, key=lambda k: (k[1], k[0])):
                n, ips, vs = self.stats[k]
                f.write("%s %04X x%d n=%-7d values %s | from %s\n" % (k[0], k[1], k[2], n, " ".join("%X:%d" % x for x in vs.most_common(6)), " ".join("%s:%d" % x for x in ips.most_common(4))))
