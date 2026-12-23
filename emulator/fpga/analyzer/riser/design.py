"""The riser with two test headers: parts, connections and places. Everything else is made from this by ../boards.sh.
Seen from the front: the face towards the CPU board's left edge. The upper edge goes into the CPU board's slot, the lower one into the Digital
Board's. The slots face each other, so row B is in front at the upper edge and behind at the lower one, and pin 1 is on the right at both."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from signals import HEADER, SLOT, BIT
_g = globals().get; HEADS, LIB = _g("HEADS", "AB"), _g("LIB", "riser")      # ../riser_a runs this file with other values
NAME, TITLE = "upl_" + LIB, _g("TITLE", "UPL ISA riser with test headers for the logic analyzer")
W, H, LAYERS = 134.5, 23.2, _g("LAYERS", 6); TRACK, VIA, DRILL, GAP = 0.15, 0.5, 0.3, 0.15
V5, V33, GND = "+5V", "+3V3", "GND"; FLAGS = ()
C, P = {}, {}                            # parts; places: x, y, angle
def part(ref, sym, value, fp, pins, place): C[ref] = dict(sym=sym, value=value, fp=fp, pins=pins); P[ref] = place
A, B, Cc, D = (SLOT[k] for k in "ABCD")
slot = {"%s%d" % (r, i + 1): n for r in "ABCD" for i, n in enumerate(SLOT[r])}
for p in slot: slot[p] += {"B3": "_1", "B29": "_2", "D16": "_3"}.get(p, "")      # the three +5 V lines meet on the boards, not here
X1 = 131.98                              # contact 1
def col(pin): return int(pin[1:]) + (34 if pin[0] in "CD" else 0)
def x_of(c): return round(X1 - 2.54 * (c - 1), 3)
part("J1", "upl:ISA_Slot_16bit", "to the CPU board", LIB + ":ISA_Edge_top", slot, (X1, 0, 0))
part("J2", "upl:ISA_Slot_16bit", "to the Digital Board", LIB + ":ISA_Edge_bottom", slot, (X1, H, 0))
where = {n: p for p, n in slot.items()}
taps = sorted({n for h in HEADS for n in HEADER[h] if n}, key=lambda n: (col(where[n]), n))
CY = H / 2; HX = {h: x_of(c) for h, c in _g("HEADER_AT", {"A": 39.25, "B": 18.75}).items()}      # middle of each header; the pins stand over the gaps between the lanes on the back
for h, ref in (("A", "J3"), ("B", "J4")):
    if h not in HEADS: continue
    part(ref, "Connector_Generic:Conn_02x20_Odd_Even", "header " + h, LIB + ":Header_2x20_P1.27mm_SMD", {i + 1: "T_" + n if n else GND for i, n in enumerate(HEADER[h])}, (HX[h], CY, 270))

OFF = 0.64                               # the lanes on the back: this far left and right of the contact's middle
# 470 ohm in series with every tapped line, each in the nearest free place on the front
def places():
    power = {col(p) for p, n in slot.items() if n[:3] in ("GND", "+5V")}; half = 12.065 + 0.37 + 0.25 + 0.75       # power has its own copper on the front
    ok = lambda x: 2 < x < W - 2 and all(abs(x - x_of(c) + OFF) > 1.25 for c in power) and all(abs(x - h) > half for h in HX.values())
    return [(round(X1 + 1.27 - 1.27 * k, 3), y) for k in range(108) if ok(X1 + 1.27 - 1.27 * k) for y in (CY - 1.925, CY + 1.925)]
def assign():
    from scipy.optimize import linear_sum_assignment
    pl = places(); d = [[(abs(x - x_of(col(where[n])))) ** 2.5 + (0 if (y < CY) == (where[n][0] in "BD") else 0.4) for x, y in pl] for n in taps]
    return {taps[i]: pl[j] for i, j in zip(*linear_sum_assignment(d))}
_f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "places.json")     # KiCad's Python has no scipy
import json
if __name__ == "__main__": json.dump(assign(), open(_f, "w"), indent=0)
place = json.load(open(_f))
for i, n in enumerate(taps):
    x, y = place[n]; up = y < CY; bus_up = where[n][0] in "BD"
    part("R%d" % (i + 1), "Device:R", "470", LIB + ":R_0603_tight", {1: n, 2: "T_" + n}, (x, y, 270 if bus_up else 90))

# Every line: contact in front - short piece - via - lane on the back - contact behind. B and D: via at the top. A and C: at the bottom.
LANES, VIAS = [], []                     # (net, layer, x1, y1, x2, y2, width), (net, x, y)
VY = 7.95
for pin, n in slot.items():
    x = x_of(col(pin)); power = n[:3] in ("GND", "+5V"); w = 0.4 if power else 0.3 if n in ("-5V", "-15V", "+12V") else 0.25; up = pin[0] in "BD"; assert up or not power
    a = x - OFF if up else x + OFF; y = VY if up else H - VY; e = 6.5 if up else H - 6.5
    LANES += [(n, 0, a, e, a, y, 0.4), (n, LAYERS - 1, a, y, a, H - e, w)]; VIAS += [(n, a, y)]
    if power: LANES += [(n, 0, a, e, a, H - VY - 0.45, 1.0), (n, 0, a, CY, a, H - VY, 0.4)]; VIAS += [(n, a, y_) for y_ in (H - VY, CY, VY + 0.8, H - VY - 0.8)]
NETS = {}
for r, c in C.items():
    for k, net in c["pins"].items():
        if net: NETS.setdefault(net, []).append((r, str(k)))
key = (48.0, 53.4)                       # the slot's key, from the left
def edge(y, s):                          # one edge from left to right; s = +1: inwards is down
    k1, k2 = key; return [(0, y + 1.5 * s), (1.5, y), (k1 - 1.5, y), (k1, y + 1.5 * s), (k1, y + 6.1 * s), (k1 + 1.5, y + 7.6 * s), (k2 - 1.5, y + 7.6 * s), (k2, y + 6.1 * s), (k2, y + 1.5 * s), (k2 + 1.5, y), (W - 1.5, y), (W, y + 1.5 * s)]
OUTLINE = edge(0, 1) + edge(H, -1)[::-1]
FILL = (0.6, 7.95, W - 0.6, H - 7.95)    # ground on all layers, not between the contacts
TEXT = _g("TEXT") or [("UP=CPU", 108.6, 11.6, 0.9, 90), ("UP=CPU", 7.0, 11.6, 0.9, 90), ("<A", 55.3, 11.6, 1.2, 0), ("B>", 59.9, 11.6, 1.2, 0)]
# for the router: nothing between the contacts, nor near the key
KEEP = [(0, 0, W, 7.4), (0, H - 7.4, W, H), (key[0] - 0.25, 0, key[1] + 0.25, 7.85), (key[0] - 0.25, H - 7.85, key[1] + 0.25, H)]
SHEET = [("Upper edge: the CPU board's slot. Lower edge: the Digital Board's slot. All 98 contacts straight through.", 40, 30), ("Test headers (one cable, on A or on B)", 260, 30), ("470 ohm in series with every tapped line", 40, 200)]; PAPER = "A2"
SCH = {"J1": (90, 105), "J2": (170, 105), "J3": (290, 70), **({"J4": (370, 70)} if "B" in HEADS else {}), **{"R%d" % (i + 1): (50 + i % 16 * 20, 225 + i // 16 * 42) for i in range(len(taps))}}
