"""Four footprints of our own in upl.pretty, made from KiCad's:
- the SMD fuse holder and the SMD electrolytics, with a group of vias at each pad: the current goes to the inner layers, and one via isn't enough
- the buzzer with its pins 6.5 mm apart: those without a tone generator of their own have that, not 7.6
- one place for the 14.318 MHz oscillator in three sizes: DIP-14, DIP-8 and 7 x 5 mm SMD. Their corners mean the same, so touching pads share a net."""
import os
from sexp import *
HERE = os.path.dirname(os.path.abspath(__file__)); LIB = os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad") + "/footprints/"
def load(path, name, descr):
    m = parse(open(LIB + path + ".kicad_mod", encoding="utf8").read()); m[1] = q(name)
    m[:] = [x for x in m if not (isinstance(x, list) and x[0] in ("model", "descr", "tags"))]; m.insert(4, ["descr", q(descr)]); return m
def save(m, name): open(os.path.join(HERE, "upl.pretty", name + ".kicad_mod"), "w", encoding="utf8", newline="\n").write(dump(m) + "\n")
def copper(n, x, w, h): return ["pad", q(n), "smd", "rect", ["at", x, 0], ["size", w, h], ["layers", q("F.Cu")], ["zone_connect", 2]]        # under the solder mask
def via(n, x, y): return ["pad", q(n), "thru_hole", "circle", ["at", x, y], ["size", 0.6, 0.6], ["drill", 0.3], ["layers", q("*.Cu")], ["zone_connect", 2]]
def with_vias(path, name, descr, x1, x2, h, xs, ys):
    m = load(path, name, descr)
    for n, s in (("1", -1), ("2", 1)): m += [copper(n, round(s * (x1 + x2) / 2, 3), round(x2 - x1, 3), h)] + [via(n, s * x, y) for x in xs for y in ys]
    save(m, name)
with_vias("Fuse.pretty/Fuseholder_Littelfuse_Nano2_154x", "Fuseholder_154_vias", "Littelfuse 154 series SMD holder with fuse, 8 vias at each pad", 1.2, 7.4, 3.8, (6.0, 7.0), (-1.5, -0.5, 0.5, 1.5))
with_vias("Capacitor_SMD.pretty/CP_Elec_8x10", "CP_Elec_8x10_vias", "SMD electrolytic 8 x 10 mm, 3 vias at each pad", 1.6, 6.0, 2.5, (5.6,), (-0.9, 0, 0.9))
m = load("Oscillator.pretty/Oscillator_DIP-14", "Oscillator_DIP14_DIP8_SMD7050", "Oscillator, one of: DIP-14, DIP-8, SMD 7 x 5 mm (pads 1, 2, 3, 4 are 1, 7, 8, 14 here)")
import copy
dip = {un(p[1]): p for p in get(m, "pad")}
for n in ("7", "8"):                     # the half-size can ends 7.62 mm earlier
    p = copy.deepcopy(dip[n]); a = get(p, "at")[0]; a[1] = "7.62"; m.append(p)
for n, x, y in (("1", 1.27, -1.71), ("7", 6.35, -1.71), ("8", 6.35, -5.91), ("14", 1.27, -5.91)):
    m.append(["pad", q(n), "smd", "rect", ["at", x, y], ["size", 1.8, 2.0], ["layers", q("F.Cu"), q("F.Mask"), q("F.Paste")]])
save(m, "Oscillator_DIP14_DIP8_SMD7050"); 
m = load("Buzzer_Beeper.pretty/Buzzer_12x9.5RM7.6", "Buzzer_12x9.5RM6.5", "Buzzer 12 mm, pins 6.5 mm apart (PUI AT-1224-TWT-5V-2-R)")
for p in get(m, "pad"): a = get(p, "at")[0]; a[1] = {"1": "0.55", "2": "7.05"}[un(p[1])]
save(m, "Buzzer_12x9.5RM6.5"); print("4 footprints")
