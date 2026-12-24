"""Makes the two boards (filter = box A, notch = box B) as KiCad 10 projects. build.sh calls the steps:
    boards.py BOARD lib|sch|check     any Python
    boards.py BOARD pcb           KiCad's own Python
Everything is in mm. Board coordinates start at the top left corner; inputs are on the left, outputs on the right."""
import collections, json, math, os, sys, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "..", "..", "emulator", "fpga", "adapter"))
from sexp import parse, dump, get, un, q

SHARE = os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad")
NS = uuid.UUID("0d3a5b62-7a35-4b0c-9a0e-6f1b1a7f1008")
XLR_IN = ("Connector_Audio:NC3FAAH1", "Connector_Audio:Jack_XLR_Neutrik_NC3FAAH1_Horizontal", "NC3FAAH1")
XLR_OUT = ("Connector_Audio:NC3MAAH-1", "Connector_Audio:Jack_XLR_Neutrik_NC3MAAH-1_Horizontal", "NC3MAAH-1")
RES = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"
BIG = "Capacitor_THT:C_Rect_L31.5mm_W15.0mm_P27.50mm_MKS4"
FILM, COIL = "thd:C_Film_L18_W9_P5_P10_P15", "thd:L_AirCore_D57_flat"
PAD, HOLE = "TestPoint:TestPoint_THTPad_D3.0mm_Drill1.5mm", "MountingHole:MountingHole_3.2mm_M3"
R = lambda v, s, p: ("Device:R", RES, v, s, p)
C = lambda v, fp, s, p: ("Device:C", fp, v, s, p)
Y = 53.81                       # pin 1 of both XLRs; their centre is then at y = 50


def rail(y, *xs): return [(a, y, b, y) for a, b in zip(xs, xs[1:])]
def drop(x, *ys): return [(x, a, x, b) for a, b in zip(ys, ys[1:])]
def path(net, layer, w, *pts): return [(net, layer, w, *a, *b) for a, b in zip(pts, pts[1:])]


# ref: (symbol, footprint, value, (sheet x, y, turn), (board x, y, turn))
def tank(n, s, xc, cx):
    """One coil with its capacitors: sheet x of the coil, board x of the coil centre, board x of the big capacitor."""
    return {f"L{n}": ("Device:L", COIL, "10 mH", (s, 63.5, 0), (xc, 64, 0)),
            f"C{n}a": C("2.2uF", BIG, (s + 15.24, 63.5, 0), (cx, 19, 0)),
            f"C{n}b": C("270nF", FILM, (s + 30.48, 63.5, 0), (cx + 33, 24.5, 0)),
            f"C{n}c": C("trim", FILM, (s + 45.72, 63.5, 0), (cx + 33, 13, 0))}


def tank_copper(p, m, xc, cx, xm):
    """Top copper: pin 2 side. Bottom copper, right under it: pin 3 side, from xm (where its resistor lands)."""
    b = cx + 33
    return (path(p, "F", 2.5, (xc - 28, 38), (xc - 28, 31), (b, 31)) + path(m, "B", 2.5, (xm, 31), (b + 15, 31))
            + path(p, "F", 2.5, (cx, 19), (cx, 31)) + path(m, "B", 2.5, (cx + 27.5, 19), (cx + 27.5, 31))
            + path(p, "F", 2.5, (b, 13), (b, 24.5), (b, 31)) + path(m, "B", 2.5, (b + 5, 13), (b + 10, 13), (b + 15, 13), (b + 15, 24.5), (b + 15, 31))
            + path(m, "B", 2.5, (b + 5, 24.5), (b + 10, 24.5), (b + 15, 24.5)) + path(m, "B", 2.5, (xc + 28, 31), (xc + 28, 38)))


