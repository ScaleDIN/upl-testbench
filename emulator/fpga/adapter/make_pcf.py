"""Writes ../hx8k-evb.pcf from design.py."""
import re
from design import PINS, GUARD
L = ["# iCE40HX8K-EVB Rev B1 on the adapter board. Made by adapter/make_pcf.py: balls from Olimex's board file, header pins from adapter/design.py.", "set_io clk100 J3"]
for n, b in PINS.items(): L.append("set_io %-10s %s" % (re.sub(r"^(sd|sa)(\d+)$", r"\1[\2]", n), b))
L += ["# PGM1, the same wires as in the speed test", "set_io spi_sck R11", "set_io spi_mosi P12", "set_io spi_miso P11", "set_io spi_cs_n T16", "set_io attn L11", "# unused ribbon wires, driven low as screens"]
L += ["set_io guard[%d] %s" % (i, b) for i, b in enumerate(GUARD)] + [l.strip() for l in open("../speedtest.pcf") if l.startswith(("set_io ram_", "set_io led"))]
open("../hx8k-evb.pcf", "w", newline="\n").write("\n".join(L) + "\n"); print(len(L), "lines,", len(GUARD), "screens")
