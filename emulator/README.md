# UPL firmware emulator (feasibility test)

**New here? [GUIDE.md](GUIDE.md): what it can do and how it works.** This page is the reference: options, results, details.

What the whole project is: [OVERVIEW.md](OVERVIEW.md). State and next steps: `HANDOFF.md`.

Runs the original `UPL_UI.EXE` 3.06 on a PC with **faked** measurement hardware, to find out whether a
Raspberry Pi (or similar) plus an FPGA on the ISA slot could replace a dead CPU board. **It can't measure
anything:** the DSP programs are loaded but not run. Readings come from a made-up signal: the generator's tone
through a 10 kHz low-pass.

![The firmware's own screen, Channel menu open](screen.png)

    py upl_emu.py --cdrive COPY_OF_C_DRIVE --out OUTDIR --seconds 24 --panel 18:13

- `--cdrive`: a **copy** of the UPL's disk files. The firmware writes to it, so a path containing
  `results` is refused. Include `DOS\EGA.CPI`: the letters come from its 8x16 font. Without it they are drawn
  from a Windows font and the scroll bars look like grids.
- `--panel TIME:ROWCOL`: front-panel button through the fake key controller. 13 SELECT, 30 "1", 50 UP,
  51 PGDN, 52 LEFT, 53 DOWN, 54 RIGHT, 33 ESC. The full table is at DS `2E5C:0060`, 32 bytes per row, 4 per key.
- `--knob TIME:STEPS`: turn the knob; negative moves the cursor down.
- `--key TIME:SCAN:ASCII`: PC keyboard, e.g. `21:1C:0D` for ENTER.
- Start-up prompts (blank EEPROM, no analog boards) get ENTER automatically; `--no-boot-keys` leaves them waiting.
  The panels are ready after about 15 s.
- `--tcp 5025`: virtual COM2. The emulator sets OPTIONS -> Remote via COM2 itself (about 20 s after start, log line
  "remote control ready"); then every script here works with `--port socket://localhost:5025`, for example
  `py upl_capture.py --port socket://localhost:5025 --timeout 30 nsweep --points 10`. `--once`: stop when the client leaves.
- `--fpga sim`: reach the fake hardware through the simulated FPGA, see `fpga/README.md`.
- `--adrive DIR`: a folder as drive A:, for example a USB stick. The firmware saves, loads, copies and checks files there; only names
  that fit 8.3 are listed.
- `--slow N`: behave like a computer N times slower. `--no-port-log`: skip `ports.log`.
- `--no-hw`: no hardware; the firmware stops with "Cannot boot DSP 0!".
- `--trace-stack`, `--watch ADDR`, `--trace-xms`: debugging.

Needs `unicorn`, `capstone`, `numpy`, `Pillow`, `pyserial` and `gcc` (builds `slicer.dll`/`.so` on first run). Written to run
on Linux too, but only run on Windows so far.
Output: `emu.log`, `ports.log` (every I/O access), `ports_summary.txt`, `dsp.log` (DSP commands by name), `screen_*.png`.

| File | What |
|---|---|
| `upl_emu.py` | CPU loop, DOS, BIOS, XMS, loader |
| `devices.py` | VGA, interrupt/timer/DMA/keyboard chips, port log |
| `uplhw.py` | fake SERPA, PERIF2, EEPROM, setup RAM, DSP loader protocol |
| `bench.py` | speed test, see below |
| `dosdrv.py` | loads DOS device drivers for `--basic` |
| `fpga_link.py`, `fpga/` | the FPGA for a real ISA slot (simulated only) and the driver for it |
| `slicer.c` | native hooks: hands control back for the timer, delivers interrupts |
| `udis.py`, `c3xdis.py` | x86 and TMS320C3x listers used for the analysis |

## Works
Boot, self-test message, both DSP programs loaded, saved setup read, all three panels drawn. Arrow buttons, SELECT, ENTER and the
knob work: picking channel 2 in the Channel menu switches the panel to Ch2.
30 s runs without a crash.

## Open
- The fake EEPROM is blank, so the firmware reports "A new and empty EEPROM on Analog Board has been detected!".
- Not tried: GPIB, zoom FFT, real timing, real DSP code. FFT levels are not scaled to volts. Digital instruments (D48) are refused: no B29 board.
- THD, THD+N and DFD finish without a value, WAVEFORM hangs: `GUIDE.md`.
- Options B1, B5 and B29 are missing from `*OPT?`: their boards aren't faked.
- R&S's drivers (`STRINX`, `GRAPHX`...) aren't loaded.
- A screenshot can catch a line half redrawn.

## Is this computer fast enough? (stage 1 of the Pi + FPGA idea)

    python3 -m pip install unicorn capstone numpy pillow pyserial
    python3 emulator/bench.py --disk results/DISK

It works on a temporary copy, boots the firmware, runs `*IDN?`, `*RST`, readings, a sweep and an 8k FFT over SCPI, and
checks the answers. For comparison, the real UPL took 4.9 s for a 10-point sweep (2026-09-23).

| | Boot | `*RST` | 10-point sweep | 8k FFT incl. setup | Answers |
|---|---|---|---|---|---|
| **Raspberry Pi 4, 1.5 GHz** (1 run) | 40 s | 8.3 s | 4.0 s | 12 s | all right |
| This desktop PC (2 runs, side by side) | 17 s | 1.0 s | 2.3 s | 2.8 s | all right |
| PC made 6x slower (1 run) | 45 s | 10 s | 3.6 s | 13 s | all right |
| *Before interrupts moved to C:* Pi 4 (1 run) | 53 s | 13 s | 7.2 s | 17 s | all right |
| *Before the FPU fix too:* Pi 4 (1 run) | 88 s | 31 s | 9.6 s | 123 s | all right |
| PC made 6x slower | 141 s | 49 s | 16 s | 155 s | all right |
| PC made 10x slower | 260 s | 73 s | 19 s | 297 s | all right |

A slower computer makes it sluggish, not wrong: no timeout or error up to 10x. The Pi (Rev 1.1, 64-bit Debian 13, Python
3.13, 2026-12-22) needed no porting; one core fully used, 52 C, no throttling.

**The FPU fix:** the fake BIOS equipment word (40:10h, INT 11h) must have **bit 1 set, "FPU fitted"**. Without it the
firmware's Borland runtime emulates floating point in software: about 690,000 `INT 34h-3Dh` calls per run, each through
Python. With it, each call is replaced by a real x87 instruction the first time it runs (28,000 calls), like on the real UPL.

**Interrupts in C** (`slicer.c`, `on_intr`): one whose handler is firmware code is delivered inside the emulation; only our
own DOS and BIOS stubs stop the CPU and go to Python. Python reads registers through `slicer.c` too, not unicorn's slow layer.
Same DSP settings, screen, button and knob behaviour as before. The library is rebuilt by itself when `slicer.c` is newer.

**Clock and key poll in C: tried and undone** (2026-12-23). INT 1Ah functions 0, 2, 4 and INT 16h functions 1, 2, 11h, 12h, answered inside
`slicer.c`, gave the same results in 6000 random calls but **made nothing faster:** the firmware makes these calls while it waits, so it
just asked 3 to 4 times as often. Two runs each, PC made 6x slower: boot 35.5 s (without it 35.8), sweep 5.7 and 5.9 s (5.7 and 5.8),
20 x `*IDN?` 0.33 s (0.21; cause not found, a shorter `--slice` didn't help). Not run on a Pi.

**What's left:** the CPU emulation, already C, about half of the time on the PC (it includes the cost of calling Python); port callbacks
11-15 %, timer and serial checks 8-14 %, VGA callbacks 7-8 %. Part of that is waiting too, so these shares are no forecast of a gain.

## How the firmware measures
- START `DUAL_RMS` / `DUAL_SAMPLE` on DSP-B, wait for `C0_RMS_READY`, read `C0_MEASURE_VAL` (sum of squares), `_TIME`, `_LIN`.
- FFT: `WINDOW`, `DUAL_SAMPLE`, `FFT`, `REVERS_LOG`, then the data by DMA channel 6 (3744 lines = 7488 words) or a block
  read. A result vector is 7 words: count, address, 0 = even X spacing, X step, X start, minimum, maximum.
- Generator frequency: phase step of a 4096-point table, `80990Bh` (integer part) and `O0_GENTAB` (fraction).
- Status register 1390h bit 9 is the generator board's alarm (GINT, **active low**), bit 10 a PERIF2 event. With bit 9
  stuck at 0 the firmware shows GEN OVERLOAD and restarts every measurement for ever.

## The UPL's own video BIOS and screen
- `--vbios FILE`: the UPL's video BIOS (Cirrus CL-GD62x5 1.22B, 32 KB, saved from C0000h) is started as a PC does it and then does INT 10h
  instead of our stand-in. Same picture: 495 of 307,200 pixels differed, at a turning symbol and one grey pattern.
- `--screen upl --fpga ...`: every display access also goes through the FPGA to the UPL's own display chip, and the video BIOS is read from the
  Digital Board. In simulation (`--fpga sim --board-rom FILE`) a second display model on the bus ends up with the same picture,
  palette and registers (`screen_upl.png`), after 1.7 million bytes. Our display model knows only standard VGA, so what the
  BIOS does to the real chip's own registers and to the LCD is **not tested**.
- Cost: the benchmark needs 10.7 s of SPI time with the screen, 2 s without. Half of it is reading screen memory, which only loads the chip's latches.

## Beeper
The PC speaker: `BEPX.SYS` and the firmware's own routine (image offset `291AFh`) set timer 2 (ports 43h, 42h) and bits 0-1 of port 61h.
That is on the CPU board, not on the ISA bus, so the FPGA never sees it. `emu.log` gets a `BEEP` line; no sound is made. The firmware sounds the
bell character at the empty-EEPROM prompt and for a BASIC error (seen with `--basic`). Its own routine hasn't run yet, not at the
end of a sweep, nor for a value out of range, with Beeper ON.

## Macros (.BAS)
Start with `--basic`; then `SYST:PROG:EXEC 'A:\SNDFILE.BAS'` runs a macro from drive A: or C:. Tried: `SNDFILE.BAS` (sent the right number of
bytes), `USERMAC.BAS` and `IMPEDANC.BAS` (screens and soft keys drawn). `*OPT?` lists B10 from the keys in `UPL\REF\INSTKEY.NR` on the disk copy.
- `--basic` gives the start options of `UPL.BAT` for the unit's setting (`UPL.CFG`) and loads R&S's own DOS drivers `STRINX` (console and
  `STRIN`), `GRAPHX` and `BEPX`, running their code (`dosdrv.py`). `IECX` is left out: there is no GPIB. The EEPROM
  prompt now needs a board number, and gets a made-up 0101.
- **Don't send queries while a macro starts:** the macro reads the reply itself. That is why `SNDFILE` once said "file not found".
- Macros must be saved with SAVE. BASIC doesn't run a plain-text listing this way; load that with its `ALOAD` command.
- `COMMAND.COM /C` handles `cd`, `del`, `copy`, `ren`, `md`, one file at a time. Other commands fail and are logged.
- What a macro sends to COM1, COM2 or a printer is thrown away.

## Screen text
The firmware hooks INT 10h (`0884:0125`) and draws console text itself in mode 12h, so console output has to go
through that hook. Codes in the text: 13h/14h double/normal height, 15h/16h one pixel line down/up, 17h offset
back to 0, 18h next colour, 19h colour back to 0.

## Knob counter
PERIF2's count (`4392h` low, `4B90h` high byte) reads **8000h when the knob hasn't moved**. Returning 0 means a huge
turn: the firmware then sees endless knob steps (key code `0E7F`), which hid the arrow buttons at first. Two counts
per step.

## Two Unicorn traps
- `emu_stop()` from a second thread corrupts the CPU state (about 1 boot in 3 failed). Stop from a block hook.
- `mem_write()` doesn't drop already translated code. Overlays are loaded over old ones, so call `ctl_remove_cache()`.
