# Adapter board, rev B (never built)

Replaces the UPL's CPU board: an ISA slot for the riser, level shifters, and sockets for a Raspberry Pi and an Olimex iCE40HX8K-EVB,
both plugged on **face down** (rev A had them on ribbon cables).
**Measure the parts under "Measure before ordering" first.**
`../SPEEDTEST.md` passed (2026-12-31). Before ordering, check the paper template against the original board.

![The board, parts side](board.png)

| File | What |
|---|---|
| `upl_adapter.kicad_pro`, `.kicad_sch`, `.kicad_pcb` | KiCad 10 project |
| `upl_adapter_schematic.pdf` | schematic, one A1 sheet |
| `upl_adapter_gerbers.zip` | for the PCB maker: **145 x 173 mm, 4 layers, 1.6 mm**, tracks and gaps 0.2 mm, smallest hole 0.3 mm |
| `paper_template_1to1.pdf` | print at 100 % and lay it on the original board |
| `parts.csv` | parts list, with cables and spacers. **Where to buy: [../SHOPPING.md](../SHOPPING.md)** |
| `place.py` | where the two plugged-on boards sit, and the openings |
| `assign.py` | chooses the FPGA pins for short tracks (`header_use.py`); run it by hand after moving things |
| `make_fp.py` | our own footprints: SMD fuse holder and electrolytics with groups of vias, oscillator in three sizes, buzzer |
| `design.py` | **the source**: parts and connections. `sh build.sh` makes everything else from it, including the routing |

Changes made by hand in KiCad are overwritten by `build.sh`.

**Changed 2026-12-31:** fuse, electrolytics and data pull-ups (16 single resistors instead of two networks) are SMD, the oscillator fits in three sizes, the buzzer's pins
are 6.5 mm apart. All checks below were run again.

## Checked (2026-12-23)
- KiCad's electrical and design rule checks: no errors, nothing unconnected, board = schematic. A few label overlaps are left.
- Board = `design.py` = the FPGA pin file `../hx8k-evb.pcf` (made by `make_pcf.py`). The FPGA design reaches 102 to 114 MHz with these pins (four seeds, 100 needed).
- Every socket pin and spacer hole lies exactly under the plugged-on board's own, mirrored (`check.py`). Olimex: their board file. Pi: from the known
  drawing, typed in by hand; a real Pi looked right on the paper template (2026-12-31).
- **R&S's own drawings** (Service Manual Vol. 2, 1078.2708.01S): slot X6 (sheet 2) agrees on all 98 pins; B5 is not connected there, B7 is -15 V.
  The display chip uses SMEMR and SMEMW, and the SERPA decoder needs REFRESH high: both as drawn here. IRQ10 and DRQ6 come from one
  SERPA pin through D7, always driven, so JP1 doesn't matter for them. D7 (74HCT125, 6 mA) also pulls IOCS16 low, so its pull-up is
  1 k, not the 330 ohm of a PC.
- Slot pinout: all 98 pins agree with KiCad's own ISA symbol. SN74LVC4245A pins and direction: agree with TI's data sheet.
- Olimex header pins: from Olimex's own board file (Rev B1), balls the same in their schematic.
- Slot, holes and outline: as measured on the original board.

**Not checked:** real parts in the footprints (above all the ISA socket: rows 5.08 mm apart, 1.1 mm holes; the original measured 4.8 mm), all heights,
and heat.

## Parts chosen (2026-12-23, drawings checked, not yet known to be ordered)
| Place | Part | Against the board |
|---|---|---|
| J1 | Foxconn ISA socket, 98 pins in one piece, 15.24 mm high | rows 5.08, sections 10.16, body 138.68 x 9.0 mm, holes 1.02 +/- 0.08: fits. The long section goes to A1 |
| J2-J4 | 1.27 mm socket 2x20, through-hole, body 4.3 mm, pins 2.9 mm | holes 0.7 mm: fits. The listing's photo was a 2x2: order **2x20** |
| J6 | tall Pi stacking header, 8.4 mm body, 10.5 mm pins in a frame | the pins must stick out of the frame by 2.3 mm or more, about 3 expected: measure. The short one (6 mm pins) is too low |

Buy these before ordering the adapter and push them through the paper template.

## Measure before ordering
The openings assume these heights; none was measured. The Olimex boards are ordered (2026-12-23).
1. **Gap of the plugged 1.27 mm connectors** (Olimex header in its socket), expected 6-7 mm. The four M3 spacers must have exactly this length.
   The Olimex headers must be plain pins without a plastic wall round them.
2. **Olimex parts outside the two openings** must be lower than that gap: buttons, coils, D1.

