// The logic analyzer (analyzer.v) listening to the simulated ISA bus of ../tb.cpp, as a library for analyzer.py --sim and test.py.
// The bus side (a Pi with isa_bridge.v, and the Digital Board) runs as a thread of its own that takes turns with the caller:
// simulated time only passes during ana_xfer() and ana_wait().
#define main tb_main
#include "../tb.cpp"
#undef main
#define cxxrtl_design ana_design
#define cxxrtl_design_create ana_design_create
#include "../build/analyzer.cc"
#undef cxxrtl_design
#undef cxxrtl_design_create
#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

static ana_design::p_analyzer__sim a;
struct Cycle { double t0, t1; uint32_t lines, pad; }; struct Event { double t; uint32_t lines, pad; };
static vector<Cycle> cycles; static vector<Event> events; static int map_[28]; static uint32_t strobes, watch; static bool truth = false; static int ramfails = 0;

// ---- the lines, by number: 0-15 SD, 16-39 SA/LA 0-23, then these
enum { IOR = 40, IOW, SMEMR, SMEMW, IOCS16, MEMCS16, IOCHRDY, AEN, BALE, TC, BCLK, SBHE, REFRESH, RESETDRV, DACK6, DRQ6, IRQ3, IRQ9 };
static uint32_t bus() {
    bool rd_ = !d.p_ior__n.get<bool>() || !d.p_memr__n.get<bool>(); uint64_t v = d.p_d__oe.get<bool>() ? d.p_d__out.get<uint16_t>() : rd_ ? d.p_d__in.get<uint16_t>() : 0xFFFF;
    uint32_t ad = d.p_a.get<uint32_t>(), q = d.p_irq.get<uint32_t>(); bool low = ad < 1 << 20; v |= (uint64_t)ad << 16;
    auto s = [&](int n, bool x) { v |= (uint64_t)x << n; };
    s(IOR, d.p_ior__n.get<bool>()); s(IOW, d.p_iow__n.get<bool>()); s(SMEMR, d.p_memr__n.get<bool>() || !low); s(SMEMW, d.p_memw__n.get<bool>() || !low);
    s(IOCS16, d.p_iocs16__n.get<bool>()); s(MEMCS16, d.p_memcs16__n.get<bool>()); s(IOCHRDY, d.p_iochrdy.get<bool>()); s(AEN, d.p_aen.get<bool>()); s(BALE, d.p_bale.get<bool>()); s(TC, d.p_tc.get<bool>());
    s(BCLK, d.p_bclk.get<bool>()); s(SBHE, d.p_sbhe__n.get<bool>()); s(REFRESH, 1); s(RESETDRV, d.p_resetdrv.get<bool>()); s(DACK6, d.p_dack6__n.get<bool>()); s(DRQ6, b.intpin); s(IRQ3, q & 1); s(IRQ9, q >> 5 & 1);
    uint32_t r = 0; for (int k = 0; k < 28; k++) r |= (uint32_t)(v >> map_[k] & 1) << k; return r;
}

// ---- wires: 470 ohm, ribbon and level shifter, each line a little different; and a glitch now and then on the strobes
static double late[28]; static deque<pair<double, bool>> wires_[28]; static uint32_t seen = 0, raw = 0; static mt19937 r2(7); static double glitches = 0;
static double period = 10.0007, edge_a = 3.3; static bool sync_ = false;

// ---- the SRAM: K6R4016V1D-10, with time for the FPGA's pins
struct Ram2 {
    vector<uint16_t> m = vector<uint16_t>(1 << 18, 0xEEEE); uint32_t pa = 0; uint16_t pd = 0; bool pwe = false, poe = false, pdr = false; double ta = 0, tw = 0, to = 0, tr = -1e9;
    void bad(const char *s) { if (++ramfails < 9) printf("   SRAM: %s at %.0f ns\n", s, edge_a); }
    void step(double t) {
        uint32_t ad = a.p_ram__a.get<uint32_t>(); uint16_t dv = a.p_ram__d.get<uint16_t>(); bool we = !a.p_ram__we__n.get<bool>(), oe = !a.p_ram__oe__n.get<bool>(), dr = a.p_ram__drive.get<bool>();
        if (ad != pa || dv != pd || dr != pdr) { if (we || (pwe && !we)) bad("address or data moved during a write"); if (t - tr < 4) bad("hold after a write"); ta = t; }
        if (we && !pwe) { tw = t; if (t - ta < 4) bad("setup before a write"); if (!dr) bad("write without data"); }
        if (!we && pwe) { if (t - tw < 9) bad("write pulse"); m[pa] = pd; tr = t; }
        if (oe && dr) bad("bus fight"); if (oe && !poe) to = t;
        pa = ad; pd = dv; pwe = we; poe = oe; pdr = dr; a.p_ram__q.set<uint16_t>(oe && t - ta >= 17 && t - to >= 12 ? m[ad] : 0xDEAD);
    }
} r2m;

