# Connecting the logic analyzer

From the drawings; **nothing here has been tried on hardware yet.** What it is and how to use it: `README.md`.

**UPL riser → 40-way ribbon → cable board → 20-way and 14-way ribbons → iCE40-DIO → iCE40HX1K-EVB → 7 wires → Raspberry Pi**

| From | To | With |
|---|---|---|
| Riser, header **A or B** (one at a time; `riser_a/` only has A) | cable board J1 "RISER" | 40-way ribbon, **1.27 mm**, 10 cm (Olimex CABLE-40-40-10CM) |
| Cable board J2 "DIO EXT2" | DIO EXT2 | 20-way ribbon, 2.54 mm, 15 cm or shorter |
| Cable board J3 "DIO EXT1" | DIO EXT1 | 14-way ribbon, 2.54 mm, 15 cm or shorter |
| DIO GPIO_In1 | HX1K GPIO1 | drawn as "IDC34R", so most likely it plugs straight in; if not, a 34-way ribbon, 2.54 mm |
| HX1K PGM1 | Raspberry Pi | 7 jumper wires, below |
| 5 V supply | HX1K power socket | feeds the DIO too, through GPIO1. **One supply only:** not from the Pi as well |

- **The 40-way ribbon can be plugged in backwards at both ends.** The coloured wire goes to pin 1. Riser: right-hand end, upper row, seen from
  the side with the parts (`<PIN 1` on the riser with one header; only a thin line on the other). Cable board: the end marked "1". The DIO's sockets
  (box headers) and those on the cable board are keyed.
- Header A: SERPA, PERIF2, DMA. Header B: timing and display. All signals: `../ANALYZER.md`.
- **In the UPL** the 40-way ribbon leaves the riser on one side, goes out past the CPU board's edge and up. The cable board then sits above or beside the
  CPU board, on something insulating; the DIO, HX1K and Pi outside the case.

## PGM1 to the Pi
| PGM1 pin | Signal | Raspberry Pi pin |
|---|---|---|
| 2 | ground | 20 |
| 5 | FPGA started | 22 (GPIO25) |
| 6 | FPGA reset | 18 (GPIO24) |
| 7 | data to the Pi | 21 (GPIO9, MISO) |
| 8 | data from the Pi | 19 (GPIO10, MOSI) |
| 9 | clock | 23 (GPIO11, SCLK) |
| 10 | select, flash chip | 24 (GPIO8, CE0) |

**Leave pins 1, 3 and 4 open**, and the HX1K's solder jumpers RxD_E1 and TxD_E1 too: those two lines are inputs of the analyzer.

## The first time, in this order
1. **DIO not connected.** Wire up the Pi and the HX1K, then load the analyzer: `sudo sh ../load.sh analyzer.bin`. Olimex's demo, which is in the board as
   delivered, drives two pins that the DIO drives too.
2. Switch off. Fit **all four jumpers** DIR1 to DIR4 on the DIO. Without them its channels are outputs and would drive the UPL's bus.
3. Plug the DIO into the HX1K and connect the cable board, but not the riser. Switch on and measure: EXT2 pin 4 at 5 V; pins 1 and 24 of U2 and U3 at 0 V.
   If not, stop.
4. UPL off and unplugged: fit the new riser, without a cable, the side with the parts towards the CPU board's near edge, "UP=CPU" upwards. Does the UPL start and
   pass its self-test?
5. UPL off: connect the 40-way ribbon. Then analyzer on, UPL on, `python3 analyzer.py check`.

**Every time: analyzer on first, then the UPL. Off in the other order.**

## Before ordering the riser
Measure the 40-way ribbon's plug: it must fit in the 8.4 mm between the two slots. Compare a real 2x20 1.27 mm SMD header with the pads.