**Measured on the real Olimex board (user, 2026-12-31):** headers are plain pins, no wall. Plastic at their foot about 2.4 mm, pins about 2.87 mm above it.
So the gap should be about 6.7 mm (4.3 mm socket + 2.4), if the socket goes all the way down; **still to be measured with a real socket** before buying spacers.
The fourth header, EXT4, isn't used: its pins end about 5.3 mm up, 1.4 mm short of the adapter, and only covered tracks lie under it.
Tallest part 11 mm: the power socket. It goes through the opening (0.5 mm to spare at its right side) and about 3 mm out at the back.
Buttons, coils and D1 are well below the gap. **Paper template: Pi and Olimex board, face down, look right on it** (user, by eye).

**Space round the adapter: plenty** (user, 2026-12-23, no figures). Needed: about 8 mm behind it, where PGM1's cable plug comes through the opening, and
about 40 mm to the right for straight USB and LAN plugs.

## Heights
32 mm are free towards the Digital Board. With the tall header the Pi sits about 18 to 18.5 mm up and takes about 22 mm in all. That lifts its USB sockets (16 mm) about 2 mm clear of the adapter, so nothing had to
be cut away for them. They end about flush with the right edge; HDMI and USB-C face the top edge. The Pi's connector shells are ground: keep them off the chassis.
A heatsink up to about 10 mm fits between Pi and adapter.

## How it works
- **Power:** +5 V from the slot. F1 (4 A slow, a small SMD fuse in its holder: it can be replaced) only protects the computer board, which gets it over J6 or the terminals J7. The Olimex board gets 5 V over its
  sockets: **don't use its own power socket at the same time.** Its regulator makes the 3.3 V for the level shifters.
- **Level shifters stay off** until the FPGA runs and pulls their enable low through Q1. Until then resistors hold the strobes idle and RESETDRV active.
- **31 unused header pins** are driven low by the FPGA.
- **R18 on the Olimex board** (22 ohm) sends the 100 MHz clock to every header. Those pins end in the sockets here, so it may stay. Taking it out is cleaner
  (the FPGA's own clock goes through R10), but only possible before plugging the board on.
- **B5, B7 and B9 (-5, -15, +12 V) are not connected.** The rings around the four chassis holes have no copper within 5 mm.

## The 10-pin cable (J5 to PGM1)
The only cable between the boards: the Pi's link to the FPGA, and how it writes the FPGA's flash chip. A straight ribbon, 2.54 mm IDC
plugs, 8 to 10 cm, pin 1 to pin 1. The plug goes onto PGM1 from the back of the adapter through the opening, and the ribbon folds back through the
same opening to J5. Not tried with real parts.

| Pin | Signal | Raspberry Pi pin |
|---|---|---|
| 1 | 3.3 V of the Olimex board | not connected on the adapter |
| 2 | ground | ground |
| 3 | attention | 16 |
| 4 | select, FPGA | 26 (JP2) |
| 5 | FPGA started | 22 |
| 6 | FPGA reset | 18 |
| 7 | data to the Pi | 21 |
| 8 | data from the Pi | 19, through 33 ohm |
| 9 | clock | 23, through 33 ohm |
| 10 | select, flash chip | 24 (JP3) |

## The oscillator X1: fit one of three
14.31818 MHz, **5 V**. The place takes a 14-pin can, an 8-pin can (towards the left, pin 1 on the square pad) or a 7 x 5 mm SMD part (pin 1 next to the square pad).
Under a metal can the SMD pads are bare, one of them +5 V: put a piece of heat-proof tape there first. Pin 1 stays unconnected; parts with an enable pin there usually run
when it is open: check its data sheet.

## Solder jumpers
| | As made | Other way |
|---|---|---|
| JP1 | interrupt lines pulled up, as in a PC | pulled down |
| JP2 | FPGA select on pin 26 (CE1) | pin 24 (CE0) |
| JP3 | flash select on pin 24 (CE0) | pin 26 (CE1) |

JP2 and JP3 are for computer boards with other SPI selects. Such a board also needs SPI on pins 19, 21 and 23, and `../load.sh` changed: it uses a
Raspberry Pi tool. ROCK 4 boards may share these pins with a flash chip of their own; not checked further.

## Putting it together
1. Solder the flat parts first (U1-U9, 0805, F1, C1, C2: their + is on the left).
2. **J2-J4 together:** plug the three sockets onto the Olimex board, put it on its spacers, screw it down, then solder the sockets from the back. Soldered one by
   one they may not line up. Take the board off again, pulling evenly at both ends.
3. Then the tall parts. J6: plug the tall header onto the Pi, screw the Pi down on its spacers, then solder the pins from the back.
4. **Before plugging anything in:** no short between +5 V and ground, and none between 3.3 V and ground (J2 pins 1, 2, 3).
5. First test on the bench with 5 V on the slot's B3 and B1, without the UPL: LED D2 on, then `../speedtest.py`.
6. Then a spare Digital Board, not the working UPL.
