"""The adapter board's parts and connections, in one place. Everything else (schematic, board, FPGA pin file) is made from this.
net names: SLOT_x = 5 V side, plain names = 3.3 V side (the FPGA's names in top.v)."""
from olimex_pins import EXT

C = {}                                   # ref -> dict(sym, value, fp, pins={number: net or None}, block)
def part(ref, sym, value, fp, pins, block): C[ref] = dict(sym=sym, value=value, fp=fp, pins=pins, block=block)
V5, V33, GND = "+5V", "+3V3", "GND"
R0805, C0805 = "Resistor_SMD:R_0805_2012Metric_Pad1.20x1.40mm_HandSolder", "Capacitor_SMD:C_0805_2012Metric_Pad1.18x1.45mm_HandSolder"

# ---- the ISA slot
A = ["IOCHCK"] + ["SD%d" % i for i in range(7, -1, -1)] + ["IOCHRDY", "AEN"] + ["SA%d" % i for i in range(19, -1, -1)]
B = [GND, "RESETDRV", V5, "IRQ9", None, "DRQ2", None, "0WS", None, GND, "SMEMW", "SMEMR", "IOW", "IOR", "DACKX", "DRQ3", "DACKX", "DRQ1", "REFRESH", "BCLK",
     "IRQ7", "IRQ6", "IRQ5", "IRQ4", "IRQ3", "DACKX", "TC", "BALE", V5, "OSC", GND]           # 5, 7, 9: -5 V, -15 V (!), +12 V
Cc = ["SBHE"] + ["LA%d" % i for i in range(23, 16, -1)] + ["MEMR", "MEMW"] + ["SD%d" % i for i in range(8, 16)]
D = ["MEMCS16", "IOCS16", "IRQ10", "IRQ11", "IRQ12", "IRQ15", "IRQ14", "DACKX", None, "DACKX", None, "DACK6", "DRQ6", "DACKX", None, V5, "MASTER", GND]
isa = {}
for row, names in (("A", A), ("B", B), ("C", Cc), ("D", D)):
    for i, n in enumerate(names):
        if n in ("DRQ1", "DRQ2", "DRQ3"): n = None
        if n in ("LA17", "LA18", "LA19"): n = "SA" + n[2:]                                     # the same address lines
        isa["%s%d" % (row, i + 1)] = n if n in (None, V5, GND) else "SLOT_" + n
part("J1", "upl:ISA_Slot_16bit", "ISA socket 98-pin", "upl:ISA_Socket_98", isa, "slot")

# ---- level shifters
def u4245(ref, slot, fpga):
    p = {1: V5, 2: "sd_rd", 11: GND, 12: GND, 13: GND, 22: "OE_N", 23: V33, 24: V33}
    for i in range(8): p[3 + i] = slot[i]; p[21 - i] = fpga[i]
    part(ref, "upl:SN74LVC4245A", "SN74LVC4245ADW", "Package_SO:SOIC-24W_7.5x15.4mm_P1.27mm", p, "shift")
def u541(ref, value, a, y, vcc, oe):
    """a, y: bit 7 first, the order from top to bottom on the board (AHCT) or bit 0 first (LVC)."""
    p = {1: oe, 19: oe, 10: GND, 20: vcc}
    for i in range(8): p[2 + i] = a[i]; p[18 - i] = y[i]
    part(ref, "74xx:74AHCT541", value, "Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm", p, "shift")
S5 = lambda *n: ["SLOT_" + x if x else None for x in n]
u4245("U1", S5(*["SD%d" % i for i in range(7, -1, -1)]), ["sd%d" % i for i in range(7, -1, -1)])
u4245("U2", S5(*["SD%d" % i for i in range(8, 16)]), ["sd%d" % i for i in range(8, 16)])
SER = {"IOR", "IOW", "MEMR", "MEMW", "BALE", "BCLK"}                                           # with 33 ohm in series
OUT = {"U3": "AEN SMEMW SA19 SMEMR IOW IOR SA18 SA17", "U4": "SA16 SA15 SA14 SA13 SA12 SA11 SA10 SA9", "U5": "SA8 SA7 SA6 SA5 SA4 SA3 SA2 SA1",
       "U6": "SA0 BCLK TC BALE SBHE LA23 LA22 LA21", "U7": "LA20 MEMR MEMW DACK6 RESETDRV - - -"}
