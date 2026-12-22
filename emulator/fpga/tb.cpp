// Test bench for isa_bridge.v: a Pi on the SPI side, the UPL's Digital Board on the ISA side.
// The board model follows SERPA_PERIF.md. It checks the bus timing on every cycle.
#include "build/bridge.cc"
#include <cstdio>
#include <cstdint>
#include <deque>
#include <functional>
#include <random>
#include <string>
#include <vector>
#include <cstdlib>
#include <cstring>
#include <cmath>
using namespace std;
typedef cxxrtl_design::p_isa__bridge Dut;
enum { NOP, OUT16, OUT8, IN16, IN8, WR8, WR16, RD8, RD16, STATUS, CLEAR, ARM, STOP, FETCH, RESET, LEFT };

static Dut d; static double now = 0; static int fails = 0, checks = 0; static mt19937 rng(1);
static void fail(const string &s) { if (++fails <= 25) printf("   FAIL %.2f us  %s\n", now / 1000, s.c_str()); }
static void expect(bool ok, const string &s) { checks++; if (!ok) fail(s); }
static string hx(uint32_t v) { char b[16]; snprintf(b, 16, "%04X", v); return b; }

// ---------------------------------------------------------------- the Digital Board
struct Board {
    deque<uint32_t> tx[2]; vector<uint32_t> got[2]; uint16_t lo[2] = {0, 0}, reg[16] = {0}; int half = 0; bool intpin = false, irqsrc = false, dma_en = false;
    uint16_t ram[64]; int ra = 0; uint8_t perif[16] = {0}; uint8_t key = 0x35, pst = 0;
    uint8_t vga[256]; uint16_t mem16[256];
    double chrdy_ns = 0; bool stuck = false; bool cs16 = true;       // knobs for the tests
    bool dma_uses_sa1 = true;
    // recorded traffic
    bool replay = false; deque<uint32_t> want; size_t reads = 0, writes = 0; vector<uint32_t> seen;
    // timing
    double t_addr = -1e9, t_low = 0, t_high = -1e9, t_data = -1e9, t_dack = -1e9, rdy_at = 0; uint32_t pa = 0; uint16_t pd = 0; bool poe = false; int ps = 0; bool pdack = false; uint32_t cyc = 0;
    double min_setup = 1e9, min_w16 = 1e9, min_w8 = 1e9, min_rec = 1e9, min_wset = 1e9; bool was16 = false; double dlat = 0; uint16_t out = 0xFFFF; int tcs = 0, dmaw = 0; bool ptc = false;

