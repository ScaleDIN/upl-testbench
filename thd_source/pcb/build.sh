#!/bin/sh
# sh build.sh    makes both boards from boards.py, runs KiCad's checks, and writes the order files. Needs KiCad 10.
set -e
cd "$(dirname "$0")"; KB=${KICAD_BIN:-"/c/Program Files/KiCad/10.0/bin"}; CLI="$KB/kicad-cli"; PY="$KB/python"
"$PY" boards.py filter lib
make_board() {
  B=$1; N=$B/thd_$B; O=build/$B; rm -rf "$O"; mkdir -p "$O/gerbers"
  "$PY" boards.py $B sch
  "$CLI" sch erc $N.kicad_sch -o $O/erc.json --format json --severity-all > /dev/null
  "$CLI" sch export netlist $N.kicad_sch -o $O/net.net --format kicadsexpr > /dev/null
  "$PY" boards.py $B pcb
  "$CLI" pcb drc $N.kicad_pcb -o $O/drc.json --format json --severity-all --schematic-parity > /dev/null
  "$PY" boards.py $B check $O
  "$CLI" pcb export gerbers $N.kicad_pcb -o $O/gerbers/ --layers F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,Edge.Cuts --no-protel-ext --subtract-soldermask > /dev/null
  "$CLI" pcb export drill $N.kicad_pcb -o $O/gerbers/ --format excellon --excellon-separate-th > /dev/null
  "$PY" -c "import shutil; shutil.make_archive('${N}_gerbers', 'zip', '$O/gerbers')"
  "$CLI" sch export pdf $N.kicad_sch -o ${N}_schematic.pdf > /dev/null
  "$CLI" pcb render $N.kicad_pcb -o $N.png --width 1800 --height $([ $B = filter ] && echo 880 || echo 1700) --side top --zoom $([ $B = filter ] && echo 1.9 || echo 0.95) > /dev/null
}
mkdir -p build
for B in filter notch; do (set -e; make_board $B) > build/$B.log 2>&1 & eval "P_$B=$!"; done      # both at once
R=0; wait $P_filter || R=1; wait $P_notch || R=1
for B in filter notch; do echo "== $B"; cat build/$B.log; done; exit $R
