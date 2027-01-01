"""Makes a KiCad 10 project from BOARD/design.py. boards.sh calls the steps:  boards.py BOARD sch|pcb|finish|check|zip
sch, check, zip: any Python; pcb, finish: KiCad's own. It borrows the symbol and schematic code of ../adapter."""
import json, math, os, sys, uuid
HERE = os.path.dirname(os.path.abspath(__file__)); BOARD, STEP = sys.argv[1], sys.argv[2]; DIR = os.path.join(HERE, BOARD); OUT = os.path.join(HERE, "..", "build", BOARD); os.makedirs(OUT, exist_ok=True)
sys.dont_write_bytecode = True; sys.path[:0] = [DIR, os.path.join(HERE, "..", "adapter")]
import design as Dn
RISER = BOARD.startswith("riser")
from sexp import parse, dump, get, un, q
F = lambda ext: os.path.join(DIR, Dn.NAME + ext); LIB = os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad")
NS = uuid.UUID("5f0a7e0e-3b0d-4c55-9a57-2f1f5f1c0a01"); uid = lambda *a: str(uuid.uuid5(NS, "/".join(map(str, a)))); OX, OY = 50, 50
def write(p, t): open(p, "w", encoding="utf8", newline="\n").write(t)


def footprints():
    d = os.path.join(DIR, BOARD + ".pretty"); os.makedirs(d, exist_ok=True)
    m = parse(open(LIB + "/footprints/Connector_PinHeader_1.27mm.pretty/PinHeader_2x20_P1.27mm_Vertical_SMD.kicad_mod", encoding="utf8").read()); m[1] = q("Header_2x20_P1.27mm_SMD")
    for p in get(m, "pad") if RISER else []:            # the riser: KiCad's pads, but 0.35 mm shorter at the inner end: room for vias under the header
        a, s = get(p, "at")[0], get(p, "size")[0]; a[1] = -2.125 if float(a[1]) < 0 else 2.125; s[1] = 2.05
    m[:] = [x for x in m if not (isinstance(x, list) and x[0] == "model")]; write(os.path.join(d, "Header_2x20_P1.27mm_SMD.kicad_mod"), dump(m) + "\n")
    if not RISER: return
    r = open(LIB + "/footprints/Resistor_SMD.pretty/R_0603_1608Metric.kicad_mod", encoding="utf8").read(); assert "0.73" in r; m = parse(r.replace("0.73)", "0.6)")); m[1] = q("R_0603_tight")      # 1.27 mm apart: a narrower courtyard
    m[:] = [x for x in m if not (isinstance(x, list) and x[0] == "model")]; write(os.path.join(d, "R_0603_tight.kicad_mod"), dump(m) + "\n")
    for name, front, s in (("ISA_Edge_top", "BD", 1), ("ISA_Edge_bottom", "AC", -1)):          # contacts 1.78 x 7 mm, from 0.45 mm to 7.45 mm
        pads = [["pad", q(p), "connect", "rect", ["at", round(-2.54 * (Dn.col(p) - 1), 3), 3.95 * s], ["size", 1.78, 7.0], ["layers", *([q("F.Cu"), q("F.Mask")] if p[0] in front else [q("B.Cu"), q("B.Mask")])]] for p in Dn.slot]
        t = lambda k, v: ["property", q(k), q(v), ["at", 0, 0, 0], ["layer", q("F.Fab")], ["hide", "yes"], ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]]
        write(os.path.join(d, name + ".kicad_mod"), dump(["footprint", q(name), ["version", "20241229"], ["generator", q("pcbnew")], ["layer", q("F.Cu")], t("Reference", "REF**"), t("Value", name), ["attr", "exclude_from_pos_files"], *pads]) + "\n")


