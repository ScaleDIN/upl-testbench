# UPL firmware emulator (feasibility test)

Runs the original `UPL_UI.EXE` 3.06 on a PC with **faked** measurement hardware, to find out whether a
Raspberry Pi (or similar) plus an FPGA on the ISA slot could replace a dead CPU board. **It can't measure
anything:** the DSP programs are loaded but not run, so every value is meaningless.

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
- `--no-hw`: no hardware; the firmware stops with "Cannot boot DSP 0!".
- `--trace-stack`, `--watch ADDR`, `--trace-xms`: debugging.

Needs `unicorn`, `capstone`, `numpy`, `Pillow` and `gcc` (builds `slicer.dll` on first run). Windows only as written.
Output: `emu.log`, `ports.log` (every I/O access), `ports_summary.txt`, `dsp.log` (DSP commands by name), `screen_*.png`.

| File | What |
|---|---|
| `upl_emu.py` | CPU loop, DOS, BIOS, XMS, loader |
| `devices.py` | VGA, interrupt/timer/DMA/keyboard chips, port log |
| `uplhw.py` | fake SERPA, PERIF2, EEPROM, setup RAM, DSP loader protocol |
| `slicer.c` | native hook that hands control back for the timer |
| `udis.py`, `c3xdis.py` | x86 and TMS320C3x listers used for the analysis |

## Works
Boot, self-test message, both DSP programs loaded, saved setup read, all three panels drawn. Arrow buttons, SELECT, ENTER and the
knob work: picking channel 2 in the Channel menu switches the panel to Ch2.
30 s runs without a crash.

## Open
- The fake EEPROM is blank, so the firmware reports "A new and empty EEPROM on Analog Board has been detected!".
- Not tried: sweeps, the DMA block transfer, remote control (COM2/GPIB), real timing, real DSP code.
- R&S's drivers (`STRINX`, `GRAPHX`...) aren't loaded.
- A screenshot can catch a line half redrawn.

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