LOW = {"IOR": "ior_n", "IOW": "iow_n", "MEMR": "memr_n", "MEMW": "memw_n", "SMEMR": "memr_n", "SMEMW": "memw_n", "SBHE": "sbhe_n", "DACK6": "dack6_n"}
def fp_name(n): return LOW.get(n) or ("sa%s" % n[2:] if n[:2] in ("SA", "LA") else n.lower())
for ref, s in OUT.items():
    s = s.split()
    a = [GND if n == "-" else fp_name(n) for n in s]; y = [None if n == "-" else ("DRV_" if n in SER else "SLOT_") + n for n in s]
    u541(ref, "74AHCT541 (SO-20W)", a[::-1], y[::-1], V5, "OE_N")
IN1, IN2 = "IRQ7 IRQ6 IRQ5 IRQ4 IRQ3 IRQ9 IOCHRDY -".split(), "MEMCS16 IOCS16 IRQ10 IRQ11 IRQ12 IRQ15 IRQ14 DRQ6".split()
inn = lambda n: {"IOCS16": "iocs16_n", "MEMCS16": "memcs16_n"}.get(n, n.lower())
for ref, s in (("U8", IN1), ("U9", IN2)):
    u541(ref, "SN74LVC541ADW", [GND if n == "-" else "SLOT_" + n for n in s], [None if n == "-" else inn(n) for n in s], V33, GND)

# ---- resistors
rn = [0]
def res(value, a, b, block="pull"): rn[0] += 1; part("R%d" % rn[0], "Device:R", value, R0805, {1: a, 2: b}, block)
for n in ("IOR", "IOW", "MEMR", "MEMW", "BALE", "BCLK"): res("33", "DRV_" + n, "SLOT_" + n, "series")
res("33", "OSC_OUT", "SLOT_OSC", "series")
for n in ("IOR", "IOW", "MEMR", "MEMW", "SMEMR", "SMEMW", "DACK6", "RESETDRV", "REFRESH", "DACKX", "IOCHCK", "MASTER"): res("4k7", V5, "SLOT_" + n)
res("1k", V5, "SLOT_IOCHRDY"); res("1k", V5, "SLOT_0WS"); res("1k", V5, "SLOT_IOCS16"); res("1k", V5, "SLOT_MEMCS16")     # not the 330 ohm of a PC: D7 on the Digital Board, which pulls IOCS16 low, is a 74HCT125 (6 mA)
res("10k", "SLOT_DRQ6", GND)
for n in (3, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15): res("10k", "IRQ_PULL", "SLOT_IRQ%d" % n)
part("JP1", "Jumper:SolderJumper_3_Bridged12", "IRQ pull: up / down", "Jumper:SolderJumper-3_P1.3mm_Bridged12_RoundedPad1.0x1.5mm", {1: V5, 2: "IRQ_PULL", 3: GND}, "pull")
part("RN1", "Device:R_Network08", "8x10k SIP-9", "Resistor_THT:R_Array_SIP9", {1: V5, **{2 + i: "SLOT_SD%d" % (7 - i) for i in range(8)}}, "pull")
part("RN2", "Device:R_Network08", "8x10k SIP-9", "Resistor_THT:R_Array_SIP9", {1: V5, **{2 + i: "SLOT_SD%d" % (8 + i) for i in range(8)}}, "pull")

