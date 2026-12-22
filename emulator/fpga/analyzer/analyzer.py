"""Logic analyzer for the UPL's bus: the Raspberry Pi's side. Wiring, order of switching on and the modes: README.md here.

    python3 analyzer.py check                                 link, SRAM and the level of every line
    python3 analyzer.py record boot.ana --seconds 60          every I/O access, as long as you like (header A)
    python3 analyzer.py wave dma.ana --trigger DRQ6=1         every change of every line, some ms (header A or B)
    python3 analyzer.py show boot.ana                         a recording as text
    python3 analyzer.py report boot.ana                       strobe lengths, DMA halves, how long an interrupt waits
    python3 analyzer.py vcd dma.ana dma.vcd                   for GTKWave or PulseView
    python3 analyzer.py compare boot.ana ports.log            against the emulator's accesses

It never drives the bus. Recording only needs python3-spidev; everything after it also works on a PC."""
import argparse, array, collections, difflib, json, os, re, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from signals import BIT, LINES, STROBES

TICK = 10                                # ns per sample
WORDS, FRAME = 1024, 2 + 7 + 2048 + 1 + 2
LATE = 2                                 # samples: a strobe's record is written this much later than a change's
CYCLES, CHANGES = 0, 1                   # the two ways to record
ALL = (1 << 28) - 1


# ------------------------------------------------------------------ the link
CRC = []
for _i in range(256):
    _c = _i << 8
    for _ in range(8): _c = (_c << 1 ^ (0x1021 if _c & 0x8000 else 0)) & 0xFFFF
    CRC.append(_c)
def crc16(b):
    c = 0xFFFF
    for x in b: c = (c << 8 & 0xFFFF) ^ CRC[c >> 8 ^ x]
    return c


class Spi:
    """/dev/spidev0.0: CE0 is the select line of the FPGA and of its flash chip."""
    def __init__(self, dev="/dev/spidev0.0", mhz=15.6):
        try: import spidev
        except ImportError: sys.exit("spidev is missing:  sudo apt install python3-spidev")
        n = re.search(r"(\d+)\.(\d+)$", dev); self.s = spidev.SpiDev(); self.s.open(int(n[1]), int(n[2])); self.s.mode = 0; self.s.max_speed_hz = int(mhz * 1e6)
    def xfer(self, b): return bytes(self.s.xfer2(list(b)))
    def pause(self, s): time.sleep(s)
    def clock(self): return time.monotonic()


class LinkError(RuntimeError): pass
State = collections.namedtuple("State", "run go compact over lost seq level")


class Analyzer:
    def __init__(self, link):
        self.link = link; self.retries = 0; self.freed = 0; self.seq = None
        self.link.xfer(b"\xB9")          # the flash chip shares these wires: put it to sleep, or it answers too
        self.link.pause(1e-4); self.read()

    def read(self):
        """One frame: state and the next 1024 words, valid or not. Nothing is lost if it fails: words stay until freed."""
        for k in range(8):
            r = self.link.xfer(b"\x05" + bytes(FRAME - 1)); s = r[2:9]
            if s[0] == 0xA5 and s[1] >> 4 == 1 and crc16(r[2:2057]) == r[2058] << 8 | r[2059]: break
            self.retries += 1
        else: raise LinkError("no sensible answer from the analyzer (first bytes: %s)" % r[:9].hex(" "))
        return State(s[1] & 1, s[1] >> 1 & 1, s[1] >> 2 & 1, s[1] >> 3 & 1, s[2], s[3], s[4] | s[5] << 8 | s[6] << 16), r[9:2057]

    def command(self, op, payload=b""):
        """The answer's counter says whether the command was carried out, so that a bad one is sent again and a good one never twice."""
        c = 0xA5 ^ op
        for x in payload: c ^= x
        before = self.settle()[0].seq
        for k in range(8):
            self.link.xfer(bytes((op, c)) + payload); s = self.read()[0]
            if s.seq == before + 1 & 0xFF: return s
            self.retries += 1
        raise LinkError("the analyzer doesn't take command %02X" % op)

    def start(self, way, watch, strobes=0, trigger=None):
        ctl = 1 | way << 1 | (0 if trigger else 4); line, high = trigger or (0, 0)
        return self.command(1, struct.pack("<BIB", ctl, watch | strobes << 28, line | bool(high) << 5))
    def stop(self): return self.command(2)

    def free(self, n): p = struct.pack("<H", n); self.link.xfer(bytes((6, 0xA5 ^ 6 ^ p[0] ^ p[1])) + p)
    def settle(self):
        """Reads, and makes sure that the words taken last time have really been freed: the next frame's counter tells."""
        s, d = self.read()
        while self.freed:
            if s.seq == self.seq + 1 & 0xFF: self.freed = 0
            elif s.seq == self.seq: self.retries += 1; self.free(self.freed); s, d = self.read()
            else: raise LinkError("the analyzer has lost count (%d, not %d): was it reset?" % (s.seq, self.seq))
        return s, d

    def take(self, n_words=WORDS):
        """State and the next words. One frame for each 1024 words. The state's level is what is left after them."""
        s, d = self.settle(); n = min(s.level, WORDS, n_words)
        if n: self.free(n); self.freed = n; self.seq = s.seq
        return s._replace(level=s.level - n), d[:2 * n]


