# Emulator handoff

Where the work stands, for picking it up in a new session. The whole project on one page: `OVERVIEW.md`. How the emulator works: `GUIDE.md`; options and details: `README.md`. Hardware: `../SERPA_PERIF.md`.

**Updated:** 2026-12-31 · Goal: a Raspberry Pi running the original firmware plus an FPGA on the ISA slot, as the last
resort if the UPL's CPU board dies (after a same Kontron module, another ETX module, a Vortex86).

**Committed and pushed** to `master` (2026-12-23): everything here, with adapter rev B and the logic analyzer.

## Next
- **Speed test passed on the real Pi 4 and Olimex board (2026-12-31):** the link adds about 8 s (limit 15), 28.5 us per read, FFT data right, IRQ10 seen. Figures: `fpga/SPEEDTEST.md`; setting up the Pi: `fpga/pi/README.md`.
  So the speed no longer stands in the way of ordering the adapter board. Still open: the real ISA bus, and the firmware itself running over this link.
0. **Logic analyzer for the bus of the working UPL: simulated and drawn (2026-12-23), nothing built.** How: `fpga/analyzer/README.md`; building, cables, recordings: `BUILD.md`, `WIRING.md`, `RECORDING.md` there; why, and the bench plan:
   `fpga/ANALYZER.md`. Next, for the user: the cable's plug fits (3.09 mm wide, 8.4 mm between the slots) and its ribbon bends out sharply enough (room beside the riser and cable length are fine on the photos), the SMD header's drawing agrees with the pads (tape under it, `BUILD.md`), then order the
   two boards. When the parts are here: step 3 in `ANALYZER.md`. Ordered: HX8K, HX1K, iCE40-DIO, 4 ribbon cables. Still to buy: a 20-way and a 14-way 2.54 mm ribbon, a 5 V supply for the HX1K.
   **Order the six-layer riser, `analyzer/riser`, with green solder mask** (2027-01-01): the high price was another mask colour; in green it costs a few dollars more than `riser_a` (4 layers, header A only). Not ordered yet.
   **The cable board takes the riser's SMD header since 2027-01-01** (one part fewer to buy); rerouted, all checks passed.
   Tools: Yosys and nextpnr are pip packages (`yowasp-yosys`, `yowasp-nextpnr-ice40`), compiler `CXX="zig c++"` (fails now and then: run it again),
   KiCad 10, `PYTHON=py`. The user's service manuals are a zip in `external/manuals`; slot and display are on PDF pages 15, 25, 26 and 39 of Service Manual Vol. 2.
   **What to buy, with links: `fpga/SHOPPING.md`** (2026-12-31). The same day the adapter got an SMD fuse, SMD electrolytics, 16 single resistors instead of the two networks, a place for the oscillator in three sizes
   and 6.5 mm for the buzzer's pins (`make_fp.py`); all checks passed again.
   **Adapter rev B, waiting for parts.** Pi and Olimex board plug on face down; the user wants the Pi's USB and LAN sockets reachable (right edge, plenty of room there and
   behind the adapter). Details, chosen parts and what to measure: `fpga/adapter/README.md`. **Don't order the adapter before:**
   a) the paper template fits the original board and the ISA socket (a Pi and the Olimex board, face down: **look right, 2026-12-31**);
   b) `fpga/SPEEDTEST.md` passes on the real boards: **done 2026-12-31**;
   c) the gap of an Olimex header in its 1.27 mm socket is measured with a real socket (about 6.7 mm expected; no plastic walls, and the other parts are low enough: **checked 2026-12-31**);
   d) the tall Pi header is measured: pins out of the frame by 2.3 mm or more, and the Pi's height, which sets the spacers.
   If a height is wrong: change `CUTS` in `place.py`, run `assign.py` only if a socket or an opening moved, then `PYTHON=py sh build.sh` (about 1.5 minutes).
   The adapter needs none of the four ribbon cables; the analyzer needs one.
1. Speed on a Pi 4 is good enough now (sweep as fast as the real UPL). INT 1Ah and INT 16h in C were tried on
   2026-12-23 and undone: no gain (idle polling, see `README.md`). If ever more is needed: port and VGA callbacks; first measure how much of their time is waiting.
2. The FPGA logic is written and simulated (`fpga/README.md`). The firmware runs through it (`--fpga sim`).
   With an Olimex board and a Pi: run `fpga/SPEEDTEST.md` (passed 2026-12-31)
   before ordering an adapter board. The board itself is drawn and checked in
   KiCad: `fpga/adapter/README.md`. Without hardware left: mount a USB stick for `--adrive` by itself,
   a sound for `BEEP` (a Pi pin and a buzzer).
