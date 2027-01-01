# Building the riser and the cable board

**There are two risers; you need one: take `riser/`**, with headers A and B and 6 layers. It also shows bus timing and the display. `riser_a/` has header A only and 4 layers: enough for
SERPA, PERIF2, DMA, IRQ10 and the comparison with the emulator, but only a few dollars cheaper. **Choose green solder mask:** another colour made the 6-layer one look more than twice as expensive.

**Neither board has been made yet.** This guide comes from the board files. Connecting everything afterwards: `WIRING.md`.

## Before ordering
1. The 40-way ribbon's plug fits: 3.09 mm wide (user, 2026-12-31), 8.4 mm free between the slots. The ribbon bends out almost 90 degrees right at the plug, so the slot isn't in its way.
2. **Header: a drawing the user found fits** (2026-12-31): legs 5.5 mm from tip to tip, pads 6.3 mm outside, 0.74 mm wide, 1.27 mm apart, all as on the riser; about 1.6 mm of each leg lies on its pad. Pins 4.2 mm, plastic 3.4 mm wide.
   Still lay a real one on a 1:1 print. The pads are 0.35 mm shorter on the inside than usual, so **the inner ends of the legs lie over vias, some of another signal** (6 on `riser_a`, 10 on the other), covered by solder mask only: see "Soldering".
   The header must be the upright kind without a plastic wall.

## Ordering
| | Riser, header A | Riser, headers A and B | Cable board |
|---|---|---|---|
| Files | `riser_a/upl_riser_a_gerbers.zip` | `riser/upl_riser_gerbers.zip` | `cable/upl_cable_gerbers.zip` |
| Layers | **4** | **6** | 2 |
| Size | 134.5 x 23.2 mm | the same | 72 x 36 mm |
| Thickness | **1.6 mm**, or it doesn't fit the slots | the same | 1.6 mm |
| Narrowest track and gap | 0.15 mm | the same | 0.2 mm |
| Smallest hole / its ring | 0.3 / 0.5 mm | the same | 0.3 / 0.6 mm |
| Surface | gold: ENIG, or hard gold on the contacts | the same | any |
| Solder mask | **green** (others can cost much more) | the same | the same |
| Extra | **bevelled edges on both long sides** | the same | none |

The inner layers are In1, In2 (and In3, In4), from front to back. Tell the maker that both long sides are edge connectors.

## Parts
| Board | Part | Pieces |
|---|---|---|
| Riser | resistor 470 ohm, 0603 | 28 (header A only) or 47 |
| Riser | pin header 2x20, 1.27 mm, SMD, upright (J3 = header A, J4 = header B) | 1 or 2 |
| Cable board | pin header 2x20, 1.27 mm, SMD, upright: **the same as on the riser** (J1) | 1 |
| Cable board | box header 2x10, 2.54 mm (J2) | 1 |
| Cable board | box header 2x7, 2.54 mm (J3) | 1 |
| Cable board | capacitor 10 uF, 10 V, 0805, ceramic (C1) | 1 |

JP1 on the cable board is closed as made. Leave it: it feeds the DIO's input side with 5 V.

## Soldering
- **Before the header: a strip of polyimide (Kapton) tape, 2 mm wide, along the middle between its two rows of pads.** It keeps the legs off the vias there. Little solder, and only on the outer half of the legs.
- **Riser: resistors first, then the headers.** All parts are on the front. The resistors stand as close as 1.27 mm from each other; there is no room for
  0805. They are all the same, and it doesn't matter which way round they are.
- **Keep solder off the gold contacts.** Cover them with heat-proof tape.
- **Cable board: J1 first**, pin 1 at the end marked "1". No tape needed: its pads are longer and no via lies under it. SMD pads hold less than pins in holes, so hold the board when pulling the ribbon off.
- Cable board: the notches of J2 and J3 go towards the edge with the "DIO" lettering, like the drawing on the board; pin 1 has the triangle.
- Clean the flux off the riser, above all between the contacts and the header pins.