FILTER = dict(
    name="thd_filter", title="Box A: 1 kHz filter", W=219, H=100,
    parts={"J1": (*XLR_IN, (30.48, 50.8, 0), (12.2, Y, 180)),
           "R1a": R("220", (48.26, 50.8, 90), (22, 15, 0)), "R1b": R("220", (48.26, 76.2, 90), (22, 24, 0)),
           **tank(1, 63.5, 60, 42),
           "R2a": R("499", (124.46, 50.8, 90), (97, 15, 0)), "R2b": R("499", (124.46, 76.2, 90), (97, 24, 0)),
           **tank(2, 139.7, 128, 117),
           "J2": (*XLR_OUT, (205.74, 50.8, "y"), (201.72, Y, 90)),
           "TP1": ("Connector:TestPoint", PAD, "box", (124.46, 91.44, 0), (190, 62, 0))},
    wires=rail(50.8, 38.1, 44.45) + drop(30.48, 58.42, 76.2) + rail(76.2, 30.48, 44.45)
        + sum((rail(y, 52.07, 63.5, 78.74, 93.98, 109.22, 120.65) for y in (50.8, 76.2)), [])
        + rail(50.8, 128.27, 139.7, 154.94, 170.18, 185.42, 198.12)
        + rail(76.2, 128.27, 139.7, 154.94, 170.18, 185.42, 205.74) + drop(205.74, 76.2, 58.42)
        + sum((drop(x, 50.8, 59.69) + drop(x, 67.31, 76.2) for x in (63.5, 78.74, 93.98, 109.22, 139.7, 154.94, 170.18, 185.42)), [])
        + drop(22.86, 50.8, 91.44) + rail(91.44, 22.86, 124.46, 213.36) + drop(213.36, 91.44, 50.8),
    labels={"IN2": (39.37, 50.8), "IN3": (33.02, 76.2), "T1P": (53.34, 50.8), "T1M": (53.34, 76.2), "OUT2": (190.5, 50.8), "OUT3": (190.5, 76.2), "PIN1": (25.4, 91.44)},
    nets={"IN2": "J1.2 R1a.1", "IN3": "J1.3 R1b.1", "T1P": "R1a.2 L1.1 C1a.1 C1b.1 C1c.1 R2a.1", "T1M": "R1b.2 L1.2 C1a.2 C1b.2 C1c.2 R2b.1",
          "OUT2": "R2a.2 L2.1 C2a.1 C2b.1 C2c.1 J2.2", "OUT3": "R2b.2 L2.2 C2a.2 C2b.2 C2c.2 J2.3", "PIN1": "J1.1 J2.1 TP1.1"},
    copper=path("IN2", "F", 1.5, (12.835, 46.19), (12.835, 24.165), (22, 15)) + path("IN3", "B", 1.5, (16.65, 50), (16.65, 29.35), (22, 24))
        + path("T1P", "F", 1.5, (32.16, 15), (36, 15), (36, 31)) + path("T1M", "B", 1.5, (32.16, 24), (32.16, 31))
        + tank_copper("T1P", "T1M", 60, 42, 32.16)
        + path("T1P", "F", 1.5, (75, 31), (93.5, 31), (93.5, 15), (97, 15)) + path("T1M", "B", 1.5, (90, 31), (97, 31), (97, 24))
        + path("OUT2", "F", 1.5, (107.16, 15), (111, 15), (111, 31)) + path("OUT3", "B", 1.5, (107.16, 24), (107.16, 31))
        + tank_copper("OUT2", "OUT3", 128, 117, 107.16)
        + path("OUT2", "F", 1.5, (150, 31), (186.53, 31), (201.72, 46.19)) + path("OUT3", "B", 1.5, (165, 31), (176.72, 31), (195.72, 50), (201.72, 50))
        + path("PIN1", "B", 2.0, (12.2, Y), (190, Y), (201.72, Y)) + path("PIN1", "B", 2.0, (190, Y), (190, 62)),
    text=[("THD source, box A: 1 kHz filter", 190, 12, 1.6), ("drive at 1008 Hz, balanced", 190, 15.5, 1.3), ("rev A", 190, 18.7, 1.3),
          ("FROM GENERATOR", 15, 71, 1.3), ("TO ANALYZER", 201, 71, 1.3), ("box", 190, 66, 1.2),
          ("no steel near the coils:", 178, 82, 1.3), ("nylon or brass screws, cable ties", 178, 85, 1.3)])