    bool isSerpa(uint32_t a) { return (a & 0x7F0) == 0x390; }
    void step() {
        uint32_t a = d.p_a.get<uint32_t>(); bool aen = d.p_aen.get<bool>(), dack = !d.p_dack6__n.get<bool>(), tc = d.p_tc.get<bool>();
        int s = (!d.p_ior__n.get<bool>()) | (!d.p_iow__n.get<bool>()) << 1 | (!d.p_memr__n.get<bool>()) << 2 | (!d.p_memw__n.get<bool>()) << 3;
        bool oe = d.p_d__oe.get<bool>(), dir = d.p_d__dir.get<bool>(); uint16_t dv = d.p_d__out.get<uint16_t>(); bool sbhe = !d.p_sbhe__n.get<bool>();
        if (a != pa) { if (s && ps) fail("address changed during a strobe"); if (now - t_high < 25 && t_high > 0) fail("address hold under 25 ns"); t_addr = now; pa = a; }
        if (oe && (dv != pd || !poe)) { if (ps & 10) fail("write data changed during a strobe"); t_data = now; } pd = dv; poe = oe;
        if (oe && !dir) fail("FPGA drives its pins against the level shifter");
        if ((s & 5) && (oe || dir)) fail("bus fight: FPGA or shifter drives during a read");
        if (s & (s - 1)) fail("two strobes at once");
        if (dack && !aen) fail("DACK without AEN"); if (dack && s && s != 1) fail("wrong strobe during DMA");
        if (dack != pdack) { if (s) fail("DACK moved during a strobe"); t_dack = now; pdack = dack; }
        if (tc && !ptc) tcs++; ptc = tc;
        // open-collector answers, decoded from the address
        bool io16 = !aen && isSerpa(a) && !(a & 0x4000) && cs16, m16 = (a >> 17) == (0xC0000 >> 17) && a < 0xE0000 && !ext;
        d.p_iocs16__n.set<bool>(!io16); d.p_memcs16__n.set<bool>(!m16);
        if (s && !ps) {                                            // strobe starts
            t_low = now; cyc++; was16 = dack || (s & 3 ? io16 : m16);
            double su = now - (dack ? t_dack : t_addr); min_setup = std::min(min_setup, su); if (su < 91) fail("address or DACK setup under 91 ns");
            if (t_high > 0) { min_rec = std::min(min_rec, now - t_high); if (now - t_high < 120) fail("strobe recovery under 120 ns"); }
            if (s & 10) { if (!oe) fail("write without data"); min_wset = std::min(min_wset, now - t_data); }
            rdy_at = stuck ? 1e18 : chrdy_ns ? now + chrdy_ns : 0; dlat = now + 100;   // data comes 100 ns after the strobe
            if (s & 5) out = rd(a, s, dack);
        }
        d.p_iochrdy.set<bool>(!(s && now < rdy_at && now - t_low >= 20));
        if (s & 5) d.p_d__in.set<uint16_t>(now >= dlat ? out : 0xDEAD); else d.p_d__in.set<uint16_t>(oe ? dv : 0xFFFF);
        if (!s && ps) {                                            // strobe ends
            double w = now - t_low; (was16 ? min_w16 : min_w8) = std::min(was16 ? min_w16 : min_w8, w);
            if (w < (was16 ? 160 : 530)) fail("strobe too short: " + to_string((int)w) + " ns");
            if (rdy_at < 1e18 && now < rdy_at) fail("strobe ended while IOCHRDY was low");
            if (ps & 10) { if (!oe) fail("no write data hold"); wr(a, ps, dv, sbhe); }
            else after_read(a, ps, dack);
            t_high = now;
        }
        ps = s;
        if (d.p_resetdrv.get<bool>()) { reset(); }
        // one INT pin feeds both IRQ10 and DRQ6 (SERPA_PERIF.md 2.1)
        intpin = irqsrc || pst || (dma_en && !tx[ctl >> 5 & 1].empty());
        if (ext) intpin = *xlines != 0;
        d.p_drq6.set<bool>(ext ? *xlines >> 1 & 1 : dma_en && intpin);
        uint32_t q = extra_irq | (intpin ? 1 << 6 : 0); d.p_irq.set<uint32_t>(q);
    }
    uint32_t extra_irq = 0; uint16_t ctl = 0;
    void reset() { memset(reg, 0, sizeof reg); irqsrc = false; pst = 0; dma_en = false; }
    // simlib.cpp: another program is the board. xlines: bit 0 = interrupt, bit 1 = DMA request
    bool ext = false; int (*xin)(int, int) = nullptr; void (*xout)(int, int, int) = nullptr; int (*xdma)() = nullptr; uint32_t *xlines = nullptr;
    uint16_t rd(uint32_t a, int s, bool dack) {
        if (ext) { if (dack) return xdma(); bool w = !(s & 4) && !(a & 1) && !d.p_sbhe__n.get<bool>(); int v = xin(s & 4 ? a | 1 << 30 : a, w ? 2 : 1);     // bit 30: memory
             return w ? v : v << 8 | v; }
        if (dack) { int ch = ctl >> 5 & 1; dmaw++; bool hi = dma_uses_sa1 ? a >> 1 & 1 : half; if (tx[ch].empty()) { fail("DMA read with nothing to give"); return 0; } return hi ? tx[ch].front() >> 16 : tx[ch].front(); }
        if (replay) { if (want.empty()) return 0; uint32_t v = want.front(); return v; }
        if (s & 4) { if (a >= 0xA0000 && a < 0xA0100) return 0xFF00 | vga[a & 255]; if ((a >> 17) == (0xC0000 >> 17)) return mem16[a >> 1 & 255]; return 0xFFFF; }
        if (!isSerpa(a)) return a == 0x61 ? 0xFF5A : 0xFFFF;
        int n = a >> 11 & 7, hi = a >> 1 & 1;
        if (a & 0x4000) { if (a == 0x5B92) return 0xFF00 | pst; if (a == 0x4390) return 0xFF00 | key; return 0xFF00 | perif[n << 1 | hi]; }
        if (!cs16 && (a & 1)) return 0xFF00 | (reg[n << 1 | hi] >> 8);
        if (n < 2) return tx[n].empty() ? 0 : hi ? tx[n].front() >> 16 : tx[n].front();
        if (n == 2) return 0x313 | !tx[0].empty() << 2 | !tx[1].empty() << 3 | (pst ? 1 << 10 : 0);
        if (n == 6 && hi) return ram[ra & 63];
        return reg[n << 1 | hi];
    }
    void after_read(uint32_t a, int s, bool dack) {
        if (ext) return;
        if (dack) { half ^= 1; if (!half) { int ch = ctl >> 5 & 1; if (!tx[ch].empty()) tx[ch].pop_front(); } return; }
        if (replay) { if (!want.empty()) want.pop_front(); reads++; seen.push_back(1u << 31 | a); return; }
        if (s & 4 || !isSerpa(a)) return;
        int n = a >> 11 & 7, hi = a >> 1 & 1;
        if (a & 0x4000) { if (a == 0x5B92) pst = 0; return; }
        if (n < 2 && hi && !tx[n].empty()) tx[n].pop_front();
        if (n == 6 && hi) ra++;
    }
    void wr(uint32_t a, int s, uint16_t v, bool sbhe) {
        if (ext) { if (s & 8) xout(a | 1 << 30, 1, a & 1 && sbhe ? v >> 8 : v & 0xFF); if (s & 2) { bool w = !(a & 1) && sbhe; xout(a, w ? 2 : 1, w ? v : a & 1 ? v >> 8 : v & 0xFF); } return; }
        if (replay) { writes++; seen.push_back(a << 16 | ((a & 0x4000) || !sbhe ? v & 0xFF : v)); return; }
        if (s & 8) { if (a >= 0xA0000 && a < 0xA0100) vga[a & 255] = v; if ((a >> 17) == (0xC0000 >> 17)) { uint16_t &m = mem16[a >> 1 & 255]; if (!(a & 1)) m = (m & 0xFF00) | (v & 0xFF); if (sbhe) m = (m & 0xFF) | (v & 0xFF00); } return; }
        if (!isSerpa(a)) return;
        int n = a >> 11 & 7, hi = a >> 1 & 1;
        if (a & 0x4000) { perif[n << 1 | hi] = v; return; }
        if (!cs16) { uint16_t &r = reg[n << 1 | hi]; r = a & 1 ? (r & 0xFF) | v << 8 : (r & 0xFF00) | (v & 0xFF); return; }
        reg[n << 1 | hi] = v;
        if (n < 2) { if (!hi) lo[n] = v; else got[n].push_back((uint32_t)v << 16 | lo[n]); }
        if (n == 4 && hi) irqsrc = false;
        if (n == 6 && hi) { ram[ra & 63] = v; ra++; }
        if (n == 2 && !hi) { ctl = v; dma_en = false; }              // the test arms it by hand
    }
} b;

