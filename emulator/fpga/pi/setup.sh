#!/bin/sh
# On the Pi, once, with internet:  sh /boot/firmware/upl/setup.sh      Guide: README.md in emulator/fpga/pi
set -e
SRC=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" != 0 ] || { echo "Run it without sudo; it asks for that itself."; exit 1; }
tr -d '\0' < /proc/device-tree/model; echo
sudo apt-get update
sudo apt-get install -y flashrom python3-spidev
mkdir -p "$HOME/upl"
cp -r "$SRC/." "$HOME/upl/"
command -v pinctrl > /dev/null || { echo "The program pinctrl is missing. Is this Raspberry Pi OS?"; exit 1; }
[ -e /dev/spidev0.0 ] && [ -e /dev/spidev0.1 ] || { echo "SPI is off. Run:  sudo raspi-config nonint do_spi 0 && sudo reboot   and then this script again."; exit 1; }
echo
echo "The Pi is ready. Switch it off with  sudo poweroff , unplug it and connect the FPGA board."
echo "After that, the test is:  sh ~/upl/test.sh"