NOTCH = dict(
    name="thd_notch", title="Box B: twin-T notch", W=99, H=100,
    parts={"J1": (*XLR_IN, (30.48, 50.8, 0), (12.2, Y, 180)),
           "Ra": R("1.58k", (66.04, 50.8, 90), (26, 30, 0)), "Rb": R("1.58k", (116.84, 50.8, 90), (62, 30, 0)),
           "Ca": C("100nF", FILM, (66.04, 68.58, 90), (24, 70, 0)), "Cb": C("100nF", FILM, (116.84, 68.58, 90), (58, 70, 0)),
           "Rs1": R("1.58k", (76.2, 80.01, 0), (45, 66.5, 90)), "Rs2": R("1.58k", (86.36, 80.01, 0), (52, 66.5, 90)),
           "Cs1": C("100nF", FILM, (99.06, 80.01, 0), (42, 21, 0)), "Cs2": C("100nF", FILM, (111.76, 80.01, 0), (42, 10.5, 0)),
           "J2": (*XLR_OUT, (152.4, 50.8, "y"), (81.72, Y, 90)),
           "TP1": ("Connector:TestPoint", PAD, "box", (91.44, 101.6, 0), (50, 92, 0))},
    wires=rail(50.8, 38.1, 50.8, 62.23) + rail(50.8, 69.85, 99.06, 113.03) + rail(50.8, 120.65, 132.08, 144.78)
        + drop(50.8, 50.8, 68.58) + rail(68.58, 50.8, 62.23) + rail(68.58, 69.85, 76.2, 86.36, 113.03) + rail(68.58, 120.65, 132.08) + drop(132.08, 68.58, 50.8)
        + drop(76.2, 68.58, 76.2) + drop(86.36, 68.58, 76.2) + drop(99.06, 50.8, 73.66, 76.2) + rail(73.66, 99.06, 111.76) + drop(111.76, 73.66, 76.2)
        + sum((drop(x, 83.82, 91.44) for x in (76.2, 86.36, 99.06, 111.76)), []) + drop(30.48, 58.42, 91.44)
        + rail(91.44, 30.48, 76.2, 86.36, 99.06, 111.76, 152.4) + drop(152.4, 91.44, 58.42)
        + drop(22.86, 50.8, 101.6) + rail(101.6, 22.86, 91.44, 160.02) + drop(160.02, 101.6, 50.8),
    labels={"IN2": (39.37, 50.8), "OUT2": (133.35, 50.8), "RMID": (71.12, 50.8), "CMID": (88.9, 68.58), "PIN3": (33.02, 91.44), "PIN1": (25.4, 101.6)},
    nets={"IN2": "J1.2 Ra.1 Ca.1", "OUT2": "J2.2 Rb.2 Cb.2", "RMID": "Ra.2 Rb.1 Cs1.1 Cs2.1", "CMID": "Ca.2 Cb.1 Rs1.1 Rs2.1",
          "PIN3": "J1.3 J2.3 Rs1.2 Rs2.2 Cs1.2 Cs2.2", "PIN1": "J1.1 J2.1 TP1.1"},
    copper=path("IN2", "F", 1.5, (12.835, 46.19), (12.835, 43), (12.835, 30), (26, 30)) + path("IN2", "F", 1.5, (12.835, 43), (22, 43), (22, 68), (24, 70))
        + path("RMID", "F", 1.5, (36.16, 30), (42, 30), (62, 30)) + path("RMID", "F", 1.5, (42, 30), (42, 21), (42, 10.5))
        + path("PIN3", "B", 1.5, (47, 10.5), (52, 10.5), (57, 10.5), (57, 21), (57, 50)) + path("PIN3", "B", 1.5, (47, 21), (52, 21), (57, 21))
        + path("PIN3", "B", 1.5, (16.65, 50), (45, 50), (52, 50), (57, 50), (81.72, 50)) + path("PIN3", "B", 1.5, (45, 50), (45, 56.34)) + path("PIN3", "B", 1.5, (52, 50), (52, 56.34))
        + path("CMID", "F", 1.5, (29, 70), (34, 70), (39, 70), (45, 70), (52, 70), (58, 70)) + path("CMID", "F", 1.5, (45, 70), (45, 66.5)) + path("CMID", "F", 1.5, (52, 70), (52, 66.5))
        + path("OUT2", "F", 1.5, (63, 70), (68, 70), (73, 70), (76, 67), (76, 46.19), (76, 30), (72.16, 30)) + path("OUT2", "F", 1.5, (76, 46.19), (81.72, 46.19))
        + path("PIN1", "B", 2.0, (12.2, Y), (12.2, 84), (50, 84), (81.72, 84), (81.72, Y)) + path("PIN1", "B", 2.0, (50, 84), (50, 92)),
    text=[("THD source, box B: twin-T notch", 49.5, 79, 1.6), ("null near 1007 Hz", 49.5, 82, 1.3), ("rev A", 70, 93, 1.3),
          ("FROM SOURCE", 14, 71, 1.3), ("TO ANALYZER", 85, 71, 1.3), ("box", 45.5, 92, 1.2)])

