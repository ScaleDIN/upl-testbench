"""Boot the UPL's own program (UPL_UI.EXE) on this PC, with the measurement hardware faked.

An experiment, not a product: it answers "would the firmware run on an emulated PC, and which ISA
addresses does it touch?".  CPU: the `unicorn` package (real mode).  DOS, BIOS, XMS and VGA are
small Python stand-ins, not real DOS.  Works on a COPY of the disk backup (--cdrive); never
point it at results/DISK, the program writes files such as SETUP\\UPL.SET.

    py emulator/upl_emu.py --cdrive <copy of results/DISK> --out <folder> --seconds 40
"""
import argparse, collections, datetime, os, re, shutil, struct, sys, time
from unicorn import *
from unicorn.x86_const import *
import devices, dosdrv

STUB = 0xF000
CALL_END = 0x910          # where a driver returns to, see guest_call()
XMS_OFF = 0x0800
PRINT_OFF = 0x940
CF, ZF, IF, TF = 1, 0x40, 0x200, 0x100
R = dict(ax=UC_X86_REG_AX, bx=UC_X86_REG_BX, cx=UC_X86_REG_CX, dx=UC_X86_REG_DX, si=UC_X86_REG_SI,
         di=UC_X86_REG_DI, bp=UC_X86_REG_BP, sp=UC_X86_REG_SP, ip=UC_X86_REG_IP, cs=UC_X86_REG_CS,
         ds=UC_X86_REG_DS, es=UC_X86_REG_ES, ss=UC_X86_REG_SS, fl=UC_X86_REG_EFLAGS,
         al=UC_X86_REG_AL, ah=UC_X86_REG_AH, bl=UC_X86_REG_BL, bh=UC_X86_REG_BH, cl=UC_X86_REG_CL,
         ch=UC_X86_REG_CH, dl=UC_X86_REG_DL, dh=UC_X86_REG_DH, edx=UC_X86_REG_EDX, ebx=UC_X86_REG_EBX)


class Exit(Exception):
    pass


class KeyBuffer:
    """The BIOS keyboard buffer at 0040:001A. The firmware's IRQ10 handler puts panel buttons straight in it."""
    def __init__(self, e): self.e = e
    def ptr(self): return self.e.r16(0x41A), self.e.r16(0x41C)
    def reset(self):
        for a, v in ((0x41A, 0x1E), (0x41C, 0x1E), (0x480, 0x1E), (0x482, 0x3E)): self.e.w16(a, v)
    def __bool__(self): h, t = self.ptr(); return h != t
    def __getitem__(self, i): return self.e.r16(0x400 + self.ptr()[0])
    def popleft(self):
        h = self.ptr()[0]; v = self.e.r16(0x400 + h)
        self.e.log("key %04X taken by the firmware" % v)
        self.e.w16(0x41A, 0x1E if h + 2 >= 0x3E else h + 2); return v
    def append(self, v):
        h, t = self.ptr(); n = 0x1E if t + 2 >= 0x3E else t + 2
        if n != h: self.e.w16(0x400 + t, v); self.e.w16(0x41C, n)

