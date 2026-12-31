# FPGA side of the Pi + FPGA idea (simulated only)

Verilog for an iCE40 HX8K (Olimex iCE40HX8K-EVB) between a Raspberry Pi and the UPL's ISA slot. The Pi runs the firmware
emulator and sends bus accesses over SPI; the FPGA runs the ISA cycles, watches the interrupt lines and does DMA channel 6.
**The Pi-FPGA link passed its speed test on real boards (2026-12-31); no adapter has been built.** The firmware runs through the simulated FPGA: `upl_emu.py --fpga sim`.

| File | What |
|---|---|
| `isa_bridge.v` | the logic |
| `top.v`, `hx8k-evb.pcf` | pins on the Olimex board. the pin file is made by `adapter/make_pcf.py` and belongs to that board |
| `ANALYZER.md`, `analyzer/` | a logic analyzer that records the bus of the working UPL: logic, Pi program, riser with test headers |
| `SPEEDTEST.md`, `speedtest.*`, `load.sh` | how fast is the Pi-FPGA link: test for a Pi and a bare Olimex board |
| `tb.cpp` | test bench: a Pi, the board's SRAM, and a model of the Digital Board (SERPA, PERIF2) made from `../../SERPA_PERIF.md` |
| `simlib.cpp`, `../fpga_link.py` | the simulation as a library, and the Pi's side of the SPI link |
| `build.sh` | `sh build.sh` simulates, `sh build.sh lib` builds that library, `sh build.sh fit` checks size and speed on the chip |

`sh build.sh --mhz 20 --delay 15` sets the SPI clock and how late the answer line is (ns). `--trace FILE` replays the SERPA and
PERIF2 accesses in an emulator `ports.log`.

## Results (2026-12-22)
- **The original firmware runs through it:** `python bench.py --disk ../results/DISK --fpga sim` (after `sh fpga/build.sh lib`) boots and
  gives the same readings, 10-point sweep and 8k FFT as without the FPGA. 512,547 bus cycles, no timing or protocol error,
  1.8 s of SPI time and 244,000 SPI transfers. Slower than without it (boot 40-46 s, not 18 s) because the simulation is slow.
- All DMA buffers the firmware used start at an address divisible by 4, so SERPA's use of SA1 makes no difference there.
- **All tests pass** at 8, 15.6, 20 and 25 MHz SPI: DSP link words, setup RAM auto-increment (no access doubled or lost), 8-bit
  and 16-bit cards, screen memory, slow and stuck cards, IRQ10 and the other lines, an 8k FFT and 64K words by DMA with other
  cycles in between, SPI transfers cut short, queue overflow, 3000 random accesses.
- **A recorded firmware start (60 s, one button, one knob turn) replayed exactly:** 421,237 accesses, same order, same values.
  Long polling loops are shortened to 21 repeats.
- **Bus timing seen by the board model:** address 120 ns before the strobe, strobe 300 ns (16-bit) or 600 ns (8-bit), 240 ns
  between strobes, write data 120 ns before and 60 ns after.
- **Fits:** 1196 of 7680 logic cells, 4 of 32 RAM blocks, 113 pins. 108 MHz with placement seed 4, 100 needed; four of four
  seeds pass with the adapter board's pins (2026-12-23).
- Five faults put in on purpose were all caught.

**What this doesn't show:** the model is our reading of the schematic and firmware, not a measurement, so a wrong idea
about SERPA would pass here. Signals are ideal: no ringing, level shifters or connectors. Clock-crossing trouble isn't modelled.

**SPI speed:** 4.85 us per access at 15.6 MHz, so the replay needs 2.0 s of SPI time. The Pi's own delay for each transfer
comes on top. It isn't measured, and two thirds of the accesses are reads, which each have to be waited for.

## Things the design depends on
- **Interrupts behave like an 8259:** a request is dropped if the line goes low before it is taken. SERPA has one INT pin for both
  IRQ10 and DRQ6, so a simple latch reports a false interrupt after every DMA.
- **DMA puts the real memory address on the bus.** SERPA's SA1 pin selects half of a 32-bit word and may do so during
  DMA too. Tested both ways. MEMW stays off, so nothing else on the bus is written.
- **Flip-flops start as 0, which means every strobe active.** The logic starts them at 1, and `buf_on` switches the
  level shifters on through a transistor, so they stay off until the FPGA has loaded and has power.
- **IRQ10 is handed to the emulator's interrupt controller only while the FPGA still has it**, and cleared in the FPGA when taken.
- Only DMA channel 6 exists, so the UPL's floppy (channel 2) can't work. It isn't needed: a folder is drive A:. The same chip (FDC37C665 on
  the Digital Board) also has serial and parallel ports, which need no DMA. Using them through the FPGA is not tried.

## Commands
SPI mode 0, most significant bit first; numbers low byte first. Any number of commands in one transfer.