// ---------------------------------------------------------------- the SRAM on the Olimex board (10 ns part)
struct Sram {
    vector<uint16_t> m = vector<uint16_t>(1 << 18, 0xEEEE); bool pwe = false; double t_a = 0, t_we = 0; uint32_t pa = 0; uint16_t pd = 0;
    void step() {
        uint32_t a = d.p_ram__a.get<uint32_t>(); bool we = !d.p_ram__we__n.get<bool>(), oe = !d.p_ram__oe__n.get<bool>(), dr = d.p_ram__drive.get<bool>();
        if (a != pa) { if (we || pwe) fail("SRAM address moved during a write"); t_a = now; pa = a; }
        if (oe && dr) fail("SRAM bus fight");
        if (we && !pwe) { t_we = now; if (now - t_a < 5) fail("SRAM address setup"); }
        if (!we && pwe) { if (now - t_we < 12) fail("SRAM write pulse too short"); if (!dr) fail("SRAM write without data"); m[a] = d.p_ram__d.get<uint16_t>(); }
        pwe = we; d.p_ram__q.set<uint16_t>(oe && now - t_a >= 14 ? m[a] : 0xDEAD);          // 10 ns part + pins
    }
} ram;

// ---------------------------------------------------------------- the clock and the Pi
static double sck_half = 32, miso_delay = 25; static deque<pair<double, bool>> mhist;
static function<void()> every, probe;                             // probe: twice a clock, for analyzer/sim.cpp
static void clk() {
    d.p_clk.set<bool>(false); d.step(); now += 5; b.step(); ram.step(); if (probe) probe(); d.p_clk.set<bool>(true); d.step(); now += 5; b.step(); ram.step(); if (probe) probe();
    mhist.push_back({now, d.p_miso.get<bool>()}); while (mhist.size() > 2 && mhist[1].first < now - 200) mhist.pop_front();
    if (every) every();
}
static void run(double ns) { double e = now + ns; while (now < e) clk(); }
static double edge = 0;
static void until(double t) { while (now + 10 <= t) clk(); }
static bool miso_at(double t) { bool v = false; for (auto &m : mhist) if (m.first <= t - miso_delay) v = m.second; return v; }
static vector<uint8_t> xfer(const vector<uint8_t> &o, int cut = 0) {   // cut: raise CS after this many bits of the last byte
    vector<uint8_t> in; d.p_cs__n.set<bool>(false); run(150); edge = now + (rng() % 10);
    for (size_t i = 0; i < o.size(); i++) {
        uint8_t v = 0;
        for (int k = 7; k >= 0; k--) {
            if (cut && i + 1 == o.size() && 7 - k >= cut) goto out;
            d.p_mosi.set<bool>(o[i] >> k & 1); edge += sck_half; until(edge); v = v << 1 | miso_at(edge); d.p_sck.set<bool>(true);
            edge += sck_half; until(edge); d.p_sck.set<bool>(false);
        }
        in.push_back(v);
    }
out: run(60); d.p_cs__n.set<bool>(true); run(150); return in;
}
struct Pi {                                                       // the driver's side of the protocol
    vector<uint8_t> o; deque<uint8_t> raw; long bytes = 0;
    void b1(int v) { o.push_back(v); }
    void out(int op, uint32_t a, uint16_t v) { b1(op); b1(a); b1(a >> 8); if (op == WR8 || op == WR16) b1(a >> 16); b1(v); if (op == OUT16 || op == WR16) b1(v >> 8); }
    void in(int op, uint32_t a) { b1(op); b1(a); b1(a >> 8); if (op == RD8 || op == RD16) b1(a >> 16); }
    void flush(int pad = 0, int cut = 0) { o.insert(o.end(), pad, 0); if (o.empty()) return; bytes += o.size(); for (uint8_t x : xfer(o, cut)) raw.push_back(x); o.clear(); }
    vector<uint16_t> get(int words) {                              // next answer: skip 00s, A5, then the data
        vector<uint16_t> r; int n = 0;
        auto next = [&]() { while (raw.empty()) { if (++n > 400) return -1; flush(8); } int v = raw.front(); raw.pop_front(); return v; };
        flush(); int v; while ((v = next()) == 0); if (v != 0xA5) { fail("no answer, got " + hx(v & 0xFFFF)); return vector<uint16_t>(words, 0xBAD); }
        for (int i = 0; i < words; i++) { int l = next(), h = next(); r.push_back(l | h << 8); } return r;
    }
    uint16_t inp(int op, uint32_t a) { in(op, a); flush(8); return get(1)[0]; }
    uint16_t status() { b1(STATUS); flush(5); return get(1)[0]; }
    void arm(uint32_t a, int n) { b1(ARM); b1(a); b1(a >> 8); b1(a >> 16); b1(n); b1(n >> 8); }
    void w16(int op, int v) { b1(op); b1(v); b1(v >> 8); }
} pi;
static void start() { d.p_rst.set<bool>(true); d.p_cs__n.set<bool>(true); d.p_iochrdy.set<bool>(true); run(200); d.p_rst.set<bool>(false); run(100); pi.raw.clear(); pi.o.clear(); pi.b1(RESET); pi.b1(0); pi.flush(); run(2000); }
static bool only_trace = false; static const char *skip = nullptr;   // --only-trace: just the replay; --skip TEXT: leave out tests with it in their name
static void test(const char *name, function<void()> f) { if ((only_trace && strncmp(name, "replay", 6)) || (skip && strstr(name, skip))) return; int f0 = fails, c0 = checks; double t = now; f(); printf("%-5s %-58s %4d checks %8.1f us\n", fails == f0 ? "ok" : "FAIL", name, checks - c0, (now - t) / 1000); }

