"""Step 2 of the board (KiCad's own Python): the router's tracks, ground on the outer layers, fill the areas."""
import json, os, sys, pcbnew
HERE = os.path.dirname(os.path.abspath(__file__)); OX, OY = 50, 30; mm = pcbnew.FromMM; pt = lambda x, y: pcbnew.VECTOR2I(mm(float(x) + OX), mm(float(y) + OY))
b = pcbnew.LoadBoard(HERE + "/upl_adapter.kicad_pcb"); nets = b.GetNetsByName(); W, H = 145, 173
ds = b.GetDesignSettings(); ds.m_MinClearance = mm(0.15); ds.m_TrackMinWidth = mm(0.15); ds.m_ViasMinSize = mm(0.5); ds.m_MinThroughDrill = mm(0.3); ds.m_CopperEdgeClearance = mm(0.4); ds.m_HoleClearance = mm(0.2); ds.m_HoleToHoleMin = mm(0.25); ds.m_MinResolvedSpokes = 1
vias = []
for l in open(HERE + "/out/tracks.txt"):
    w = l.split()
    if w[0] == "V" and (float(w[2]), float(w[3])) in vias: continue          # two pads share it
    if w[0] == "V": v = pcbnew.PCB_VIA(b); v.SetPosition(pt(w[2], w[3])); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3)); v.SetNet(nets[w[1]]); b.Add(v); vias.append((float(w[2]), float(w[3])))
    else: t = pcbnew.PCB_TRACK(b); t.SetLayer((pcbnew.F_Cu, pcbnew.B_Cu)[int(w[2])]); t.SetStart(pt(w[3], w[4])); t.SetEnd(pt(w[5], w[6])); t.SetWidth(mm(0.2)); t.SetNet(nets[w[1]]); b.Add(t)
def zone(layer):
    z = pcbnew.ZONE(b); z.SetLayer(layer); z.SetNet(nets["GND"]); o = z.Outline(); o.NewOutline(); e = 0.6
    for x, y in ((e, e), (W - e, e), (W - e, H - e), (e, H - e)): o.Append(pt(x, y))
    z.SetLocalClearance(mm(0.25)); z.SetMinThickness(mm(0.25)); z.SetThermalReliefGap(mm(0.3)); z.SetThermalReliefSpokeWidth(mm(0.4)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); b.Add(z)
zone(pcbnew.F_Cu); zone(pcbnew.B_Cu)
# ground vias over the board, wherever there is room on all layers
import math
occ = [l.split() for l in open(HERE + "/out/tracks.txt")]; seg = [tuple(map(float, w[3:7])) for w in occ if w[0] == "T"]; pads = json.load(open(HERE + "/out/pads.json")); n = 0
def far(x, y):
    if x < 1.5 or y < 1.5 or x > W - 1.5 or y > H - 1.5: return False
    for p in pads:
        if max(abs(x - p["x"]) - p["w"] / 2, abs(y - p["y"]) - p["h"] / 2) < (1.0 if p["ref"] == "CUT" else 3.6 if p["np"] else 0.7): return False
    for a, c in vias:
        if math.hypot(a - x, c - y) < 1.0: return False
    for x1, y1, x2, y2 in seg:
        dx, dy = x2 - x1, y2 - y1; t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / ((dx * dx + dy * dy) or 1)))
        if math.hypot(x - x1 - t * dx, y - y1 - t * dy) < 0.75: return False
    return True
for i in range(1, 17):
    for k in range(1, 20):
        for ox, oy in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1), (1.5, 1.5), (-1.5, -1.5)):
            x, y = i * 9 + ox, k * 9 + oy
            if far(x, y): v = pcbnew.PCB_VIA(b); v.SetPosition(pt(x, y)); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3)); v.SetNet(nets["GND"]); b.Add(v); vias.append((x, y)); n += 1; break
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); b.Save(HERE + "/upl_adapter.kicad_pcb"); print("tracks", len(seg), "vias", len(vias), "of them for ground", n)
