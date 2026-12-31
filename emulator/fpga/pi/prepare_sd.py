"""Adds the speed test to an SD card that Raspberry Pi Imager has just written.  Guide: README.md in this folder.

    py prepare_sd.py            finds the card by itself (Windows)
    py prepare_sd.py E:\\        or say where the card's "bootfs" is

It only adds a folder "upl" and switches SPI on in config.txt. It formats and deletes nothing."""
import os, string, sys
HERE = os.path.dirname(os.path.abspath(__file__)); EMU = os.path.dirname(os.path.dirname(HERE))
FILES = ["fpga_link.py", "fpga/speedtest.py", "fpga/speedtest.bin", "fpga/load.sh"]     # below emulator/
SPI = "dtparam=spi=on"


def is_card(d): return all(os.path.isfile(os.path.join(d, f)) for f in ("config.txt", "cmdline.txt"))


def put(src, dst):
    b = open(src, "rb").read()
    if not src.endswith(".bin"): b = b.replace(b"\r\n", b"\n")              # Linux can't run scripts with Windows line ends
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f: f.write(b); f.flush(); os.fsync(f.fileno())
    if open(dst, "rb").read() != b: sys.exit("%s was not written correctly. Is the card all right?" % dst)


def main():
    if len(sys.argv) > 2 or sys.argv[1:2] in (["-h"], ["--help"]): sys.exit(__doc__)
    if len(sys.argv) == 2: cards = [sys.argv[1]]
    else: cards = [d for d in (c + ":\\" for c in string.ascii_uppercase if c != "C") if is_card(d)]
    if len(cards) > 1: sys.exit("More than one card found: %s. Say which, for example:  py prepare_sd.py %s" % (" ".join(cards), cards[0]))
    if not cards or not is_card(cards[0]): sys.exit("No Raspberry Pi card found. Write it with Raspberry Pi Imager first, then take it out and put it back in.")
    d = cards[0]; c = os.path.join(d, "config.txt")
    for f in FILES: put(os.path.join(EMU, *f.split("/")), os.path.join(d, "upl", "emulator", *f.split("/")))
    for f in ("setup.sh", "test.sh", "wires.sh"): put(os.path.join(HERE, f), os.path.join(d, "upl", f))
    t = open(c, "rb").read()
    if SPI.encode() not in [l.strip() for l in t.splitlines()]:
        with open(c, "ab") as f: f.write(("\n\n[all]\n%s\n" % SPI).encode()); f.flush(); os.fsync(f.fileno())
    print("Done: the test is on %s and SPI is on.\nEject the card, put it into the Pi, log in, and run:  sh /boot/firmware/upl/setup.sh" % d)


if __name__ == "__main__": main()
