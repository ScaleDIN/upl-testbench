#!/bin/sh
# On the Pi: puts a design into the Olimex board's flash chip and starts it. Wiring: SPEEDTEST.md. Worked on a Pi 4 (2026-12-31).
#   sudo sh load.sh speedtest.bin     write and start
#   sudo sh load.sh                   only start (after switching the board on)
# The FPGA reads its flash over the same wires that the Pi drives, so the Pi lets go of them while it starts.
set -e
RESET=24 DONE=25
if [ -n "$1" ]; then
    T=$(mktemp); cp "$1" "$T"; truncate -s 2M "$T"              # flashrom wants a file of the chip's size
    pinctrl set $RESET op dl                                    # hold the FPGA, so that it leaves the wires alone
    # the FPGA, or the logic analyzer's program, may have put the flash chip to sleep: ABh wakes it
    python3 -c 'import spidev; s = spidev.SpiDev(); s.open(0, 0); s.max_speed_hz = 1000000; s.xfer2([0xAB])'
    flashrom -p linux_spi:dev=/dev/spidev0.0,spispeed=8000 -w "$T" || { echo "Writing failed. Is the board on? To find a bad wire:  sudo sh ~/upl/wires.sh"; pinctrl set $RESET ip pu; rm "$T"; exit 1; }
    rm "$T"
fi
pinctrl set $RESET op dl; pinctrl set 7-11 ip pn; sleep 0.1
pinctrl set $RESET ip pu; sleep 0.5
OK=$(pinctrl get $DONE | grep -c "| hi" || true)
pinctrl set 7,8 op dh; pinctrl set 9-11 a0
[ "$OK" = 1 ] && echo "The FPGA is running." || { echo "The FPGA did not start (CDONE is low)."; exit 1; }