| Code | Command | Bytes after it | Answer |
|---|---|---|---|
| 0 | nothing (use it to clock answers out) | | |
| 1 / 2 | I/O write 16 / 8 bits | address 2, data 2 / 1 | |
| 3 / 4 | I/O read 16 / 8 bits | address 2 | value |
| 5 / 6 | memory write 8 / 16 bits | address 3, data 1 / 2 | |
| 7 / 8 | memory read 8 / 16 bits | address 3 | value |
| 9 | status: bit 15 card stuck, 14 command lost, 13 DMA finished, 12 DMA armed, 10-0 IRQ 15 14 12 11 10 9 7 6 5 4 3. Reading clears 15 and 14 | | value |
| 10 | clear interrupt requests | mask 2 | |
| 11 | arm DMA channel 6 | address 3, words 2 (0 = 65536) | |
| 12 | stop DMA, clear "finished" | | |
| 13 | fetch DMA data | words 2 | that many words |
| 14 | RESETDRV (1 = reset; on after power-up) | value 1 | |
| 15 | words left in the DMA | | value |

An answer is `A5`, then the data. `00` before it means "not yet". Answers come in the order of the commands and wait if the
transfer ends early. 16-bit accesses must be at even addresses. Up to about 245 commands can wait.
`attn` is high while an interrupt request is waiting or a DMA has finished.

## The adapter board
- The CPU board is a small **motherboard with a female 98-pin ISA slot**; a male-male riser joins it to the Digital Board. So the
  replacement needs an ordinary ISA socket, no gold edge fingers.
- Someone has drawn that riser:
  [bvksound/UPL-Miscellaneous](https://github.com/bvksound/UPL-Miscellaneous/tree/main/ISA%20INTERCONNECT). Checked in the KiCad file: all 98
  pins straight through, same number both ends, 2.54 mm pitch, about 134.5 x 23.2 mm. The R&S riser (user's photos) looks the same: same size,
  short traces from edge to edge, wider ones on the power pins.
- **Measured by the user (2026-12-22),** component side up, slot on the left, X3 at the top: board 145 x 173 mm; four 4 mm holes, centres
  124 x 155 mm apart, the left ones 7.0-7.3 mm from the left edge, the top ones 10.5 mm from the top edge, the bottom ones 7.5 mm from the bottom.
  **Slot pin A1** is 15 mm below and 12.5 mm to the right of the top left hole's centre (so about 19.65 / 25.5 mm from the left / top edge).
  Last pin of that row: 10.25 mm above the bottom left hole, 12.5 mm sideways (10.5 expected from a standard 129.54 mm row). Row B 4.8 mm away
  (5.08 expected; use the socket's datasheet). Slot top 15.3 mm above the board, board 1.7 mm thick.
- **The boards sit on 39 mm standoffs.** That fits two facing boards: two 15.3 mm slots leave 8.4 mm, so a 23.2 mm riser goes about 7.4 mm into each.
  The CPU board's parts face the Digital Board, whose tallest parts there are about 7 mm (capacitors by the Cirrus chip): **32 mm free.**
  M3 screws. **The rings around the holes are not connected to ground:** keep the adapter's rings unconnected too, with 10 mm clear around them,
  and don't let the Pi's connector shells (they are ground) touch the chassis.
- **Cables:** X3 goes to the keyboard socket on the rear panel (round plug seen in the photo). X2 looks like a PC speaker header, with a buzzer
  beside it. No other cable seen. Free space behind the adapter: not measured.
- **Power** comes from the supply (linear, +5 V) through the Digital Board's ISA slot and the riser. Enough by design: the original CPU was a
  Pentium 133 (user). Estimate for a Pi 4 plus the FPGA: 1.5 A, 3 A at worst, over three +5 V pins. **5.06 V** at B29/B31 with the
  original CPU board (user, 2026-12-22); a Pi 4 complains below about 4.7 V.
- **Saved (2026-12-22), in `results/BIOS` (not in git):** the video BIOS at C0000h, Cirrus "CL-GD62x5 VGA BIOS Version 1.22B", 32 KB, checksum
  right; and the system BIOS at F0000h, PhoenixBIOS 4.0 Release 6.0, dated 02/04/04. So the start-up code for the UPL's own LCD
  exists as a file. **It sits on the Digital Board:** D52, a 32 KB EPROM that the Cirrus chip switches on (Service Manual Vol. 2, drawing
  1078.2708.01S). It survives a dead CPU board, and the adapter can read it at C0000h. It runs in the emulator (`../README.md`).
- **The UPL's LCD** (user, 2026-12-23): Sharp LQ084V1DG21, 8.4 inch, 640x480 TFT, 18-bit parallel, with a small board in between (buffer or level shifter? not traced).
  Discontinued in 2009; Sharp's drop-in is the [LQ084V1DG41](https://www1.futureelectronics.com/doc/SHARP/LQ084V1DG41.pdf) (31-pin DF9, 3.3 or 5 V, inputs high from 2.1 V). Backup: the rear VGA socket.
- **Decided (2026-12-22):** own LCD with HDMI as fallback, Pi 4, Olimex board plugged on, the user solders it by hand.
- **Drawn (2026-12-23): `adapter/`**, schematic, board, parts list and order files. Rev B: Pi and Olimex board plug on face down, USB and LAN at the right edge. Never built.
- **Remote control:** the Pi's Ethernet first. The emulator already takes SCPI over TCP (`--tcp`), but only from the Pi itself; it has to be opened to
  the network, which has no password. Ethernet rather than Wi-Fi: metal case, and a radio inside an analyzer. Unshielded cable, against a ground
  loop. **GPIB** is optional: its chip (TNT4882C, I/O 2C0h) is on the Digital Board, so on the ISA bus, but the emulator doesn't load `IECX.SYS`. Not tried.
