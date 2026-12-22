"""Chooses which FPGA header pin carries which signal, for short tracks, and writes header_use.py. Run by hand when positions change (needs scipy).
Cost = way from the level shifter's pin to the header pin round the other headers' pins (no track fits between pins 1.27 mm apart)."""
import heapq, math, os, sys
EXPO = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0; OUT = sys.argv[2] if len(sys.argv) > 2 else "header_use.py"
if not os.path.exists("header_use.py"): open("header_use.py", "w").write("USE = {}\n")
import numpy as np
from scipy.optimize import linear_sum_assignment
from design import C, HDR, SIGNALS
from olimex_pins import EXT
from place import *
G = 0.635; NX, NY = int(145 / G), int(173 / G); wall = np.zeros((NX, NY), bool); cell = lambda x, y: (round(x / G), round(y / G))
hp = {(e, k): ext_pin(e, k) for e in HDR.values() for k in range(1, 41)}
for x, y in hp.values(): wall[cell(x, y)] = True; wall[round(x / G), int(y / G)] = True; wall[round(x / G), int(y / G) + 1] = True
for x1, y1, x2, y2 in CUTS: wall[int(x1 / G) - 1:int(x2 / G) + 2, int(y1 / G) - 1:int(y2 / G) + 2] = True
Y = {"U1": 26.5, "U3": 42.2, "U4": 56.6, "U8": 71, "U5": 85.4, "U6": 99.8, "U7": 114.2, "U9": 128.6, "U2": 144.3}
src = {"buf_on": (50, 157), "sd_rd": (43, 22)}                                # sd_rd goes to U1 and U2
for u, y in Y.items():
    p = C[u]["pins"]; n = len(p) // 2
    for k, net in p.items():
        if net in SIGNALS and net not in src: i = (2 * n - k) if k > n else k - 1; i = i if k > n else n - 1 - (k - 1); src[net] = (41.5, y + (i - (n - 1) / 2) * 1.27)
def way(start):
    d = np.full((NX, NY), np.inf); s = cell(*start); d[s] = 0; q = [(0, s)]
    while q:
        c, (x, y) = heapq.heappop(q)
        if c > d[x, y]: continue
        if wall[x, y] and (x, y) != s: continue                              # may end on a pin, not go through it
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            X, Y_ = x + dx, y + dy
            if 65 < X < NX - 2 and 2 < Y_ < NY - 2:
                e = c + math.hypot(dx, dy) * G
                if e < d[X, Y_]: d[X, Y_] = e; heapq.heappush(q, (e, (X, Y_)))
    return d
names = sorted(src); slots = [(e, k) for e in HDR.values() for k in sorted(EXT[e])]; M = np.zeros((len(names), len(slots)))
PEN = float(sys.argv[3]) if len(sys.argv) > 3 else 24                   # mm added for the crowded space between EXT3 and EXT1
for i, n in enumerate(names):
    d = way((max(43, src[n][0]), src[n][1]))
    for j, s in enumerate(slots): M[i, j] = (d[cell(*hp[s])] + PEN * (s[0] == "EXT1" or s[0] == "EXT3" and s[1] % 2)) ** EXPO
r, c = linear_sum_assignment(M); use = {slots[j]: names[i] for i, j in zip(r, c)}
with open(OUT, "w", newline="\n") as f:
    f.write('"""Which signal is on which pin of the FPGA board\'s headers. Made by assign.py."""\nUSE = {\n')
    for e in HDR.values(): f.write("    " + " ".join('("%s", %d): "%s",' % (e, k, use[e, k]) for k in sorted(EXT[e]) if (e, k) in use) + "\n")
    f.write("}\n")
print(len(names), "signals, longest way %.0f mm, sum %.0f mm" % (max(M[i, j] ** (1 / EXPO) for i, j in zip(r, c)), sum(M[i, j] ** (1 / EXPO) for i, j in zip(r, c))))
