/* Block hook: stops the CPU after every LIMIT code blocks, from inside the emulation.
   (Stopping it from a second thread corrupts unicorn's state, seen 2026-12-22.)
   gcc -O2 -shared -o slicer.dll slicer.c   (upl_emu.py builds it when missing) */
#include <stdint.h>
__declspec(dllexport) uint64_t blocks = 0;
__declspec(dllexport) uint32_t limit = 3000;
__declspec(dllexport) int (*stop)(void *) = 0;
__declspec(dllexport) int (*regs)(void *, int *, void **, int) = 0;
__declspec(dllexport) uint32_t rsp[4096], rss[4096], rbp[4096], trace_regs = 0;
static uint32_t n = 0;
__declspec(dllexport) uint32_t ring[4096];      /* linear addresses of the last blocks */
__declspec(dllexport) void on_block(void *uc, uint64_t addr, uint32_t size, void *user) {
    if (trace_regs) {                             /* sp, ss, bp of each block: --trace-stack */
        static int id[3] = {47, 49, 6}; uint32_t v[3] = {0, 0, 0}; void *p[3] = {&v[0], &v[1], &v[2]};
        regs(uc, id, p, 3); int k = blocks & 4095; rsp[k] = v[0] & 0xFFFF; rss[k] = v[1] & 0xFFFF; rbp[k] = v[2] & 0xFFFF;
    }
    ring[blocks++ & 4095] = (uint32_t)addr;
    if (++n >= limit) { n = 0; stop(uc); }
}
