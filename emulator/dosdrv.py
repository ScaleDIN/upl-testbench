"""DOS character device drivers (.SYS) for upl_emu.py --basic: loads R&S's own files, runs their code and passes them requests as DOS does."""
import os, struct

SEG, TOP = 0x0100, 0x0700                       # the drivers go from here up to TOP; TOP:0 = request block, stack above it
INIT, IOCTL_IN, READ, PEEK, IN_READY, IN_FLUSH, WRITE, OUT_READY, IOCTL_OUT = 0, 3, 4, 5, 6, 7, 8, 10, 12
BUSY, ERROR = 0x200, 0x8000


class Device(str):
    """One device of a driver. A str, because upl_emu.py marks device handles with strings."""
    def __new__(cls, name, *_): return str.__new__(cls, name)
    def __init__(self, name, emu, seg, off, attr, strat, intr): self.e, self.seg, self.off, self.attr, self.strat, self.intr, self.raw = emu, seg, off, attr, strat, intr, False
    def request(self, cmd, body=b""):
        q = TOP * 16; self.e.put(q, struct.pack("<BBBH8x", 13 + len(body), 0, cmd, 0) + body)
        for a in (self.strat, self.intr): self.e.guest_call(self.seg, a, es=TOP, bx=0)
        return self.e.r16(q + 3)
    def transfer(self, cmd, seg, off, n):
        """Returns status and how many bytes went."""
        s = self.request(cmd, struct.pack("<BHHHHI", 0, off, seg, n, 0, 0)); return s, self.e.r16(TOP * 16 + 0x12)
    def read(self, seg, off, n):
        if self.raw: return self.transfer(READ, seg, off, n)[1]
        for i in range(n):                      # like DOS: character by character, up to a carriage return
            s, k = self.transfer(READ, seg, off + i, 1)
            if s & ERROR or not k: return i
            c = self.e.m(seg * 16 + off + i, 1)[0]
            if self == "CON": self.e.con_put(c)
            if c == 13:
                if self != "CON" or i + 1 == n: return i + 1
                self.e.put(seg * 16 + off + i + 1, b"\n"); self.e.con_put(10); return i + 2
        return n
    def info(self): return 0x80 | self.attr & 0x4000 | self.attr & 15 | (0x20 if self.raw else 0) | 0x40


def load(emu, lines):
    """lines: what stands after DEVICE= in CONFIG.SYS. Returns {name: Device}."""
    seg, found = SEG, {}
    for line in lines:
        d = open(emu.host(line.split()[0]), "rb").read(); emu.put(seg * 16, d); off, new = 0, []
        while True:
            nxt, _, attr, st, it = struct.unpack_from("<5H", d, off); name = d[off + 10:off + 18].decode("ascii").strip()
            new.append(Device(name, emu, seg, off, attr, st, it))
            if nxt == 0xFFFF: break
            off = nxt
        arg = TOP * 16 + 0x40; emu.put(arg, line.encode() + b"\r\n\0"); end = 0
        for x in new:                           # DOS initialises every device of a file
            s = x.request(INIT, struct.pack("<BHHHHB", 0, 0, TOP, 0x40, TOP, 0)); o, g = struct.unpack("<HH", emu.m(TOP * 16 + 0x0E, 4)); end = max(end, g * 16 + o)
            emu.log("driver %s: %s at %04X, status %04X, ends at %05X" % (line, x, seg, s, g * 16 + o))
            if not s & ERROR: found[str(x)] = x
        seg = max(end, seg * 16 + len(d)) + 15 >> 4
        if seg > TOP: raise RuntimeError("no room for driver " + line)
    return found