def sch():
    import make_sch as M
    footprints(); lib = '(%s_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s")(options "")(descr ""))\n)\n'
    write(os.path.join(DIR, "fp-lib-table"), lib % ("fp", BOARD, BOARD + ".pretty")); write(os.path.join(DIR, "sym-lib-table"), lib % ("sym", "upl", "../../adapter/upl.kicad_sym"))
    for s, x, y in Dn.SHEET: M.text(s, x, y)
    for r in Dn.C: M.place(r, *Dn.SCH[r])
    syms = {c["sym"]: M.lib_symbol(c["sym"]) for c in Dn.C.values()}
    if Dn.FLAGS:
        fl = [x for x in get(parse(open(LIB + "/symbols/power.kicad_sym", encoding="utf8").read()), "symbol") if un(x[1]) == "PWR_FLAG"][0]; fl[1] = q("power:PWR_FLAG"); syms["power:PWR_FLAG"] = fl
        for i, n in enumerate(Dn.FLAGS):
            x, y, r = 290 + 20.32 * i // 1.27 * 1.27, 60.96, "#FLG0%d" % (i + 1); x = round(round(x / 1.27) * 1.27, 3); M.label(n, x, y, 270); pr = lambda k, v, *h: ["property", q(k), q(v), ["at", x, y - 5, "0"], *h, M.FX]
            M.items.append(["symbol", ["lib_id", q("power:PWR_FLAG")], ["at", x, y, "0"], ["unit", "1"], ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"], ["uuid", q(uid("sym", r))], pr("Reference", r, ["hide", "yes"]), pr("Value", "PWR_FLAG"), pr("Footprint", "", ["hide", "yes"]), pr("Datasheet", "~", ["hide", "yes"]), pr("Description", "", ["hide", "yes"]),
                ["pin", q("1"), ["uuid", q(uid("pin", r))]], ["instances", ["project", q("upl_adapter"), ["path", q("/" + M.ROOT), ["reference", q(r)], ["unit", "1"]]]]])
    t = dump(["kicad_sch", ["version", "20250114"], ["generator", q("eeschema")], ["generator_version", q("9.0")], ["uuid", q(M.ROOT)], ["paper", q(Dn.PAPER)], ["title_block", ["title", q(Dn.TITLE)], ["rev", q("A")], ["comment", "1", q("Made by boards.py from design.py")]],
              ["lib_symbols", *syms.values()], *M.items, ["sheet_instances", ["path", q("/"), ["page", q("1")]]]])
    write(F(".kicad_sch"), t.replace('"upl_adapter"', q(Dn.NAME)) + "\n")
    pro = json.load(open(os.path.join(HERE, "..", "adapter", "upl_adapter.kicad_pro"), encoding="utf8")); pro["meta"]["filename"] = Dn.NAME + ".kicad_pro"; pro["sheets"] = []
    r = pro["board"]["design_settings"]["rules"]; r["min_clearance"] = r["min_track_width"] = 0.15; pro["net_settings"]["classes"][0].update(clearance=0.15, track_width=Dn.TRACK, via_diameter=Dn.VIA, via_drill=Dn.DRILL)
    write(F(".kicad_pro"), json.dumps(pro, indent=2) + "\n")


def pt(x, y): import pcbnew; return pcbnew.VECTOR2I(pcbnew.FromMM(float(x) + OX), pcbnew.FromMM(float(y) + OY))
def cu(): import pcbnew as p; return [p.F_Cu, p.In1_Cu, p.In2_Cu, p.In3_Cu, p.In4_Cu][:Dn.LAYERS - 1] + [p.B_Cu]