# ------------------------------------------------------------------ recordings
Rec = collections.namedtuple("Rec", "t width lines gap")   # ns since the start (a strobe: its end), strobe length in ns or 0, bit pattern, records lost before this one


def save(path, head, data):
    with open(path, "wb") as f: f.write(json.dumps(head).encode() + b"\n" + data)

def load(path):
    with open(path, "rb") as f: head = json.loads(f.readline()); data = f.read()
    return head, data

def decode(head, data):
    w = array.array("H", data[:len(data) // 2 * 2]); t = 0
    if sys.byteorder == "big": w.byteswap()
    if head["way"] == CYCLES:
        for i in range(0, len(w) - 3, 4):
            r = w[i] | w[i + 1] << 16 | w[i + 2] << 32 | w[i + 3] << 48; t += r >> 28 & 0xFFFFFF; n = r >> 52 & 0x7FF
            yield Rec((t - (LATE if n else 0)) * TICK, n * TICK, r & ALL, r >> 63)
    else:
        i = 0
        while i + 1 < len(w):
            d = w[i + 1] >> 12; v = w[i] | (w[i + 1] & 0xFFF) << 16; i += 2
            if d == 15:
                if i == len(w): break
                d = w[i]; i += 1
            t += d; yield Rec(t * TICK, 0, v, 0)


def strobes(recs):
    """Only the strobes; a gap marked on a change in between moves to the next strobe."""
    gap = 0
    for r in recs:
        gap |= r.gap
        if r.width: yield r._replace(gap=gap); gap = 0


Access = collections.namedtuple("Access", "t kind port size value width lines gap")
class View:
    """What the bits of a recording mean."""
    def __init__(self, head): self.h = head["header"]; self.b = BIT[self.h]; self.names = LINES[self.h]
    def bit(self, v, n): return v >> self.b[n] & 1
    def num(self, v, names): return sum(self.bit(v, n) << i for i, n in names)
    def text(self, v): return " ".join(n for c, n in sorted(self.names.items()) if not n.startswith(("SD", "SA", "LA")) and (v >> c & 1) != n.endswith("#"))
    def access(self, r):
        """Header A: a strobe as an I/O access. Only 7 address lines are recorded: 'port' is right for SERPA and PERIF2 (x390h, x392h), None for others."""
        v = r.lines; b = lambda n: self.bit(v, n); d = self.num(v, [(i, "SD%d" % i) for i in range(16)])
        wr = not b("IOW#")
        if not b("DACK6#"): return Access(r.t, "D", b("SA1") << 1, 2, d, r.width, v, r.gap)
        serpa = b("SA9") and not b("SA6") and (b("SA14") or not b("IOCS16#")); port = None
        if serpa: port = 0x390 | b("SA14") << 14 | b("SA13") << 13 | b("SA12") << 12 | b("SA11") << 11 | b("SA1") << 1
        size = 1 if b("IOCS16#") else 2
        return Access(r.t, "W" if wr else "R", port, size, d if size == 2 else d & 0xFF, r.width, v, r.gap)
    def accesses(self, recs): return [self.access(r) for r in strobes(recs)]


# ------------------------------------------------------------------ what the recordings say
def show(head, recs, out=print, limit=0):
    v = View(head); last = 0
    for i, r in enumerate(recs):
        if limit and i >= limit: out("..."); break
        if r.gap: out("---------------- records lost here, times after this are still right unless the gap was over 0.16 s")
        s = "%14.3f us %+10.3f " % (r.t / 1000, (r.t - last) / 1000); last = r.t
        if r.width and v.h == "A":
            a = v.access(r); p = "DMA %s half " % ("high" if a.port else "low ") if a.kind == "D" else "%s %s" % ({"R": "read ", "W": "write"}[a.kind], "%04Xh" % a.port if a.port else "other")
            out(s + "%s %-*s  %4d ns  %s" % (p, 4, ("%04X" if a.size == 2 else "%02X") % a.value, a.width, v.text(r.lines & ~sum(1 << c for c in STROBES[:2]) | sum(1 << c for c in STROBES[:2]))))
        elif r.width:
            out(s + "strobe %4d ns  A19-16=%X A0=%d D3-0=%X  %s" % (r.width, v.num(r.lines, [(i, "SA%d" % (16 + i)) for i in range(4)]), v.bit(r.lines, "SA0"), v.num(r.lines, [(i, "SD%d" % i) for i in range(4)]), v.text(r.lines)))
        else: out(s + ("change  " if head["way"] == CYCLES else "") + ("D=%04X " % v.num(r.lines, [(i, "SD%d" % i) for i in range(16)]) if v.h == "A" else "") + v.text(r.lines))


def spread(x): x = sorted(x); return "%d, shortest %d, half under %d, longest %d" % (len(x), x[0], x[len(x) // 2], x[-1]) if x else "none"

def report(head, recs, out=print):
    v = View(head); span = recs[-1].t / 1e6 if recs else 0
    out("%d records in %.3f ms, %d gap(s)" % (len(recs), span, sum(r.gap for r in recs)))
    if head["way"] == CHANGES: return edges(head, recs, out)
    if v.h != "A":
        for n in ("IOR#", "IOW#", "SMEMR#", "SMEMW#"): out("%-7s strobes, ns: %s" % (n, spread([r.width for r in recs if r.width and not v.bit(r.lines, n)])))
        return
    acc = v.accesses(recs)
    for k, n in (("R", "reads"), ("W", "writes"), ("D", "DMA reads")):
        for size, what in ((2, "16-bit"), (1, "8-bit")):
            x = [a.width for a in acc if a.kind == k and a.size == size]
            if x: out("%s %s, strobe in ns: %s" % (what, n, spread(x)))
    rest = [b.t - b.width - a.t for a, b in zip(acc, acc[1:]) if not b.gap]; out("rest between strobes, ns: %s" % spread(rest))
    dma = [a for a in acc if a.kind == "D"]
    if dma:
        runs = []; n = 0                                    # consecutive DMA cycles
        for a in acc:
            if a.kind == "D": n += 1
            elif n: runs.append(n); n = 0
        first = dma[0].port; alt = sum(a.port != b.port for a, b in zip(dma, dma[1:])) / max(1, len(dma) - 1)
        out("DMA: %d words; SA1 is %d at the first one and changes at %.1f %% of the next ones" % (len(dma), first >> 1, 100 * alt))
        out("DMA: words without another access in between: %s" % spread(runs + ([n] if n else [])))
    # DRQ6 = IRQ10: one pin. A rise answered by DACK6 is a DMA request, any other an interrupt.
    irq, req, fall, up = [], [], [], None; q = v.b["DRQ6"]; prev = None; lastdma = None
    for r in recs:
        if r.gap: up = prev = None
        now = r.lines >> q & 1
        if not r.width and prev is not None and now != prev:
            if now: up = r.t
            elif lastdma is not None: fall.append(r.t - lastdma); lastdma = None
        if not r.width: prev = now
        if r.width:
            a = v.access(r)
            if a.kind == "D": lastdma = r.t - r.width
            if up is not None: (req if a.kind == "D" else irq).append(r.t - r.width - up); up = None
    out("DRQ6/IRQ10 rises, then an ordinary access, after ns: %s" % spread(irq)); out("DRQ6/IRQ10 rises, then a DMA read, after ns: %s" % spread(req))
    out("DRQ6 falls after the start of the last DMA strobe, ns: %s" % spread(fall))


def edges(head, recs, out=print):
    """Changes mode: how long each line stays low and high."""
    v = View(head); last, low, high, prev = {}, collections.defaultdict(list), collections.defaultdict(list), None
    for r in recs:
        if prev is not None:
            for c in range(28):
                if (r.lines ^ prev) >> c & 1:
                    if c in last: (high if prev >> c & 1 else low)[c].append(r.t - last[c])
                    last[c] = r.t
        prev = r.lines
    for c, n in sorted(v.names.items(), key=lambda x: x[1]): out("%-9s low ns: %-52s high ns: %s" % (n, spread(low[c]), spread(high[c])))


def vcd(head, recs, path):
    v = View(head); ids = {c: chr(33 + c) for c in range(28)}; prev = None; extra = "~"
    with open(path, "w") as f:
        f.write("$timescale 1ns $end\n$scope module upl $end\n" + "".join("$var wire 1 %s %s $end\n" % (ids[c], n) for c, n in v.names.items()) + "$upscope $end\n$enddefinitions $end\n")
        for r in recs:
            ch = [c for c in range(28) if prev is None or (r.lines ^ prev) >> c & 1]; prev = r.lines
            if ch: f.write("#%d\n%s\n" % (r.t, "\n".join("%d%s" % (r.lines >> c & 1, ids[c]) for c in ch)))


def read_log(path):
    """The emulator's ports.log: SERPA and PERIF2 accesses, as (kind, port, size, value), with DMA left out."""
    out = []
    for l in open(path):
        m = re.match(r"\s*[\d.]+ ([RW]) ([0-9A-Fa-f]+) (\d) ([0-9A-Fa-f]+)", l)
        if m:
            p = int(m[2], 16); keep = p < 0x10000 and p & 0x7F0 == 0x390
            if keep: out.append((m[1], p, int(m[3]), int(m[4], 16)))
        else:
            m = re.search(r"repeated (\d+) more", l)
            if m and out and keep: out += [out[-1]] * int(m[1])
    return out

def tokens(acc):
    """Order, address, size and written values; not the values read, which are measurements. A register polled again and again counts once."""
    t = []
    for k, p, size, v in acc:
        x = "%s %04X %d%s" % (k, p, 1 if p & 0x4000 else size, " %04X" % v if k == "W" else "")
        if not t or t[-1] != x or k == "W": t.append(x)
    return t

def compare(head, recs, log, out=print, most=20):
    v = View(head)
    if v.h != "A" or head["way"] != CYCLES: sys.exit("compare needs a recording made with 'record' on header A")
    mine = tokens([(a.kind, a.port, a.size, a.value) for a in v.accesses(recs) if a.port is not None and a.kind != "D"]); his = tokens(read_log(log))
    n = 0                                               # the equal start first: difflib is slow on long lists
    while n < min(len(mine), len(his)) and mine[n] == his[n]: n += 1
    out("%d accesses recorded, %d in the emulator's log (polling counted once). The first %d are the same." % (len(mine), len(his), n))
    if n == len(mine) == len(his): return True
    a, b = his[n:n + 4000], mine[n:n + 4000]; k = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal": continue
        k += 1
        if k > most: out("... and more"); break
        out("at %d: emulator: %s | UPL: %s" % (n + i1, ", ".join(a[i1:i2][:6]) or "-", ", ".join(b[j1:j2][:6]) or "-"))
    return False


# ------------------------------------------------------------------ recording
def trigger_arg(s, header):
    m = re.fullmatch(r"(\w+#?)=([01])", s)
    if not m: sys.exit("--trigger wants LINE=LEVEL, for example DRQ6=1 or SMEMR#=0")
    n = m[1] if m[1] in BIT[header] else m[1] + "#"
    if n not in BIT[header]: sys.exit("header %s has no line %s. It has: %s" % (header, m[1], " ".join(sorted(BIT[header]))))
    return BIT[header][n], int(m[2])

def names_arg(s, header):
    v = 0
    for n in s.replace(",", " ").split(): v |= 1 << trigger_arg(n + "=0", header)[0]
    return v

def record(an, header, way, watch, trigger, seconds, out=print, stop=lambda: False, start=lambda: None):
    """Returns (head, data). cycles: until the time is over or Ctrl-C; changes: until the SRAM is full."""
    strobes = 0 if way == CHANGES else 3 if header == "A" else 15
    an.start(way, watch, strobes, trigger); start(); data = bytearray(); t0 = an.link.clock(); told = False; most = 0; s = None
    try:
        while not stop():
            s, d = an.take(); data += d; most = max(most, s.level + len(d) // 2)
            if s.go and not told and trigger: out("triggered"); told = True
            if not s.run or (seconds and an.link.clock() - t0 > seconds): break
            if len(d) < 2 * WORDS: an.link.pause(0.002)
    except KeyboardInterrupt: out("stopped")
    s = an.stop()
    while s.level:
        s, d = an.take(); data += d
    if not data: out("Nothing recorded." + (" The trigger never came." if trigger else ""))
    if s.lost and way == CYCLES: out("%s%d records were lost: the Pi was too slow. The places are marked." % ("at least " if s.lost == 255 else "", s.lost))
    if an.retries: out("%d transfers had to be repeated: shorten the SPI wires or use a lower --mhz" % an.retries)
    return dict(format=1, header=header, way=way, tick_ns=TICK, watch=watch, lost=s.lost, fullest_words=most), bytes(data)


def check(an, header, out=print, stop=lambda: False):
    """The link, and every line's level and whether it moves."""
    for i in range(50): an.read()
    out("The link works%s." % (", %d of 50 transfers had to be repeated" % an.retries if an.retries else ": 50 transfers without an error"))
    h, d = record(an, header, CHANGES, ALL, None, 0.5, lambda *x: None, stop); recs = list(decode(h, d)); v = View(h)
    if not recs: out("But it records nothing."); return False
    moved = 0; lev = recs[0].lines; n = collections.Counter()
    for a, b in zip(recs, recs[1:]):
        x = a.lines ^ b.lines; moved |= x
        for c in range(28): n[c] += x >> c & 1
    out("Header %s, watched for %.3f ms:" % (header, recs[-1].t / 1e6))
    for p, c in sorted(((n_, c) for c, n_ in v.names.items())): out("  IO%02d %-9s %s" % (c, p, "moves, %d times" % n[c] if moved >> c & 1 else "stays %s" % ("high" if lev >> c & 1 else "low")))
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = ap.add_subparsers(dest="cmd", required=True)
    def hw(p):
        p.add_argument("--dev", default="/dev/spidev0.0"); p.add_argument("--mhz", type=float, default=15.6, help="SPI clock (default 15.6)"); p.add_argument("--header", choices="AB", default="A", help="which of the riser's headers the cable is on")
    p = sp.add_parser("check"); hw(p)
    p = sp.add_parser("record"); hw(p); p.add_argument("file"); p.add_argument("--seconds", type=float, default=0, help="0 = until Ctrl-C"); p.add_argument("--trigger", default=""); p.add_argument("--watch", default="", help="lines whose changes are recorded besides the strobes")
    p = sp.add_parser("wave"); hw(p); p.add_argument("file"); p.add_argument("--trigger", default=""); p.add_argument("--ignore", default="", help="lines whose changes alone make no record, such as BCLK: then more time fits"); p.add_argument("--seconds", type=float, default=0, help="give up after this time")
    p = sp.add_parser("show"); p.add_argument("file"); p.add_argument("--limit", type=int, default=0)
    p = sp.add_parser("report"); p.add_argument("file")
    p = sp.add_parser("vcd"); p.add_argument("file"); p.add_argument("out")
    p = sp.add_parser("compare"); p.add_argument("file"); p.add_argument("log")
    a = ap.parse_args()
    if a.cmd in ("check", "record", "wave"):
        try:
            an = Analyzer(Spi(a.dev, a.mhz))
            if a.cmd == "check": return 0 if check(an, a.header) else 1
            trig = trigger_arg(a.trigger, a.header) if a.trigger else None
            if a.cmd == "record": way, watch = CYCLES, names_arg(a.watch or ("DRQ6 DACK6" if a.header == "A" else "IRQ3 IRQ9 DRQ6 DACK6 RESETDRV REFRESH"), a.header)
            else: way, watch = CHANGES, ALL & ~names_arg(a.ignore, a.header)
            print("Recording. Ctrl-C stops."); h, d = record(an, a.header, way, watch, trig, a.seconds); save(a.file, h, d); print("%s: %d bytes" % (a.file, len(d))); report(h, list(decode(h, d)))
        except LinkError as e: sys.exit("%s.\nIs the FPGA board on and loaded (load.sh)? Check the wires." % e)
        return 0
    h, d = load(a.file); recs = list(decode(h, d))
    if a.cmd == "show": show(h, recs, limit=a.limit)
    elif a.cmd == "report": report(h, recs)
    elif a.cmd == "vcd": vcd(h, recs, a.out)
    elif a.cmd == "compare": return 0 if compare(h, recs, a.log) else 1
    return 0


if __name__ == "__main__":
    try: sys.exit(main())
    except BrokenPipeError: pass