# ---- level shifters off until the FPGA says so
part("Q1", "Transistor_BJT:MMBT3904", "MMBT3904", "Package_TO_SOT_SMD:SOT-23", {1: "Q1_B", 2: GND, 3: "OE_N"}, "ctl")
res("4k7", "buf_on", "Q1_B", "ctl"); res("10k", "Q1_B", GND, "ctl"); res("4k7", V5, "OE_N", "ctl")

# ---- 14.318 MHz for the slot
part("X1", "Oscillator:CXO_DIP14", "14.31818 MHz 5 V", "Oscillator:Oscillator_DIP-14", {1: None, 7: GND, 8: "OSC_OUT", 14: V5}, "ctl")

# ---- FPGA board: three 40-way 1.27 mm ribbons, and the 10-way programming connector
HDR = {"J2": ("EXT1", ["U1", "U3", "U4"]), "J3": ("EXT2", ["U8", "U5", "U6"]), "J4": ("EXT3", ["U7", "U9", "U2"])}
STROBES = {"ior_n", "iow_n", "memr_n", "memw_n", "bale", "bclk", "dack6_n", "aen", "resetdrv", "buf_on"}  # nothing busy beside them in the ribbon
PINS, GUARD = {}, []                     # FPGA net -> ball; unused header pins, driven low as screens
def fpga_side(ref):
    p = C[ref]["pins"]
    if ref in ("U1", "U2"): o = [21 - i for i in range(8)]
    elif ref in ("U8", "U9"): o = [18 - i for i in range(8)]
    else: o = [9 - i for i in range(8)]
    return [p[k] for k in o if p[k] not in (None, GND)]
seen = set()
for j, (ext, chips) in HDR.items():
    want = [n for u in chips for n in fpga_side(u) if not (n in seen or seen.add(n))]
    if j == "J2": want = ["sd_rd"] + want
    if j == "J4": want = want + ["buf_on"]
    pins = sorted(EXT[ext]); extra = len(want) - sum(k & 1 for k in pins); use, k = {}, 7
    # odd pins in order; an even pin only between two signals that may have neighbours
    i = 0
    for k in pins:
        if i == len(want): break
        if k & 1: use[k] = want[i]; i += 1
        elif extra > 0 and k - 1 in use and use[k - 1] not in STROBES and want[i] not in STROBES and (i + 1 == len(want) or want[i + 1] not in STROBES): use[k] = want[i]; i += 1; extra -= 1
    assert i == len(want), (j, i, len(want))
    p = {1: V5, 2: GND, 3: V33, 4: GND, 5: V33, 6: None, 8: GND}
    for k in pins:
        p[k] = use.get(k)
        if k in use: PINS[use[k]] = EXT[ext][k][1]
        else: GUARD.append(EXT[ext][k][1])
    part(j, "Connector_Generic:Conn_02x20_Odd_Even", "FPGA board " + ext, "upl:Header_2x20_P1.27mm", p, "fpga")
part("J5", "Connector_Generic:Conn_02x05_Odd_Even", "FPGA board PGM1", "Connector_IDC:IDC-Header_2x05_P2.54mm_Vertical",
     {1: None, 2: GND, 3: "attn", 4: "spi_cs_n", 5: "cdone", 6: "creset", 7: "spi_miso", 8: "FPGA_MOSI", 9: "FPGA_SCK", 10: "flash_cs_n"}, "fpga")

