"""parts.csv from design.py, and the zip with the order files."""
import csv, glob, re, zipfile
from design import C
g = {}
for r, c in C.items():
    if r[0] != "H" and r[:2] != "JP": g.setdefault((c["value"], c["fp"].split(":")[1]), []).append(r)
key = lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r)))
extra = [("Fuse T 4 A, 5x20 mm", 1, "for F1"), ("Ribbon cable 40-way, 1.27 mm connectors, 10 cm, 1:1 (Olimex CABLE-40-40-10CM)", 3, "J2-J4 to EXT1-EXT3"), ("Ribbon cable 10-way, 2.54 mm IDC, about 6 cm", 1, "J5 to PGM1"), ("Ribbon cable 40-way, 2.54 mm IDC, about 6 cm", 1, "J6 to the computer board"),
         ("Spacers M3 x 5 mm with screws", 4, "FPGA board"), ("Spacers M2.5 x 5 mm with screws", 4, "computer board"), ("Olimex iCE40HX8K-EVB", 1, ""), ("Raspberry Pi 4 or one with the same header", 1, "")]
with open("parts.csv", "w", newline="", encoding="utf8") as f:
    w = csv.writer(f); w.writerow(["Quantity", "Part", "Footprint", "Reference"])
    for (v, fp), r in sorted(g.items(), key=lambda k: key(sorted(k[1], key=key)[0])): w.writerow([len(r), v, fp, " ".join(sorted(r, key=key))])
    for v, n, note in extra: w.writerow([n, v, "", note])
with zipfile.ZipFile("upl_adapter_gerbers.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(glob.glob("order/*")): z.write(p, p.split("/")[-1].split("\\")[-1])
print(sum(len(r) for r in g.values()), "parts in", len(g), "kinds")
