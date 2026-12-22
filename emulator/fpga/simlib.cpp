// The simulated FPGA and ISA bus of tb.cpp as a library, for upl_emu.py --fpga sim. Accesses that arrive on the
// bus go to Python (the fake UPL hardware of uplhw.py). The timing checks of tb.cpp stay on.
#define main tb_main
#include "tb.cpp"
#undef main
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
API void sim_open(int (*in)(int, int), void (*out)(int, int, int), int (*dma)(), uint32_t *lines, double mhz, double delay) {
    b.ext = true; b.xin = in; b.xout = out; b.xdma = dma; b.xlines = lines; sck_half = 500 / mhz; miso_delay = delay;
    d.p_rst.set<bool>(true); d.p_cs__n.set<bool>(true); d.p_iochrdy.set<bool>(true); run(200); d.p_rst.set<bool>(false); run(100);
}
API void sim_xfer(const uint8_t *o, uint8_t *i, int n) { auto r = xfer(vector<uint8_t>(o, o + n)); memcpy(i, r.data(), n); }
API void sim_run(double ns) { run(ns); }
API int sim_attn() { return d.p_attn.get<bool>(); }
API int sim_fails() { return fails; }
API double sim_time() { return now; }
API uint32_t sim_cycles() { return b.cyc; }
