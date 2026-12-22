# The UPL emulator: what it can do and how it works

The emulator runs R&S's own instrument program, `UPL_UI.EXE` 3.06, on a PC or a Raspberry Pi. **The program is the original, unchanged. Everything
round it is imitated:** the processor, DOS, the PC's chips, and the UPL's measurement hardware.

It was made to find out whether a Raspberry Pi could take over from a dead CPU board ([overview](OVERVIEW.md)). It is also a safe
place to look at the menus, try remote commands, and see what the firmware says to its hardware.
All options, and notes on details: [README.md](README.md).

![The firmware's own screen in the emulator, Channel menu open](screen.png)

## What it can do

| | Works | Doesn't, or not tried |
|---|---|---|
| **Start-up** | self-test, both DSP programs loaded, saved setup read, about 17 s on a PC, 40 s on a Pi 4 | |
| **Screen** | the full 640x480 picture, saved as PNG files | no live window |
| **Operation** | front-panel buttons, knob and PC keys, at times given at the start | pressing buttons live |
| **Remote control** | SCPI over a virtual COM2, with this project's own tools | GPIB |
| **Files** | drive C: and drive A: are folders: setups, traces, copying, MD5 | |
| **Macros** | R&S's BASIC programs `SNDFILE`, `USERMAC`, `IMPEDANC` start and draw their screens | macros that measure |
| **Real hardware** | through the FPGA logic, in simulation | a real FPGA or a real UPL |

### Measurements: never real
**Every reading is made up.** The emulator pretends that the generator's tone goes through a 10 kHz low-pass into the analyzer. So the right answer is known, and
the test can check that the firmware works out and shows the right number. The generator's level makes no difference to it.

Tried over remote control after `*RST`, each in a fresh start (2026-12-23, one run each):

| Function | Result |
|---|---|
| RMS, selective RMS (`RMSS`) | a value |
| Frequency sweep, RMS | right to 0.001 % (10 points) |
| 8k FFT | 3744 lines, tone found at the right frequency; levels are not in volts |
| THD, THD+N, difference tone (`DFD`) | finish, but give `9.93e37`, the UPL's "no value" |
| Quasi-peak (`QPE`) | finishes, gives 0 V |
| Frequency (`SENS3`), channel 2 | "no value" in the state after `*RST` |
| Waveform (`WAV`) | **no answer within 14 s**, the remote link hangs: start the emulator again |
| Digital analyzer (`INST2 D48`) | refused, "Option Digital Audio I/O": that board isn't imitated |

`*OPT?` lists the software options (B4, B6, B10, B21, B22, B23) of the disk copy, but not B1, B5 and B29, which are boards.

## Using it
Needed: Python, `gcc`, and a **copy** of a UPL's disk files (at least the folder `UPL`, and `DOS\EGA.CPI` for the letters). The firmware
writes to that copy. Paths containing a folder `results` are refused, so that a backup there can't be changed. Run these in the project folder.

    python -m pip install unicorn capstone numpy pillow pyserial

**Start, press a button, look at the screen:** SELECT after 20 s, the knob two steps after 25 s.

    python emulator/upl_emu.py --cdrive DISKCOPY --out OUT --seconds 30 --panel 20:13 --knob 25:-2

The pictures are `OUT/screen_t010.png` (every 10 s) and `OUT/screen_end.png`. The button codes are in the [README](README.md).

**Use it like a UPL on a serial port:** start it in one window and wait for "remote control ready" in `OUT/emu.log`, about 20 s.

    python emulator/upl_emu.py --cdrive DISKCOPY --out OUT --seconds 600 --tcp 5025

In a second window, the same tool as for the real instrument:

    python upl_capture.py --port socket://localhost:5025 --timeout 30 nsweep --points 10 -o sweep.csv

Good for trying a script before it goes to the instrument. It shows whether the firmware accepts the commands, not whether a measurement is right.
The port can only be reached from the same computer.

**Save to a "USB stick":** add `--adrive FOLDER`, then for example `MMEM:STOR:STAT 2,'A:\TEST.SCO'`.

**Is this computer fast enough?** `python emulator/bench.py --disk results/DISK`: starts the firmware on a temporary copy, checks the answers, prints the times.

## How it works

```mermaid
flowchart TB
    FW["UPL_UI.EXE, unchanged"]
    CPU["Processor: unicorn, 16-bit real mode<br/>slicer.c gives control back regularly"]
    FW --> CPU
    CPU -->|"INT 21h, 10h, 16h, 1Ah, XMS"| SW["DOS and BIOS stand-ins<br/>upl_emu.py"]
    CPU -->|"I/O ports, screen memory"| DEV["PC chips and display<br/>devices.py"]
    DEV -->|"390h, 4390h, ..."| HW{"UPL hardware"}
    HW -->|normally| FAKE["imitated: uplhw.py"]
    HW -->|"--fpga"| LINK["fpga_link.py, SPI, FPGA<br/>the ISA bus"]
```

### 1. The processor
`unicorn`, a ready-made CPU emulator, runs the program's x86 code. After every 3000 blocks of code a small C routine
(`slicer.c`) stops it, so that the main loop can look after the timer, keys, remote control and hardware. There is no emulated clock:
**the firmware sees real time**, so a slower computer makes it slower, not wrong.

### 2. DOS and BIOS
Neither is loaded. `upl_emu.py` places the program in memory as DOS would, and every interrupt vector first points to a stub that stops the processor. Python then does
what was asked: open a file in the disk copy, give out memory, tell the time, draw a character. The firmware replaces some vectors by its own
routines; `slicer.c` calls those directly, without stopping, which is most of the speed.

It gets 640 KB of memory, upper memory, and 15 MB of XMS. The BIOS must report a maths coprocessor: without it the firmware calculates in software,
and an FFT took 7 times longer on the Pi.

Two parts can be R&S's own code instead: the video BIOS (`--vbios`), and the DOS drivers for console, graphics and beeper (`--basic`).

### 3. The PC's chips
`devices.py` answers the I/O ports: interrupt controllers, timer, DMA controller, keyboard, clock, COM2 and a 16-colour VGA. COM2 behaves like the
real chip, with interrupts and handshake, and its other end is a TCP connection. The VGA keeps the four colour planes and turns them into
a PNG when a picture is due.

### 4. The UPL's hardware
`uplhw.py` imitates what the firmware finds behind the ISA bus:

| Part | Imitated as |
|---|---|
| SERPA, the link to the DSPs (from 390h) | registers and the word queues in both directions |
| Two DSPs | their memory, and the command set of R&S's loader. **Their programs are loaded but never run** |
| PERIF2 (from 4390h) | buttons and knob, reported by interrupt IRQ10 |
| Setup memory | 32K words |
| EEPROM on the Analog Board | blank, so the firmware asks for a board number; the emulator presses ENTER |

The registers come from R&S's drawings and the firmware: [SERPA_PERIF.md](../SERPA_PERIF.md). The names of the DSPs' variables come from the
files `A.H`, `B.H` and `LOADER.H` on the UPL's own disk, which is why the logs can show names.

### Example: one RMS reading
1. The firmware sends "start `DUAL_RMS`" to DSP B, as 32-bit words through SERPA.
2. The emulator notes when the measurement would be finished: the number of samples asked for, at 48,000 a second.
3. When that time is up it writes into the DSP's memory what the real program would leave there: sum of squares, peaks, number of samples, and "ready".
4. The firmware, which keeps asking for "ready", fetches the numbers, works out the level and draws it.

Any other DSP program is only answered with "ready". That is why THD ends without a value. An FFT also uses DMA: the emulator calculates the
spectrum, and DMA channel 6 puts it into the firmware's memory.

### Example: a button
A button code is due, so the emulator raises IRQ10. The firmware's own handler reads the code from PERIF2 and puts a key into the keyboard buffer, as in the real instrument.

### Through the FPGA
With `--fpga sim` the accesses to the UPL's hardware don't go straight to `uplhw.py`. They become SPI messages to the FPGA logic, compiled from its Verilog into a library,
which makes real bus cycles; `uplhw.py` answers at the far end. With `--fpga /dev/spidev0.0` the same messages would go to a real FPGA board. **That has never been tried.**
[The FPGA logic](fpga/README.md).

## Looking inside
The folder given with `--out` holds:

| File | What |
|---|---|
| `emu.log` | what happened, with times: files opened, prompts, keys, errors; at the end where it stopped |
| `ports.log`, `ports_summary.txt` | every hardware access with the address of the code that made it; the count per port |
| `dsp.log` | what the firmware asked the DSPs, by name |
| `screen_*.png` | the screen |

`ports.log` is what the FPGA simulation replays, and what a recording by the [logic analyzer](fpga/ANALYZER.md) will be compared with. It grows by about 14 MB in 30 s; `--no-port-log` leaves it out.

**If something hangs:** `dsp.log` shows the flag the firmware keeps asking for. The DSP program that should set it is the one that is missing in `on_start()` or
`finish()` in `uplhw.py`; that is also where to add a new measurement.

## What it proves, and what it doesn't
It shows that the firmware accepts imitated surroundings, that a Pi 4 is fast enough, and which hardware addresses are used. It does not show
that our picture of the hardware is right: the imitation was made from the same drawings and the same firmware. Bus timing, interrupt delays and DMA on real hardware are untested.
