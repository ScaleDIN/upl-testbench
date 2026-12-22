"""Step 1 of the board: outline, holes, parts and planes (KiCad's own Python). Coordinates in mm from the board's top left corner,
seen from the parts side, as measured on the original CPU board (../README.md)."""
import json, os, sys, uuid, pcbnew
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
from design import C, V5, V33, GND
NS = uuid.UUID("5f0a7e0e-3b0d-4c55-9a57-2f1f5f1c0a01"); uid = lambda *a: str(uuid.uuid5(NS, "/".join(map(str, a))))
LIB = os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad") + "/footprints/"; OX, OY = 50, 30
W, H = 145, 173; mm = pcbnew.FromMM; pt = lambda x, y: pcbnew.VECTOR2I(mm(x + OX), mm(y + OY))
AX, AY = 19.65, 25.5                                       # slot pin A1
FPGA, PI = (58, 19), (56, 104)                             # corners of the two boards on spacers

P = {"J1": (AX, AY, 0)}
Y = {"U1": 26.5, "U3": 42.2, "U4": 56.6, "U8": 71, "U5": 85.4, "U6": 99.8, "U7": 114.2, "U9": 128.6, "U2": 144.3}
for u, y in Y.items(): P[u] = (36, y, 180 if u in ("U3", "U4", "U5", "U6", "U7") else 0)
P.update(J2=(50, 27, 0), J3=(50, 74, 0), J4=(50, 118, 0), J6=(61.5, 98.8, 90), J5=(123, 98.8, 90))
P.update(H1=(7.15, 10.5, 0), H2=(131.15, 10.5, 0), H3=(7.15, 165.5, 0), H4=(131.15, 165.5, 0))
for i, (x, y) in enumerate(((3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5))): P["H%d" % (i + 5)] = (PI[0] + x, PI[1] + y, 0)
for i, (x, y) in enumerate(((20, 23), (64, 23), (20, 62), (64, 62))): P["H%d" % (i + 9)] = (FPGA[0] + x, FPGA[1] + y, 0)
P.update(X1=(18, 13.5, 0), C1=(42, 9, 0), F1=(51, 9, 0), C2=(79, 9, 0), J7=(91, 9.5, 0), LS1=(64, 166.5, 0), Q2=(82, 166.5, 0), D1=(88, 166.5, 0), D2=(104, 166.5, 0), Q1=(45.5, 158.5, 0))

def slot_y(net):
    for k, n in C["J1"]["pins"].items():
        if n == net: return AY + 2.54 * (int(k[1:]) - 1) + (86.36 if k[0] in "CD" else 0)
R = {r: c for r, c in C.items() if r[0] == "R" and r[1].isdigit()}
left = sorted((slot_y([n for n in c["pins"].values() if n not in (V5, GND, "IRQ_PULL")][0]), r) for r, c in R.items() if c["block"] == "pull")
y = 21.0
for i, (t, r) in enumerate(left): y = max(y, min(t - 1, 156 - 4.55 * (len(left) - 1 - i))) if i else 21.0; P[r] = (8.6, y, 0); y += 4.55
P["RN1"] = (3, 27, 270); P["RN2"] = (3, 126, 270); P["JP1"] = (4, 80, 90)
# between slot and chips: series resistors and the chips' capacitors, as near as possible to where they belong
mid = []
for r, c in R.items():
    if c["block"] == "series": mid.append((slot_y(c["pins"][2]), r, 26.2, 180))
for r, c in C.items():
    if c.get("near"):
        u = c["near"]
        if u == "X1": P[r] = (17, 18.4, 0); continue
        rot = P[u][2] == 180; top = P[u][1]
        if u in ("U1", "U2"):
            if c["pins"][1] == V5: mid.append((top - 7, r, 26.2, 0))
            else: P[r] = (44.6, top - 7, 90)
        elif rot: mid.append((top + 5.7, r, 26.2, 0))
        else: P[r] = (44.6, top - 5.7, 90)
mid.sort(); y = 0
for t, r, x, a in mid: y = max(y, t); P[r] = (x, y, a); y += 2.6
ctl = [r for r, c in R.items() if c["block"] == "ctl"]
for i, r in enumerate(ctl): P[r] = (52 if i < 2 else 38, 154 + 2.8 * i if i < 2 else 159.5, 0)
pw = [r for r, c in R.items() if c["block"] == "power"]; P[pw[0]] = (76, 166.5, 180); P[pw[1]] = (99, 166.5, 180)
pi = [r for r, c in R.items() if c["block"] == "pi"]; P[pi[0]] = (91, 88.4, 90); P[pi[1]] = (96, 88.4, 90); P["JP2"] = (106, 89, 0); P["JP3"] = (114, 89, 0)
last = [r for r, c in C.items() if c["value"] == "10u 10V"][0]; P[last] = (46.8, 108, 90)
missing = set(C) - set(P); assert not missing, missing

b = pcbnew.CreateEmptyBoard(); b.SetCopperLayerCount(4); ds = b.GetDesignSettings(); ds.SetBoardThickness(mm(1.6))
b.SetLayerName(pcbnew.In1_Cu, "GND.Cu"); b.SetLayerName(pcbnew.In2_Cu, "PWR.Cu"); b.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER); b.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_POWER)
nets = {}
for c in C.values():
    for n in c["pins"].values():
        if n and n not in nets: nets[n] = pcbnew.NETINFO_ITEM(b, n); b.Add(nets[n])
