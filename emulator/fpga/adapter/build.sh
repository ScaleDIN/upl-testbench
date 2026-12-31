#!/bin/sh
# Makes the schematic and the board from design.py, routes it and runs KiCad's checks. Needs KiCad 10 and a C++ compiler.
set -e
cd "$(dirname "$0")"; mkdir -p out
KB=${KICAD_BIN:-"/c/Program Files/KiCad/10.0/bin"}; PY=${PYTHON:-python3}
"$PY" make_fp.py; "$PY" make_sch.py; "$PY" make_pcf.py
"$KB/kicad-cli" sch erc upl_adapter.kicad_sch -o out/erc.json --format json --severity-all > /dev/null
"$KB/kicad-cli" sch export netlist upl_adapter.kicad_sch -o out/upl.net --format kicadsexpr > /dev/null
"$KB/python" make_pcb.py
"$PY" -c "
import json
for p in json.load(open('out/pads.json')): print(p['ref'], p['num'] or '0', p['net'].replace(' ', '_') or '-', *[round(p[k], 4) for k in 'xywh'], int(p['th']), int(p['np']), int(p['round']))" > out/pads.txt
[ out/router.exe -nt router.cpp ] || ${CXX:-g++} -std=c++17 -O3 -w router.cpp -o out/router.exe
./out/router.exe out/pads.txt out/tracks.txt | tail -2
"$KB/python" finish_pcb.py
"$KB/kicad-cli" pcb drc upl_adapter.kicad_pcb -o out/drc.json --format json --severity-all --schematic-parity | tail -3
"$PY" check.py
# files for ordering, looking and printing
mkdir -p order; "$KB/kicad-cli" pcb export gerbers upl_adapter.kicad_pcb -o order/ --layers F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,F.Paste,Edge.Cuts --no-protel-ext --subtract-soldermask > /dev/null
"$KB/kicad-cli" pcb export drill upl_adapter.kicad_pcb -o order/ --format excellon --excellon-separate-th > /dev/null
"$KB/kicad-cli" sch export pdf upl_adapter.kicad_sch -o upl_adapter_schematic.pdf > /dev/null
"$KB/kicad-cli" pcb export pdf upl_adapter.kicad_pcb -o paper_template_1to1.pdf --layers Edge.Cuts,F.SilkS,F.Mask --mode-single --black-and-white --drill-shape-opt 2 > /dev/null
"$KB/kicad-cli" pcb render upl_adapter.kicad_pcb -o board.png --width 1300 --height 1500 --side top > /dev/null
"$PY" make_bom.py
