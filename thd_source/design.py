#!/usr/bin/env python3
"""Calculations behind the THD source: a passive 1 kHz filter (box A) and a twin-T notch (box B).

    python thd_source/design.py            print the numbers used in README.md
    python thd_source/design.py --plot     also write response.png next to this file

Plain linear circuit analysis (nodal, with the coils' magnetic coupling). It says how much of the
generator's harmonics get through; it can't say how linear the real parts are.
"""
import argparse
import os
import numpy as np

F0 = 1008.0                 # Hz; harmonics 2...5 stay >= 10 Hz away from multiples of 50 Hz
KT4 = 4 * 1.380649e-23 * 295
RA, CA = 200e3, 60e-12      # UPL analyzer input, pin 2 to pin 3 (2 x 100k || 120p in series)

A = dict(Rg=10.0, R1=440.0, R2=1000.0, L1=10e-3, L2=10e-3, C1=2.47e-6, C2=2.47e-6,
         r1=3.0, r2=3.0, esr=0.02, k=0.0)
B = dict(Ra=1580.0, Rb=1580.0, Rs=790.0, Ca=100e-9, Cb=100e-9, Cs=200e-9)


def solve(f, a=None, b=None, rg=10.0):
    """Response at one frequency. a = box A values or None, b = box B values or None.
    Returns (output/EMF, impedance the generator sees including its own, output noise V/rtHz)."""
    w = 2j * np.pi * f
    idx = {}
    n = lambda name: idx.setdefault(name, len(idx))
    parts = []                                     # (node, node, admittance, resistive?)
    add = lambda p, q, y, noisy=False: parts.append((p, q, y, noisy))
    src = 'in'
    add('emf', 'in', 1 / (a['Rg'] if a else rg), True)
    out = 'in'
    if a:
        add('in', 't1', 1 / a['R1'], True)
        add('t1', 't2', 1 / a['R2'], True)
        for t, c in (('t1', a['C1']), ('t2', a['C2'])):
            add(t, None, 1 / (a['esr'] + 1 / (w * c)))
        out = 't2'
    if b:
        add(out, 'p', 1 / b['Ra'], True); add('p', 'o', 1 / b['Rb'], True); add('p', None, w * b['Cs'])
        add(out, 'q', w * b['Ca']); add('q', 'o', w * b['Cb']); add('q', None, 1 / b['Rs'], True)
        out = 'o'
    add(out, None, 1 / RA + w * CA)
    for p, q, *_ in parts:
        for x in (p, q):
            if x and x != 'emf':
                n(x)
    Y = np.zeros((len(idx),) * 2, complex)
    I = np.zeros(len(idx), complex)
    for p, q, y, _ in parts:
        for x, o in ((p, q), (q, p)):
            if x is None or x == 'emf':
                continue
            Y[idx[x], idx[x]] += y
            if o == 'emf':
                I[idx[x]] += y
            elif o is not None:
                Y[idx[x], idx[o]] -= y
    if a:                                          # the two coils, with mutual inductance
        m = a['k'] * np.sqrt(a['L1'] * a['L2'])
        yl = np.linalg.inv([[a['r1'] + w * a['L1'], w * m], [w * m, a['r2'] + w * a['L2']]])
        t = [idx['t1'], idx['t2']]
        Y[np.ix_(t, t)] += yl
    Z = np.linalg.inv(Y)
    v = Z @ I
    noise = 0.0
    for p, q, y, noisy in parts:
        if noisy:
            zt = (Z[idx[out], idx[p]] if p in idx else 0) - (Z[idx[out], idx[q]] if q in idx else 0)
            noise += KT4 * np.real(y) * abs(zt) ** 2
    if a:                                          # coil resistance
        for t_, r, l in (('t1', a['r1'], a['L1']), ('t2', a['r2'], a['L2'])):
            noise += KT4 * r / abs(r + w * l) ** 2 * abs(Z[idx[out], idx[t_]]) ** 2
    zin = 1 / ((1 - v[idx['in']]) / (a['Rg'] if a else rg))
    return v[idx[out]], zin, np.sqrt(noise)


db = lambda x: 20 * np.log10(abs(x))


