"""Where the two plugged-in boards sit, in mm from the adapter's top left corner, seen from its parts side. Both lie FACE DOWN on the adapter, so
we look at their undersides: everything of theirs is mirrored."""
W, H = 145, 173
FPGA = (57, 92)                          # corner of the Olimex board; 67 wide, 65 high here
PI = (57, 17)                            # corner of the Pi; USB and LAN at the adapter's right edge, HDMI and USB-C at its top edge
fpga_xy = lambda x, y: (FPGA[0] + y, FPGA[1] + x)            # x, y as in Olimex's board file, from its top left corner
pi_xy = lambda x, y: (PI[0] + x, PI[1] + 56 - y)             # x, y seen from the Pi's top, header at the top, USB right
def ext_pin(ext, n):
    """Olimex's 1.27 mm headers: middle of each from their board file; odd pins on the side away from the board's edge."""
    cx, cy = {"EXT1": (15.18, 12.41), "EXT2": (46.93, 12.41), "EXT3": (15.18, 3.52)}[ext]
    return fpga_xy(cx - 12.065 + 1.27 * ((n - 1) // 2), cy + (0.635 if n & 1 else -0.635))
def pi_pin(n): return pi_xy(8.37 + 2.54 * ((n - 1) // 2), 4.77 if n & 1 else 2.23)
FPGA_HOLES = [fpga_xy(x, y) for x, y in ((3, 20), (3, 64), (42, 20), (42, 64))]
PI_HOLES = [pi_xy(x, y) for x, y in ((3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5))]
# openings for what is taller than the 1.27 mm connectors: x1, y1, x2, y2
CUTS = [(FPGA[0] + 29.3, FPGA[1] - 7, FPGA[0] + 60.6, FPGA[1] + 10.2),       # PGM1 with its cable, and the power socket
        (FPGA[0] + 15.8, FPGA[1] + 55, FPGA[0] + 68.4, FPGA[1] + 70.7)]      # GPIO1 (34-way, not used)
Y5PI = 84.0                              # inner layer: +5V_PI is right of x = 57 and above this line
