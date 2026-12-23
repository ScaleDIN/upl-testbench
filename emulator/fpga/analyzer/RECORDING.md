# Making and reading a recording

Assumes that everything is connected and checked as in `WIRING.md`. **Tried only in simulation.** The sample output below comes from a small made-up recording.
Recording runs on the Pi and needs `python3-spidev`; reading a recording works on any PC with Python 3.

## Which way to record
| | `record` | `wave` |
|---|---|---|
| Keeps | one entry per read or write, with its length | every change of every line |
| Lasts | as long as you like; the Pi reads along | some milliseconds, until the memory is full |
| Good for | what the firmware does, comparing with the emulator | the exact order of edges |

Header **B** is only on the six-layer riser. Header **A** shows SERPA, PERIF2 and DMA. Header **B** shows timing and the display. Change the ribbon only with the UPL off, and add `--header B` to every
command that records.

## First recording: the UPL starting up
1. UPL off, ribbon on header A, analyzer on: `python3 analyzer.py check`. It must say "The link works".
2. `python3 analyzer.py record boot.ana`
3. Switch the UPL on, and wait until its normal screen is there.
4. Ctrl-C. The file is saved and a report is printed.
5. UPL off, then the analyzer.

While the UPL is off its lines are low, which looks like a long strobe: expect one odd entry at the start.

## The commands
    python3 analyzer.py record boot.ana --seconds 60            stops by itself
    python3 analyzer.py record x.ana --trigger IOW#=0           starts when a line reaches a level
    python3 analyzer.py wave dma.ana --trigger DRQ6=1
    python3 analyzer.py wave vga.ana --header B --trigger SMEMW#=0 --ignore BCLK
    python3 analyzer.py show boot.ana --limit 200
    python3 analyzer.py report boot.ana
    python3 analyzer.py vcd dma.ana dma.vcd                     open in GTKWave or PulseView
    python3 analyzer.py compare boot.ana ports.log

A trigger is one line and one level. `--ignore BCLK` leaves the bus clock out, so that a `wave` lasts longer. In some shells `#` needs quotes: `'SMEMW#=0'`;
or leave it out, `SMEMW=0` works too.

## Reading `show`
         4.980 us     +4.980 write 3390h 0012   300 ns  IOCS16#
         6.180 us     +1.200 read  3392h A5C3   310 ns  IOCS16#
        15.200 us     +9.020 change  D=0000 DRQ6

From the left: time, time since the entry before, what happened, port, value, length of the strobe, and the lines that are active. A line ending in `#` is
listed when it is low. What each port does: `../../../SERPA_PERIF.md`.

- **"other" instead of a port:** the access wasn't for SERPA or PERIF2. Only seven address lines are recorded, so the program can't say which port it was.
- **"change":** no access; a watched line moved (on header A: DRQ6 and DACK6#).
- **"DMA low half / high half":** a DMA read; SA1 decides which.
- **"records lost here":** the Pi was too slow at this point. What comes after it is right again.

## Reading `report`
    16-bit reads, strobe in ns: 2, shortest 300, half under 310, longest 310
    DRQ6/IRQ10 rises, then an ordinary access, after ns: 1, shortest 14680, half under 14680, longest 14680

The first number is how many there were; "half under" is the median. DRQ6 and IRQ10 come from the same SERPA pin, so the program tells them apart by what follows:
a DMA read means a DMA request, anything else an interrupt.

| Question from `../ANALYZER.md` | Recording | Where to look |
|---|---|---|
| Same accesses as in the emulator? | `record`, header A, start-up | `compare` |
| Which half of a DMA word comes first? | `record`, header A, during an FFT | `report`, "SA1 is ... at the first one" |
| When does DRQ6 fall? | the same | `report`, last line; exact edges with `wave --trigger DRQ6=1` |
| How long are the strobes? | `record`, header A | `report`, first lines |
| Does the display use IOCHRDY and MEMCS16? | `wave --header B --trigger SMEMW#=0` | `vcd`, in GTKWave |
| How long does IRQ10 wait? | `record`, header A | `report`, "then an ordinary access" |

## Comparing with the emulator
Run the emulator on a **copy** of the UPL's disk (`../../README.md`); it writes `ports.log` into its output folder. Then:

    python3 analyzer.py compare boot.ana ports.log

It compares order, port, size and written values of the SERPA and PERIF2 accesses. Values that were *read* are left out, since they are measurements, and so is DMA.
A register polled many times counts once. Each difference is one line:

    at 2: emulator: W 0390 2 0004 | UPL: R 0390 2

**Expect differences** with a real UPL: the emulator has a blank EEPROM and no analog boards, so the firmware asks other questions and takes other
branches. The first difference matters most; later ones often only follow from it.

## If something is wrong
| What you see | Likely reason |
|---|---|
| "no sensible answer from the analyzer" | board off, not loaded (`sudo sh ../load.sh` starts it again after switching on), or a PGM1 wire wrong |
| "transfers had to be repeated" | SPI wires too long, or too fast: try `--mhz 8`. The recording is still right |
| "records were lost" | too many accesses without a pause. Close other programs on the Pi |
| "the analyzer has lost count" | the FPGA board lost its supply for a moment |
| every line "stays low" in `check` | UPL off, or the ribbon not plugged in |
| lines move, but ports and values make no sense | ribbon plugged in backwards, or the wrong `--header` |
| "Nothing recorded. The trigger never came." | wrong line or level, or the ribbon is on the other header |
| **the UPL doesn't start with the riser in** | switch off. Try the riser without the ribbon, then the original riser. Then the meter tests in `BUILD.md` |
