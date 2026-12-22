/* Block hook: stops the CPU after every LIMIT code blocks, from inside the emulation.
   (Stopping it from a second thread corrupts unicorn's state, seen 2026-12-22.)
   gcc -O2 -shared -fPIC -o slicer.dll (Linux: slicer.so) slicer.c   (upl_emu.py builds it when missing) */
#include <stdint.h>
#ifndef _WIN32
#define __declspec(x)
#endif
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

/* Interrupts.  One whose handler is firmware code is delivered right here, without leaving the emulation; one whose
   vector still points at our own stubs (segment stub_seg: DOS, BIOS) is delivered too, then the CPU stops so that
   upl_emu.py can do the work in Python. */
__declspec(dllexport) int (*rread)(void *, int, void *) = 0;
__declspec(dllexport) int (*rwrite)(void *, int, const void *) = 0;
__declspec(dllexport) int (*mread)(void *, uint64_t, void *, uint64_t) = 0;
__declspec(dllexport) int (*mwrite)(void *, uint64_t, const void *, uint64_t) = 0;
__declspec(dllexport) int r_ip, r_cs, r_ss, r_sp, r_fl;       /* unicorn's register numbers */
__declspec(dllexport) uint32_t stub_seg = 0xF000;
__declspec(dllexport) int stopped = -1, failed = 0;           /* interrupt that stopped the CPU; a memory error here */
__declspec(dllexport) uint64_t counts[256];
__declspec(dllexport) uint32_t get(void *uc, int id) { uint32_t v = 0; rread(uc, id, &v); return v; }
__declspec(dllexport) void set(void *uc, int id, uint32_t v) { rwrite(uc, id, &v); }
/* What the CPU does for INT n in real mode; returns the handler's segment. */
__declspec(dllexport) uint32_t deliver(void *uc, uint32_t n) {
    uint32_t fl = get(uc, r_fl), sp = get(uc, r_sp), ss = get(uc, r_ss) << 4;
    uint16_t f[3] = {(uint16_t)get(uc, r_ip), (uint16_t)get(uc, r_cs), (uint16_t)fl}, v[2] = {0, 0};
    for (int i = 2; i >= 0; i--) { sp = (sp - 2) & 0xFFFF; failed |= mwrite(uc, ss + sp, &f[i], 2); }
    failed |= mread(uc, n * 4, v, 4);
    set(uc, r_sp, sp); set(uc, r_fl, fl & ~0x300u); set(uc, r_cs, v[1]); set(uc, r_ip, v[0]);
    return v[1];
}
__declspec(dllexport) void on_intr(void *uc, uint32_t n, void *user) {
    counts[n & 255]++;
    if (deliver(uc, n & 255) == stub_seg || failed) { stopped = n; stop(uc); }
}