static void replay(const char *path) {
    // ports.log of the emulator: "time R|W port size value @code", the SERPA/PERIF2 part of a real boot
    FILE *f = fopen(path, "r"); if (!f) { printf("no %s\n", path); fails++; return; }
    struct A { char k; uint32_t p, v; int s; }; vector<A> l; char ln[256]; int rep;
    while (fgets(ln, 256, f)) { double t; char k; unsigned p, v; int s;
        if (sscanf(ln, " ... repeated %d more", &rep) == 1) { if (l.size()) { A x = l.back(); for (int i = 0; i < rep && i < 20; i++) l.push_back(x); } }
        else if (sscanf(ln, "%lf %c %x %d %x", &t, &k, &p, &s, &v) == 5) { if (p < 0x10000 && (p & 0x7F0) == 0x390) l.push_back({k, p, v, s}); else l.push_back({'-', 0, 0, 0}); } }
    fclose(f); vector<A> m; for (auto &x : l) if (x.k != '-') m.push_back(x);
    b.replay = true; double t = now; long n0 = pi.bytes; size_t bad = 0; vector<uint32_t> want; size_t nr = 0;
    for (size_t i = 0; i < m.size();) {                             // writes are batched, a read ends the batch
        bool r = false; uint32_t v = 0;
        for (; i < m.size() && !r && pi.o.size() < 600; i++) { auto &x = m[i]; bool w = x.s == 2;
            if (x.k == 'W') { pi.out(w ? OUT16 : OUT8, x.p, x.v); want.push_back(x.p << 16 | ((x.p & 0x4000) ? x.v & 0xFF : x.v)); }
            else { pi.in(w ? IN16 : IN8, x.p); b.want.push_back(x.v); want.push_back(1u << 31 | x.p); v = w ? x.v : x.v & 0xFF; r = true; nr++; } }
        pi.flush(r ? 8 : 0); if (r) { uint16_t g = pi.get(1)[0]; if (g != v) bad++; }
    }
    run(20000); expect(bad == 0, to_string(bad) + " wrong values read"); expect(b.seen == want, "the board saw other accesses than the firmware made: " + to_string(b.seen.size()) + " / " + to_string(want.size()));
    printf("      %zu accesses (%zu reads): %.1f ms at this SPI clock, %.2f us each, %.1f SPI bytes each\n", m.size(), nr, (now - t) / 1e6, (now - t) / 1000 / m.size(), double(pi.bytes - n0) / m.size());
    b.replay = false;
}

