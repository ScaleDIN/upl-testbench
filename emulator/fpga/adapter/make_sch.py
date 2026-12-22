"""Writes upl_adapter.kicad_sch, the project's own symbols and footprints, from design.py."""
import copy, os, uuid
from sexp import *
from design import C, NETS, V5, V33, GND
LIB = os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad"); HERE = os.path.dirname(os.path.abspath(__file__)); NS = uuid.UUID("5f0a7e0e-3b0d-4c55-9a57-2f1f5f1c0a01")
uid = lambda *a: str(uuid.uuid5(NS, "/".join(map(str, a)))); ROOT = uid("root"); FX = ["effects", ["font", ["size", "1.27", "1.27"]]]

def pin(kind, x, y, a, name, num, length="2.54"): return ["pin", kind, "line", ["at", x, y, a], ["length", length], ["name", q(name), FX], ["number", q(num), FX]]
def box(x1, y1, x2, y2): return ["rectangle", ["start", x1, y1], ["end", x2, y2], ["stroke", ["width", "0.254"], ["type", "default"]], ["fill", ["type", "background"]]]
def symbol(name, ref, h, pins, w):
    p = lambda k, v, y, hide=False: ["property", q(k), q(v), ["at", "0", y, "0"], *([["hide", "yes"]] if hide else []), FX]
    return ["symbol", q(name), ["pin_names", ["offset", "1.016"]], ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], p("Reference", ref, h + 1.27), p("Value", name, -h - 1.27), p("Footprint", "", 0, True), p("Datasheet", "", 0, True), p("Description", "", 0, True),
            ["symbol", q(name + "_0_1"), box(-w, h, w, -h)], ["symbol", q(name + "_1_1"), *pins]]

def own_symbols():
    p = []; r = lambda a: 45.72 + 2.54 * 4 - 2.54 * a
    from design import A, B, Cc, D
    pw = {"-5V": "passive"}
    names = {"B5": "-5V", "B7": "-15V !", "B9": "+12V", "B16": "DRQ3", "B6": "DRQ2", "B18": "DRQ1", "B15": "DACK3", "B17": "DACK1", "B26": "DACK2", "D8": "DACK0", "D9": "DRQ0", "D10": "DACK5", "D11": "DRQ5", "D14": "DACK7", "D15": "DRQ7"}
    for row, l, x, a, y0 in (("B", B, -17.78, 0, 63.5), ("A", A, 17.78, 180, 63.5), ("D", D, -17.78, 0, -20.32), ("C", Cc, 17.78, 180, -20.32)):
        for i, n in enumerate(l): p.append(pin("passive", x, round(y0 - 2.54 * i, 2), a, names.get(row + str(i + 1), n or "NC"), row + str(i + 1)))
    isa = symbol("ISA_Slot_16bit", "J", 66.04, p, 15.24)
    p = [pin("bidirectional", -15.24, 10.16 - 2.54 * i, 0, "A%d" % (i + 1), 3 + i) for i in range(8)] + [pin("bidirectional", 15.24, 10.16 - 2.54 * i, 180, "B%d" % (i + 1), 21 - i) for i in range(8)]
    p += [pin("power_in", -5.08, 17.78, 270, "VCCA", 1), pin("power_in", 2.54, 17.78, 270, "VCCB", 23), pin("power_in", 5.08, 17.78, 270, "VCCB", 24), pin("input", -15.24, -10.16, 0, "DIR", 2), pin("input", -15.24, -12.7, 0, "~{OE}", 22)]
    p += [pin("power_in", x, -17.78, 90, "GND", n) for x, n in ((-2.54, 11), (0, 12), (2.54, 13))]
    return {"ISA_Slot_16bit": isa, "SN74LVC4245A": symbol("SN74LVC4245A", "U", 15.24, p, 12.7)}

def lib_symbol(libid, cache={}):
    if libid in cache: return cache[libid]
    lib, name = libid.split(":")
    if lib == "upl": s = copy.deepcopy(own_symbols()[name])
    else:
        t = parse(open("%s/symbols/%s.kicad_sym" % (LIB, lib), encoding="utf8").read()); by = {un(x[1]): x for x in get(t, "symbol")}; s = copy.deepcopy(by[name]); ex = get(s, "extends")
        if ex:
            base = un(ex[0][1]); b = copy.deepcopy(by[base]); props = {x[1]: x for x in get(s, "property")}
            b = [props.pop(x[1], x) if isinstance(x, list) and x[0] == "property" else x for x in b]
            for u in get(b, "symbol"): u[1] = q(un(u[1]).replace(base, name, 1))
            s = b
    s[1] = q(name if lib == "x" else libid); cache[libid] = s; return s

