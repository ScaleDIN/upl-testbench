# Speed test: a Raspberry Pi and the Olimex board

Measures how long the Pi needs to reach the FPGA, before any adapter board is made. Nothing else is connected: the FPGA contains a
pretend card. **Passed on a real Pi 4 and board (2026-12-31): 8 s added, fast enough.**

You need: a Raspberry Pi 4, the Olimex iCE40HX8K-EVB, 11 female-female jumper wires of 10 cm. The Pi powers the board: GPIO1 pin 1 (+5 V) to
Pi pin 2, GPIO1 pin 2 (ground) to Pi pin 6. Then leave the board's own power socket empty.

## Wiring (both switched off)
Connector **PGM1** on the Olimex board, 10 pins, normal 2.54 mm spacing:

| PGM1 pin | Signal | Raspberry Pi pin |
|---|---|---|
| 1 | 3.3 V | **leave open**: the Olimex board makes its own |
| 2 | ground | 20 |
| 3 | attention | 16 (GPIO23, not used by the test) |
| 4 | select, test | 26 (GPIO7, CE1) |
| 5 | FPGA started | 22 (GPIO25) |
| 6 | FPGA reset | 18 (GPIO24) |
| 7 | data to the Pi | 21 (GPIO9, MISO) |
| 8 | data from the Pi | 19 (GPIO10, MOSI) |
| 9 | clock | 23 (GPIO11, SCLK) |
| 10 | select, flash chip | 24 (GPIO8, CE0) |

## Running it
**From an empty SD card, step by step, with scripts: [pi/README.md](pi/README.md).** By hand: on the Pi, with this project copied over:

    sudo raspi-config nonint do_spi 0 && sudo reboot
    sudo apt install flashrom python3-spidev
    cd emulator/fpga
    sudo sh load.sh speedtest.bin
    python3 speedtest.py

After switching the Olimex board off and on, run `sudo sh load.sh` again.

## Reading the result
It looks for the fastest clock without errors, checks that no access is lost or doubled, then times reads, writes and an FFT by DMA.
From the numbers counted in the emulator it works out how much time the link costs the firmware: under 15 s for a start, a sweep and
an FFT together is fast enough, above 40 s the design has to change. Limits chosen by us, not by R&S.

Expected from the simulation: errors start between 15.6 and 25 MHz, depending on the wires. The simulated Pi needs no time of its own,
so its 7.6 us per read is the least possible; the real Pi's figure is what this test is for.

## Result on the real board (2026-12-31, one run)
Pi 4, jumper wires, board powered by the Pi. **About 8 s added for a start, a sweep and an FFT: fast enough** (limit 15 s; the emulator itself takes about 70 s).
- Clock: no errors in 5000 reads at each step up to 20.8 MHz, all wrong at 25 MHz. Used: 15.6 MHz.
- Read 28.5 us on average (99 % under 30.5, slowest 112), against 7.6 us simulated: the rest is the Pi's own time. Write 5.0 us, in groups.
- 8k FFT by DMA: 14.6 ms, data right. IRQ10 seen and gone again. The 5 V held (`throttled=0x0`).
- Not covered: the real ISA bus of the UPL, and the firmware itself running over this link.
- First try failed ("No EEPROM/flash device found"): PGM1 wires 9 and 10 were swapped.

## Building
`speedtest.bin` is ready to use. To rebuild it: `sh build.sh speedfit` (placement seed 2 reaches 101.6 MHz, 100 needed; not every seed
does). To try the test without hardware: `sh build.sh speedlib`, then `python3 speedtest.py --sim`.
