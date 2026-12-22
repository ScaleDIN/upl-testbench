#!/bin/sh
# sh build.sh       builds the simulation and runs test.py (needs yowasp-yosys, and g++ or CXX="zig c++")
# sh build.sh fit   analyzer.bin for the iCE40HX1K-EVB (needs yowasp-nextpnr-ice40)
# Install the tools with:  python3 -m pip install yowasp-yosys yowasp-nextpnr-ice40
set -e
cd "$(dirname "$0")"; mkdir -p ../build; Y=${YOSYS:-yowasp-yosys}; PY=${PYTHON:-python3}
"$PY" signals.py > /dev/null
if [ "$1" = fit ]; then
    "$Y" -q -p "read_verilog analyzer.v; synth_ice40 -top top -json ../build/analyzer.json" 2>&1 | grep -v "tri-state" || true
    "${NEXTPNR:-yowasp-nextpnr-ice40}" --hx1k --package vq100 --json ../build/analyzer.json --pcf analyzer.pcf --freq 100 --seed "${SEED:-1}" --asc ../build/analyzer.asc 2>&1 | grep -E "ICESTORM_LC:|ICESTORM_RAM:|Max frequency|ERROR"
    exec "${ICEPACK:-yowasp-icepack}" ../build/analyzer.asc analyzer.bin
fi
INC=${CXXRTL:-$("${TOOLPY:-$PY}" -c "import os, yowasp_yosys as y; print(os.path.join(os.path.dirname(y.__file__), 'share/include/backends/cxxrtl/runtime'))")}
"$Y" -q -p "read_verilog ../isa_bridge.v; hierarchy -top isa_bridge; write_cxxrtl ../build/bridge.cc"
"$Y" -q -p "read_verilog analyzer.v; hierarchy -top analyzer_sim; proc; flatten; write_cxxrtl ../build/analyzer.cc"
case "$(uname)" in Linux|Darwin) L=../build/analyzer.so; ST= ;; *) L=../build/analyzer.dll; ST=-static ;; esac
${CXX:-g++} -std=c++17 -O2 -w -shared -fPIC -pthread $ST "-I$INC" sim.cpp -o $L
exec "$PY" test.py "$@"