def pcb():
    import pcbnew; mm = pcbnew.FromMM; b = pcbnew.CreateEmptyBoard(); b.SetCopperLayerCount(Dn.LAYERS); b.GetDesignSettings().SetBoardThickness(mm(1.6)); nets = {}
    def net(n):
        if n not in nets: nets[n] = pcbnew.NETINFO_ITEM(b, n); b.Add(nets[n])
        return nets[n]
    NC = {}
    for n in get(get(parse(open(OUT + "/net.net", encoding="utf8").read()), "nets")[0], "net"):
        name = un(get(n, "name")[0][1])
        if name.startswith("unconnected"):
            for x in get(n, "node"): NC[un(get(x, "ref")[0][1]), un(get(x, "pin")[0][1])] = name
    pads = []; L = cu()
    for ref, c in Dn.C.items():
        lib, name = c["fp"].split(":"); f = pcbnew.FootprintLoad(os.path.join(DIR, lib + ".pretty") if lib == BOARD else LIB + "/footprints/" + lib + ".pretty", name); assert f, c["fp"]
        f.SetFPID(pcbnew.LIB_ID(lib, name)); f.SetReference(ref); f.SetValue(c["value"]); f.SetPath(pcbnew.KIID_PATH("/" + uid("sym", ref))); x, y, a = Dn.P[ref]; b.Add(f); f.SetPosition(pt(x, y)); f.SetOrientationDegrees(a)
        pins = {str(k): v for k, v in c["pins"].items()}; f.Value().SetVisible(False)
        if ref[0] in "RH" or RISER: f.Reference().SetVisible(False)
        if ref[0] == "H" or ref[:2] == "JP": f.SetExcludedFromBOM(True)
        t = f.Reference(); t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); t.SetTextThickness(mm(0.12))
        for p in f.Pads():
            n = pins.get(p.GetNumber()) or NC.get((ref, p.GetNumber()))
            if n: p.SetNet(net(n))
            v, s = p.GetPosition(), p.GetBoundingBox(); th = p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
            pads.append((ref, p.GetNumber() or "0", n or "-", pcbnew.ToMM(v.x) - OX, pcbnew.ToMM(v.y) - OY, pcbnew.ToMM(s.GetWidth()), pcbnew.ToMM(s.GetHeight()), sum(1 << i for i, l in enumerate(L) if th or p.IsOnLayer(l)), int(th), int(p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE)))
    for i, (x, y) in enumerate(Dn.OUTLINE):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(pt(x, y)); s.SetEnd(pt(*Dn.OUTLINE[(i + 1) % len(Dn.OUTLINE)])); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)
    for s, x, y, size, a in Dn.TEXT:
        t = pcbnew.PCB_TEXT(b); t.SetText(s); t.SetPosition(pt(x, y)); t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15)); t.SetLayer(pcbnew.F_SilkS); t.SetTextAngleDegrees(a); b.Add(t)
    for n, l, x1, y1, x2, y2, w in Dn.LANES:
        t = pcbnew.PCB_TRACK(b); t.SetLayer(L[l]); t.SetStart(pt(x1, y1)); t.SetEnd(pt(x2, y2)); t.SetWidth(mm(w)); t.SetNet(net(n)); b.Add(t); pads.append(("lane", "0", n, (x1 + x2) / 2, (y1 + y2) / 2, w, abs(y2 - y1) + w, 1 << l, 0, 0))
    for n, x, y in Dn.VIAS: via(b, net(n), x, y); pads.append(("via", "0", n, x, y, Dn.VIA, Dn.VIA, (1 << Dn.LAYERS) - 1, 1, 1))
    for x1, y1, x2, y2 in Dn.KEEP: pads.append(("keep", "0", "-", (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, (1 << Dn.LAYERS) - 1, 0, 0))
    for x1, y1, x2, y2 in getattr(Dn, "NOVIA", []): pads.append(("novia", "0", "-", (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, 0, 0, 0))      # tracks may pass, vias not
    b.Save(F(".kicad_pcb")); write(OUT + "/pads.txt", "".join(" ".join(str(round(v, 4)) if isinstance(v, float) else str(v).replace(" ", "_") for v in p) + "\n" for p in pads)); print(len(Dn.C), "parts,", len(pads), "pieces of copper")

def via(b, n, x, y):
    import pcbnew; v = pcbnew.PCB_VIA(b); v.SetPosition(pt(x, y)); v.SetWidth(pcbnew.FromMM(Dn.VIA)); v.SetDrill(pcbnew.FromMM(Dn.DRILL)); v.SetNet(n); b.Add(v)


def finish():
    import pcbnew; mm = pcbnew.FromMM; b = pcbnew.LoadBoard(F(".kicad_pcb")); nets = b.GetNetsByName(); L = cu(); seen = set(); segs = []
    for l in open(OUT + "/tracks.txt"):
        w = l.split()
        if w[0] == "V":
            if (w[2], w[3]) not in seen: via(b, nets[w[1]], w[2], w[3]); seen.add((w[2], w[3]))
        else: t = pcbnew.PCB_TRACK(b); t.SetLayer(L[int(w[2])]); t.SetStart(pt(w[3], w[4])); t.SetEnd(pt(w[5], w[6])); t.SetWidth(mm(Dn.TRACK)); t.SetNet(nets[w[1]]); b.Add(t)
    x1, y1, x2, y2 = Dn.FILL
    for l in L:
        z = pcbnew.ZONE(b); z.SetLayer(l); z.SetNet(nets["GND"]); o = z.Outline(); o.NewOutline()
        for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)): o.Append(pt(x, y))
        z.SetLocalClearance(mm(0.2)); z.SetMinThickness(mm(0.2)); z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.3)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones()); b.Save(F(".kicad_pcb"))