class Emu:
    def __init__(self, a):
        self.a = a
        self.t0 = time.perf_counter()
        self.out = a.out
        os.makedirs(a.out, exist_ok=True)
        self.logf = open(os.path.join(a.out, "emu.log"), "w", encoding="utf-8")
        self.uc = uc = Uc(UC_ARCH_X86, UC_MODE_16)
        self.native(a.slice)
        uc.mem_map(0, 0xA0000)
        uc.mem_map(0xB0000, 0x60000)
        self.vga = devices.VGA(self)
        uc.mmio_map(0xA0000, 0x10000, self.vga.read, None, self.vga.write, None)
        self.bus = devices.Bus(self)
        if a.screen == "upl":
            if not self.bus.fpga: sys.exit("--screen upl needs --fpga")
            self.vga.far = self.bus.fpga
        self.err = None
        self.running = True
        self.seen = set()
        self.con = []
        self.keys = KeyBuffer(self)
        self.xms = {}
        self.files = {}
        self.cwds = {"C": "UPL", "A": ""}; self.drive = "C"; self.roots = {"C": a.cdrive, "A": a.adrive}; self.via = self.modes = 0; self.lasttext = self.remote = self.nextkey = self.panels = 0
        self.dta = (0, 0)
        self.finds = {}
        self.lasterr = self.strategy = self.umb = 0
        self.umb_next, self.umb_top = 0xC800, 0xEFFF
        self.unhandled = collections.Counter()
        for i in range(256):
            self.w16(i * 4, i * 4)
            self.w16(i * 4 + 2, STUB)
            uc.mem_write(STUB * 16 + i * 4, b"\xf4\xcf\x90\x90")
        uc.mem_write(STUB * 16 + XMS_OFF, b"\xf4\xcb")
        uc.mem_write(STUB * 16 + CALL_END, b"\xf4\x90")
        uc.mem_write(STUB * 16 + 0x900, b"\xf4\x90\xcd\x1c\xcf")   # IRQ0: tick, then the user hook INT 1Ch
        self.w16(8 * 4, 0x900)
        # INT 21h/40h to the console, ds:dx text, cx count: push regs; for each char INT 10h ah=0Eh bl=7; pop; iret
        uc.mem_write(STUB * 16 + PRINT_OFF, bytes.fromhex("50 53 51 56 57 fc 89 d6 e3 10 ac 56 51 b4 0e bb 07 00 cd 10 59 5e 49 eb ef 90 5f 5e 59 5b 58 cf"))
        uc.mem_write(0xFFFF0, b"\xea\x00\x00\x00\xf0" + b"01/01/99\x00\xfc")
        self.w16(0x410, 0x0023); self.w16(0x413, 640); self.w16(0x463, 0x3D4)
        self.w16(0x400, 0x3F8); self.w16(0x402, 0x2F8); self.w16(0x408, 0x378)
        self.w16(0x41A, 0x1E); self.w16(0x41C, 0x1E); self.w16(0x480, 0x1E); self.w16(0x482, 0x3E)
        self.w8(0x449, 3); self.w16(0x44A, 80); self.w8(0x484, 24); self.w16(0x44C, 4096)
        for i in range(2000):
            self.w16(0xB8000 + 2 * i, 0x0720)
        uc.mem_write(STUB * 16 + 0x1000, self.vga.font.tobytes())
        f8 = self.vga.font[:, ::2] | self.vga.font[:, 1::2]
        uc.mem_write(STUB * 16 + 0x2000, f8.tobytes())
        self.w16(0x1F * 4, 0x2400); self.w16(0x43 * 4, 0x1000); self.w8(0x485, 16)
        self.keys.reset()
        self.watched = collections.deque(maxlen=5)
        if self.a.watch:       # last writes to one linear address, printed when the program crashes
            w = int(self.a.watch, 16)
            uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, acc, ad, size, v, _: self.watched.append("%04X:%04X wrote %X size %d at %05X es:bx %04X:%04X si %04X cx %04X" % (
                self.r("cs"), self.r("ip"), v & 0xFFFFFFFF, size, ad, self.r("es"), self.r("bx"), self.r("si"), self.r("cx")) + " frame " + self.m(self.r("ss") * 16 + self.r("bp") - 14, 40).hex()), begin=w - 1, end=w)
        uc.hook_add(UC_HOOK_INSN, self.bus.on_in, None, 1, 0, UC_X86_INS_IN)
        uc.hook_add(UC_HOOK_INSN, self.bus.on_out, None, 1, 0, UC_X86_INS_OUT)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, self.on_unmapped)
        self.cf = self.zf = None; self.dev = {}; self.basic = ""; self.base = 0; self.rom10 = self.chain = None
        if a.vbios: self.start_vbios(open(a.vbios, "rb").read())
        elif a.screen == "upl": self.start_vbios(self.bus.fpga.read_rom(0xC0000, 32768))     # from the chip on the Digital Board
        if a.basic:             # as UPL.BAT and the unit's own CONFIG file do it, without IECX: there is no GPIB
            c = os.path.join(a.cdrive, "UPL", "UPL.CFG"); self.basic = open(c).read().strip() if os.path.exists(c) else ""
            n = {"BAS0": "-bp64 -bd32", "BAS1": "-bp32 -bd64"}.get(self.basic, "-bp64 -bd64"); self.basic = self.basic if self.basic[:3] == "BAS" else "BAS2"; a.args = (n + " " + a.args).strip()
            self.dev = dosdrv.load(self, ["C:\\UPL\\DRIVER\\" + x for x in ("STRINX.SYS", "GRAPHX.SYS /A", "BEPX.SYS")])
        self.load(a.exe, a.args)

    # ---- small helpers -------------------------------------------------------------------
    def now(self): return time.perf_counter() - self.t0
    def r(self, n): return self.get(self.uch, R[n])              # straight to C: unicorn's own Python layer is slow
    def s(self, n, v): self.set(self.uch, R[n], v)
    def w8(self, a, v): self.put(a, bytes([v & 255]))
    def w16(self, a, v): self.put(a, struct.pack("<H", v & 0xFFFF))
    def w32(self, a, v): self.put(a, struct.pack("<I", v & 0xFFFFFFFF))
    def m(self, a, n): return bytes(self.uc.mem_read(a, n))
    def r16(self, a): return struct.unpack("<H", self.m(a, 2))[0]
    def r32(self, a): return struct.unpack("<I", self.m(a, 4))[0]
    def asciz(self, a):
        return self.m(a, 160).split(b"\0")[0].decode("cp437")
    def log(self, *x):
        self.logf.write("%8.3f %s\n" % (self.now(), " ".join(map(str, x))))
    def where(self):
        cs, ip = self.r("cs"), self.r("ip")
        return "%04X:%04X" % (cs - self.base if cs >= self.base else cs, ip)
    def callers(self, n=6):
        """Best-effort BP-chain backtrace (Borland far calls)."""
        out, ss, bp = [], self.r("ss"), self.r("bp")
        for _ in range(n):
            nb, ip, cs = struct.unpack("<3H", self.m(ss * 16 + bp, 6))
            out.append("%04X:%04X" % (cs - self.base if cs >= self.base else cs, ip))
            if nb <= bp: break
            bp = nb
        return " < ".join(out)

    # ---- hooks (record only; the main loop does the work) ---------------------------------
    def on_unmapped(self, uc, acc, addr, size, val, _):
        self.err = "unmapped access %x at %s" % (addr, self.where())
        return False

    def start_vbios(self, d):
        """Start the UPL's own video BIOS as a PC does: at C000h, by a far call to its byte 3. From then on it does INT 10h."""
        if d[:2] != b"\x55\xaa" or sum(d[:d[2] * 512]) & 255: sys.exit("the video BIOS is not an intact option ROM")
        self.put(0xFF065, b"\xcf")              # the system BIOS's video entry of old, which it calls: nothing to do
        self.put(0xC0000, d); self.w16(0x472, 0); self.guest_call(0xC000, 3)
        o, g = self.r16(0x40), self.r16(0x42); self.log("video BIOS started, INT 10h at %04X:%04X, mode %02X" % (g, o, self.m(0x449, 1)[0]))
        if g != 0xC000: sys.exit("the video BIOS did not take over INT 10h")
        self.rom10 = g, o; self.w16(0x40, 0x40); self.w16(0x42, STUB)       # ours first, to see what is printed; then the real one
    def int42(self): pass                       # the system BIOS's own video routines: no other display here

    # ---- program loader ------------------------------------------------------------------
    def load(self, exe, args):
        d = open(self.host(exe), "rb").read()
        h = struct.unpack("<14H", d[:28])
        n = h[2] * 512 - ((512 - h[1]) if h[1] else 0)
        hdr = h[4] * 16
        env = b"".join(x.encode() + b"\0" for x in (
            "COMSPEC=C:\\COMMAND.COM", "PATH=C:\\UPL;C:\\DOS", "TEMP=C:\\TEMP", "UPL_PATH=C:\\UPL\\",
            "BOARD=UM586", "UPL_LANG=U", "UPL_SET=" + (self.basic or "NONE"), "PROMPT=$p$g")) + b"\0\x01\0" + exe.encode() + b"\0"
        first = 0x0800
        self.mcbs = [[first, 0x20, 0x0000]]
        envs = first + 1
        self.put(envs * 16, env)
        self.psp = envs + 0x20 + 1
        self.mcbs[0][2] = self.psp
        self.mcbs.append([self.psp - 1, 0x9FFF - self.psp, self.psp])
        self.write_mcbs()
        p = bytearray(256)
        p[0:2] = b"\xcd\x20"
        struct.pack_into("<H", p, 2, 0x9FFF)
        p[0x18:0x2C] = b"\x01\x01\x01\x00\x02" + b"\xff" * 15
        struct.pack_into("<H", p, 0x2C, envs)
        struct.pack_into("<HI", p, 0x32, 20, (self.psp << 16) | 0x18)
        p[0x50:0x53] = b"\xcd\x21\xcb"
        t = (" " + args).encode() if args else b""
        p[0x80] = len(t)
        p[0x81:0x82 + len(t)] = t + b"\r"
        self.put(self.psp * 16, bytes(p))
        self.base = self.psp + 16
        img = bytearray(d[hdr:n])
        for i in range(h[3]):
            o, sg = struct.unpack_from("<HH", d, h[12] + 4 * i)
            x = sg * 16 + o
            struct.pack_into("<H", img, x, (struct.unpack_from("<H", img, x)[0] + self.base) & 0xFFFF)
        self.put(self.base * 16, bytes(img))
        for k, v in dict(ds=self.psp, es=self.psp, ss=h[7] + self.base, sp=h[8], cs=h[11] + self.base,
                         ip=h[10], ax=0, bx=0, cx=0xFF, dx=self.psp, fl=0x202).items():
            self.s(k, v)
        self.dta = (self.psp, 0x80)
        self.log("loaded", exe, "image", len(img), "psp %04X base %04X" % (self.psp, self.base))

    def write_mcbs(self):
        for i, (sg, sz, own) in enumerate(self.mcbs):
            self.put(sg * 16, struct.pack("<cHH", b"Z" if i == len(self.mcbs) - 1 else b"M", own, sz))

    # ---- main loop -----------------------------------------------------------------------
    def push(self, v):
        sp = (self.r("sp") - 2) & 0xFFFF
        self.s("sp", sp)
        self.w16(self.r("ss") * 16 + sp, v)

    def pop(self):
        sp = self.r("sp")
        v = self.r16(self.r("ss") * 16 + sp)
        self.s("sp", (sp + 2) & 0xFFFF)
        return v

    def interrupt(self, n): self.deliver(self.uch, n)

    def native(self, limit):
        """slicer.c: returns to the main loop every `limit` code blocks, so timer and keys get served; delivers interrupts."""
        import ctypes as C, subprocess
        from unicorn.unicorn_py3 import unicorn as impl
        here = os.path.dirname(os.path.abspath(__file__)); src = os.path.join(here, "slicer.c")
        dll = os.path.join(here, "slicer.dll" if os.name == "nt" else "slicer.so")
        fresh = lambda: os.path.exists(dll) and os.path.getmtime(dll) >= os.path.getmtime(src)
        if not fresh():
            tmp = "%s.%d" % (dll, os.getpid())
            subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", tmp, src], check=True)
            try: os.replace(tmp, dll)
            except OSError:                       # another emulator is using it
                os.remove(tmp)
                if not fresh(): raise
        self.sl = L = C.CDLL(dll); self.uch = self.uc._uch; lib = impl.uclib
        for k, f in dict(stop=lib.uc_emu_stop, regs=lib.uc_reg_read_batch, rread=lib.uc_reg_read, rwrite=lib.uc_reg_write,
                         mread=lib.uc_mem_read, mwrite=lib.uc_mem_write).items():
            C.c_void_p.in_dll(L, k).value = C.cast(f, C.c_void_p).value
        for k, v in dict(limit=limit, trace_regs=self.a.trace_stack, stub_seg=STUB).items(): C.c_uint32.in_dll(L, k).value = v
        for k in ("ip", "cs", "ss", "sp", "fl"): C.c_int.in_dll(L, "r_" + k).value = R[k]
        self.get, self.set, self.deliver = L.get, L.set, L.deliver
        self.get.argtypes = [C.c_void_p, C.c_int]; self.get.restype = C.c_uint32
        self.set.argtypes = [C.c_void_p, C.c_int, C.c_uint32]; self.set.restype = None
        self.deliver.argtypes = [C.c_void_p, C.c_uint32]; self.deliver.restype = C.c_uint32
        f = lib.uc_hook_add; old = f.argtypes; f.argtypes = None
        for kind, fn in ((UC_HOOK_BLOCK, L.on_block), (UC_HOOK_INTR, L.on_intr)):
            rc = f(self.uch, C.byref(C.c_size_t()), C.c_int(kind), C.cast(fn, C.c_void_p), None, C.c_uint64(1), C.c_uint64(0))
            if rc: raise RuntimeError("native hook: %d" % rc)
        f.argtypes = old
        self.stopped = C.c_int.in_dll(L, "stopped"); self.failed = C.c_int.in_dll(L, "failed")
        self.blocks = lambda: C.c_uint64.in_dll(L, "blocks").value
        self.counts = lambda: collections.Counter({i: v for i, v in enumerate((C.c_uint64 * 256).in_dll(L, "counts")) if v})

    def run(self):
        end, shot = self.a.seconds, self.a.shot
        try:
            t1 = time.perf_counter(); self.busy = 0.0
            while True:
                d = time.perf_counter() - t1
                if self.a.slow > 1:              # behave like a computer `slow` times slower
                    while time.perf_counter() - t1 < d * self.a.slow: pass
                t1 = time.perf_counter()
                t = self.now()
                if t > min(end, self.a.seconds):
                    self.log("time limit"); break
                if t > shot:
                    self.snapshot("t%03d" % shot); shot += self.a.shot
                self.tend(t)
                if not self.step(): break
        except Exit as e:
            self.log("EXIT", e)
        finally:
            self.running = False
            self.log("stopped at", self.where(), "callers", self.callers())
            self.log("code:\n" + self.disasm(self.r("cs"), self.r("ip")))
            ss, bp = self.r("ss"), self.r("bp")
            for _ in range(3):
                bp, i, c = struct.unpack("<3H", self.m(ss * 16 + bp, 6)); self.log("caller %04X:%04X\n" % (c - self.base & 0xFFFF, i) + self.disasm(c, i))
            self.snapshot("end")
            self.report()

    def tend(self, t):
        self.bus.poll(t)
        if self.modes == 1: self.boot_keys(); self.panels = time.time()
        elif self.a.tcp and self.modes > 1 and self.remote < 6: self.go_remote()

    def step(self):
        """One slice of the CPU, or one of our DOS and BIOS stand-ins. False = the program crashed."""
        if self.r("fl") & IF and (self.r("cs") != STUB or self.r("ip") > 0x900):
            v = self.bus.irq()
            if v is not None:
                self.interrupt(v)
        cs, ip = self.r("cs"), self.r("ip")
        if cs == STUB and (ip < 0x400 or ip in (0x900, 0x901, XMS_OFF, XMS_OFF + 1)):   # HLT may leave ip on or after it
            self.stub(ip); return True
        self.stopped.value = -1
        try:
            self.uc.emu_start(cs * 16 + ip, 0xFFFFFFFF)
        except UcError as e:
            if self.stopped.value < 0:
                self.log("CPU ERROR", e, self.err, self.where(), self.m(self.r("cs") * 16 + self.r("ip"), 16).hex())
                self.log("callers", self.callers())
                return False
        if self.bus.fault:
            raise self.bus.fault
        if self.failed.value: raise RuntimeError("no memory for the stack of an interrupt, at " + self.where())
        return True

    def guest_call(self, seg, off, **regs):
        """Run a far routine of a device driver to its end, from inside a DOS call, on DOS's own stack."""
        old = {n: self.r(n) for n in R}; via, cf, zf = self.via, self.cf, self.zf; self.via = 0
        for n, v in dict(regs, ss=dosdrv.TOP, sp=0x0FF0, ds=seg, cs=seg, ip=off, fl=0x202).items(): self.s(n, v)
        self.push(STUB); self.push(CALL_END)
        while not (self.r("cs") == STUB and self.r("ip") in (CALL_END, CALL_END + 1)):
            self.tend(self.now())
            if not self.step(): raise RuntimeError("a device driver crashed")
            if self.now() > self.a.seconds: raise Exit("time limit in a device driver")
        for n, v in old.items(): self.s(n, v)
        self.via, self.cf, self.zf = via, cf, zf

    def stub(self, ip):
        if ip in (0x900, 0x901):
            self.int08(); self.s("ip", 0x902); return
        if ip in (XMS_OFF, XMS_OFF + 1):
            self.xms_call()
            i = self.pop(); c = self.pop()
            self.s("ip", i); self.s("cs", c)
            return
        n = ip >> 2
        self.cf = self.zf = None
        getattr(self, "int%02x" % n, lambda: self.unknown_int(n))()
        i, c, f = self.pop(), self.pop(), self.pop()
        if self.cf is not None: f = f & ~CF | self.cf
        if self.zf is not None: f = f & ~ZF | (ZF if self.zf else 0)
        if self.via:       # finish the call in guest code at F000:via, which returns with IRET
            sp = self.r("sp") - 6; self.s("sp", sp); self.uc.mem_write(self.r("ss") * 16 + sp, struct.pack("<3H", i, c, f))
            i, c, f, self.via = self.via, STUB, 0x202, 0
        if self.chain:     # hand the call on, as if it had gone there at once
            sp = self.r("sp") - 6; self.s("sp", sp); self.uc.mem_write(self.r("ss") * 16 + sp, struct.pack("<3H", i, c, f))
            (c, i), self.chain, f = self.chain, None, f & ~(IF | TF)
        self.s("ip", i); self.s("cs", c); self.s("fl", f)

    def retaddr(self):
        ss, sp = self.r("ss"), self.r("sp")
        i, c = struct.unpack("<HH", self.m(ss * 16 + sp, 4))
        return "%04X:%04X" % (c - self.base, i)

    def unknown_int(self, n):
        k = "int %02X ax=%04X from %s" % (n, self.r("ax"), self.retaddr())
        self.unhandled[k] += 1
        if self.unhandled[k] == 1: self.log("UNHANDLED", k)
        if n in (0, 6): raise Exit("cpu exception %d from %s" % (n, self.retaddr()))

    # ---- BIOS ----------------------------------------------------------------------------
    def int08(self):
        self.w32(0x46C, self.r32(0x46C) + 1)
        self.bus.eoi(0)

    def int1c(self): pass
    def int09(self): self.bus.kbd_read(); self.bus.eoi(0)
    def int11(self): self.s("ax", 0x0023)      # equipment; bit 1 = FPU: without it every FP instruction stays a slow INT 34h-3Dh
    def int12(self): self.s("ax", 640)
    def int20(self): raise Exit("int 20")
    def int28(self): pass
    def int29(self): self.tty(self.r("al"))
    def int1b(self): pass
    def int23(self): pass
    def int33(self): self.s("ax", 0)
    def int13(self): self.s("ah", 1); self.cf = 1
    def int14(self): self.s("ax", 0x6000)
    def int17(self): self.s("ah", 0x90)
    def int74(self): self.bus.eoi(1)

    def int15(self):
        ah = self.r("ah")
        if ah == 0x88: self.s("ax", 15 * 1024); self.cf = 0
        elif ah == 0x86:
            time.sleep(min(((self.r("cx") << 16) | self.r("dx")) / 1e6, 1)); self.cf = 0
        elif ah == 0x4F: self.cf = 1
        else: self.s("ah", 0x86); self.cf = 1

    def int1a(self):
        ah = self.r("ah"); n = datetime.datetime.now(); b = lambda v: v // 10 * 16 + v % 10
        if ah == 0:
            t = self.r32(0x46C); self.s("cx", t >> 16); self.s("dx", t & 0xFFFF); self.s("al", 0)
        elif ah == 2:
            self.s("cx", b(n.hour) << 8 | b(n.minute)); self.s("dx", b(n.second) << 8); self.cf = 0
        elif ah == 4:
            self.s("cx", b(n.year // 100) << 8 | b(n.year % 100)); self.s("dx", b(n.month) << 8 | b(n.day)); self.cf = 0
        else: self.cf = 1

    def int16(self):
        ah = self.r("ah") & 0xEF
        if ah == 0:
            if self.keys: self.s("ax", self.keys.popleft())
            else:  # wait: re-run the interrupt until a key arrives
                time.sleep(0.002)
                ss, sp = self.r("ss"), self.r("sp"); i = self.r16(ss * 16 + sp)
                self.w16(ss * 16 + sp, i - 2)
        elif ah == 1:
            self.zf = not self.keys
            if self.keys: self.s("ax", self.keys[0])
        elif ah == 2: self.s("al", 0)

    def int10(self):
        k = "int10 ax=%04X bx=%04X" % (self.r("ax"), self.r("bx")); self.i10 = getattr(self, "i10", collections.Counter()); self.i10[k] += 1
        if self.i10[k] == 1: self.log(k, "from", self.retaddr(), "b1470=" + self.m((self.base + 0x884) * 16 + 0x1470, 4).hex())
        ah, al = self.r("ah"), self.r("al")
        if self.rom10:
            if ah == 0: self.modes += al == 0x12; self.vga.mode = al & 0x7F; self.log("video mode %02X" % al, "from", self.retaddr())
            elif ah in (9, 10, 0x0E): self.con.append(chr(al))
            elif ah == 0x13: self.con += self.m(self.r("es") * 16 + self.r("bp"), self.r("cx") * (2 if al & 2 else 1))[::2 if al & 2 else 1].decode("cp437")
            self.chain = self.rom10; return
        if ah == 0:
            self.modes += al == 0x12      # the 1st is the opening screen, the 2nd the panels
            self.log("video mode %02X" % al, "from", self.retaddr()); self.vga.set_mode(al & 0x7F, al & 0x80)
            self.w8(0x449, al & 0x7F)
        elif ah == 0x0F: self.s("al", self.vga.mode); self.s("ah", 80); self.s("bh", 0)
        elif ah == 0x0E: self.con.append(chr(al)); self.tele(al, self.r("bl"))
        elif ah in (9, 10):
            self.con.append(chr(al)); y, x = self.cur
            for i in range(self.r("cx")):
                if x + i < 80: self.vga.char(al, x + i, y, self.r("bl"))
        elif ah == 2: self.cur = [self.r("dh"), self.r("dl")]
        elif ah == 3: self.s("cx", 0x0607); self.s("dh", self.cur[0]); self.s("dl", self.cur[1])
        elif ah in (6, 7): self.vga.scroll(al if ah == 6 else -al, self.r("cl"), self.r("ch"), self.r("dl"), self.r("dh"), self.r("bh"))
        elif ah == 8: self.s("ax", 0x0720)
        elif ah == 0x13:
            a = self.r("es") * 16 + self.r("bp"); y, x = self.r("dh"), self.r("dl"); st = 2 if al & 2 else 1
            b = self.m(a, self.r("cx") * st)
            for i in range(self.r("cx")): self.con.append(chr(b[i * st])); self.vga.char(b[i * st], x + i, y, b[i * st + 1] if st == 2 else self.r("bl"))
        elif ah == 0x11 and al == 0x30:   # font pointer: 8x8 fonts in bh 1/3/4, else 8x16
            f = {1: 0x2000 + 0, 3: 0x2000, 4: 0x2400}.get(self.r("bh"), 0x1000)
            self.s("es", STUB); self.s("bp", f); self.s("cx", 16); self.s("dl", 29)
        elif ah == 0x12 and self.r("bl") == 0x10: self.s("bx", 3); self.s("cx", 9)
        elif ah == 0x12: self.s("al", 0x12)
        elif ah == 0x1A: self.s("al", 0x1A); self.s("bx", 8)
        elif ah == 0x10 and al == 0x10:
            self.vga.dac[self.r("bx") & 255] = [self.r("dh"), self.r("ch"), self.r("cl")]
        elif ah == 0x10 and al == 0x12:
            a = self.r("es") * 16 + self.r("dx")
            for i in range(self.r("cx")): self.vga.dac[(self.r("bx") + i) & 255] = list(self.m(a + 3 * i, 3))
        elif ah == 0x10 and al == 0: self.vga.pal[self.r("bl") & 15] = self.r("bh")
        elif ah == 0x10 and al == 2:
            self.vga.pal[:] = list(self.m(self.r("es") * 16 + self.r("dx"), 16))
        elif ah == 0x1B:   # "what can this VGA do": the firmware needs this to pick 640x480x16
            t = bytearray(64); m = self.vga.mode
            struct.pack_into("<HHBH", t, 0, 0x0A00, STUB, m, 80); t[0x22] = 25; t[0x23] = 16; t[0x25] = 8
            struct.pack_into("<H", t, 0x27, 16); t[0x29] = 1; t[0x2A] = 3 if m >= 0x11 else 2; t[0x31] = 3
            self.put(STUB * 16 + 0xA00, b"\xff\xe0\x0f\0\0\0\0\x07\x08\x02\xff\x0e\0\0\x3f\0")
            self.put(self.r("es") * 16 + self.r("di"), bytes(t)); self.s("al", 0x1B)
        elif ah in (1, 5, 0x0B, 0x10, 0x11): pass
        else: self.unknown_int(0x10)

    @property
    def cur(self): return [self.m(0x451, 1)[0], self.m(0x450, 1)[0]]      # row, column: the BIOS cursor, shared with the firmware's hook
    @cur.setter
    def cur(self, v): self.w16(0x450, v[0] << 8 | v[1])

    def tele(self, c, col):
        y, x = self.cur
        if c == 13: x = 0
        elif c == 10: y += 1
        elif c == 8: x = max(0, x - 1)
        elif c >= 32:
            self.vga.char(c, x, y, col); x += 1
            if x == 80: x = 0; y += 1
        self.cur = [min(y, 29), x]

    def int05(self):
        ss, sp = self.r("ss"), self.r("sp"); i, c = struct.unpack("<HH", self.m(ss * 16 + sp, 4))
        self.log("bytes", self.m(c * 16 + i, 8).hex(), "stack", self.m(ss * 16 + sp, 96).hex(), "\n" + self.disasm(c, i))
        open(os.path.join(self.a.out, "memory.bin"), "wb").write(self.m(0, 0x100000))
        for x in self.watched: self.log("watch", x)
        t = self.trail(300); self.log("last blocks", " ".join(t))
        for x in t[-10:]:
            x = int(x[:5], 16); self.log("block %05X (linear)\n" % x + self.disasm(x >> 4, x & 15, 0, 40))
        raise Exit("int 5 (BOUND or print screen) from " + self.retaddr())

    def trail(self, n=60):
        """The last n code blocks that ran, oldest first, as program-relative linear addresses."""
        import ctypes
        r = (ctypes.c_uint32 * 4096).in_dll(self.sl, "ring"); b = self.blocks()
        sp, ss, bp = [(ctypes.c_uint32 * 4096).in_dll(self.sl, x) for x in ("rsp", "rss", "rbp")]
        if self.a.trace_stack:
            return ["%05X %04X:%04X bp %04X\n" % (r[i & 4095], ss[i & 4095], sp[i & 4095], bp[i & 4095]) for i in range(max(0, b - n), b)]
        return ["%05X" % r[i & 4095] for i in range(max(0, b - n), b)]

    def tty(self, c): self.con.append(chr(c)); self.lasttext = time.time(); c == 7 and self.log("BEEP (bell character)")

    def go_remote(self):
        """--tcp: once the panels are up, OPTIONS -> Remote via -> COM2, by key press like an operator."""
        t = time.time()
        if t - self.lasttext < 0.0 or t < self.nextkey or self.keys: return
        if self.remote == 0:
            if "Press SELECT" not in "".join(self.con[-3000:]) or t - self.panels < 5: return
            self.log("setting Remote via COM2")
        if self.remote == 5: self.log("remote control ready on TCP port %d" % self.a.tcp); self.logf.flush(); self.remote = 6; return
        self.keys.append((0x1800, 0x3920, 0x5000, 0x1C0D, 0x011B)[self.remote]); self.remote += 1; self.nextkey = t + 1.0

    def boot_keys(self):
        """Press ENTER at the start-up prompts (blank EEPROM, no analog boards...) once one has stood for 0.3 s."""
        if self.modes != 1 or self.a.no_boot_keys or self.keys or time.time() - self.lasttext < 0.3: return
        t = "".join(self.con[-160:]); self.lasttext = time.time() + 0.5
        if any(k in t for k in ("any key", "other key", "board nr.:", "ENTER ->")):
            self.log("start-up prompt: ENTER pressed")
            if self.dev and "board nr.:" in t:           # needs a number now; the blank EEPROM is only in memory
                for c in "0101": self.keys.append(ord(c))
            self.keys.append(0x1C0D)

    def hooked_write(self):
        """The firmware hooks INT 10h and draws console text itself in mode 12h (colour, pixel offset and
        double height by codes 13h-19h). So return from this DOS call through a loop that sends each
        character to INT 10h, as R&S's console driver does."""
        if self.vga.mode != 0x12 or self.r16(0x10 * 4 + 2) == STUB: return
        self.via = PRINT_OFF


    # ---- multiplex, XMS ------------------------------------------------------------------
    def int2f(self):
        ax = self.r("ax")
        if ax == 0x4300: self.s("al", 0x80)
        elif ax == 0x4310: self.s("es", STUB); self.s("bx", XMS_OFF)
        elif ax == 0x1600: self.s("al", 0)
        elif ax >> 8 in (0x15, 0x16, 0x12, 0x4A, 0xB7): pass
        else: self.unknown_int(0x2F)

    def xms_call(self):
        if self.a.trace_xms: self.log("xms ah=%02X dx=%d at %04X:%04X from %s" % (self.r("ah"), self.r("dx"), self.r("cs"), self.r("ip"), self.retaddr()))
        ah, dx = self.r("ah"), self.r("dx")
        ok = 1
        if ah == 0: self.s("ax", 0x0300); self.s("bx", 0x030A); self.s("dx", 1); return
        if ah in (8, 0x88):
            free = 15 * 1024 - sum(len(b) for b in self.xms.values()) // 1024
            self.s("ax", free); self.s("dx", free); self.s("bl", 0); return
        if ah in (9, 0x89):
            h = max(self.xms, default=0) + 1
            self.xms[h] = bytearray(dx * 1024); self.s("dx", h); self.log("XMS alloc %d kB -> %d" % (dx, h))
        elif ah == 0x0A: self.xms.pop(dx, None)
        elif ah == 0x0B:
            a = self.r("ds") * 16 + self.r("si")
            n, sh, so, dh, do = struct.unpack("<IHIHI", self.m(a, 16))
            lin = lambda o: (o >> 16) * 16 + (o & 0xFFFF)
            data = self.xms[sh][so:so + n] if sh else self.m(lin(so), n)
            if dh: self.xms[dh][do:do + n] = data
            else: self.put(lin(do), bytes(data))
        elif ah in (3, 4, 5, 6): pass
        elif ah == 7: self.s("ax", 1); return
        elif ah == 0x0E: self.s("bh", 0); self.s("bl", 20); self.s("dx", len(self.xms.get(dx, b"")) // 1024)
        elif ah == 0x0F:
            b = self.xms[dx]; n = self.r("bx") * 1024
            self.xms[dx] = (b + bytes(max(0, n - len(b))))[:n]
        elif ah == 0x10: self.s("bl", 0xB1); self.s("dx", 0); ok = 0
        else: self.s("bl", 0x80); ok = 0; self.log("XMS unknown", hex(ah))
        self.s("ax", ok)

    # ---- DOS -----------------------------------------------------------------------------
    def host(self, p):
        p = p.replace("/", "\\").strip()
        dr = self.drive
        if p[1:2] == ":": dr = p[0].upper(); p = p[2:]
        root = self.roots.get(dr)
        if not root or not os.path.isdir(root): raise FileNotFoundError(dr + ":" + p)      # no stick in drive A:
        if not p.startswith("\\"): p = self.cwds[dr] + "\\" + p
        parts = []
        for x in p.split("\\"):
            if x == "..": parts = parts[:-1]
            elif x not in ("", "."): parts.append(x if os.name == "nt" else x.upper())     # the backup is all upper case
        if dr == "C": return os.path.join(root, *parts)
        r = root                                        # a stick may hold names in either case
        for x in parts: r = os.path.join(r, next((n for n in (os.listdir(r) if os.path.isdir(r) else ()) if n.upper() == x.upper()), x.upper()))
        return r
    def rel(self, h):
        """A file's DOS name, for the log."""
        d = next(d for d, r in self.roots.items() if r and os.path.abspath(h).startswith(os.path.abspath(r))); return d + ":\\" + os.path.relpath(h, self.roots[d]).replace("/", "\\")

    def fail(self, e): self.cf = 1; self.s("ax", e); self.lasterr = e

    def int25(self): self.cf = 1
    def int24(self): self.s("al", 3)

    def int21(self):
        ah = self.r("ah"); self.cf = 0
        f = getattr(self, "d%02x" % ah, None)
        if not f:
            self.unknown_int(0x21); self.cf = 1; return
        try: f()
        except (FileNotFoundError, NotADirectoryError): self.fail(2)
        except PermissionError: self.fail(5)
        except OSError as e:
            if e.errno != 22: raise
            self.fail(3)                     # a name that Windows cannot have

    def dsdx(self): return self.r("ds") * 16 + self.r("dx")

    # With --basic the console is R&S's CON driver (colours, cursor and function key codes); otherwise tty().
    def con_out(self, seg, off, n):
        t = self.m(seg * 16 + off, n).decode("cp437") if n else ""; self.con += t; self.lasttext = time.time()
        if "\7" in t: self.log("BEEP (bell character)")
        return self.dev["CON"].transfer(dosdrv.WRITE, seg, off, n)[1]
    def con_put(self, c): self.w8(dosdrv.TOP * 16 + 0x80, c); self.con_out(dosdrv.TOP, 0x80, 1)
    def con_key(self): self.dev["CON"].transfer(dosdrv.READ, dosdrv.TOP, 0x80, 1); return self.m(dosdrv.TOP * 16 + 0x80, 1)[0]
    def con_ready(self): return not self.dev["CON"].request(dosdrv.PEEK, b"\0") & dosdrv.BUSY

    def d02(self): self.con_put(self.r("dl")) if self.dev else self.tty(self.r("dl"))
    def d06(self):
        if self.dev:
            if self.r("dl") != 0xFF: self.con_put(self.r("dl")); return
            k = self.con_ready(); self.zf = not k; self.s("al", self.con_key() if k else 0); return
        if self.r("dl") != 0xFF: self.tty(self.r("dl")); return
        self.zf = not self.keys
        self.s("al", self.keys.popleft() & 255 if self.keys else 0)
    def d07(self):
        if self.dev:
            c = self.con_key(); self.s("al", c)
            if self.r("ah") == 1: self.con_put(c)       # function 1 shows the key
        elif self.keys: self.s("al", self.keys.popleft() & 255)
        else: self.log("waiting for a DOS key: ", self.retaddr()); raise Exit("DOS key wait; console: " + "".join(self.con)[-400:])
    d08 = d01 = d07
    def d09(self):
        a = self.dsdx()
        if self.dev: self.con_out(self.r("ds"), self.r("dx"), self.m(a, 1000).find(b"$")); return
        for c in self.m(a, 1000).split(b"$")[0]: self.tty(c)
    def d0b(self): self.s("al", 0xFF if (self.con_ready() if self.dev else self.keys) else 0)
    def d0c(self): pass
    def d0d(self): pass
    def d0e(self):
        d = chr(65 + self.r("dl")); self.s("al", 22)
        if self.roots.get(d): self.drive = d
    def d19(self): self.s("al", ord(self.drive) - 65)
    def d1a(self): self.dta = (self.r("ds"), self.r("dx"))
    def d25(self):
        n = self.r("al"); self.log("set vector %02X = %04X:%04X" % (n, self.r("ds") - self.base, self.r("dx")))
        self.w16(n * 4, self.r("dx")); self.w16(n * 4 + 2, self.r("ds"))
    def d2a(self):
        n = datetime.datetime.now(); self.s("cx", n.year); self.s("dh", n.month); self.s("dl", n.day); self.s("al", (n.weekday() + 1) % 7)
    def d2b(self): self.s("al", 0)
    def d2c(self):
        n = datetime.datetime.now(); self.s("cx", n.hour << 8 | n.minute); self.s("dx", n.second << 8 | n.microsecond // 10000)
    d2d = d2b
    def d2e(self): pass
    def d2f(self): self.s("es", self.dta[0]); self.s("bx", self.dta[1])
    def d30(self): self.s("ax", 0x1606); self.s("bx", 0); self.s("cx", 0)
    def d31(self): raise Exit("TSR")
    def d33(self): self.s("dl", 0)
    def d34(self): self.s("es", 0x50); self.s("bx", 0)
    def d35(self):
        n = self.r("al"); self.s("bx", self.r16(n * 4)); self.s("es", self.r16(n * 4 + 2))
    def d36(self): self.s("ax", 64); self.s("bx", 60000); self.s("cx", 512); self.s("dx", 65000)
    def d37(self): self.s("dl", 0x2F); self.s("al", 0)
    def d38(self): self.s("bx", 1); self.put(self.dsdx(), bytes(2) + b"$\0\0\0\0,\0.\0-\0:\0" + bytes(17))
    def d39(self): os.mkdir(self.host(self.asciz(self.dsdx())))
    def d3a(self): self.fail(5)
    def d3b(self):
        h = self.host(self.asciz(self.dsdx()))
        if not os.path.isdir(h): return self.fail(3)
        d, p = self.rel(h).split(":\\"); self.cwds[d] = "" if p == "." else p; self.log("chdir", d, p)

    def newfile(self, p, mode, tag):
        if os.path.basename(p).upper().split(".")[0] in ("CON", "NUL", "AUX", "PRN", "COM1", "COM2", "LPT1"):
            f = "dev:" + os.path.basename(p)
        elif os.path.isdir(p): return self.fail(5)
        else: f = open(p, mode)
        self.newhandle(f, None); h = self.r("ax"); self.log(tag, p if isinstance(f, str) else self.rel(p), "->", h)
    def newhandle(self, f, n):
        h = 5
        while h in self.files: h += 1
        self.files[h] = f; self.s("ax", h)
        if n: self.log("open device", f, "->", h)
    def d3c(self): self.newfile(self.host(self.asciz(self.dsdx())), "w+b", "create")
    def d5b(self):
        p = self.host(self.asciz(self.dsdx()))
        if os.path.exists(p): return self.fail(80)
        self.newfile(p, "w+b", "create")
    def d3d(self):
        n = self.asciz(self.dsdx()); d = self.dev.get(n.upper().split("\\")[-1].split(".")[0].rstrip(":"))
        if d is not None: return self.newhandle(d, n)
        try: self.newfile(self.host(n), "rb" if self.r("al") & 7 == 0 else "r+b", "open")
        except FileNotFoundError: self.log("open FAILED", n, "from", self.retaddr()); raise
    def d3e(self):
        f = self.files.pop(self.r("bx"), None)
        if f and not isinstance(f, str): f.close()
    def d3f(self):
        h, n = self.r("bx"), self.r("cx"); f = self.files.get(h)
        if isinstance(f, dosdrv.Device): return self.s("ax", f.read(self.r("ds"), self.r("dx"), n))
        if self.dev and h == 0: return self.s("ax", self.dev["CON"].read(self.r("ds"), self.r("dx"), n))
        if f is None: return self.fail(6) if h > 4 else self.s("ax", 0)
        b = b"" if isinstance(f, str) else f.read(n)
        if b: self.put(self.dsdx(), b)
        self.s("ax", len(b))
    def d40(self):
        h, n = self.r("bx"), self.r("cx"); f = self.files.get(h); b = self.m(self.dsdx(), n) if n else b""
        if isinstance(f, dosdrv.Device): return self.s("ax", f.transfer(dosdrv.WRITE, self.r("ds"), self.r("dx"), n)[1])
        if f is None or isinstance(f, str):
            if f and f[4:7].upper() not in ("CON", ""): return self.s("ax", n)       # serial and printer ports: nothing is connected
            if self.dev: self.s("ax", self.con_out(self.r("ds"), self.r("dx"), n)); return
            for c in b: self.tty(c)
            self.hooked_write()
        elif n: f.write(b)
        else: f.truncate()
        self.s("ax", n)
    def d41(self): p = self.host(self.asciz(self.dsdx())); self.log("delete", self.rel(p)); os.remove(p)
    def d42(self):
        f = self.files.get(self.r("bx")); o = self.r("cx") << 16 | self.r("dx")
        if f is None or isinstance(f, str): self.s("ax", 0); self.s("dx", 0); return
        if o & 0x80000000: o -= 1 << 32
        wh = self.r("al")
        p = max(0, o + (0 if wh == 0 else f.tell() if wh == 1 else f.seek(0, 2)))
        f.seek(p); self.s("ax", p & 0xFFFF); self.s("dx", p >> 16)
    def d43(self):
        p = self.host(self.asciz(self.dsdx()))
        if not os.path.exists(p): return self.fail(2)
        if self.r("al") == 0: self.s("cx", 0x10 if os.path.isdir(p) else 0x20)
    def d44(self):
        al, h = self.r("al"), self.r("bx"); f = self.files.get(h)
        if isinstance(f, dosdrv.Device) and al < 8:
            if al == 0: self.s("dx", f.info())
            elif al == 1: f.raw = bool(self.r("dl") & 0x20)
            elif al in (2, 3):
                s, n = f.transfer((dosdrv.IOCTL_IN, dosdrv.IOCTL_OUT)[al - 2], self.r("ds"), self.r("dx"), self.r("cx")); self.s("ax", n)
                if s & dosdrv.ERROR: self.fail(1)
            elif al in (6, 7): self.s("al", 0 if f.request((dosdrv.IN_READY, dosdrv.OUT_READY)[al - 6]) & dosdrv.BUSY else 0xFF)
            else: self.fail(1)
            return
        if al == 0: self.s("dx", 0x80D3 if h < 3 else 0x80C0 if f is None or isinstance(f, str) else 2)
        elif al in (6, 7): self.s("al", 0xFF)
        elif al == 8: self.s("ax", 0 if (h & 255 or ord(self.drive) - 64) == 1 else 1)
        elif al in (9, 10): self.s("dx", 0)
        elif al == 0x0E: self.s("al", 0)
        elif al == 1: pass
        else: self.fail(1)
    def d45(self): self.fail(4)
    def d47(self): self.put(self.r("ds") * 16 + self.r("si"), self.cwds.get(chr(64 + self.r("dl")) if self.r("dl") else self.drive, "").upper().encode() + b"\0")

    def merge(self):
        i = 0
        while i < len(self.mcbs) - 1:
            a, b = self.mcbs[i:i + 2]
            if a[2] == b[2] == 0: a[1] += b[1] + 1; del self.mcbs[i + 1]
            else: i += 1
        self.write_mcbs()
    def split(self, i, n):
        sg, sz, own = self.mcbs[i]
        if sz > n: self.mcbs[i][1] = n; self.mcbs.insert(i + 1, [sg + n + 1, sz - n - 1, 0])
    def d48(self):
        n = self.r("bx")
        if self.umb and self.strategy & 0xC0 and self.umb_top - self.umb_next > n:   # EMM386's upper memory
            sg = self.umb_next; self.umb_next += n + 1
            self.put(sg * 16, struct.pack("<cHH", b"M", self.psp, n))
            self.s("ax", sg + 1); self.log("alloc %d kB in upper memory at %04X" % (n // 64, sg + 1)); return
        L = list(enumerate(self.mcbs))
        for i, b in (L[::-1] if self.strategy & 3 == 2 else L):
            if b[2] == 0 and b[1] >= n:
                if self.strategy & 3 == 2 and b[1] > n:
                    self.split(i, b[1] - n - 1); i += 1; b = self.mcbs[i]
                else: self.split(i, n)
                b[2] = self.psp; self.merge(); self.s("ax", b[0] + 1)
                self.log("alloc %d kB at %04X" % (n // 64, b[0] + 1)); return
        self.s("bx", max([b[1] for b in self.mcbs if b[2] == 0], default=0)); self.fail(8)
    def d49(self):
        if self.r("es") >= 0xA000: return
        for b in self.mcbs:
            if b[0] + 1 == self.r("es"): b[2] = 0; self.merge(); return
        self.fail(9)
    def d4a(self):
        n = self.r("bx")
        for i, b in enumerate(self.mcbs):
            if b[0] + 1 == self.r("es"):
                if i + 1 < len(self.mcbs) and self.mcbs[i + 1][2] == 0 and n > b[1]:
                    b[1] += self.mcbs[i + 1][1] + 1; del self.mcbs[i + 1]
                ok = b[1] >= n
                if not ok: self.s("bx", b[1])
                else: self.split(i, n)
                self.merge(); self.log("resize %04X to %d kB %s" % (b[0] + 1, n // 64, ok))
                return None if ok else self.fail(8)
        self.fail(9)
    def d4b(self):
        n = self.asciz(self.dsdx()); o, g = struct.unpack("<HH", self.m(self.r("es") * 16 + self.r("bx") + 2, 4)); a = g * 16 + o
        tail = self.m(a + 1, self.m(a, 1)[0]).decode("cp437").strip(); self.log("EXEC", n, tail)
        if self.r("al") or not n.upper().endswith("COMMAND.COM") or tail[:2].upper() != "/C": return self.fail(2)
        self.exitcode = 0
        try: self.command(tail[2:].strip())
        except (OSError, ValueError) as e: self.exitcode = 1; self.log("DOS command failed:", e)

    def command(self, c):
        """The simple DOS commands that BASIC macros use. No wildcards."""
        w = c.split() or [""]; n = w[0].lower(); a = [x for x in w[1:] if not x.startswith("/")]
        if n[:2] == "cd" and len(n) > 2: a = [n[2:]] + a; n = "cd"           # cd\upl
        if n in ("cd", "chdir") and a:
            h = self.host(a[0])
            if not os.path.isdir(h): raise FileNotFoundError(a[0])
            d, p = self.rel(h).split(":\\"); self.cwds[d] = "" if p == "." else p
        elif len(n) == 2 and n[1] == ":" and self.roots.get(n[0].upper()): self.drive = n[0].upper()
        elif n in ("del", "erase") and len(a) == 1: os.remove(self.host(a[0])); self.log("delete", a[0])
        elif n in ("md", "mkdir") and len(a) == 1: os.mkdir(self.host(a[0]))
        elif n == "copy" and len(a) == 2:
            t = self.host(a[1]); shutil.copyfile(self.host(a[0]), os.path.join(t, os.path.basename(self.host(a[0]))) if os.path.isdir(t) else t)
        elif n in ("ren", "rename") and len(a) == 2: h = self.host(a[0]); os.rename(h, os.path.join(os.path.dirname(h), a[1].upper()))
        else: raise ValueError("not supported here: " + c)
    def d4c(self): raise Exit("exit code %d; callers %s" % (self.r("al"), self.callers()))
    exitcode = 0
    def d4d(self): self.s("ax", self.exitcode)

    def d4e(self):
        p = self.asciz(self.dsdx()); h = self.host(p); d, pat = os.path.split(h); at = self.r("cx")
        if not os.path.isdir(d): return self.fail(3)
        def fit(n):
            def x(v, w):
                pp, q = (v.upper().split(".") + [""])[:2]
                a, b = (w.upper().split(".") + [""])[:2]
                def one(s, m):
                    for i, c in enumerate(m):
                        if c == "*": return True
                        if i >= len(s): return all(k in "?*" for k in m[i:])
                        if c != "?" and c != s[i]: return False
                    return len(s) == len(m)
                return one(pp, a) and one(q, b)
            return x(n, pat)
        L = [os.path.join(d, n) for n in sorted(os.listdir(d)) if fit(n)]
        L = [x for x in L if at & 0x10 or not os.path.isdir(x)]
        L = [x for x in L if re.fullmatch(r"[^. ]{1,8}(\.[^. ]{1,3})?", os.path.basename(x))]     # DOS can't show other names
        k = len(self.finds) + 1; self.finds[k] = L
        self.put(self.dta[0] * 16 + self.dta[1], struct.pack("<I", k) + bytes(17))
        self.d4f(first=True)
        if self.cf: self.log("find FAILED", p); self.lasterr = 2; self.s("ax", 2)
    def d4f(self, first=False):
        a = self.dta[0] * 16 + self.dta[1]; L = self.finds.get(self.r32(a), [])
        if not L: return self.fail(18)
        p = L.pop(0); st = os.stat(p); t = datetime.datetime.fromtimestamp(st.st_mtime)
        self.put(a + 21, struct.pack("<BHHI", 0x10 if os.path.isdir(p) else 0x20, t.hour << 11 | t.minute << 5 | t.second // 2,
                          (t.year - 1980) << 9 | t.month << 5 | t.day, st.st_size & 0xFFFFFFFF) + os.path.basename(p).upper().encode()[:12] + b"\0")
    def d50(self): self.psp_cur = self.r("bx")
    def d51(self): self.s("bx", self.psp)
    d62 = d51
    def d52(self): self.s("es", 0x60); self.s("bx", 0x26); self.w16(0x624, 0x0800)
    def d56(self): os.replace(self.host(self.asciz(self.dsdx())), self.host(self.asciz(self.r("es") * 16 + self.r("di"))))
    def d57(self):
        if self.r("al") == 0: self.s("cx", 0); self.s("dx", 0x5A21)
    def d58(self):
        al = self.r("al"); self.log("alloc strategy ax=%04X bx=%04X" % (self.r("ax"), self.r("bx")))
        if al == 0: self.s("ax", self.strategy)
        elif al == 1: self.strategy = self.r("bx")
        elif al == 2: self.s("al", self.umb)
        elif al == 3: self.umb = self.r("bx") & 1
    def d59(self): self.s("ax", self.lasterr); self.s("bx", 0x0803); self.s("ch", 1)
    def d66(self): self.s("bx", 437); self.s("dx", 437)
    def d67(self): pass

    def put(self, addr, data):
        """Write memory from outside the CPU. Unicorn keeps already translated code for that range,
        and overlays are loaded over old ones, so the translations have to go too."""
        self.uc.mem_write(addr, data)
        if len(data) > 8:
            try: self.uc.ctl_remove_cache(addr, addr + len(data))
            except UcError as e: self.unhandled["cache " + str(e)] += 1

    def disasm(self, seg, off, before=48, after=48):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_16
        a = max(0, off - before); b = self.m(seg * 16 + a, off - a + after); md = Cs(CS_ARCH_X86, CS_MODE_16); md.skipdata = True
        return "\n".join("   %s %04X: %s %s" % (">" if x.address == off else " ", x.address, x.mnemonic, x.op_str) for x in md.disasm(b, a))

    # ---- output --------------------------------------------------------------------------
    def snapshot(self, name):
        try: self.vga.png(os.path.join(self.out, "screen_%s.png" % name))
        except Exception as e: self.log("snapshot", e)

    def report(self):
        t = self.m(0xB8000, 4000)[::2].decode("cp437")
        self.log("text screen:\n" + "\n".join(x for x in (t[i:i + 80].rstrip() for i in range(0, 2000, 80)) if x))
        self.log("console:", "".join(self.con)[-3000:])
        self.log("%.1f M code blocks" % (self.blocks() / 1e6)); self.log("int counts", dict(self.counts().most_common(12)))
        self.log("unhandled", dict(self.unhandled))
        self.bus.report()
        if self.bus.fpga: self.log(self.bus.fpga.report())
        self.logf.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cdrive", required=True, help="a COPY of the UPL's C: drive")
    ap.add_argument("--adrive", default="", help="folder that is drive A: (a USB stick, for example); the firmware may write to it")
    ap.add_argument("--basic", action="store_true", help="start with BASIC (option B10) as UPL.BAT does, with R&S's DOS drivers: needed for .BAS macros")
    ap.add_argument("--vbios", default="", help="the UPL's own video BIOS (32 KB, saved from C0000h): it does INT 10h instead of our stand-in")
    ap.add_argument("--screen", default="", choices=("", "upl"), help="upl: draw on the UPL's own screen too, through --fpga, with the video BIOS found there")
    ap.add_argument("--board-rom", default="", help="with --fpga sim: the video BIOS file that the simulated Digital Board holds")
    ap.add_argument("--exe", default="C:\\UPL\\UPL_UI.EXE")
    ap.add_argument("--args", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--shot", type=float, default=10, help="screenshot interval, s")
    ap.add_argument("--trace-xms", action="store_true")
    ap.add_argument("--watch", default="", help="linear address (hex): log the last writes to it")
    ap.add_argument("--trace-stack", action="store_true")
    ap.add_argument("--slice", type=int, default=3000, help="code blocks between timer checks")
    ap.add_argument("--no-hw", action="store_true", help="leave SERPA/PERIF2 out (reads give FFFF)")
    ap.add_argument("--fpga", default="", help="reach the hardware through fpga/isa_bridge.v: 'sim' = simulated (fpga/build.sh lib), or an SPI device such as /dev/spidev0.0 (never tried)")
    ap.add_argument("--mux", default="56", help="hex, SERPA status pins 0-6")
    ap.add_argument("--key", action="append", default=[], help="TIME:SCANCODE:ASCII hex, e.g. 20:1C:0D")
    ap.add_argument("--no-port-log", action="store_true", help="don't log hardware accesses: much faster")
    ap.add_argument("--slow", type=float, default=1, help="run this many times slower, to find out how fast a computer it needs")
    ap.add_argument("--once", action="store_true", help="stop when the TCP client disconnects")
    ap.add_argument("--dsp-log", type=int, default=40, help="log this many reads of each DSP variable")
    ap.add_argument("--tcp", type=int, default=0, help="virtual COM2 on this local TCP port, and switch to Remote via COM2")
    ap.add_argument("--no-boot-keys", action="store_true", help="don't press ENTER at the start-up prompts")
    ap.add_argument("--panel", action="append", default=[], help="front-panel button TIME:ROWCOL hex, e.g. 25:42 (table in README)")
    ap.add_argument("--knob", action="append", default=[], help="turn the knob TIME:STEPS, e.g. 25:-3")
    a = ap.parse_args()
    if "results" in os.path.abspath(a.cdrive).split(os.sep): sys.exit("--cdrive must be a copy, not results/DISK")
    e = Emu(a); e.run()
    print("done; see", a.out)
