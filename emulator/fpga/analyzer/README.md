# Logic analyzer for the UPL's bus

Records what the original CPU board does on the ISA bus: 28 lines, 100 MHz, on an Olimex iCE40HX1K-EVB with an iCE40-DIO, read by a Raspberry Pi.
It only listens. Why, and where it connects: `../ANALYZER.md`. **Simulated and drawn only; nothing has been built or tried on hardware.**

| File | What |
|---|---|
| `BUILD.md` | ordering, soldering and testing the two boards; the headers' pins |
| `WIRING.md` | which cable goes where, and what to check before the UPL is connected |
| `RECORDING.md` | making a recording, reading it, and what to do if something is wrong |
| `signals.py` | **the source of all connections**: slot contact, header pin, DIO channel, FPGA pin |
| `analyzer.v`, `analyzer.pcf`, `analyzer.bin` | the FPGA's logic, its pins (made by `signals.py`), and the finished file for the board |
| `analyzer.py` | the program on the Pi; reading a recording also works on a PC |
| `build.sh`, `sim.cpp`, `test.py` | simulation: `sh build.sh`; chip file: `sh build.sh fit` |
| `riser_a/`, `riser/`, `cable/` | the riser with header A only (4 layers), **the riser with headers A and B (6 layers, the one to order)**, the cable board: KiCad 10 project, schematic, picture, order files. Source: `design.py` in each |
| `boards.sh`, `boards.py`, `route.cpp` | `sh boards.sh riser`, `sh boards.sh cable` make them from it, with routing and KiCad's checks. Changes made by hand in KiCad are overwritten |

## Using it
**Wiring, and the order for the first time: `WIRING.md`. More about recordings: `RECORDING.md`.**

    sudo sh ../load.sh analyzer.bin           BEFORE the DIO is connected: Olimex's demo drives two pins that the DIO drives too
    python3 analyzer.py check                 link, and the level of every line
    python3 analyzer.py record boot.ana       every I/O access (cable on header A) until Ctrl-C
    python3 analyzer.py wave dma.ana --trigger DRQ6=1                  every change of every line, until the SRAM is full
    python3 analyzer.py wave vga.ana --header B --trigger SMEMW#=0     add --ignore BCLK for a longer time
    python3 analyzer.py report boot.ana       strobe lengths, DMA halves, how long an interrupt waits
    python3 analyzer.py show|vcd|compare ...  as text, for GTKWave, against the emulator's ports.log

**Never swap the order: analyzer on, then UPL; UPL off, then analyzer.** The DIO's jumpers and supply: `../ANALYZER.md`.

## What the simulation showed (2026-12-23)
The analyzer listens to the simulated bus of `../tb.cpp`, with a different crystal, 9 to 19 ns of delay that differs from line to line, and the
SRAM's timing checked. Every record is compared with what was really on the bus. All right, in about 30 s:
- 17,026 strobes, each recorded once, with the right bits, length (within 20 ns) and time; the same with one SPI transfer in ten damaged and
  false 10 ns pulses on the strobes.