def check():
    import collections; bad = 0
    for f, keys in (("erc", None), ("drc", ("violations", "unconnected_items", "schematic_parity"))):
        d = json.load(open(OUT + "/%s.json" % f, encoding="utf8")); v = [x for s in d["sheets"] for x in s["violations"]] if f == "erc" else [x for k in keys for x in d[k]]
        c = collections.Counter((x["severity"], x["type"]) for x in v); print("%s: %s" % (f.upper(), dict(c) or "nothing found")); bad += sum(n for (s, t), n in c.items() if s == "error"); shown = collections.Counter()
        for x in v:
            shown[x["type"]] += 1
            if shown[x["type"]] <= (99 if "-v" in sys.argv else 3): print("  ", x["severity"], x["type"], x["description"][:110], [i["description"][:60] + " @%.2f,%.2f" % (i["pos"]["x"] - OX, i["pos"]["y"] - OY) for i in x["items"]])
    b = parse(open(F(".kicad_pcb"), encoding="utf8").read()); on = {}; face = {}
    for m in get(b, "footprint"):
        r = [un(p[2]) for p in get(m, "property") if un(p[1]) == "Reference"][0]
        for p in get(m, "pad"):
            n = get(p, "net"); face[r, un(p[1])] = un(get(p, "layers")[0][1])
            if n and not un(n[0][-1]).startswith("unconnected"): on.setdefault(un(n[0][-1]), set()).add((r, un(p[1])))
    def want(ok, s): nonlocal bad; print(("ok    " if ok else "WRONG ") + s); bad += not ok
    want(on == {k: set(v) for k, v in Dn.NETS.items()}, "board connections = design.py")
    net = {x: n for n, s in on.items() for x in s}
    from signals import SLOT, HEADER, CHANNEL, DIO_PIN
    if RISER:
        want(all(net["J1", r + str(i + 1)] == net["J2", r + str(i + 1)] and net["J1", r + str(i + 1)].split("_")[0] == n for r in SLOT for i, n in enumerate(SLOT[r])), "98 contacts straight through, named as in signals.py")
        want(all({face["J1", p], face["J2", p]} == {"F.Cu", "B.Cu"} and (face["J1", p] == "F.Cu") == (p[0] in "BD") for p in Dn.slot), "each contact on opposite faces at the two ends")
        want(all(len(on[n]) == 2 for n in ("-5V", "-15V", "+12V")), "-5 V, -15 V, +12 V: only straight through")
        cu_ = [(w[2], float(w[3]), float(w[4]), float(w[7]), int(w[9])) for w in (l.split() for l in open(OUT + "/pads.txt")) if w[0] == "via" and w[2] in ("-5V", "-15V", "+12V")]; near = 9
        for l in open(OUT + "/tracks.txt"):
            w = l.split(); ends = [(float(w[2]), float(w[3]))] if w[0] == "V" else [(float(w[3]) + (float(w[5]) - float(w[3])) * k / 50, float(w[4]) + (float(w[6]) - float(w[4])) * k / 50) for k in range(51)]; r = Dn.VIA / 2 if w[0] == "V" else Dn.TRACK / 2
            for n, vx, vy, _, _ in cu_:
                for x, y in ends:
                    near = min(near, math.hypot(x - vx, y - vy) - Dn.VIA / 2 - r)
                    if w[0] == "V" or w[2] == str(Dn.LAYERS - 1): near = min(near, abs(x - vx) - 0.15 - r)
        want(near > 0.3, "nearest routed copper to -5 V, -15 V, +12 V on the same layer: %.2f mm" % near)
        R = {}
        for r in Dn.C:
            if r[0] == "R": R[net[r, "2"]] = net[r, "1"]
        want(all(R.get(net["J3" if h == "A" else "J4", str(i + 1)]) == n if n else net["J3" if h == "A" else "J4", str(i + 1)] == "GND" for h in Dn.HEADS for i, n in enumerate(HEADER[h])), "every header pin: ground, or its line through its own 470 ohm")
        far = [math.hypot(0, abs(Dn.P[r][0] - Dn.x_of(Dn.col(Dn.where[c["pins"][1]])))) for r, c in Dn.C.items() if r[0] == "R"]; print("      %d resistors, sideways from their contact: %.1f mm at most, %d over 5 mm" % (len(far), max(far), sum(f > 5 for f in far)))
    else:
        want(all(net["J1", str(p)] == net["J2" if DIO_PIN[c][0] == "EXT2" else "J3", str(DIO_PIN[c][1])] for p, c in CHANNEL.items()), "cable pin to DIO channel as in signals.py")
        v = [(float(w[2]), float(w[3])) for w in (l.split() for l in open(OUT + "/tracks.txt")) if w[0] == "V"]; want(not any(a < x < c and b_ < y < d_ for x, y in v for a, b_, c, d_ in Dn.NOVIA), "no via under the header")
    print("ALL RIGHT" if not bad else "%d PROBLEM(S)" % bad); sys.exit(bool(bad))


def pack():
    import glob, zipfile
    with zipfile.ZipFile(F("_gerbers.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(glob.glob(OUT + "/order/*")): z.write(p, os.path.basename(p))

{"sch": sch, "pcb": pcb, "finish": finish, "check": check, "zip": pack}[STEP]()
