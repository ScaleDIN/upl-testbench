"""Summary of KiCad's checks, and a comparison of the board with design.py and the FPGA pin file."""
import collections, json, os, sys
from sexp import *
from design import NETS, PINS, GUARD, C
bad = 0
for f, keys in (("erc", None), ("drc", ("violations", "unconnected_items", "schematic_parity"))):
    d = json.load(open("out/%s.json" % f, encoding="utf8")); v = [x for s in d["sheets"] for x in s["violations"]] if f == "erc" else [x for k in keys for x in d[k]]
    c = collections.Counter((x["severity"], x["type"]) for x in v); print("%s: %s" % (f.upper(), dict(c) or "nothing found")); bad += sum(n for (s, t), n in c.items() if s == "error")
    for x in v:
        if x["severity"] == "error" or "-v" in sys.argv: print("  ", x["type"], x["description"][:90], [i["description"][:60] for i in x["items"]])
b = parse(open("upl_adapter.kicad_pcb", encoding="utf8").read()); on = {}
for m in get(b, "footprint"):
    r = [un(p[2]) for p in get(m, "property") if un(p[1]) == "Reference"][0]
    for p in get(m, "pad"):
        n = get(p, "net")
        if n and not un(n[0][-1]).startswith("unconnected"): on.setdefault(un(n[0][-1]), set()).add((r, un(p[1])))
same = on == {k: set(v) for k, v in NETS.items()}; print("board connections = design:", same); bad += not same
pcf = {}
for l in open("../hx8k-evb.pcf"):
    w = l.split("#")[0].split()
    if w: pcf[w[1].replace("[", "").replace("]", "")] = w[2]
name = lambda n: n
wrong = [(n, x, pcf.get(n)) for n, x in PINS.items() if pcf.get(n) != x]; print("FPGA pin file = board: %s" % (not wrong or wrong[:5])); bad += len(wrong)
g = {v for k, v in pcf.items() if k.startswith("guard")}; print("screen pins in the pin file:", g == set(GUARD)); bad += g != set(GUARD)
# do the sockets, seen from below, lie where the plugged-in boards have their pins?
from place import ext_pin, pi_pin, FPGA_HOLES, PI_HOLES
from design import HDR
P = {(p["ref"], p["num"]): (p["x"], p["y"]) for p in json.load(open("out/pads.json"))}; dist = lambda a, b: ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
off = max([dist(P[j, str(n)], ext_pin(e, n)) for j, e in HDR.items() for n in range(1, 41)] + [dist(P["J6", str(n)], pi_pin(n)) for n in range(1, 41)] + [dist(P["H%d" % (i + 5), ""], h) for i, h in enumerate(PI_HOLES + FPGA_HOLES)])
print("sockets and holes under the boards' own: %s (largest error %.3f mm)" % (off < 0.02, off)); bad += off >= 0.02
print("ALL RIGHT" if not bad else "%d PROBLEM(S)" % bad); sys.exit(bool(bad))
