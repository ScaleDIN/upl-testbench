#!/bin/sh
# sh build.sh       builds and runs the simulation (needs yowasp-yosys and g++, or CXX="zig c++")
# sh build.sh lib   builds the library for  upl_emu.py --fpga sim
# sh build.sh fit   checks size and speed on the real chip (needs yowasp-nextpnr-ice40)
# Install the tools with:  python3 -m pip install yowasp-yosys yowasp-nextpnr-ice40
set -e
cd "$(dirname "$0")"; mkdir -p build
Y=${YOSYS:-yowasp-yosys}
if [ "$1" = fit ]; then
    "$Y" -q -p "read_verilog top.v isa_bridge.v; synth_ice40 -top top -json build/top.json"
    exec "${NEXTPNR:-yowasp-nextpnr-ice40}" --hx8k --package ct256 --json build/top.json --pcf hx8k-evb.pcf --freq 100 --seed "${SEED:-2}" --asc build/top.asc
fi
INC=${CXXRTL:-$("${PYTHON:-python3}" -c "import os, yowasp_yosys as y; print(os.path.join(os.path.dirname(y.__file__), 'share/include/backends/cxxrtl/runtime'))")}
"$Y" -q -p "read_verilog isa_bridge.v; hierarchy -top isa_bridge; write_cxxrtl build/bridge.cc"
if [ "$1" = lib ]; then
    case "$(uname)" in Linux|Darwin) L=build/bridge.so ;; *) L=build/bridge.dll ;; esac
    exec ${CXX:-g++} -std=c++17 -O2 -w -shared -fPIC "-I$INC" simlib.cpp -o $L
fi
${CXX:-g++} -std=c++17 -O2 -w "-I$INC" tb.cpp -o build/sim.exe
./build/sim.exe "$@"
