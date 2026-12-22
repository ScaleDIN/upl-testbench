"""parts.csv from design.py, and the zip with the order files."""
import csv, glob, re, zipfile
from design import C
g = {}
for r, c in C.items():
    if r[0] != "H" and r[:2] != "JP": g.setdefault((c["value"], c["fp"].split(":")[1]), []).append(r)
key = lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r)))
extra = [("Fuse T 4 A, 5x20 mm", 1, "for F1"), ("Tall Pi stacking header 2x20, 2.54 mm: 8.4 mm body + 10.5 mm pins in a plastic frame", 1, "soldered into J6 instead of an ordinary socket"),
         ("Ribbon cable 10-way, 2.54 mm IDC, about 8 cm", 1, "J5 through the opening to PGM1"), ("Spacers M3 with screws, LENGTH = MEASURED GAP of the plugged 1.27 mm connectors (about 6-7 mm)", 4, "FPGA board"),
         ("Spacers M2.5 with screws, LENGTH = Pi board to the end of the header's frame (about 18 mm)", 4, "computer board"), ("Olimex iCE40HX8K-EVB", 1, ""), ("Raspberry Pi 4 or one with the same header", 1, "")]
with open("parts.csv", "w", newline="", encoding="utf8") as f:
    w = csv.writer(f); w.writerow(["Quantity", "Part", "Footprint", "Reference"])
    for (v, fp), r in sorted(g.items(), key=lambda k: key(sorted(k[1], key=key)[0])): w.writerow([len(r), v, fp, " ".join(sorted(r, key=key))])
    for v, n, note in extra: w.writerow([n, v, "", note])
with zipfile.ZipFile("upl_adapter_gerbers.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(glob.glob("order/*")): z.write(p, p.split("/")[-1].split("\\")[-1])
print(sum(len(r) for r in g.values()), "parts in", len(g), "kinds")