from sexp import parse, get, un             # unconnected pins get the names KiCad gives them
NC = {}
for n in get(get(parse(open(HERE + "/out/upl.net", encoding="utf8").read()), "nets")[0], "net"):
    name = un(get(n, "name")[0][1])
    if name.startswith("unconnected"):
        for x in get(n, "node"): NC[un(get(x, "ref")[0][1]), un(get(x, "pin")[0][1])] = name
for ref, c in C.items():
    lib, name = c["fp"].split(":"); f = pcbnew.FootprintLoad(HERE + "/upl.pretty" if lib == "upl" else LIB + lib + ".pretty", name); assert f, c["fp"]
    f.SetFPID(pcbnew.LIB_ID(lib, name)); f.SetReference(ref); f.SetValue(c["value"]); f.SetPath(pcbnew.KIID_PATH("/" + uid("sym", ref)))
    x, y, a = P[ref]; b.Add(f); f.SetPosition(pt(x, y)); f.SetOrientationDegrees(a)
    pins = {str(k): v for k, v in c["pins"].items()}
    for p in f.Pads():
        n = pins.get(p.GetNumber())
        if not n and (ref, p.GetNumber()) in NC:
            n = NC[ref, p.GetNumber()]
            if n not in nets: nets[n] = pcbnew.NETINFO_ITEM(b, n); b.Add(nets[n])
        if n: p.SetNet(nets[n])
    if ref[0] == "H" or ref[:2] == "JP": f.SetExcludedFromBOM(True)
    f.Value().SetVisible(False); t = f.Reference(); size = 0.8 if ref[0] in "RCDQ" and ref[1].isdigit() else 1.0
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15)); t.SetTextAngleDegrees(0)
    if ref[0] == "U": t.SetPosition(pt(43.6, y))
    elif ref[:2] == "RN": t.SetPosition(pt(3, y - 2.6))
    elif ref == "JP1": t.SetPosition(pt(4, y + 3.6))
    elif ref in ("R39", "R40"): t.SetPosition(pt(x + 2.6, y))
    elif ref[0] == "J" and ref in ("J2", "J3", "J4"): t.SetPosition(pt(x + 5, y + 1))
    elif 26 < x < 26.5: t.SetPosition(pt(22.9, y))
    elif ref[0] == "C" and a == 90 and x < 50: t.SetPosition(pt(x, y - 2.6))
    elif ref[0] == "H": t.SetVisible(False)
line = lambda x1, y1, x2, y2, l, w: (lambda s: (s.SetShape(pcbnew.SHAPE_T_SEGMENT), s.SetStart(pt(x1, y1)), s.SetEnd(pt(x2, y2)), s.SetLayer(l), s.SetWidth(mm(w)), b.Add(s)))(pcbnew.PCB_SHAPE(b))
def rect(x1, y1, x2, y2, l, w):
    for q in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)): line(*q, l, w)
rect(0, 0, W, H, pcbnew.Edge_Cuts, 0.1)
rect(FPGA[0], FPGA[1], FPGA[0] + 67, FPGA[1] + 65, pcbnew.F_SilkS, 0.15); rect(PI[0], PI[1], PI[0] + 85, PI[1] + 56, pcbnew.F_SilkS, 0.15)
def text(s, x, y, size=1.5, a=0, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(b); t.SetText(s); t.SetPosition(pt(x, y)); t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15)); t.SetLayer(layer); t.SetTextAngleDegrees(a); b.Add(t)
text("Olimex iCE40HX8K-EVB\nEXT connectors on this side <-", 100, 60, 1.6); text("Raspberry Pi 3 / 4\n40-pin header at this edge, USB ->", 98, 118, 1.6); text("UPL CPU adapter  rev A", 98, 150, 2); text("A1", AX + 4, AY, 1.2); text("B7 = -15 V!", 98, 155, 1.2)
def zone(net, layer, pts, prio=0, clr=0.25):
    z = pcbnew.ZONE(b); z.SetLayer(layer); z.SetNet(nets[net]); o = z.Outline(); o.NewOutline()
    for x, y in pts: o.Append(pt(x, y))
    z.SetLocalClearance(mm(clr)); z.SetMinThickness(mm(0.2)); z.SetThermalReliefGap(mm(0.3)); z.SetThermalReliefSpokeWidth(mm(0.5)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetAssignedPriority(prio); b.Add(z); return z
e = 0.6
zone(GND, pcbnew.In1_Cu, [(e, e), (W - e, e), (W - e, H - e), (e, H - e)])
zone(V5, pcbnew.In2_Cu, [(e, e), (61, e), (61, 17), (54.5, 17), (54.5, H - e), (e, H - e)]); zone("+5V_PI", pcbnew.In2_Cu, [(62, e), (W - e, e), (W - e, H - e), (55.5, H - e), (55.5, 18), (62, 18)])
b.Save(HERE + "/upl_adapter.kicad_pcb")
# what the router needs: pads, holes, keep-outs
pads = []
for f in b.GetFootprints():
    for p in f.Pads():
        q = p.GetPosition(); s = p.GetBoundingBox(); th = p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
        pads.append(dict(ref=f.GetReference(), num=p.GetNumber(), net=p.GetNetname(), x=pcbnew.ToMM(q.x) - OX, y=pcbnew.ToMM(q.y) - OY, w=pcbnew.ToMM(s.GetWidth()), h=pcbnew.ToMM(s.GetHeight()), th=th, np=p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH, round=p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE))
json.dump(pads, open(HERE + "/out/pads.json", "w")); print(len(b.GetFootprints()), "footprints,", len(pads), "pads")
