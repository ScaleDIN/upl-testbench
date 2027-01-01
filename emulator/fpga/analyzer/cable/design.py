"""Cable board: the riser's 40-way 1.27 mm ribbon on one side, the iCE40-DIO's EXT2 (20-way) and EXT1 (14-way) on the other. See ../boards.sh."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from signals import CHANNEL, DIO_PIN
NAME, TITLE = "upl_cable", "UPL logic analyzer: riser cable to iCE40-DIO"
W, H, LAYERS = 72.0, 36.0, 2; TRACK, VIA, DRILL, GAP = 0.2, 0.6, 0.3, 0.2
V5, V33, GND = "+5V", "+3V3", "GND"; FLAGS = (("+5V"), ("VDD"), ("GND"))
A = B = Cc = D = []
C, P = {}, {}
def part(ref, sym, value, fp, pins, place): C[ref] = dict(sym=sym, value=value, fp=fp, pins=pins); P[ref] = place
net = {p: "IO%02d" % c for p, c in CHANNEL.items()}
part("J1", "Connector_Generic:Conn_02x20_Odd_Even", "cable to the riser", "cable:Header_2x20_P1.27mm_SMD", {p: net.get(p, GND) for p in range(1, 41)}, (36.065, 7.5, 90))      # the same SMD header as on the riser
e2 = {1: "+5V", 2: GND, 3: None, 4: "VDD"}; e1 = {1: "VDD", 2: GND}
for c, (h, p) in DIO_PIN.items(): (e2 if h == "EXT2" else e1)[p] = "IO%02d" % c
part("J2", "Connector_Generic:Conn_02x10_Odd_Even", "DIO EXT2", "Connector_IDC:IDC-Header_2x10_P2.54mm_Vertical", e2, (39.5, 26.5, 90))
part("J3", "Connector_Generic:Conn_02x07_Odd_Even", "DIO EXT1", "Connector_IDC:IDC-Header_2x07_P2.54mm_Vertical", e1, (8, 26.5, 90))
part("JP1", "Jumper:SolderJumper_2_Bridged", "inputs at 5 V", "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm", {1: "+5V", 2: "VDD"}, (58, 7, 0))
part("C1", "Device:C", "10u 10V", "Capacitor_SMD:C_0805_2012Metric_Pad1.18x1.45mm_HandSolder", {1: "VDD", 2: GND}, (64.5, 7, 0))
for i, (x, y) in enumerate(((3.5, 3.5), (68.5, 3.5))): part("H%d" % (i + 1), "Mechanical:MountingHole", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5", {}, (x, y, 0))
LANES, VIAS, KEEP = [], [], []; NOVIA = [(23.4, 4.2, 48.8, 10.8)]      # no vias under the header: its legs would lie on them
NETS = {}
for r, c in C.items():
    for k, n in c["pins"].items():
        if n: NETS.setdefault(n, []).append((r, str(k)))
OUTLINE = [(0, 0), (W, 0), (W, H), (0, H)]; FILL = (0.6, 0.6, W - 0.6, H - 0.6)
TEXT = [("RISER", 15.5, 9.6, 1, 0), ("DIO EXT1", 15.6, 33.5, 1, 0), ("DIO EXT2", 51, 33.5, 1, 0), ("5 V", 58, 9.6, 1, 0), ("1", 21.8, 9.6, 1, 0)]
SHEET = [("From the riser (cable 1:1)", 40, 30), ("To the iCE40-DIO (cables 1:1). JP1 feeds the DIO's inputs from 5 V instead of its own regulator.", 130, 30)]
PAPER = "A3"
SCH = {"J1": (70, 70), "J2": (160, 60), "J3": (240, 60), "JP1": (160, 110), "C1": (200, 110), "H1": (240, 110), "H2": (260, 110)}
