"""The logic analyzer's connections, in one place: slot contact -> header pin on the riser -> DIO channel -> FPGA pin.
The FPGA pin file (`python signals.py` writes it), the Pi program and the boards in riser/ all come from this.
Channel n of the DIO (IOnn) is bit n in the FPGA and in every record. Names ending in # are active low."""

# header pins 1-40, None = ground. The strobes IOW and IOR have a ground on both sides; no line is more than two wires from one.
G = None
HEADER = {
    "A": ["SD7", "SD6", G, "SD5", "SD4", G, "SD3", "SD2", G, "SD1", "SD0", "SA14", G, "IOW#", G, "SA13", "SA12", "SA11", G, "IOR#", G, "SA9", "SA6", "SA1", G,
          "IOCS16#", "DACK6#", G, "DRQ6", "SD8", "SD9", G, "SD10", "SD11", G, "SD12", "SD13", G, "SD14", "SD15"],
    "B": ["RESETDRV", "IRQ9", G, "SMEMW#", "SMEMR#", G, "SD3", "SD2", G, "SD1", "SD0", "IOCHRDY", G, "IOW#", G, "AEN", "SA19", "SA18", G, "IOR#", G, "SA17", "SA16", "REFRESH#", G,
          "BCLK", "TC", G, "IRQ3", "BALE", "SA0", G, "SBHE#", "MEMCS16#", G, "IOCS16#", "LA20", G, "DACK6#", "DRQ6"],
}
# header pin -> DIO channel (made by the cable board), the same for both headers
CHANNEL = {1: 27, 2: 17, 4: 8, 5: 21, 7: 26, 8: 18, 10: 25, 11: 19, 12: 24, 14: 16, 16: 20, 17: 23, 18: 22, 20: 0,
           22: 15, 23: 1, 24: 14, 26: 2, 27: 13, 29: 3, 30: 12, 31: 4, 33: 11, 34: 5, 36: 10, 37: 6, 39: 9, 40: 7}
LINES = {h: {CHANNEL[i + 1]: n for i, n in enumerate(p) if n} for h, p in HEADER.items()}           # header -> channel -> signal
BIT = {h: {n: c for c, n in l.items()} for h, l in LINES.items()}                                   # header -> signal -> channel
STROBES = (0, 16, 8, 21)                 # channels the FPGA can use as strobes: IOR#, IOW#, and on header B SMEMW#, SMEMR#

# slot contacts
SLOT = {"A": "IOCHCK# SD7 SD6 SD5 SD4 SD3 SD2 SD1 SD0 IOCHRDY AEN SA19 SA18 SA17 SA16 SA15 SA14 SA13 SA12 SA11 SA10 SA9 SA8 SA7 SA6 SA5 SA4 SA3 SA2 SA1 SA0".split(),
        "B": "GND RESETDRV +5V IRQ9 -5V DRQ2 -15V 0WS# +12V GND SMEMW# SMEMR# IOW# IOR# DACK3# DRQ3 DACK1# DRQ1 REFRESH# BCLK IRQ7 IRQ6 IRQ5 IRQ4 IRQ3 DACK2# TC BALE +5V OSC GND".split(),
        "C": "SBHE# LA23 LA22 LA21 LA20 LA19 LA18 LA17 MEMR# MEMW# SD8 SD9 SD10 SD11 SD12 SD13 SD14 SD15".split(),
        "D": "MEMCS16# IOCS16# IRQ10 IRQ11 IRQ12 IRQ15 IRQ14 DACK0# DRQ0 DACK5# DRQ5 DACK6# DRQ6 DACK7# DRQ7 +5V MASTER# GND".split()}

# iCE40-DIO: channel -> its header (EXT2 2x10, EXT1 2x7), and pin of GPIO1. From Olimex's iCE40-DIO board file, Rev A.
DIO_PIN = {**{c: ("EXT2", 5 + 2 * c) for c in range(8)}, **{c: ("EXT2", 36 - 2 * c) for c in range(8, 16)},
           **{16 + c: ("EXT1", 3 + 2 * c) for c in range(4)}, 20: ("EXT1", 11), 21: ("EXT1", 13), 22: ("EXT1", 14), 23: ("EXT1", 12), **{c: ("EXT1", 58 - 2 * c) for c in range(24, 28)}}
GPIO1 = [5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 29, 31, 33, 34, 32, 30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10]
# iCE40HX1K-EVB Rev B: pin of GPIO1 -> pin of the FPGA (VQ100). From Olimex's board file, the same as in their GPIO1-VQ100.txt.
VQ100 = {5: 1, 7: 2, 9: 3, 10: 40, 11: 4, 12: 51, 13: 7, 14: 37, 15: 8, 16: 36, 17: 9, 18: 34, 19: 10, 20: 33, 21: 12, 22: 30, 23: 13, 24: 29, 25: 16, 26: 28, 27: 18, 28: 27, 29: 19, 30: 26, 31: 20, 32: 25, 33: 21, 34: 24}
RAM_A = [79, 80, 81, 82, 83, 85, 86, 87, 89, 90, 91, 93, 94, 95, 96, 97, 99, 100]
RAM_DQ = [62, 63, 64, 65, 66, 68, 69, 71, 72, 60, 59, 57, 56, 54, 53, 52]

for _h, _p in HEADER.items():
    assert len(_p) == 40 and sum(x is None for x in _p) == 12 and all((x is None) == (i + 1 not in CHANNEL) for i, x in enumerate(_p)), _h
    assert all(x in sum(SLOT.values(), []) for x in _p if x) and len(set(_p)) == 29, _h
assert sorted(CHANNEL.values()) == list(range(28)) and len(set(DIO_PIN.values())) == 28
assert [LINES["B"][c] for c in STROBES] == ["IOR#", "IOW#", "SMEMW#", "SMEMR#"] and [LINES["A"][c] for c in STROBES[:2]] == ["IOR#", "IOW#"]


def pcf():
    o = ["# Olimex iCE40HX1K-EVB Rev B with iCE40-DIO. Made by signals.py", "set_io clk100 15",
         "set_io spi_sck 48     # PGM1 pin 9", "set_io spi_mosi 45    # PGM1 pin 8", "set_io spi_miso 46    # PGM1 pin 7", "set_io spi_cs_n 49    # PGM1 pin 10, shared with the flash chip"]
    o += ["set_io in[%d] %d    # IO%02d, GPIO1 pin %d: %s / %s" % (c, VQ100[g], c, g, LINES["A"][c], LINES["B"][c]) for c, g in enumerate(GPIO1)]
    o += ["set_io ram_a[%d] %d" % x for x in enumerate(RAM_A)] + ["set_io ram_dq[%d] %d" % x for x in enumerate(RAM_DQ)] + ["set_io ram_cs_n 78", "set_io ram_oe_n 74", "set_io ram_we_n 73"]
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    import os
    open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "analyzer.pcf"), "w", newline="\n").write(pcf())
    for h in "AB": print("Header %s:" % h, " ".join("%d:%s" % (i + 1, n) for i, n in enumerate(HEADER[h]) if n))
