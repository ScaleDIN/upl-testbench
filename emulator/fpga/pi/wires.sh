#!/bin/sh
# On the Pi:  sudo sh wires.sh      finds a loose or misplaced wire between the Pi and the Olimex board. Writes nothing to the flash chip.
# The board pulls four of its lines up to 3.3 V. The Pi pulls them down more weakly, so a line that still reads high is connected.
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
hi() { pinctrl get "$1" | grep -q "| hi"; }
BAD=0 HIGH=0
line() {                                                        # GPIO, name, PGM1 pin, Pi pin
    pinctrl set "$1" ip pd; sleep 0.1
    if hi "$1"; then echo "ok       $2"; HIGH=$((HIGH + 1)); else echo "NOT OK   $2: PGM1 pin $3 to Pi pin $4"; BAD=1; fi
}
restore() { pinctrl set 24 ip pu; pinctrl set 25 ip pn; pinctrl set 7,8 op dh; pinctrl set 9-11 a0; }
trap restore EXIT
pinctrl set 7,9,10 ip pn
line 24 "FPGA reset" 6 18
pinctrl set 24 op dl; sleep 0.1                                 # from here on the FPGA is held still
line 11 "clock" 9 23
line 8 "select, flash chip" 10 24
pinctrl set 25 ip pu; sleep 0.1                                 # the FPGA holds this one low during reset
if hi 25; then echo "NOT OK   FPGA started: PGM1 pin 5 to Pi pin 22"; BAD=1; else echo "ok       FPGA started"; fi
if [ $HIGH = 0 ]; then
    echo; echo "No line is high: the board has no power, or the wires start at the wrong end of PGM1."
    echo "Is the board's power light on? 5 V: GPIO1 pin 1 to Pi pin 2. Ground: GPIO1 pin 2 to Pi pin 6, PGM1 pin 2 to Pi pin 20."
    exit 1
fi
[ $BAD = 0 ] || { echo; echo "Switch off, correct the wires marked NOT OK, then run this again."; exit 1; }

# ask the flash chip for its number, slowly and by hand: clock 11, to the chip 10, from the chip 9, select 8
pinctrl set 8 op dh; pinctrl set 11 op dl; pinctrl set 10 op dl; pinctrl set 9 ip pu
send() {                                                        # one byte, highest bit first
    for M in 128 64 32 16 8 4 2 1; do
        if [ $(($1 & M)) != 0 ]; then pinctrl set 10 op dh; else pinctrl set 10 op dl; fi
        pinctrl set 11 op dh; pinctrl set 11 op dl
    done
}
pinctrl set 8 op dl; send 171; pinctrl set 8 op dh; sleep 0.1   # ABh: wake up
pinctrl set 8 op dl; send 159                                   # 9Fh: three bytes of identification
ID=0 N=0
while [ $N -lt 24 ]; do
    pinctrl set 11 op dh
    if hi 9; then ID=$((ID * 2 + 1)); else ID=$((ID * 2)); fi
    pinctrl set 11 op dl; N=$((N + 1))
done
pinctrl set 8 op dh
echo "flash chip answers: $(printf %06X $ID)"; echo
case $ID in
    0|16777215) echo "No answer. Left: the two data wires. PGM1 pin 7 to Pi pin 21, PGM1 pin 8 to Pi pin 19. Loose, or swapped?"
        echo "Or clock and select swapped, which the lines above cannot show: PGM1 pin 9 to Pi pin 23, PGM1 pin 10 to Pi pin 24."; exit 1 ;;
esac
echo "The wires are good and the flash chip answers. Run the test again:  sh ~/upl/test.sh"
echo "If writing still fails, send the number above and all that test.sh shows."
