#!/bin/sh
# On the Pi:  sh ~/upl/test.sh          loads the test into the FPGA board, runs it and keeps the result
#             sh ~/upl/test.sh again    without writing the FPGA board's flash chip once more
cd "$(dirname "$0")/emulator/fpga" || exit 1
OUT="$HOME/upl/result_$(date +%Y%m%d-%H%M%S).txt"
if [ "$1" = again ]; then BIN=; else BIN=speedtest.bin; fi
{
    if sudo sh load.sh $BIN; then python3 -u speedtest.py; fi
    echo; vcgencmd get_throttled                    # 0x0 is good; bit 0 or 16 = the 5 V was too low
} 2>&1 | tee "$OUT"
echo "Saved as $OUT"