BOARDS = {"filter": FILTER, "notch": NOTCH}
for b in BOARDS.values():
    b["parts"].update({f"H{i + 1}": ("Mechanical:MountingHole", HOLE, "M3", (30.48 + 12.7 * i, 121.92, 0), (x, y, 0))
                       for i, (x, y) in enumerate(((6, 6), (b["W"] - 6, 6), (6, b["H"] - 6), (b["W"] - 6, b["H"] - 6)))})


def write(p, t): open(p, "w", encoding="utf8", newline="\n").write(t)
def num(v): return round(v, 4)


# ---- footprints KiCad doesn't have ----
def footprints():
    d = os.path.join(HERE, "thd.pretty"); os.makedirs(d, exist_ok=True)
    line = lambda k, l, w, *a: [k, *a, ["stroke", ["width", w], ["type", "solid"]], *([["fill", "no"]] if k != "fp_line" else []), ["layer", q(l)]]
    rect = lambda l, w, x1, y1, x2, y2: line("fp_rect", l, w, ["start", x1, y1], ["end", x2, y2])
    circ = lambda l, w, r: line("fp_circle", l, w, ["center", 0, 0], ["end", r, 0])
    prop = lambda k, v, y: ["property", q(k), q(v), ["at", 0, y, 0], ["layer", q("F.Fab")], ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]]
    pad = lambda n, x, y, size, drill: ["pad", q(n), "thru_hole", "circle", ["at", x, y], ["size", size, size], ["drill", drill], ["layers", q("*.Cu"), q("*.Mask")]]
    hole = lambda x, y, dr: ["pad", q(""), "np_thru_hole", "circle", ["at", x, y], ["size", dr, dr], ["drill", dr], ["layers", q("*.Cu"), q("*.Mask")]]
    def save(name, descr, *items):
        write(os.path.join(d, name + ".kicad_mod"), dump(["footprint", q(name), ["version", "20241229"], ["generator", q("boards.py")], ["layer", q("F.Cu")], ["descr", q(descr)],
              prop("Reference", "REF**", -2), prop("Value", name, 2), ["attr", "through_hole"], *items]) + "\n")
    save("C_Film_L18_W9_P5_P10_P15", "Film capacitor up to 18 x 9 mm, lead spacing 5, 10 or 15 mm",
         pad("1", 0, 0, 2.4, 1.1), *(pad("2", x, 0, 2.4, 1.1) for x in (5, 10, 15)),
         rect("F.SilkS", 0.12, -1.6, -4.6, 16.6, 4.6), rect("F.Fab", 0.1, -1.5, -4.5, 16.5, 4.5), rect("F.CrtYd", 0.05, -1.75, -4.75, 16.75, 4.75))
    s = 23.3
    save("L_AirCore_D57_flat", "Air core coil lying flat, 57 mm diameter (62 mm at most), bore 25 mm or more: M4 nylon screw or four cable ties",
         pad("1", -28, -26, 4, 1.8), pad("2", 28, -26, 4, 1.8), hole(0, 0, 4.3), *(hole(a * c, b * c, 4) for c in (6.4, s) for a in (-1, 1) for b in (-1, 1)),
         circ("F.SilkS", 0.15, 28.5), circ("F.SilkS", 0.12, 12.5), circ("F.Fab", 0.1, 28.5), circ("F.CrtYd", 0.05, 31))


