"""The riser with header A only: 28 tapped lines, 4 layers instead of 6, so cheaper to make. Everything else as in ../riser/design.py, which this file runs."""
import os
HEADS, LIB, LAYERS, TITLE = "A", "riser_a", 4, "UPL ISA riser with one test header (A) for the logic analyzer"
HEADER_AT = {"A": float(os.environ.get("HEADER_AT", 20.75))}      # contact column under the header's middle
TEXT = [("UP = CPU", 32.0, 11.6, 1.6, 0), ("A", 63.0, 11.6, 1.5, 0), ("<PIN 1", 105.3, 9.4, 0.9, 0)]
_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "riser", "design.py")
exec(compile(open(_p, encoding="utf-8").read(), _p, "exec"))