def harmonics(a=None, b=None, f=F0, top=9):
    """Level in dB of d2...d<top> relative to the fundamental, all with equal input."""
    h1 = solve(f, a, b)[0]
    return [db(solve(k * f, a, b)[0] / h1) for k in range(2, top + 1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--plot', action='store_true')
    args = ap.parse_args()
    fmt = lambda v: '  '.join(f'd{i + 2} {x:6.1f}' for i, x in enumerate(v))

    print(f'Box A, driven at {F0:.0f} Hz')
    ff = np.linspace(850, 1200, 1401)
    r = np.array([db(solve(f, A)[0]) for f in ff])
    up = ff[r > r.max() - 3]
    print(f'  peak {ff[r.argmax()]:.0f} Hz, -3 dB {up[0]:.0f}...{up[-1]:.0f} Hz')
    h, z, _ = solve(F0, A)
    print(f'  loss {-db(h):.1f} dB; generator sees {abs(z):.0f} ohm at F0, '
          f'min {min(abs(solve(f, A)[1]) for f in np.geomspace(10, 100e3, 600)):.0f} ohm anywhere')
    print('  harmonics:', fmt(harmonics(A)))
    print('  coil resistance 1.5 / 3 / 6 ohm: loss',
          ' / '.join(f'{-db(solve(F0, dict(A, r1=x, r2=x))[0]):.1f}' for x in (1.5, 3, 6)), 'dB')
    for k in (0.003, 0.01, 0.03):
        print(f'  coils coupled by {k:.3f}:', fmt(harmonics(dict(A, k=k))[:4]), '| -k:', fmt(harmonics(dict(A, k=-k))[:4]))
    fn = np.geomspace(20, 21900, 4000)
    nd = np.array([solve(f, A)[2] for f in fn])
    print(f'  own noise, 20 Hz...21.9 kHz: {1e6 * np.sqrt(np.trapezoid(nd ** 2, fn)):.2f} uV')

    rng = np.random.default_rng(1)
    for name, tl, tc in (('untrimmed (coils and capacitors 5 %)', .05, .05), ('tanks trimmed to 1 %', .01, .0)):
        d2, d3, loss = [], [], []
        for _ in range(2000):
            t = lambda s: 1 + rng.uniform(-s, s)
            a = dict(A, L1=A['L1'] * t(tl), L2=A['L2'] * t(tl), C1=A['C1'] * t(tc), C2=A['C2'] * t(tc))
            x = harmonics(a, top=3)
            d2.append(x[0]); d3.append(x[1]); loss.append(-db(solve(F0, a)[0]))
        print(f'  {name}: worst d2 {max(d2):.1f}, worst d3 {max(d3):.1f}, loss {min(loss):.1f}...{max(loss):.1f} dB')

    print('\nBox B (twin-T)')
    fs = np.linspace(950, 1070, 1201)

    def notch(b, a=None):
        g = [abs(solve(f, a, b)[0]) for f in fs]
        return fs[int(np.argmin(g))], db(min(g))
    print('  exact parts: null at %.0f Hz' % notch(B)[0])
    dep, pos = [], []
    for _ in range(300):
        b = {k: v * (1 + rng.uniform(-.01, .01)) for k, v in B.items()}
        p, d = notch(b); dep.append(d); pos.append(p)
    print(f'  1 % parts: null {max(dep):.0f} dB or deeper (median {np.median(dep):.0f}), at {min(pos):.0f}...{max(pos):.0f} Hz')
    for name, a in (('from the generator', None), ('after box A', A)):
        ref = solve(F0, a)[0]
        print(f'  {name}: harmonics relative to the un-notched level,',
              '  '.join(f'd{k} {db(solve(k * F0, a, B)[0] / solve(k * F0, a)[0]):5.1f}' for k in range(2, 6)))
    print('  generator sees at least %.0f ohm' % min(abs(solve(f, None, B)[1]) for f in np.geomspace(10, 100e3, 600)))
    nb = np.array([solve(f, None, B)[2] for f in fn])
    print(f'  own noise at 2 / 3 kHz: {1e9 * solve(2016, None, B)[2]:.1f} / {1e9 * solve(3024, None, B)[2]:.1f} nV/rtHz')

    if args.plot:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        f = np.geomspace(100, 22000, 3000)
        fig, ax = plt.subplots(figsize=(8, 4.2), dpi=130)
        ax.semilogx(f, [db(solve(x, A)[0]) for x in f], label='Box A: filter', color='#1f6fb4')
        ax.semilogx(f, [db(solve(x, None, B)[0]) for x in f], label='Box B: notch', color='#c4622d')
        for k in range(1, 6):
            ax.axvline(k * F0, color='#bbb', lw=.7, zorder=0)
            ax.text(k * F0, 2, 'f' if k == 1 else f'd{k}', ha='center', fontsize=8, color='#555')
        ax.set(ylim=(-80, 6), xlim=(100, 22000), xlabel='Frequency / Hz', ylabel='Output re. generator EMF / dB')
        ax.grid(True, which='major', color='#e5e5e5', lw=.6); ax.legend(loc='lower left', frameon=False)
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'response.png')
        fig.tight_layout(); fig.savefig(out); print('\nwrote', out)


if __name__ == '__main__':
    main()