# ---- schematic ----
FX = ["effects", ["font", ["size", 1.27, 1.27]]]

def lib_symbol(libid):
    import copy
    lib, name = libid.split(":"); by = {un(x[1]): x for x in get(parse(open(f"{SHARE}/symbols/{lib}.kicad_sym", encoding="utf8").read()), "symbol")}
    s = copy.deepcopy(by[name]); ex = get(s, "extends")
    if ex:
        base = un(ex[0][1]); b = copy.deepcopy(by[base]); props = {x[1]: x for x in get(s, "property")}
        s = [props.pop(x[1], x) if isinstance(x, list) and x[0] == "property" else x for x in b]
        for u in get(s, "symbol"): u[1] = q(un(u[1]).replace(base, name, 1))
    s[1] = q(libid); return s


def sch(key, B):
    N = B["name"]; d = os.path.join(HERE, key); os.makedirs(d, exist_ok=True); uid = lambda *a: str(uuid.uuid5(NS, "/".join(map(str, (key, *a))))); root = uid("root"); items = []; ends = collections.Counter(); libs = {}
    for ref, (sym, fp, val, (x, y, turn), _) in B["parts"].items():
        s = libs.setdefault(sym, lib_symbol(sym)); a = 0 if turn == "y" else turn; pins = []
        for u in get(s, "symbol"):
            for p in get(u, "pin"):
                px, py = float(get(p, "at")[0][1]), float(get(p, "at")[0][2]); pins.append(un(get(p, "number")[0][1]))
                if turn == "y": px = -px
                px, py = (px, -py) if a == 0 else (-py, -px); ends[num(x + px), num(y + py)] += 1
        two = sym in ("Device:R", "Device:C", "Device:L")
        r, v, j = (((x + 2.54, y - 1.27), (x + 2.54, y + 1.27), "left") if two and a == 0 else ((x, y - 6.35), (x, y - 3.81), None) if two else ((x, y - 8.89), (x, y - 6.35), None))
        pr = lambda k, t, at, hide=False: ["property", q(k), q(t), ["at", num(at[0]), num(at[1]), a], *([["hide", "yes"]] if hide else []), ["effects", FX[1], *([["justify", j]] if j else [])]]
        items.append(["symbol", ["lib_id", q(sym)], ["at", x, y, a], *([["mirror", "y"]] if turn == "y" else []), ["unit", 1], ["exclude_from_sim", "no"], ["in_bom", "no" if ref[0] == "H" or ref[:2] == "TP" else "yes"], ["on_board", "yes"],
                      ["dnp", "yes" if val.startswith("trim") else "no"], ["uuid", q(uid("sym", ref))], pr("Reference", ref, r), pr("Value", val, v), pr("Footprint", fp, (x, y), True), pr("Datasheet", "", (x, y), True), pr("Description", "", (x, y), True),
                      *(["pin", q(p), ["uuid", q(uid("pin", ref, p))]] for p in pins), ["instances", ["project", q(N), ["path", q("/" + root), ["reference", q(ref)], ["unit", 1]]]]])
    for w in B["wires"]:
        ends[num(w[0]), num(w[1])] += 1; ends[num(w[2]), num(w[3])] += 1
        items.append(["wire", ["pts", ["xy", *w[:2]], ["xy", *w[2:]]], ["stroke", ["width", 0], ["type", "default"]], ["uuid", q(uid("wire", *w))]])
    for (x, y), n in ends.items():
        if n > 2: items.append(["junction", ["at", x, y], ["diameter", 0], ["color", 0, 0, 0, 0], ["uuid", q(uid("dot", x, y))]])
    items.append(["text", "\"All capacitors polypropylene film, coils air core, resistors 1 % metal film.\\nPin 1 and the box are not connected to pins 2 and 3.\"", ["exclude_from_sim", "no"], ["at", 30.48, 144.78, 0], ["effects", FX[1], ["justify", "left"]], ["uuid", q(uid("note"))]])
    for n, (x, y) in B["labels"].items(): items.append(["label", q(n), ["at", x, y, 0], ["effects", FX[1], ["justify", "left", "bottom"]], ["uuid", q(uid("label", n))]])
    write(f"{d}/{N}.kicad_sch", dump(["kicad_sch", ["version", "20250114"], ["generator", q("eeschema")], ["generator_version", q("9.0")], ["uuid", q(root)], ["paper", q("A4")],
          ["title_block", ["title", q("THD source, " + B["title"])], ["rev", q("A")], ["comment", 1, q("Made by boards.py")]], ["lib_symbols", *libs.values()], *items, ["sheet_instances", ["path", q("/"), ["page", q("1")]]]]) + "\n")
    write(f"{d}/fp-lib-table", '(fp_lib_table\n  (version 7)\n  (lib (name "thd")(type "KiCad")(uri "${KIPRJMOD}/../thd.pretty")(options "")(descr ""))\n)\n')
    pro = json.load(open(os.path.join(HERE, "..", "..", "emulator", "fpga", "adapter", "upl_adapter.kicad_pro"), encoding="utf8")); pro["meta"]["filename"] = N + ".kicad_pro"; pro["sheets"] = []
    pro["board"]["design_settings"]["rules"].update(min_clearance=0.3, min_track_width=0.5, min_copper_edge_clearance=0.5); pro["net_settings"]["classes"][0].update(clearance=0.4, track_width=1.5)
    write(f"{d}/{N}.kicad_pro", json.dumps(pro, indent=2) + "\n")


