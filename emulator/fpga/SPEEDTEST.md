# Speed test: a Raspberry Pi and the Olimex board

Measures how long the Pi needs to reach the FPGA, before any adapter board is made. Nothing else is connected: the FPGA contains a
pretend card. **Simulated only so far; `load.sh` and the wiring have not been tried.**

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
On the Pi, with this project copied over:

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

## Building
`speedtest.bin` is ready to use. To rebuild it: `sh build.sh speedfit` (placement seed 2 reaches 101.6 MHz, 100 needed; not every seed
does). To try the test without hardware: `sh build.sh speedlib`, then `python3 speedtest.py --sim`.