# ---- computer board: Raspberry Pi 40-pin header
pi = {k: None for k in range(1, 41)}
for k in (6, 9, 14, 20, 25, 30, 34, 39): pi[k] = GND
pi.update({2: "+5V_PI", 4: "+5V_PI", 12: "BUZZ", 16: "attn", 18: "creset", 19: "PI_MOSI", 21: "spi_miso", 22: "cdone", 23: "PI_SCK", 24: "PI_CE0", 26: "PI_CE1"})
part("J6", "Connector_Generic:Conn_02x20_Odd_Even", "Computer board (Pi header)", "Connector_IDC:IDC-Header_2x20_P2.54mm_Vertical", pi, "pi")
res("33", "PI_MOSI", "FPGA_MOSI", "pi"); res("33", "PI_SCK", "FPGA_SCK", "pi")
J3P = "Jumper:SolderJumper-3_P1.3mm_Bridged12_RoundedPad1.0x1.5mm"
part("JP2", "Jumper:SolderJumper_3_Bridged12", "FPGA select: CE1 / CE0", J3P, {1: "PI_CE1", 2: "spi_cs_n", 3: "PI_CE0"}, "pi")
part("JP3", "Jumper:SolderJumper_3_Bridged12", "flash select: CE0 / CE1", J3P, {1: "PI_CE0", 2: "flash_cs_n", 3: "PI_CE1"}, "pi")

# ---- power and buzzer
part("F1", "Device:Fuse", "T4A 5x20 mm", "Fuse:Fuseholder_Clip-5x20mm_Littelfuse_111_Inline_P20.00x5.00mm_D1.05mm_Horizontal", {1: V5, 2: "+5V_PI"}, "power")
part("J7", "Connector:Screw_Terminal_01x02", "5 V for the computer board", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal", {1: "+5V_PI", 2: GND}, "power")
for i, net in enumerate((V5, "+5V_PI")): part("C%d" % (i + 1), "Device:C_Polarized", "470u 10V", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm", {1: net, 2: GND}, "power")
n = 3
for u, net in [("U1", V5), ("U1", V33), ("U2", V5), ("U2", V33)] + [("U%d" % i, V5) for i in range(3, 8)] + [("U8", V33), ("U9", V33), ("X1", V5)]:
    part("C%d" % n, "Device:C", "100n", C0805, {1: net, 2: GND}, "power"); C["C%d" % n]["near"] = u; n += 1
part("C%d" % n, "Device:C", "10u 10V", C0805, {1: V33, 2: GND}, "power")
part("LS1", "Device:Buzzer", "Buzzer 5 V, passive, 12 mm", "Buzzer_Beeper:Buzzer_12x9.5RM7.6", {1: "+5V_PI", 2: "BUZZ_C"}, "power")
part("Q2", "Transistor_BJT:MMBT3904", "MMBT3904", "Package_TO_SOT_SMD:SOT-23", {1: "Q2_B", 2: GND, 3: "BUZZ_C"}, "power")
res("1k", "BUZZ", "Q2_B", "power")
part("D1", "Device:D", "1N4148W", "Diode_SMD:D_SOD-123", {1: "+5V_PI", 2: "BUZZ_C"}, "power")   # 1 = cathode
part("D2", "Device:LED", "LED green", "LED_SMD:LED_0805_2012Metric_Pad1.15x1.40mm_HandSolder", {1: GND, 2: "LED_A"}, "power")
res("1k", V33, "LED_A", "power")
for i in range(4): part("H%d" % (i + 1), "Mechanical:MountingHole", "M3, chassis", "upl:Hole_4mm_isolated", {}, "holes")
for i in range(4): part("H%d" % (i + 5), "Mechanical:MountingHole", "M2.5, computer board", "MountingHole:MountingHole_2.7mm_M2.5", {}, "holes")
for i in range(4): part("H%d" % (i + 9), "Mechanical:MountingHole", "M3, FPGA board", "MountingHole:MountingHole_3.2mm_M3", {}, "holes")

NETS = {}
for r, c in C.items():
    for k, net in c["pins"].items():
        if net: NETS.setdefault(net, []).append((r, str(k)))
if __name__ == "__main__":
    single = [n for n, p in NETS.items() if len(p) < 2]; print(len(C), "parts,", len(NETS), "nets; nets with one pin:", single)
    print(len(PINS), "FPGA signals,", len(GUARD), "pins as screens")
    for j in HDR: print(j, " ".join("%d:%s" % (k, v) for k, v in C[j]["pins"].items() if v and k > 5 and v != GND))
