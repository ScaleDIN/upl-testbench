"""Small TMS320C3x lister for the UPL's DSP images: c3xdis.py FILE.OUT [START END] (hex, load addresses;
the loader block at 100000h is shown at its run address 0). Not every opcode; unknown words print as .word"""
import re, struct, sys
G = "ABSF ABSI ADDC ADDF ADDI AND ANDN ASH CMPF CMPI FIX FLOAT IDLE LDE LDF LDFI LDI LDII LDM LSH MPYF MPYI NEGB NEGF NEGI NOP NORM NOT POP POPF PUSH PUSHF OR LOPWR RND ROL ROLC ROR RORC RPTS STF STFI STI STII SIGI SUBB SUBC SUBF SUBI SUBRB SUBRF SUBRI TSTB XOR IACK".split()
G = dict(enumerate(G))
RN = ["R%d" % i for i in range(8)] + ["AR%d" % i for i in range(8)] + "DP IR0 IR1 BK SP ST IE IF IOF RS RE RC".split() + ["?"] * 4
CC = {0: "", 1: "LO", 2: "LS", 3: "HI", 4: "HS", 5: "EQ", 6: "NE", 7: "LT", 8: "LE", 9: "GT", 10: "GE"}
def ind(b, d=None):
    m, a = b >> 3 & 31, RN[8 + (b & 7)]; k = "(IR0)" if 8 <= m < 16 else "(IR1)" if 16 <= m < 24 else "(%s)" % ("1" if d is None else d)
    if m == 24: return "*" + a
    if m == 25: return "*%s++(IR0)B" % a
    if m > 25: return "?mod%d" % m
    return ["*+%s%s", "*-%s%s", "*++%s%s", "*--%s%s", "*%s++%s", "*%s--%s", "*%s++%s%%", "*%s--%s%%"][m & 7] % (a, k)
def src(w):
    g, s = w >> 21 & 3, w & 0xFFFF
    if g == 0: return RN[s & 31]
    if g == 1: return "@%04X" % s
    if g == 2: return ind(s >> 8, s & 255)
    return "#%X" % s
def dis(w, pc):
    t = w >> 29
    if t == 0:
        n = G.get(w >> 23); d = RN[w >> 16 & 31]
        if n is None: return ".word"
        if n in ("POP", "PUSH", "POPF", "PUSHF"): return "%s %s" % (n, d)
        if n in ("STI", "STF", "STFI", "STII"): return "%s %s,%s" % (n, d, src(w))
        return "%s %s,%s" % (n, src(w), d) if n not in ("NOP", "RPTS", "IDLE") else n + " " + src(w)
    if t == 1:
        n = "ADDC3 ADDF3 ADDI3 AND3 ANDN3 ASH3 CMPF3 CMPI3 LSH3 MPYF3 MPYI3 OR3 SUBB3 SUBF3 SUBI3 TSTB3 XOR3".split(); o = w >> 23 & 63; g = w >> 21 & 3
        a = ind(w >> 8 & 255) if g & 2 else RN[w >> 8 & 31]; b = ind(w & 255) if g & 1 else RN[w & 31]
        return "%s %s,%s,%s" % (n[o] if o < len(n) else "?3", b, a, RN[w >> 16 & 31])
    if t == 2: return "%s%s %s,%s" % ("LDI" if w >> 28 & 1 else "LDF", CC.get(w >> 23 & 31, "c%d" % (w >> 23 & 31)), src(w), RN[w >> 16 & 31])
    o = w >> 24; c = CC.get(w >> 16 & 31, "c%d" % (w >> 16 & 31)); s = w & 0xFFFF; s -= (s & 0x8000) << 1
    if o in (0x60, 0x61, 0x62, 0x64): return "%s %06X" % ({0x60: "BR", 0x61: "BRD", 0x62: "CALL", 0x64: "RPTB"}[o], w & 0xFFFFFF)
    if o in (0x68, 0x6A, 0x70, 0x72):
        dl = w >> 21 & 1; n = "CALL" if o & 0x10 else "B"
        return "%s%s%s %s" % (n, c, "D" if dl else "", RN[s & 31] if not o & 2 else "%06X" % (pc + s + (3 if dl else 1) & 0xFFFFFF))
    if o & 0xFC in (0x6C, ) or o in (0x6E, 0x6F): return "DB%s AR%d %06X" % (c, w >> 22 & 7, pc + s + (3 if w >> 21 & 1 else 1) & 0xFFFFFF)
    if o == 0x78: return ("RETS" if w >> 23 & 1 else "RETI") + c
    if t >= 4: return "par %08X  %s | %s" % (w, ind(w >> 8 & 255), ind(w & 255))
    return ".word"
def load(fn):
    d = open(fn, "rb").read(); ns, = struct.unpack_from("<H", d, 2); oh, = struct.unpack_from("<H", d, 16); m = {}
    for i in range(ns):
        n, pa, va, sz, sc = struct.unpack_from("<8sIIII", d, 20 + oh + 40 * i)
        if sc:
            for k in range(sz): m[(va + k) & (0xFFFFF if va & 0xF00000 == 0x100000 else 0xFFFFFF)] = struct.unpack_from("<I", d, sc + 4 * k)[0]
    return m
def syms(fn, pre):
    return {int(b, 16): a[len(pre):] for a, b in re.findall(r"#define\s+(\w+)\s+0x(\w+)L", open(fn, encoding="latin1").read()) if a.startswith(pre)}
if __name__ == "__main__":
    m = load(sys.argv[1]); a, b = [int(x, 16) for x in sys.argv[2:4]]; S = syms(*sys.argv[4:6]) if len(sys.argv) > 5 else {}
    for p in range(a, b):
        if p in m: 
            t = dis(m[p], p); q = re.search(r"\b([0-9A-F]{6})$", t); q = q and S.get(int(q[1], 16))
            print("%s%06X %08X %s%s" % (S[p] + ":\n" if p in S else "", p, m[p], t, "   ; " + q if q else ""))