- 5,997 accesses of a real firmware start (the emulator's log, replayed on the bus): `compare` finds no difference, and finds one changed value.
- Too much data: the loss is reported and marked, and everything after it is right again.
- Changes mode: 27 ms of DMA traffic on header A, 7 ms with the bus clock on header B.
- 1007 of 1280 logic cells, 114 MHz (100 needed).

**Not shown:** real signals (ringing, cross-talk in the ribbon cables), the DIO's level shifters, the Pi's own speed. SPI: 15.6 MHz with an answer 20 ns
late works; 20 MHz with 20 ns doesn't. A long burst of over about 60,000 accesses without a pause loses records; the firmware's biggest DMA is 7,488.

## Records and commands
**Cycles** (`record`): 64 bits. Bits 0-27 lines, 28-51 time since the last record, 52-62 length of the strobe (0 = a watched line changed), 63 = records were lost before
this one. In units of 10 ns. The lines are those 10 to 20 ns before the end of the strobe. A strobe must be steady for two samples, so single spikes don't count.
A strobe over 20.47 us shows as 20.47. A strobe's record is written 20 ns later than a change's; `analyzer.py` corrects that.
**Changes** (`wave`): bits 0-27 lines, 28-31 time since the last record; 15 = the time is in 16 more bits.

SPI mode 0, every frame starts with a command. The check byte makes the XOR of the whole frame A5; the command is carried out when the select line goes up.

| Code | Command | Bytes after it |
|---|---|---|
| 01 | clear, set, run | check, control (1 run, 2 changes mode, 4 don't wait for the trigger), watched lines and strobes (4), trigger line + 32 if high |
| 02 | stop | check |
| 05 | read | 2059 bytes: 1 empty, `A5`, state, lost, commands done, words waiting (3), 1024 words, 1 empty, CRC-16 (CCITT) |
| 06 | free words | check, number (2) |

Words stay in the SRAM until they are freed, so a damaged transfer is simply repeated. The flash chip on the same wires is put to sleep first (B9);
`../load.sh` wakes it again.

## The boards
![Riser, front](riser/upl_riser.png)

- **Riser:** 134.5 x 23.2 mm, **6 layers**, 1.6 mm, tracks and gaps 0.15 mm, holes 0.3 mm. **Order it with gold contacts (ENIG or hard gold) and bevelled edges on
  both long sides.** On four layers our router found no way for it.
- **Riser with header A only (`riser_a/`): 4 layers**, 28 resistors, one header; size, order settings and way of plugging in are the same. It lacks header B's lines (IOCHRDY, MEMCS16#,
  BCLK, the display's strobes ...), so two of the questions in `../ANALYZER.md` stay open or half open: the display, and exact bus timing. KiCad: nothing found.
  The header is right of the key, pin 1 is printed. `design.py` there only changes a few values and runs `riser/design.py`.
- **The slots face each other, so each line changes sides:** row B is in front at the CPU board's end and at the back at the Digital Board's end, as on
  bvksound's riser (checked: all 98 lines). Front = the side with the parts = towards the CPU board's left edge. "UP=CPU" is printed on it. Pin 1 is on the right.
- **It can't connect wrongly:** turned left to right, the key stops it. Turned end over end it fits and is electrically the same, but the headers then face away from the open side.
- 470 ohm (0603) in series with each of the 47 tapped lines, at most 14 mm sideways from its contact, so there is a short stub before it. The three +5 V lines and the grounds have
  wide copper on the front as well as the back. -5, -15 and +12 V go straight through, nothing routed within 0.7 mm of them on their layer.
- **Header A is the one next to the key, header B the other.** They have no plastic wall, so the cable can be plugged in the wrong way round. The resistors
  protect the bus from it, but the recording is nonsense: pin 1 is at the right-hand end, upper row (its mark is only a thin line), wire 1 of the cable is coloured.
- **Cable board:** 72 x 36 mm, 2 layers. JP1 (closed as made) feeds the DIO's input side with 5 V, which replaces the wire in the old plan.

| Parts | |
|---|---|
| Riser | 47 x 470 ohm 0603; 2 x pin header 2x20, 1.27 mm, SMD, upright (pads: KiCad's, inner ends 0.35 mm shorter) |
| Cable board | pin header 2x20 1.27 mm, SMD, the same as on the riser; IDC box headers 2x10 and 2x7, 2.54 mm; 10 uF 0805 |
| Cables | the 40-way Olimex one; a 20-way and a 14-way IDC cable, 2.54 mm, as short as possible (no grounds between their wires): Olimex has CABLE-IDC20-15CM and CABLE-IDC14-15CM |

Checked: KiCad's rules (no errors; one track end 0.14 mm too long), board = schematic = `signals.py`, contact 1 on the same side as on bvksound's board.
The 40-way cable's plug is 3.09 mm wide (measured), so it fits between the slots (8.4 mm). The ribbon bends out almost 90 degrees at the plug, clear of the slot (tried by the user). **The header's pads agree with a maker's drawing;** put tape under it (`BUILD.md`). Room beside the riser and the 10 cm length look fine on photos: `../ANALYZER.md`.