# ---- board ----
def pcb(key, B):
    import pcbnew
    mm = pcbnew.FromMM; pt = lambda x, y: pcbnew.VECTOR2I(mm(x + 30), mm(y + 30)); N = B["name"]; uid = lambda *a: str(uuid.uuid5(NS, "/".join(map(str, (key, *a)))))
    b = pcbnew.CreateEmptyBoard(); b.SetCopperLayerCount(2); b.GetDesignSettings().SetBoardThickness(mm(1.6)); nets = {}
    net = {tuple(x.split(".")): n for n, s in B["nets"].items() for x in s.split()}
    for n in B["nets"]: nets[n] = pcbnew.NETINFO_ITEM(b, "/" + n); b.Add(nets[n])
    def text(s, x, y, size, a=0):
        t = pcbnew.PCB_TEXT(b); t.SetText(s); t.SetPosition(pt(x, y)); t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15)); t.SetLayer(pcbnew.F_SilkS); t.SetTextAngleDegrees(a); b.Add(t)
    for ref, (sym, fp, val, _, (x, y, a)) in B["parts"].items():
        lib, name = fp.split(":"); f = pcbnew.FootprintLoad(os.path.join(HERE, "thd.pretty") if lib == "thd" else f"{SHARE}/footprints/{lib}.pretty", name)
        f.SetFPID(pcbnew.LIB_ID(lib, name)); f.SetReference(ref); f.SetValue(val); f.SetPath(pcbnew.KIID_PATH("/" + uid("sym", ref))); b.Add(f); f.SetPosition(pt(x, y)); f.SetOrientationDegrees(a)
        f.Reference().SetVisible(False); f.Value().SetVisible(False); f.SetDNP(val.startswith("trim"))
        if ref[0] == "H" or ref[:2] == "TP": f.SetExcludedFromBOM(True)
        for p in f.Pads():
            if (ref, p.GetNumber()) in net: p.SetNet(nets[net[ref, p.GetNumber()]])
        big = {"C_Rect": 13.75, "C_Film": 7.5}.get(name[:6])
        if big: text(f"{ref}  {'trim, leave empty' if val == 'trim' else val.replace('nF', ' nF').replace('uF', ' uF')}", x + big, y + (0 if big > 9 else 2.9), 1.2 if big > 9 else 1.0); text("polypropylene", x + big, y + 2.5, 1.0) if big > 9 else None
        elif ref[0] == "R": text(f"{ref} {val}", *((x + 5.08, y - 2.4) if a == 0 else (x - 2.4, y - 5.08)), 1.0, a)
        elif ref[0] == "L": text(f"{ref}  10 mH", x, y + 17, 1.5); text("air core", x, y + 20, 1.2)
    for n, l, w, x1, y1, x2, y2 in B["copper"]:
        t = pcbnew.PCB_TRACK(b); t.SetLayer(pcbnew.F_Cu if l == "F" else pcbnew.B_Cu); t.SetStart(pt(x1, y1)); t.SetEnd(pt(x2, y2)); t.SetWidth(mm(w)); t.SetNet(nets[n]); b.Add(t)
    W, H = B["W"], B["H"]; o = [(0, 0), (W, 0), (W, H), (0, H)]
    for p, r in zip(o, o[1:] + o[:1]):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(pt(*p)); s.SetEnd(pt(*r)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)
    for t in B["text"]: text(*t)
    b.Save(os.path.join(HERE, key, N + ".kicad_pcb"))


