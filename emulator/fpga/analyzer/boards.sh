#!/bin/sh
# sh boards.sh riser    sh boards.sh riser_a    sh boards.sh cable    makes a board from its design.py, routes it and runs KiCad's checks. Needs KiCad 10, scipy, a C++ compiler.
set -e
cd "$(dirname "$0")"; B=$1; O=../build/$B; mkdir -p "$O/order"
KB=${KICAD_BIN:-"/c/Program Files/KiCad/10.0/bin"}; PY=${PYTHON:-python3}; CLI="$KB/kicad-cli"
N=$B/upl_$B; "$PY" "$B/design.py"; "$PY" boards.py $B sch
"$CLI" sch erc $N.kicad_sch -o $O/erc.json --format json --severity-all > /dev/null
"$CLI" sch export netlist $N.kicad_sch -o $O/net.net --format kicadsexpr > /dev/null
"$KB/python" boards.py $B pcb
R=../build/route-$B.exe; [ $R -nt route.cpp ] || ${CXX:-g++} -std=c++17 -O3 -w route.cpp -o $R
A=$("$PY" -c "import sys; sys.path.insert(0, '$B'); import design as d; print(d.W, d.H, d.LAYERS, d.TRACK, d.VIA, d.GAP)")
rm -f $O/route*.txt $O/t*.txt; k=0                              # not every setting gets everything routed: try six at once
for s in "25 6" "20 5" "30 8" "18 4" "25 9" "35 6"; do k=$((k+1)); (PFMAX=${s% *} HINC=${s#* } $R $O/pads.txt $O/t$k.txt $A > $O/route$k.txt && echo ok > $O/t$k.ok.txt || true) & done; wait
for k in 1 2 3 4 5 6; do echo "try $k: $(tail -1 $O/route$k.txt)"; done
for k in 1 2 3 4 5 6 0; do [ $k = 0 ] && exit 1; [ -f $O/t$k.ok.txt ] && break; done; cp $O/t$k.txt $O/tracks.txt; echo "using try $k"
"$KB/python" boards.py $B finish
"$CLI" pcb drc $N.kicad_pcb -o $O/drc.json --format json --severity-all --schematic-parity > /dev/null
"$PY" boards.py $B check
rm -f $O/order/*; IN=$("$PY" -c "import sys; sys.path.insert(0, '$B'); import design as d; print(''.join(',In%d.Cu' % i for i in range(1, d.LAYERS - 1)))" | tr -d '\r')
"$CLI" pcb export gerbers $N.kicad_pcb -o $O/order/ --layers F.Cu$IN,B.Cu,F.Mask,B.Mask,F.SilkS,F.Paste,Edge.Cuts --no-protel-ext --subtract-soldermask > /dev/null
"$CLI" pcb export drill $N.kicad_pcb -o $O/order/ --format excellon --excellon-separate-th > /dev/null
"$PY" boards.py $B zip
"$CLI" sch export pdf $N.kicad_sch -o ${N}_schematic.pdf > /dev/null
"$CLI" pcb render $N.kicad_pcb -o $N.png --width 1800 $([ $B != cable ] && echo --height 420 --zoom 4 || echo --height 950) --side top > /dev/null
