"""Disassemble UPL_UI.EXE by file offset (capstone numbering, as in SERPA_PERIF.md): dis.py FILE START END"""
import sys
from capstone import *
d = open(sys.argv[1], "rb").read(); a, b = int(sys.argv[2], 16), int(sys.argv[3], 16)
fp = {0x34 + i: 0xD8 + i for i in range(8)}
c = bytearray(d[a:b]); i = 0
while i < len(c) - 1:                      # Borland FP emulator calls -> real x87 opcodes
    if c[i] == 0xCD and c[i + 1] in fp: c[i], c[i + 1] = 0x9B, fp[c[i + 1]]; i += 2
    elif c[i] == 0xCD and c[i + 1] == 0x3D: c[i], c[i + 1] = 0x90, 0x9B; i += 2
    else: i += 1
md = Cs(CS_ARCH_X86, CS_MODE_16); md.skipdata = True
for x in md.disasm(bytes(c), a): print("%x: %-8s %s" % (x.address, x.mnemonic, x.op_str))