# ---- checks: KiCad's reports, and the netlist KiCad makes from the schematic against the intended circuit ----
def check(key, B, out):
    bad = 0
    for f in ("erc", "drc"):
        d = json.load(open(f"{out}/{f}.json", encoding="utf8")); v = [x for s in d["sheets"] for x in s["violations"]] if f == "erc" else [x for k in ("violations", "unconnected_items", "schematic_parity") for x in d[k]]
        print(f"{f.upper()}: {dict(collections.Counter((x['severity'], x['type']) for x in v)) or 'nothing found'}"); bad += sum(x["severity"] == "error" for x in v)
        for x in v[:12]: print("  ", x["severity"], x["type"], x["description"][:120], [i["description"][:50] + " @%.1f,%.1f" % (i["pos"]["x"] - 30, i["pos"]["y"] - 30) for i in x["items"]])
    have = {un(get(n, "name")[0][1]).strip("/"): {un(get(x, "ref")[0][1]) + "." + un(get(x, "pin")[0][1]) for x in get(n, "node")} for n in get(get(parse(open(f"{out}/net.net", encoding="utf8").read()), "nets")[0], "net")}
    ok = have == {k: set(v.split()) for k, v in B["nets"].items()}; print("schematic = intended circuit:", ok); sys.exit(bool(bad or not ok))


if __name__ == "__main__":
    k, step = sys.argv[1:3]; {"lib": lambda *a: footprints(), "sch": sch, "pcb": pcb, "check": check}[step](k, BOARDS[k], *sys.argv[3:])