def pins_of(libid):
    out = {}
    for u in get(lib_symbol(libid), "symbol"):
        for p in get(u, "pin"): a = get(p, "at")[0]; out[un(get(p, "number")[0][1])] = (float(a[1]), float(a[2]), int(float(a[3])) if len(a) > 3 else 0)
    return out

items = []
def label(net, x, y, d):
    """A short wire from the pin and a label. d = direction away from the part: 0 right, 90 up, 180 left, 270 down."""
    dx, dy = {0: (2.54, 0), 90: (0, -2.54), 180: (-2.54, 0), 270: (0, 2.54)}[d]; x2, y2 = round(x + dx, 3), round(y + dy, 3)
    items.append(["wire", ["pts", ["xy", x, y], ["xy", x2, y2]], ["stroke", ["width", "0"], ["type", "default"]], ["uuid", q(uid("w", net, x, y))]])
    items.append(["global_label", q(net), ["shape", "passive"], ["at", x2, y2, d], ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", "right" if d in (180, 270) else "left"]], ["uuid", q(uid("l", net, x, y))]])

def place(ref, X, Y):
    c = C[ref]; P = pins_of(c["sym"]); X, Y = round(X / 1.27) * 1.27, round(Y / 1.27) * 1.27
    ys = [p[1] for p in P.values()] or [0]; top, bot = Y - max(ys) - 3.81, Y - min(ys) + 3.81
    if c["sym"] in ("Device:R", "Device:C", "Device:C_Polarized", "Device:Fuse"): rx, ry, vy, j = X + 2.54, Y - 1.27, Y + 1.27, ["justify", "left"]
    elif ref[0] in "UJ" and len(P) > 2: rx, ry, vy, j = X + (12.7 if ref[0] == "U" else 0), top + (3.81 if ref[0] == "U" else 0), bot - (2.54 if ref[0] == "U" else 0), ["justify", "left"]
    else: rx, ry, vy, j = X, top - 1.27, bot + 1.27, None
    f = lambda: ["effects", ["font", ["size", "1.27", "1.27"]], *([j] if j else [])]; at = lambda x, y: ["at", round(x, 3), round(y, 3), "0"]
    items.append(["symbol", ["lib_id", q(c["sym"])], ["at", round(X, 3), round(Y, 3), "0"], ["unit", "1"], ["exclude_from_sim", "no"], ["in_bom", "no" if ref[0] == "H" or ref[:2] == "JP" else "yes"], ["on_board", "yes"], ["dnp", "no"], ["uuid", q(uid("sym", ref))],
        ["property", q("Reference"), q(ref), at(rx, ry), f()], ["property", q("Value"), q(c["value"]), at(rx, vy), f()], ["property", q("Footprint"), q(c["fp"]), at(X, Y), ["hide", "yes"], f()], ["property", q("Datasheet"), q(""), at(X, Y), ["hide", "yes"], f()], ["property", q("Description"), q(""), at(X, Y), ["hide", "yes"], f()],
        *[["pin", q(n), ["uuid", q(uid("pin", ref, n))]] for n in P], ["instances", ["project", q("upl_adapter"), ["path", q("/" + ROOT), ["reference", q(ref)], ["unit", "1"]]]]])
    want = {str(k) for k in c["pins"]}; assert want == set(P), (ref, sorted(want ^ set(P)))
    for n, (px, py, a) in P.items():
        x, y, net = round(X + px, 3), round(Y - py, 3), {str(k): v for k, v in c["pins"].items()}[n]
        if net: label(net, x, y, (a + 180) % 360)
        else: items.append(["no_connect", ["at", x, y], ["uuid", q(uid("nc", ref, n))]])

def text(s, x, y, size=2.54): items.append(["text", q(s), ["exclude_from_sim", "no"], ["at", x, y, "0"], ["effects", ["font", ["size", size, size]], ["justify", "left"]], ["uuid", q(uid("t", s))]])
def row(refs, x, y, dx, dy=0, per=99):
    for i, r in enumerate(refs): place(r, x + i % per * dx, y + i // per * dy)

if __name__ == "__main__":
    by = lambda b, pre="": [r for r in C if C[r]["block"] == b and r.startswith(pre)]
    text("ISA slot (to the Digital Board, through the riser)", 40, 30); place("J1", 90, 105); text("B5 (-5 V), B7 (-15 V, not -12 V) and B9 (+12 V) stay open", 40, 185, 1.9)
    text("Level shifters: slot 5 V <-> FPGA 3.3 V", 170, 30)
    for i, r in enumerate(["U1", "U2", "U3", "U4", "U5", "U6", "U7", "U8", "U9"]): place(r, 205 + i % 3 * 85, 70 + i // 3 * 60)
    text("Pull-ups and pull-downs", 40, 215); row([r for r in by("pull") if r[1].isdigit()], 50, 235, 17.78, 33, 16)
    place("RN1", 350, 240); place("RN2", 350, 280); place("JP1", 400, 240)
    text("33 ohm in series with the fast lines", 40, 310); row(by("series"), 50, 330, 20)
    text("Level shifters stay off until the FPGA runs", 200, 310); row([r for r in by("ctl") if r[0] == "R"], 210, 330, 20); place("Q1", 285, 330); text("Slot clock", 320, 310); place("X1", 345, 330)
    text("FPGA board: Olimex iCE40HX8K-EVB, plugged on face down. J2-J4 pins without a net are driven low.", 440, 30); row(["J2", "J3", "J4"], 470, 70, 80); place("J5", 470, 130)
    text("Computer board: Raspberry Pi 3/4 or one with the same header, plugged on face down", 440, 160); place("J6", 480, 195); row([r for r in by("pi") if r[0] == "R"], 545, 180, 20); place("JP2", 560, 215); place("JP3", 610, 215)
    text("Power and buzzer", 440, 245); place("F1", 455, 265); place("J7", 490, 265); row(["C1", "C2"] + [r for r in by("power", "C") if r not in ("C1", "C2")], 455, 300, 17.78, 30, 11)
    place("LS1", 545, 265); place("D1", 580, 265); place("Q2", 620, 265); row([r for r in by("power") if r[0] == "R"], 650, 265, 18); place("D2", 690, 265)
    text("Holes", 440, 345); row(by("holes"), 455, 360, 15)
    done = {un(get(i, "property")[0][2]) for i in items if i[0] == "symbol"}; assert done == set(C), set(C) ^ done
    flag = parse(open(LIB + "/symbols/power.kicad_sym", encoding="utf8").read()); fl = [x for x in get(flag, "symbol") if un(x[1]) == "PWR_FLAG"][0]; fl[1] = q("power:PWR_FLAG"); syms = {c["sym"]: lib_symbol(c["sym"]) for c in C.values()}; syms["power:PWR_FLAG"] = fl
    for i, net in enumerate((V5, V33, GND, "+5V_PI")):
        x, y = 640.08 + 20.32 * i, 320.04; r = "#FLG0%d" % (i + 1); label(net, x, y, 270)
        items.append(["symbol", ["lib_id", q("power:PWR_FLAG")], ["at", x, y, "0"], ["unit", "1"], ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"], ["uuid", q(uid("sym", r))], ["property", q("Reference"), q(r), ["at", x, y, "0"], ["hide", "yes"], FX], ["property", q("Value"), q("PWR_FLAG"), ["at", x, y - 5, "0"], FX], ["property", q("Footprint"), q(""), ["at", x, y, "0"], ["hide", "yes"], FX], ["property", q("Datasheet"), q("~"), ["at", x, y, "0"], ["hide", "yes"], FX], ["property", q("Description"), q(""), ["at", x, y, "0"], ["hide", "yes"], FX], ["pin", q("1"), ["uuid", q(uid("pin", r))]], ["instances", ["project", q("upl_adapter"), ["path", q("/" + ROOT), ["reference", q(r)], ["unit", "1"]]]]])
    sch = ["kicad_sch", ["version", "20250114"], ["generator", q("eeschema")], ["generator_version", q("9.0")], ["uuid", q(ROOT)], ["paper", q("A1")], ["title_block", ["title", q("UPL CPU board replacement: Raspberry Pi + FPGA on the ISA slot")], ["rev", q("B")], ["comment", "1", q("Made by make_sch.py from design.py")]],
           ["lib_symbols", *syms.values()], *items, ["sheet_instances", ["path", q("/"), ["page", q("1")]]]]
    open(HERE + "/upl_adapter.kicad_sch", "w", encoding="utf8", newline="\n").write(dump(sch) + "\n")
    own = own_symbols(); open(HERE + "/upl.kicad_sym", "w", encoding="utf8", newline="\n").write(dump(["kicad_symbol_lib", ["version", "20241209"], ["generator", q("kicad_symbol_editor")], ["generator_version", q("9.0")], *own.values()]) + "\n")
    open(HERE + "/sym-lib-table", "w").write('(sym_lib_table\n  (version 7)\n  (lib (name "upl")(type "KiCad")(uri "${KIPRJMOD}/upl.kicad_sym")(options "")(descr ""))\n)\n')
    open(HERE + "/fp-lib-table", "w").write('(fp_lib_table\n  (version 7)\n  (lib (name "upl")(type "KiCad")(uri "${KIPRJMOD}/upl.pretty")(options "")(descr ""))\n)\n')
    # own footprints
    def fp(name, pads, extra, attr="through_hole"):
        t = lambda k, v, y, l: ["property", q(k), q(v), ["at", 0, y, 0], ["layer", q(l)], ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]]
        open("%s/upl.pretty/%s.kicad_mod" % (HERE, name), "w", encoding="utf8", newline="\n").write(dump(["footprint", q(name), ["version", "20241229"], ["generator", q("pcbnew")], ["layer", q("F.Cu")], t("Reference", "REF**", -4, "F.SilkS"), t("Value", name, -6, "F.Fab"), ["attr", attr], *extra, *pads]) + "\n")
    line = lambda x1, y1, x2, y2, l, w: ["fp_line", ["start", x1, y1], ["end", x2, y2], ["stroke", ["width", w], ["type", "solid"]], ["layer", q(l)]]
    rect = lambda x1, y1, x2, y2, l, w: [line(x1, y1, x2, y1, l, w), line(x2, y1, x2, y2, l, w), line(x2, y2, x1, y2, l, w), line(x1, y2, x1, y1, l, w)]
    th = lambda n, x, y, sz, dr, sh="circle": ["pad", q(n), "thru_hole", sh, ["at", round(x, 3), round(y, 3)], ["size", sz, sz], ["drill", dr], ["layers", q("*.Cu"), q("*.Mask")]]
    # ISA socket, origin = pin A1; row B 5.08 mm to the left; C1/D1 10.16 mm below A31/B31
    pads = [th("%s%d" % (r, i + 1), 0 if r in "AC" else -5.08, 2.54 * i + (86.36 if r in "CD" else 0), 1.7, 1.1, "rect" if r + str(i) == "A0" else "circle") for r, n in (("A", 31), ("B", 31), ("C", 18), ("D", 18)) for i in range(n)]
    fp("ISA_Socket_98", pads, rect(-7.0, -4.6, 1.92, 134.1, "F.SilkS", 0.15) + rect(-7.3, -4.9, 2.2, 134.4, "F.CrtYd", 0.05) + rect(-7.0, -4.6, 1.92, 134.1, "F.Fab", 0.1))
    # 2x20 1.27 mm header: like KiCad's own
    pads = [th(str(2 * i + 1 + c), 1.27 * c, 1.27 * i, 1.0, 0.65, "rect" if i + c == 0 else "circle") for i in range(20) for c in (0, 1)]
    fp("Header_2x20_P1.27mm", pads, rect(-1.4, -1.0, 2.67, 25.13, "F.SilkS", 0.12) + [line(-2.0, 0, -1.4, 0, "F.SilkS", 0.3)] + rect(-1.8, -1.5, 3.07, 25.63, "F.CrtYd", 0.05) + rect(-1.1, -0.7, 2.37, 24.83, "F.Fab", 0.1))
    fp("Hole_4mm_isolated", [["pad", q(""), "np_thru_hole", "circle", ["at", 0, 0], ["size", 4, 4], ["drill", 4], ["layers", q("*.Cu"), q("*.Mask")]]], [["fp_circle", ["center", 0, 0], ["end", 5, 0], ["stroke", ["width", 0.05], ["type", "solid"]], ["fill", "no"], ["layer", q("F.CrtYd")]], ["zone", ["net", "0"], ["net_name", q("")], ["layers", q("*.Cu")], ["hatch", "edge", "0.5"], ["connect_pads", ["clearance", "0"]], ["min_thickness", "0.25"], ["keepout", ["tracks", "not_allowed"], ["vias", "not_allowed"], ["pads", "allowed"], ["copperpour", "not_allowed"], ["footprints", "allowed"]], ["fill", ["thermal_gap", "0.5"], ["thermal_bridge_width", "0.5"]],
        ["polygon", ["pts", *[["xy", round(5 * __import__("math").cos(k * 0.2618), 3), round(5 * __import__("math").sin(k * 0.2618), 3)] for k in range(24)]]]]], "exclude_from_pos_files")
    print("written:", len(C), "parts")
