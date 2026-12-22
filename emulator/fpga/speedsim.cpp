// speedtest.v as a library, so that speedtest.py --sim can be tried without hardware.
#include "build/speed.cc"
#include <deque>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
static cxxrtl_design::p_speedtest__sim d; static double now = 0, half, late; static std::deque<std::pair<double, bool>> h;
static void until(double t) { while (now + 10 <= t) { d.p_clk.set<bool>(false); d.step(); d.p_clk.set<bool>(true); d.step(); d.step(); /* the output lags one step */ now += 10; h.push_back({now, d.p_miso.get<bool>()}); if (h.size() > 40) h.pop_front(); } }
API void sim_speed(double mhz, double delay) { half = 500 / mhz; late = delay; }
API void sim_open() { d.p_cs__n.set<bool>(true); d.p_rst.set<bool>(true); until(now + 200); d.p_rst.set<bool>(false); until(now + 200); }
API void sim_xfer(const unsigned char *o, unsigned char *in, int n) {
    d.p_cs__n.set<bool>(false); until(now + 150); double t = now;
    for (int i = 0; i < n; i++) { int v = 0; for (int k = 7; k >= 0; k--) {
        d.p_mosi.set<bool>(o[i] >> k & 1); t += half; until(t); bool b = false; for (auto &x : h) if (x.first <= t - late) b = x.second; v = v << 1 | b;
        d.p_sck.set<bool>(true); t += half; until(t); d.p_sck.set<bool>(false); } in[i] = v; }
    until(now + 60); d.p_cs__n.set<bool>(true); until(now + 150);
}
API int sim_attn() { return d.p_attn.get<bool>(); }
API double sim_time() { return now; }
