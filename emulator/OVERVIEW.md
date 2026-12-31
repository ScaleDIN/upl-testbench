# Replacing the UPL's CPU board with a Raspberry Pi: overview

The R&S UPL is a DOS PC with measurement cards. Its CPU board is an old module that will one day be impossible to buy. This project tries
to replace it with a Raspberry Pi 4 that runs **R&S's original firmware in an emulator**, and an FPGA that works the UPL's
ISA bus. The measurement hardware stays as it is.

**Status, 2026-12-23: a last resort, and not finished. The emulator runs, also on a real Pi 4. All the hardware is only simulated and drawn: no board has been built
and nothing has been connected to a UPL.** If your CPU board is dead, look for the same Kontron module first, then another ETX module with an
ISA bus, then a Vortex86 board.

## How it fits together

```mermaid
flowchart LR
    subgraph new["Replaces the CPU board"]
        PI["Raspberry Pi 4<br/>emulator + UPL_UI.EXE"] <-->|SPI| FPGA["FPGA<br/>Olimex iCE40HX8K-EVB"]
        FPGA <-->|3.3 V| LS["Level shifters<br/>on the adapter board"]
    end
    LS <-->|"5 V, ISA slot and riser"| DB["UPL Digital Board<br/>and the measurement cards"]
```

- **The Pi** plays the PC: processor, DOS, BIOS, disk, clock. The firmware doesn't notice the difference.
- **The FPGA** does what a Pi can't do in time: bus cycles of a few hundred nanoseconds, catching interrupt IRQ10, and the
  DMA transfers (channel 6) that bring in FFT data.
- **The adapter board** has the size and mounting holes of the original. The Pi and the FPGA board plug onto it face down.
- The UPL's own DSPs still do the measuring, and in simulation its own display chip still drives its screen.

## The parts, and how far each one is

| Part | What it is | Shown so far | Not shown | Guide |
|---|---|---|---|---|
| **Emulator** | runs `UPL_UI.EXE` 3.06 with faked measurement hardware | starts, draws the screen, buttons, knob and remote control work; on a Pi 4 a 10-point sweep takes 4.0 s (real UPL: 4.9 s) | anything with real hardware; most measurement functions give no value | [GUIDE.md](GUIDE.md), [reference](README.md) |
| **FPGA logic** | the ISA bus side | in simulation the firmware runs through it; 421,237 recorded accesses replayed exactly; fits the chip | real signals and timing | [fpga/README.md](fpga/README.md) |
| **Speed test** | measures the link between a Pi and a bare FPGA board | passed on real boards (2026-12-31): 8 s added | nothing | [fpga/SPEEDTEST.md](fpga/SPEEDTEST.md) |
| **Adapter board**, rev B | carries the Pi and the FPGA board | drawn, KiCad's checks pass, agrees with R&S's drawings of the slot | heights, fit of the parts, heat | [fpga/adapter/README.md](fpga/adapter/README.md) |
| **Logic analyzer** | records the bus of a *working* UPL, to check our picture of it | simulated and drawn | real signals | [fpga/ANALYZER.md](fpga/ANALYZER.md) (why), [use](fpga/analyzer/README.md), [wiring](fpga/analyzer/WIRING.md) |

What we know of the UPL's custom chips: [SERPA_PERIF.md](../SERPA_PERIF.md). It comes from drawings and firmware, not from
measurements, and the simulations use the same picture. A mistake in it would pass every test here. That is what the logic analyzer is for.

## Try it without hardware
You need Python, `gcc` and a **copy** of your own UPL's disk files; the firmware isn't in this repository. From the project folder, with the copy in
`results/DISK` (the test works on a temporary copy of that):

    python -m pip install unicorn capstone numpy pillow pyserial
    python emulator/bench.py --disk results/DISK

It starts the firmware, runs a sweep and an FFT over remote control, checks the answers and prints the times. The readings
come from a made-up signal. The [emulator guide](GUIDE.md) shows how to get the screen, press buttons and send commands.

## Order of the hardware work
Each step can stop the next one, so don't order or connect ahead of it.

1. **Speed test**: done 2026-12-31, passed.
2. **Measure the parts, check the paper template**: heights, sockets, holes. The list is in the [adapter guide](fpga/adapter/README.md).
3. **Record the bus of the working UPL** with the logic analyzer. It isn't needed to build the adapter, but it is the only check of our
   assumptions before a UPL is connected to it.
4. **Order and build the adapter**, then test it alone with 5 V.
5. **Connect a spare Digital Board** (1078.2708). Never start with a working UPL.

## Three rules that protect the UPL
- **Slot pin B7 carries -15 V**, where a PC has -12 V. Never connect it to anything of ours.
- **Back up first:** all disk files with the calibration, and photos of the BIOS settings. These can't be bought again.
  [How to copy the files](../README.md#data-egress-tools-getting-files-off-the-upl).
- **Logic analyzer: switch it on before the UPL and off after it**, with all four jumpers on its input board. Otherwise it loads or drives the bus.

## Words used here
| | |
|---|---|
| ISA | the expansion bus of old PCs; here it joins the CPU board to the rest of the UPL |
| Riser | the small card that joins the CPU board's slot to the Digital Board's slot |
| SERPA, PERIF2 | R&S's custom chips on the Digital Board: link to the DSPs, and front panel |
| Olimex board | the ready-made FPGA board: iCE40HX8K-EVB in the adapter, iCE40HX1K-EVB in the logic analyzer |

Latest state and next steps, for whoever carries on: [HANDOFF.md](HANDOFF.md).