// ---- the Pi's SPI, driven by time
static const uint8_t *fo; static uint8_t *fi; static int fn = 0; static double half2 = 25, miso_late = 20; static deque<pair<double, bool>> mh;
static int bit_ = -1; static bool sck_hi = false; static double te = 0, wait_until = 0; static bool busy = false;
static void spi(double t) {
    while (busy && te <= t) {
        if (bit_ < 0) { a.p_cs__n.set<bool>(false); bit_ = 0; te += 200; sck_hi = false; a.p_mosi.set<bool>(fn && fo[0] >> 7 & 1); continue; }
        if (bit_ == fn * 8 + 1) { a.p_cs__n.set<bool>(true); te += 1000; bit_++; continue; }
        if (bit_ > fn * 8) { busy = false; break; }
        if (!sck_hi) {
            if (bit_ == fn * 8) { bit_++; te += half2; continue; }
            bool v = false; for (auto &x : mh) if (x.first <= te - miso_late) v = x.second;
            fi[bit_ / 8] = fi[bit_ / 8] << 1 | v; a.p_sck.set<bool>(true); sck_hi = true;
        } else { a.p_sck.set<bool>(false); sck_hi = false; bit_++; if (bit_ < fn * 8) a.p_mosi.set<bool>(fo[bit_ / 8] >> (7 - bit_ % 8) & 1); }
        te += half2;
    }
}

// ---- turns
static mutex mx; static condition_variable cv; static int turn = 0; static bool quit_ = false, go_ = false, finished = false; static thread th; static int result = 0;
static void hand(int to) { unique_lock<mutex> l(mx); turn = to; cv.notify_all(); int me = 1 - to; cv.wait(l, [&] { return turn == me; }); }

static uint32_t pstro = 0, plines = 0; static double tstart = 0; static bool active = false, first_ = true;
static void on_bus() {
    uint32_t v = bus();
    if (v != raw || first_) {
        for (int k = 0; k < 28; k++) if (first_ || (v ^ raw) >> k & 1) wires_[k].push_back({now + late[k], v >> k & 1});
        if (truth) {
            bool st = (~v & strobes) != 0, was = (~raw & strobes) != 0;
            if (st && !was) { tstart = now; active = true; } if (!st && was && active) { cycles.push_back({tstart, now, raw, 0}); active = false; }
            if ((v ^ raw) & watch) events.push_back({now, v, 0});
        }
        raw = v; first_ = false;
    }
    while (edge_a <= now) {
        for (int k = 0; k < 28; k++) while (!wires_[k].empty() && wires_[k].front().first <= edge_a) { bool x = wires_[k].front().second; if (edge_a - wires_[k].front().first < 0.3 && r2() & 1) break; seen = (seen & ~(1u << k)) | (uint32_t)x << k; wires_[k].pop_front(); }
        uint32_t in = seen; if (glitches > 0 && r2() % 100000 < glitches) in ^= strobes & (1u << (r2() % 28));
        spi(edge_a); a.p_in.set<uint32_t>(in);
        a.p_clk.set<bool>(true); a.step(); a.step(); /* outputs lag one step */ r2m.step(edge_a); mh.push_back({edge_a, a.p_miso.get<bool>()}); if (mh.size() > 30) mh.pop_front();
        a.p_clk.set<bool>(false); a.step(); a.step(); r2m.step(edge_a + period / 2); edge_a += period;
    }
    if (!busy && now >= wait_until && !quit_) hand(0);
}
static vector<string> args_;
static void body() {
    { unique_lock<mutex> l(mx); cv.wait(l, [&] { return turn == 1; }); }
    d.p_rst.set<bool>(true); d.p_cs__n.set<bool>(true); d.p_iochrdy.set<bool>(true); probe = on_bus; while (!go_ && !quit_) clk();
    if (!quit_) { vector<char *> v; static char nm[] = "tb"; v.push_back(nm); for (auto &s : args_) v.push_back(&s[0]); result = tb_main(v.size(), v.data()); fflush(stdout); }
    finished = true; while (!quit_) clk();
}

API void ana_open(const int *m, uint32_t strobe_lines, uint32_t watch_lines, double mhz, double miso_delay, double skew, double glitch, const char *args) {
    memcpy(map_, m, sizeof map_); strobes = strobe_lines; watch = watch_lines; half2 = 500 / mhz; miso_late = miso_delay; glitches = glitch; setvbuf(stdout, nullptr, _IONBF, 0);
    for (int k = 0; k < 28; k++) late[k] = 14 + skew * (r2() % 1000 / 500.0 - 1);
    string s = args; size_t p; while (s.size()) { p = s.find('\n'); args_.push_back(s.substr(0, p)); s = p == string::npos ? "" : s.substr(p + 1); }
    a.p_cs__n.set<bool>(true); th = thread(body);
}
API void ana_go() { go_ = true; truth = true; }                           // the bus gets busy
API void ana_wait(double ns) { wait_until = now + ns; hand(1); }
API void ana_xfer(const uint8_t *o, uint8_t *i, int n) { fo = o; fi = i; fn = n; memset(i, 0, n); bit_ = -1; te = edge_a; busy = true; hand(1); }
API int ana_finished() { return finished; }
API int ana_result() { return result * 1000 + ramfails; }
API double ana_time() { return now; }
API int ana_cycles(const Cycle **p) { *p = cycles.data(); return cycles.size(); }
API int ana_events(const Event **p) { *p = events.data(); return events.size(); }
API double ana_late(int k) { return late[k]; }
API void ana_close() { quit_ = true; { unique_lock<mutex> l(mx); turn = 1; cv.notify_all(); } th.join(); }
