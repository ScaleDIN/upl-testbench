# Setting up a Raspberry Pi for the speed test

From an empty SD card to the result of [../SPEEDTEST.md](../SPEEDTEST.md). Worked on a real Pi 4 (2026-12-31).

You need: a Raspberry Pi 4 with its power supply, a microSD card of 8 GB or more (**it will be erased**), a card reader, and internet for the Pi.
No screen or keyboard.

## 1. Write the card (PC)
1. Install Raspberry Pi Imager from https://www.raspberrypi.com/software/ and start it.
2. Device: **Raspberry Pi 4**. OS: **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)**. Storage: the card.
3. Customisation: hostname `uplpi`, your country and keyboard, a user name and password, Wi-Fi (skip it with a network cable), and **SSH on, with password**.
4. Write, and wait for the check.

## 2. Add the test (PC)
Take the card out and put it back in. If Windows offers to format a drive, **say no**: that is the Pi's Linux part. In the project folder:

    py emulator\fpga\pi\prepare_sd.py

It copies the test programs and the FPGA file to the card and switches SPI on. Then eject the card.

## 3. First start (FPGA board not connected)
Card into the Pi, power on, wait about 3 minutes. On the PC, with your user name from step 1:

    ssh NAME@uplpi.local

If the name isn't found, use the Pi's address from your router's list. Then on the Pi:

    sh /boot/firmware/upl/setup.sh

It should end with "The Pi is ready". Then `sudo poweroff`, wait until the green light stays off, and unplug the Pi.

## 4. Connect the FPGA board
11 wires, table in [../SPEEDTEST.md](../SPEEDTEST.md) (GPIO1 pins 1 and 2 to Pi pins 2 and 6, and PGM1). Check pin 1 of both connectors. Olimex power socket empty.

## 5. Run it
Power on, `ssh` in again, then:

    sh ~/upl/test.sh

The result is shown and saved in `~/upl/result_....txt`. To run it once more without writing the flash chip: `sh ~/upl/test.sh again`.
Copy the results to the PC, from the PC: `scp "NAME@uplpi.local:upl/result_*.txt" .`

The last line, `throttled=0x0`, means the 5 V stayed high enough. Anything else: a better power supply or shorter power wires.

| Message | Try |
|---|---|
| "No EEPROM/flash device found", "Writing failed" | `sudo sh ~/upl/wires.sh`: tests the wires; it can't tell PGM1 9 and 10 apart if they are swapped |
| "The FPGA did not start" | PGM1 wires 5 and 6 |
| "No sensible answer from the FPGA" | PGM1 wire 4, then ground |
| "Too many errors" | shorter wires, a second ground wire |