## Which way round
Look at the riser's front (the side with the parts) with the key **left** of the middle. Then the upper edge is the CPU board's:
- Contact 1 is at the **right-hand** end. Upper edge, front: rows B and D; back: A and C. Lower edge: the other way round.
- Riser with one header: it is right of the key, with `A` beside it. With two: `<A` and `B>` are printed near the key, header A is left of it, header B right.
- **Pin 1 of both headers is at the right-hand end, upper row.** The riser with one header has `<PIN 1` printed there;
  on the other one the mark is only a thin line, so add a dot of paint.

## Test with a meter, before it goes near the UPL
**Riser** (not plugged in):
1. **Straight through:** each contact on the upper edge to the contact with the same name on the lower edge, which is on the *other* face: under 1 ohm. All 98.
2. **Resistors:** each header pin to its contact (table below): about 470 ohm.
3. **Grounds:** header pins 3, 6, 9, 13, 15, 19, 21, 25, 28, 32, 35 and 38 to contact B1: under 1 ohm.
4. **No shorts:** each contact to its neighbours, and B1 (ground) to B3 (+5 V), B5 (-5 V), B7 (-15 V in the UPL) and B9 (+12 V): open.
   **B7 matters most:** a short from there puts -15 V on a logic line.

**Cable board:** J2 pin 1 to J2 pin 4 and J3 pin 1: under 1 ohm (that is JP1). J2 pin 1 to pin 2: not a short; the capacitor may make the meter move for a moment.

**All together, without the UPL:** set up steps 1 to 3 of `WIRING.md`, connect the ribbon to the riser lying on the bench, and hold a contact from the table to 5 V or
ground **through a 1 kohm resistor** while `python3 analyzer.py check` runs (add `--header B` for header B). The line should read "stays high" or "stays low" to match.
Lines that aren't held may show anything. Never do this in the UPL.

## Header pins
The same pin of A and B goes to the same DIO channel. Pins not in the table are ground. `#` = active low.

| Pin | Header A | Contact | Header B | Contact | DIO |
|---|---|---|---|---|---|
| 1 | SD7 | A2 | RESETDRV | B2 | IO27 |
| 2 | SD6 | A3 | IRQ9 | B4 | IO17 |
| 4 | SD5 | A4 | SMEMW# | B11 | IO08 |
| 5 | SD4 | A5 | SMEMR# | B12 | IO21 |
| 7 | SD3 | A6 | SD3 | A6 | IO26 |
| 8 | SD2 | A7 | SD2 | A7 | IO18 |
| 10 | SD1 | A8 | SD1 | A8 | IO25 |
| 11 | SD0 | A9 | SD0 | A9 | IO19 |
| 12 | SA14 | A17 | IOCHRDY | A10 | IO24 |
| 14 | IOW# | B13 | IOW# | B13 | IO16 |
| 16 | SA13 | A18 | AEN | A11 | IO20 |
| 17 | SA12 | A19 | SA19 | A12 | IO23 |
| 18 | SA11 | A20 | SA18 | A13 | IO22 |
| 20 | IOR# | B14 | IOR# | B14 | IO00 |
| 22 | SA9 | A22 | SA17 | A14 | IO15 |
| 23 | SA6 | A25 | SA16 | A15 | IO01 |
| 24 | SA1 | A30 | REFRESH# | B19 | IO14 |
| 26 | IOCS16# | D2 | BCLK | B20 | IO02 |
| 27 | DACK6# | D12 | TC | B27 | IO13 |
| 29 | DRQ6 | D13 | IRQ3 | B25 | IO03 |
| 30 | SD8 | C11 | BALE | B28 | IO12 |
| 31 | SD9 | C12 | SA0 | A31 | IO04 |
| 33 | SD10 | C13 | SBHE# | C1 | IO11 |
| 34 | SD11 | C14 | MEMCS16# | D1 | IO05 |
| 36 | SD12 | C15 | IOCS16# | D2 | IO10 |
| 37 | SD13 | C16 | LA20 | C5 | IO06 |
| 39 | SD14 | C17 | DACK6# | D12 | IO09 |
| 40 | SD15 | C18 | DRQ6 | D13 | IO07 |
