# Logic analyzer for the UPL's bus (plan, 2026-12-23)

**Logic and Pi program written and simulated, both boards drawn: `analyzer/README.md`. Nothing built.** This file is the reasoning and the bench plan. **Why:** the adapter and the emulator rest on our reading of R&S's drawings and firmware. Recording the bus of a
working UPL shows whether that is right, before anything is soldered.

Ordered by the user: iCE40HX1K-EVB, iCE40-DIO, 4 x CABLE-40-40-10CM (one is used here; the adapter's rev B needs none). The iCE40HX8K-EVB stays with the adapter.

## Where to connect: a new riser
Replace the riser between the CPU board and the Digital Board by one with test connectors. The original stays untouched in a drawer.
- Same card as the original: 98 contacts straight through at both ends, about 134.5 x 23.2 mm, 1.6 mm. **Model:** the KiCad file of
  [bvksound's riser](https://github.com/bvksound/UPL-Miscellaneous/tree/main/ISA%20INTERCONNECT), checked straight through.
- When plugged in, about **8.4 mm of it stays visible** between the two slots (39 mm standoffs, two slots of 15.3 mm). A 2x20 SMD header with
  1.27 mm spacing fits there: its pads span 6.3 mm.
- Put it on the side that has row B at the CPU board's end (the slots face each other, so at the other end the same side has row A), towards the CPU board's left edge: about 17 mm to the edge, then open space for the cable (the floppy drive's side).
- **Room there (user's photos, measured against the slot's length, about 10 % accurate):** about 30 mm free between the CPU board's edge and the floppy ribbon
  (opposite header B), more opposite header A. Below only flat parts. The standoffs are beyond the ends of the headers. The header of the riser with
  header A only (`analyzer/riser_a`, 4 layers) sits about where header B is on the other one.
- **Cable, 10 cm:** long enough. One cable, one side: out 17 mm, up about 20 mm past the CPU board's edge, about 6 cm left over. If its plug leads it off downwards it has to turn
  under the plug first: about 4 cm left. From a photo of the plug (2026-12-31): with the coloured wire at pin 1 it leads off upwards, so no turn is needed. The cable board then sits above or beside the CPU board, on something insulating; the DIO, HX1K and Pi outside the case.
- **470 ohm in series with every tapped line, as near to the contacts as they fit.** They keep a short in the cable, or a wrong setting of the DIO, from stopping the
  bus or hurting the UPL.
- Tap no power pin. B7 is -15 V: only straight through, with extra distance.
- Two headers, A and B (signals below); the cable goes on one at a time. 28 signals and 12 grounds each.
- A small second board turns the 1.27 mm cable into the DIO's EXT2 (2x10) and EXT1 (2x7), 2.54 mm.

**Rejected:** the empty slot X16 on the Digital Board has every signal (drawing 1078.2708.01S, sheet 2), but its holes are filled with solder, and nobody should
solder on that board. The solder side of the CPU board's slot: another board covers row D, and clips slip. A clip on SERPA itself (PLCC-68) comes
later, for its serial side.

## The iCE40-DIO: three traps (from Olimex's KiCad files, Rev A)
1. **Its channels are OUTPUTS as delivered.** DIR1-DIR4 have pull-ups, and high means FPGA to outside. **Fit all four jumpers before connecting it
   to anything.** Check with a meter that pins 1 and 24 of U2 and U3 are at 0 V.
2. **Supply of the input side:** a regulator set by a DAC over I2C, on lines that are also channels IO22 (SDA) and IO23 (SCL). Avoid it: EXT2 pin 1 (+5 V) joined to
   EXT2 pin 4 (VDD) sets it to 5 V. The cable board does that (JP1). Measure VDD first; the inputs may not go above it.
3. **Analyzer on first, UPL second; off in the other order.** Without supply the inputs would load the bus (the 470 ohm limit it to about 10 mA a line).

Channels to HX1K: IO00-IO15 are GPIO1 pins 5 7 9 11 13 15 17 19 21 23 25 27 29 31 33 34; IO16-IO27 are pins 32 30 28 26 24 22 20 18 16 14 12 10. Pins 10 and 12 also have
the HX1K's LEDs. Its PGM1 pins 3 and 4 go to pins 16 and 14 over solder jumpers RxD_E1 and TxD_E1: leave those open.

## Signals
| Header | Lines |
|---|---|
| A: SERPA, PERIF2, DMA | SD0-SD15, SA1, SA6, SA9, SA11-SA14, IOCS16, IOR, IOW, DRQ6, DACK6 |
| B: timing, display | BCLK, BALE, AEN, TC, IOCHRDY, SBHE, MEMCS16, IOCS16, SMEMR, SMEMW, REFRESH, RESETDRV, IRQ3, IRQ9, DRQ6, DACK6, IOR, IOW, SA0, SA16-SA19, LA20, SD0-SD3 |

IRQ10 is the same pin as DRQ6. A SERPA access has SA9 = 1, SA6 = 0, SA14 = 0 and IOCS16 low; PERIF2 has SA14 = 1.

## How it records
As planned, details in `analyzer/README.md`: 100 MHz, one 8-byte record per bus cycle streamed to the Pi with the 512 KB SRAM as buffer, or every change of every line after a
trigger. SPI over PGM1 with the flash chip asleep. The trigger is one line reaching a level; a pattern over all lines didn't fit in the chip.

## What it should answer
1. Do the firmware's accesses match the emulator's `ports.log` for the same start-up? Order, addresses, values.
2. **DMA channel 6:** which half of a word comes first, does SA1 decide it, when does DRQ6 fall? The adapter works either way; this shows which is real.
3. How long are the CPU board's strobes, and how much does SERPA need? We use 300 ns.
4. Does the display use IOCHRDY and MEMCS16, and how?
5. How long does IRQ10 stay up before the firmware answers? That is the time the Pi has.

## Order of work
1. Done: analyzer logic and Pi program, tested in simulation against `tb.cpp`.
2. Done: riser and cable board in KiCad. The plug fits (3.09 mm wide, 8.4 mm free). **Before ordering:** the header's real size, against `analyzer/riser`.
3. On the bench (step by step: `analyzer/WIRING.md`): load the FPGA **before** the DIO is connected (Olimex's demo drives two of its lines), DIO jumpers, VDD, then known signals from the HX8K board running `speedtest`.
4. In the UPL: first the new riser alone, without cable: does it start and pass its self-test? Then the cable.
