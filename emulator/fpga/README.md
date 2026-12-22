# FPGA side of the Pi + FPGA idea (simulated only)

Verilog for an iCE40 HX8K (Olimex iCE40HX8K-EVB) between a Raspberry Pi and the UPL's ISA slot. The Pi runs the firmware
emulator and sends bus accesses over SPI; the FPGA runs the ISA cycles, watches the interrupt lines and does DMA channel 6.
**No hardware has been built.** The firmware runs through the simulated FPGA: `upl_emu.py --fpga sim`.

| File | What |
|---|---|
| `isa_bridge.v` | the logic |
| `top.v`, `hx8k-evb.pcf` | pins on the Olimex board. FPGA balls are from Olimex's schematic (Rev B1); which header pin does what is a proposal |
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
- **Fits:** 1196 of 7680 logic cells, 4 of 32 RAM blocks, 113 pins. 105 MHz with placement seed 2, 100 needed; three of four
  seeds pass, so check the result after any change.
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
- **Flip-flops start as 0, which means every strobe active.** The logic starts them at 1, and `buf_oe_n` needs a **pull-up** so the
  level shifters stay off until the FPGA has loaded.
- **IRQ10 is handed to the emulator's interrupt controller only while the FPGA still has it**, and cleared in the FPGA when taken.
- Only DMA channel 6 exists, so the UPL's floppy (channel 2) can't work.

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
  pins straight through, same number both ends, 2.54 mm pitch, about 134.5 x 23.2 mm. Not compared with the R&S part.
- **To measure (UPL off, unplugged):** outline; the four mounting holes, size and distance from slot pin A1; which end and side A1 is on; height
  of the slot and of the spacers; free height above and below; which of X2, X3, X106, X120, X130 have a cable, and where it goes.
- **Power** comes from the supply through the Digital Board's ISA slot and the riser (user, 2026-12-22). To find out: how much +5 V that path
  can give (a Pi 4 plus the FPGA: plan for 3 A), from the supply's label or circuit diagram.
- **Saved (2026-12-22), in `results/BIOS` (not in git):** the video BIOS at C0000h, Cirrus "CL-GD62x5 VGA BIOS Version 1.22B", 32 KB, checksum
  right; and the system BIOS at F0000h, PhoenixBIOS 4.0 Release 6.0, dated 02/04/04. So the start-up code for the UPL's own LCD
  exists as a file. Not known: which board's chip it came from. Not tried: running it in the emulator.
- **To decide:** own LCD or HDMI; Pi 4 or CM4; Olimex board plugged on (first version) or the FPGA soldered on.
- Also needed: 5 V level shifters on every signal, a 14.318 MHz oscillator for the slot, **pin B7 left open (-15 V)**.