3. Then stage 2, on the bench with a spare Digital Board 1078.2708, never first in the working UPL.

## Done
- **The UPL's own video BIOS runs** (`--vbios`) and the screen goes through the simulated FPGA to a second display (`--screen upl`), identical
  (2026-12-23). To save SPI time: skip screen memory reads that aren't followed by a write.
- **Adapter compared with R&S's drawings** (Service Manual Vol. 2): slot X6, pin for pin.
- **Adapter board rev B drawn** (2026-12-23; both boards plug on face down, heights still to be measured, see its README): schematic, 4-layer board, order files, all made by `fpga/adapter/build.sh`. KiCad finds no errors. Not built.
- **Speed test** for a Pi and a bare Olimex board: passed on the real boards, 8 s added.
- **BIOS and video BIOS saved** from the real UPL over GPIB, MD5 checked: `results/BIOS` (details in `fpga/README.md`).
- **`.BAS` macros run** (`--basic`): R&S's DOS drivers are loaded and run. `bench.py --basic` right, also with `--fpga sim`.
- **Drive A: is a folder** (`--adrive`, for a USB stick): save, load, copy and MD5 checked. Beeps are logged.
- **Firmware runs through the simulated FPGA** (2026-12-22): all of `bench.py` right, no bus errors.
- **FPGA logic simulated** (2026-12-22): all tests pass, a recorded start replays exactly, fits an HX8K at 105 MHz.
- Boots to the full screen; buttons, knob, ENTER; panels, bargraph, OPTIONS.
- **`bench.py` on a real Pi 4** (2026-12-22, one run): all checks right. Boot 40 s, `*RST` 8 s, 10-point sweep 4.0 s (real
  UPL 4.9 s), 8k FFT with setup 12 s. This says nothing about ISA timing or IRQ latency.
- **Interrupts are delivered in C** (`slicer.c`), checked against the old version: DSP settings, screen, button, knob.
- **Profiling found the big slowdown was our bug:** the fake BIOS said "no FPU". Fixed in `upl_emu.py` (one bit); the FFT step
  went from 123 to 17 s on the Pi (12 s with the interrupts in C).
- The Pi was borrowed from another project and has been cleaned up. To repeat: copy `*.py`, `emulator/` and the disk copy over,
  make a venv, follow `README.md`. Profiled with `py-spy record --native -p PID` in 15 s slices.
- **Stage 1 on this PC** (`bench.py`, all checks right, also at 6x and 10x slower): SCPI over a virtual COM2 (`--tcp`),
  `*RST`, single readings, sweep, 8k FFT over DMA channel 6. `../upl_capture.py` takes `--port socket://localhost:5025`.

## Known gaps
- Macros: only three of R&S's tried; none that measures. No wildcards or other DOS programs.
- The DSP programs don't run. `uplhw.py` fakes `DUAL_RMS`, the FFT, `GET_LEVEL` and `VEC_SQRT`/`VEC_QUAD`; THD, THD+N
  and DFD finish with "no value" (9.93e37), QPE gives 0, WAVEFORM hangs the remote link (tried 2026-12-23, table in `GUIDE.md`). Filters untested.
- FFT levels aren't in volts. Channel 2 gets the same signal as channel 1. Zoom FFT and digital instruments not tried.
- Remote control needs about 20 s after start; a client that connects earlier gets its replies late.
- No GPIB. No fake boards for B1, B5, B29. The EEPROM is blank, so the start-up prompts get ENTER pressed for them.

## The hardware idea (proposed, nothing bought or built)
The CPU board has a female ISA slot and a male-male riser to the Digital Board, so the adapter is a small motherboard, not a card.
Pi 4 or CM4 + iCE40 HX8K (Olimex iCE40HX8K-EVB suits: enough pins, 512 KB SRAM for the DMA) + 5 V level shifters + 14.318 MHz oscillator on one board, linked by SPI. The FPGA does the bus
cycles, latches IRQ10 and runs DMA channel 6 into its own memory. Slot pin **B7 carries -15 V: leave it unconnected.**
Steady traffic about 2,400 accesses/s, peak about 130,000 in one second at start-up. SPI speed and prices are not checked.

## Practical
- Work on a copy of `results/DISK`, never on it (`upl_emu.py` refuses it, `bench.py` copies it). Needed: `UPL` and `DOS/EGA.CPI`.
- `--dsp-log 100000` and `dsp.log` show what the firmware asks the DSPs, by name. When it hangs, look for the flag it
  polls there; `Emu.callers()` gives the call chain, `python c3xdis.py B.OUT START END B.H DSPB_` lists the DSP's own code.
- Two or three emulators can run at once with different ports and disk copies.
- Before pushing: `python tools/checks.py`. The repo is public: no serial number, names or local paths.