int main(int c, char **v) {
    const char *trace = nullptr; for (int i = 1; i < c; i++) { if (!strcmp(v[i], "--mhz")) sck_half = 500 / atof(v[++i]); else if (!strcmp(v[i], "--delay")) miso_delay = atof(v[++i]); else if (!strcmp(v[i], "--trace")) trace = v[++i]; else if (!strcmp(v[i], "--only-trace")) only_trace = true; else if (!strcmp(v[i], "--skip")) skip = v[++i]; }
    printf("SPI %.1f MHz, answer line %.0f ns late\n", 500 / sck_half, miso_delay); start();
    test("status after reset", [] { expect((pi.status() & 0xF7FF) == 0, "not idle"); });
    test("DSP link: 32-bit words out and back, both DSPs", [] {
        for (int n = 0; n < 2; n++) for (int i = 0; i < 40; i++) { uint32_t w = rng(), r = rng(); b.tx[n].push_back(r);
            pi.out(OUT16, 0x390 + 0x800 * n, w); pi.out(OUT16, 0x392 + 0x800 * n, w >> 16);
            uint32_t g = pi.inp(IN16, 0x390 + 0x800 * n); g |= (uint32_t)pi.inp(IN16, 0x392 + 0x800 * n) << 16;
            expect(g == r, "read " + hx(g >> 16) + hx(g & 0xFFFF)); expect(b.got[n].size() == (size_t)i + 1 && b.got[n].back() == w, "word lost or doubled"); } });
    test("setup RAM: every access counts once (auto-increment)", [] {
        b.ra = 0; for (int i = 0; i < 50; i++) pi.out(OUT16, 0x3392, 0x1100 + i); pi.flush(); run(60000); expect(b.ra == 50, "counter at " + to_string(b.ra));
        b.ra = 0; for (int i = 0; i < 50; i++) pi.in(IN16, 0x3392); pi.flush(); for (int i = 0; i < 50; i++) { uint16_t g = pi.get(1)[0]; expect(g == 0x1100 + i, "RAM " + hx(g)); } expect(b.ra == 50, "read counter"); });
    test("PERIF2: 8-bit registers", [] {
        for (int i = 0; i < 16; i++) pi.out(OUT8, 0x4390 + 0x800 * (i >> 1) + 2 * (i & 1), 0x40 + i); pi.flush(); run(20000);
        for (int i = 0; i < 16; i++) expect(b.perif[i] == 0x40 + i, "register " + to_string(i)); expect(pi.inp(IN8, 0x4390) == 0x35, "key code"); expect(pi.inp(IN8, 0x61) == 0x5A, "other card"); });
    test("16-bit access to a card without IOCS16: two 8-bit cycles", [] {
        b.cs16 = false; uint32_t c0 = b.cyc; pi.out(OUT16, 0x2B92, 0xBEEF); expect(pi.inp(IN16, 0x2B92) == 0xBEEF, "value"); expect(b.cyc - c0 == 4, "cycles"); b.cs16 = true; });
    test("memory: 8-bit screen, 16-bit card", [] {
        for (int i = 0; i < 64; i++) pi.out(WR8, 0xA0000 + i, i * 3); pi.flush(); for (int i = 0; i < 64; i++) pi.in(RD8, 0xA0000 + i); for (int i = 0; i < 64; i++) expect(pi.get(1)[0] == ((i * 3) & 255), "screen byte");
        pi.out(WR16, 0xA0010, 0x1234); expect(pi.inp(RD16, 0xA0010) == 0x1234, "split"); pi.out(WR16, 0xC0010, 0xCAFE); expect(pi.inp(RD16, 0xC0010) == 0xCAFE, "16-bit");
        pi.out(WR8, 0xC0011, 0x77); expect(pi.inp(RD16, 0xC0010) == 0x77FE, "odd byte"); expect(pi.inp(RD8, 0xC0011) == 0x77, "odd byte read"); });
    test("IOCHRDY: a slow card is waited for", [] { for (double t : {150.0, 900.0, 5000.0}) { b.chrdy_ns = t; expect(pi.inp(IN8, 0x4390) == 0x35, "value"); expect(pi.inp(IN16, 0x1390) == 0x313, "status"); } b.chrdy_ns = 0; expect(!(pi.status() >> 15), "false alarm"); });
    test("IOCHRDY stuck: gives up, says so, goes on", [] { b.stuck = true; pi.inp(IN8, 0x4390); b.stuck = false; expect(pi.status() >> 15, "not reported"); expect(!(pi.status() >> 15), "flag stays"); expect(pi.inp(IN8, 0x4390) == 0x35, "dead"); });
    test("IRQ10: key press, seen, read, gone", [] {
        double t0 = now; b.pst = 1; while (!d.p_attn.get<bool>() && now - t0 < 5000) clk(); double lat = now - t0; expect(lat < 100, "late"); expect(pi.status() & 1 << 6, "not in STATUS");
        pi.w16(CLEAR, 1 << 6); pi.flush(); run(1000); expect(!d.p_attn.get<bool>(), "attention stays"); expect(pi.inp(IN8, 0x5B92) == 1, "event"); run(1000);
        b.pst = 8; run(200); expect(d.p_attn.get<bool>(), "second one missed"); pi.w16(CLEAR, 1 << 6); pi.inp(IN8, 0x5B92); });
    test("interrupt lines: each one, and a request taken back", [] {
        for (int i = 0; i < 11; i++) if (i != 6) { b.extra_irq = 1 << i; run(300); expect((pi.status() & 0x7FF) == 1 << i, "line " + to_string(i)); b.extra_irq = 0; run(300); expect((pi.status() & 0x7FF) == 0, "ghost"); } });
    test("DMA channel 6: an 8k FFT, 3744 lines, in bursts", [] {
        for (int align = 0; align < 2; align++) { b.dma_uses_sa1 = align == 0; vector<uint32_t> w; for (int i = 0; i < 3744; i++) w.push_back(rng());
            pi.out(OUT16, 0x1390, 0x28); pi.arm(0x23450, 7488); pi.flush(); run(3000); b.tcs = b.dmaw = 0; b.half = 0; b.tx[1].clear(); b.dma_en = true; size_t k = 0; int gap = 0; double t = now, worst = 0;
            every = [&] { if (gap) gap--; else if (k < w.size() && b.tx[1].size() < 2) { b.tx[1].push_back(w[k++]); gap = rng() % 150; } };
            int polls = 0; uint16_t s; do { double p = now; s = pi.status(); worst = std::max(worst, now - p); polls++; if (now - t > 5e7) break; } while (!(s & 0x2000));
            every = nullptr; double dt = now - t; expect(s & 0x2000, "never finished"); expect(b.tcs == 1, "TC pulses: " + to_string(b.tcs)); expect(b.dmaw == 7488, "cycles " + to_string(b.dmaw)); b.dma_en = false; run(500);
            expect((pi.status() & 0x7FF) == 0, "DMA requests left an interrupt behind"); double t2 = now; pi.w16(FETCH, 7488); pi.flush(7488 * 2 + 4); auto g = pi.get(7488); double df = now - t2; size_t bad = 0;
            for (int i = 0; i < 3744; i++) bad += (g[2 * i] | (uint32_t)g[2 * i + 1] << 16) != w[i]; expect(bad == 0, to_string(bad) + " words wrong"); pi.b1(STOP); pi.flush();
            if (!align) printf("      transfer %.2f ms with random pauses, reading it back %.2f ms, slowest command meanwhile %.1f us\n", dt / 1e6, df / 1e6, worst / 1000); } b.dma_uses_sa1 = true; });
    test("DMA: 64K words, count wraps, other cycles in between", [] {
        pi.out(OUT16, 0x1390, 0x04); pi.arm(0x10000, 0); pi.flush(); run(3000); b.tx[0].clear(); b.half = 0; uint32_t k = 0; b.dma_en = true; b.tcs = 0; every = [&] { while (b.tx[0].size() < 2 && k < 32768) b.tx[0].push_back(k * 0x10001u ^ 0x5A5A0000u), k++; };
        int n = 0; while (!(pi.status() & 0x2000) && n < 20000) { expect(pi.inp(IN8, 0x4390) == 0x35, "I/O during DMA"); n++; } every = nullptr; b.dma_en = false; expect(b.tcs == 1, "TC"); expect(n > 10, "no cycles in between"); size_t bad = 0; uint32_t i = 0;
        for (int part = 0; part < 16; part++) { pi.w16(FETCH, 4096); pi.flush(8196); auto g = pi.get(4096); for (int j = 0; j < 4096; j += 2, i++) bad += (g[j] | (uint32_t)g[j + 1] << 16) != (i * 0x10001u ^ 0x5A5A0000u); } expect(!bad, to_string(bad) + " wrong"); });
    test("answers survive transfers cut short anywhere", [] {
        b.ra = 0; for (int i = 0; i < 64; i++) b.ram[i] = 0xA500 + i * 7; for (int i = 0; i < 60; i++) pi.in(IN16, 0x3392); pi.flush(); vector<uint16_t> g; deque<uint8_t> keep;
        for (int i = 0; i < 60; i++) { for (int k = 0; k < 4; k++) { pi.b1(0); pi.b1(0); pi.flush(0, 1 + rng() % 7); } } for (int i = 0; i < 60; i++) expect(pi.get(1)[0] == 0xA500 + i * 7, "answer " + to_string(i)); expect(b.ra == 60, "accesses"); });
    test("a command cut short does nothing", [] { size_t n = b.got[0].size(); uint32_t c0 = b.cyc; for (int k = 1; k < 5; k++) { pi.out(OUT16, 0x392, 0x1234); pi.o.resize(k); pi.flush(); } run(3000); expect(b.cyc == c0 && b.got[0].size() == n, "it ran"); });
    test("queue overflow is reported", [] { b.chrdy_ns = 15000; for (int i = 0; i < 400; i++) pi.out(OUT16, 0x2B92, i); pi.flush(); run(6e6); b.chrdy_ns = 0; expect(pi.status() & 0x4000, "silent loss"); expect(!(pi.status() & 0x4000), "flag stays"); });
    test("random mix, 3000 accesses", [] {
        b.ra = 0; uint16_t ram[64]; memcpy(ram, b.ram, sizeof ram); int ra = 0; uint8_t vg[256]; memcpy(vg, b.vga, 256); deque<uint16_t> want; auto check = [&] { pi.flush(4); while (want.size()) { uint16_t g = pi.get(1)[0]; expect(g == want.front(), hx(g) + " not " + hx(want.front())); want.pop_front(); } };
        for (int i = 0; i < 3000; i++) { b.chrdy_ns = rng() % 8 ? 0 : rng() % 1500; int q = rng() % 256; uint16_t x = rng();
            switch (rng() % 5) { case 0: pi.out(OUT16, 0x3392, x); ram[ra++ & 63] = x; break; case 1: pi.in(IN16, 0x3392); want.push_back(ram[ra++ & 63]); break; case 2: pi.out(WR8, 0xA0000 + q, x); vg[q] = x; break; case 3: pi.in(RD8, 0xA0000 + q); want.push_back(vg[q]); break; case 4: b.extra_irq = rng() & 0x3BF; }
            if (rng() % 10 == 0) check(); } check(); b.chrdy_ns = 0; b.extra_irq = 0; });
    if (trace) test("replay of the firmware's own accesses", [&] { replay(trace); });
    printf("shortest seen: setup %.0f, strobe %.0f (16-bit) / %.0f (8-bit), recovery %.0f, write data setup %.0f ns; %u bus cycles\n", b.min_setup, b.min_w16, b.min_w8, b.min_rec, b.min_wset, b.cyc);
    printf("%s: %d checks, %d failures\n", fails ? "FAILED" : "ALL RIGHT", checks, fails); return fails != 0;
}
