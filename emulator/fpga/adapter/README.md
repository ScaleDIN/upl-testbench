# Adapter board, rev A (never built)

Replaces the UPL's CPU board: an ISA slot for the riser, level shifters, and places for a Raspberry Pi and an Olimex iCE40HX8K-EVB.
**Run `../SPEEDTEST.md` before ordering.** Then check the paper template against the original board.

![The board, parts side](board.png)

| File | What |
|---|---|
| `upl_adapter.kicad_pro`, `.kicad_sch`, `.kicad_pcb` | KiCad 10 project |
| `upl_adapter_schematic.pdf` | schematic, one A1 sheet |
| `upl_adapter_gerbers.zip` | for the PCB maker: **145 x 173 mm, 4 layers, 1.6 mm**, tracks and gaps 0.2 mm, smallest hole 0.3 mm |
| `paper_template_1to1.pdf` | print at 100 % and lay it on the original board |
| `parts.csv` | parts list, with cables and spacers |
| `design.py` | **the source**: parts and connections. `sh build.sh` makes everything else from it, including the routing |

Changes made by hand in KiCad are overwritten by `build.sh`.

## Checked (2026-12-23)
- KiCad's electrical and design rule checks: no errors, nothing unconnected, board = schematic. A few label overlaps are left.
- Board = `design.py` = the FPGA pin file `../hx8k-evb.pcf` (made by `make_pcf.py`). The FPGA design reaches 103 to 108 MHz with these pins.
- **R&S's own drawings** (Service Manual Vol. 2, 1078.2708.01S): slot X6 (sheet 2) agrees on all 98 pins; B5 is not connected there, B7 is -15 V.
  The display chip uses SMEMR and SMEMW, and the SERPA decoder needs REFRESH high: both as drawn here. IRQ10 and DRQ6 come from one
  SERPA pin through D7, always driven, so JP1 doesn't matter for them. D7 (74HCT125, 6 mA) also pulls IOCS16 low, so its pull-up is
  1 k, not the 330 ohm of a PC.
- Slot pinout: all 98 pins agree with KiCad's own ISA symbol. SN74LVC4245A pins and direction: agree with TI's data sheet.
- Olimex header pins: from Olimex's own board file (Rev B1), balls the same in their schematic.
- Slot, holes and outline: as measured on the original board.

**Not checked:** real parts in the footprints (above all the ISA socket: rows 5.08 mm apart, 1.1 mm holes; the original measured 4.8 mm), how clean the
signals are on the ribbon cables, and heat.

## How it works
- **Power:** +5 V from the slot. F1 (4 A) only protects the computer board, which gets it over J6 or the terminals J7. The Olimex board gets 5 V over the
  ribbons: **don't use its own power socket at the same time.** Its regulator makes the 3.3 V for the level shifters.
- **Level shifters stay off** until the FPGA runs and pulls their enable low through Q1. Until then resistors hold the strobes idle and RESETDRV active.
- **Ribbon cables:** 31 unused wires are driven low by the FPGA. They lie beside the strobes, as screens.
- **Remove R18 on the Olimex board** (22 ohm). It sends the 100 MHz clock to every header, so along every ribbon. The FPGA doesn't need it: its own clock
  goes through R10.
- **B5, B7 and B9 (-5, -15, +12 V) are not connected.** The rings around the four chassis holes have no copper within 5 mm.

## Solder jumpers
| | As made | Other way |
|---|---|---|
| JP1 | interrupt lines pulled up, as in a PC | pulled down |
| JP2 | FPGA select on pin 26 (CE1) | pin 24 (CE0) |
| JP3 | flash select on pin 24 (CE0) | pin 26 (CE1) |

JP2 and JP3 are for computer boards with other SPI selects. Such a board also needs SPI on pins 19, 21 and 23, and `../load.sh` changed: it uses a
Raspberry Pi tool. ROCK 4 boards may share these pins with a flash chip of their own; not checked further.

## Putting it together
1. Solder the flat parts first (U1-U9, 0805), then J2-J4, then the tall ones.
2. **Before plugging anything in:** no short between +5 V and ground, and none between 3.3 V and ground (J2 pins 1, 2, 3).
3. First test on the bench with 5 V on the slot's B3 and B1, without the UPL: LED D2 on, then `../speedtest.py`.
4. Then a spare Digital Board, not the working UPL.
