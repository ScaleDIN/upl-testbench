#!/usr/bin/env python3
"""adc_test.py - characterize an ADC / audio-interface input with the UPL.

The mirror of dac_test.py. Signal flow:

    UPL analog generator  ->  device analog input  ->  ADC  ->  USB  ->  this PC records  ->  analysis

The UPL is the source (its universal/B1 generator is far cleaner than any consumer ADC, loopback
THD+N -103..-122 dB), and this PC is the analyzer: it records the digitised signal over USB with
sounddevice and does the FFT/THD+N in numpy (the same analyze_tone() as audio_tests.py). So it needs
no UPL analyzer - only the generator.

Wiring (e.g. a Behringer UCA202): UPL generator out -> the device's line input (the UCA202 has RCA
inputs, so XLR->RCA adapters or BNC->RCA, and --unbal either way), USB to this PC.

    python plugins/adc/adc_test.py --port GPIB0::20::INSTR --device <input> check
    python plugins/adc/adc_test.py --port GPIB0::20::INSTR --device <input> --fs 44100,48000 --bits 16 all
    python plugins/adc/adc_test.py --dry-run all              # offline: synthesises the recording

--device is the sounddevice INPUT index (upl's web UI lists them; or `python -m sounddevice`).
First run live on 2026-12-24 (UCA202, 16 bit, GPIB). In Windows, set the recording device to 2 channels.
--dry-run exercises everything offline.
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from upl_capture import connect, DryRunUPL, go_local, reset_upl  # noqa: E402
from report import Run, add_output_args  # noqa: E402
import preflight  # noqa: E402
from audio_tests import analyze_tone  # noqa: E402  (pure-numpy single-tone analysis)

STD_RATES = [44100, 48000, 88200, 96000]


# --------------------------------------------------------------------------- the UPL generator
class Gen:
    """The UPL's analog generator (no analyzer used here)."""
    def __init__(self, upl, bal=True, settle=0.3, vmax=10.0):
        self.u = upl
        self.bal = bal
        self.settle = settle
        self.vmax = vmax
        self.rejected = []

    def _w(self, cmd):
        self.u.write(cmd)
        if cmd == "*CLS":
            return
        self.u.query("*OPC?")
        err = self.u.query("SYST:ERR?")
        if not err.startswith("0,") and (cmd, err) not in self.rejected:
            self.rejected.append((cmd, err))
            print("  REJECTED by the UPL: %s  [%s]" % (cmd, err))

    def reset(self):
        self.rejected += reset_upl(self.u)
        time.sleep(0.5)
        self._w("OUTP:TYPE BAL" if self.bal else "OUTP:TYPE UNB")
        self._w("SOUR:FUNC SIN")
        self._w("SOUR:LOWD OFF")   # standard generator; B1 is sine-only and even cleaner if fitted

    def tone(self, freq, vrms, chan=None):
        v = min(vrms, self.vmax)
        if chan:
            self._w("OUTP:SEL %s" % chan)           # CH1 | CH2 (crosstalk)
        self._w("SOUR:FREQ %g HZ" % freq)
        self._w("SOUR:VOLT %g V" % v)
        time.sleep(self.settle)

    def both(self):
        self._w("OUTP:SEL CH2Is1")      # both outputs, the same signal; the UPL knows no "BOTH"

    def mute(self):
        self._w("SOUR:VOLT 1e-20 V")
        time.sleep(self.settle)


# --------------------------------------------------------------------------- recording
def record(device, fs, secs, channels, bits, dry=False, freq=1000.0):
    """Record `secs` of audio from the input `device`. Returns (x[frames, channels] in +/-1, mode)."""
    if dry:
        return _fake(fs, secs, channels, freq), "dry-run (synthesised)"
    import sounddevice as sd
    frames = int(secs * fs)
    dtype = "int16" if bits == 16 else "int32"
    scale = float(2 ** (15 if bits == 16 else 31))
    mode = "WASAPI exclusive"
    try:
        rec = sd.rec(frames, samplerate=fs, channels=channels, device=device, dtype=dtype,
                     extra_settings=sd.WasapiSettings(exclusive=True))
        sd.wait()
    except Exception:
        rec = sd.rec(frames, samplerate=fs, channels=channels, device=device, dtype=dtype)
        sd.wait()
        mode = "shared mode (may be resampled - results suspect)"
    x = np.asarray(rec, dtype=np.float64) / scale
    trim = int(0.1 * fs)                 # drop the first 100 ms (settling / buffer priming)
    return x[trim:], mode


def _fake(fs, secs, channels, freq):
    n = int(secs * fs)
    t = np.arange(n) / fs
    base = (0.3 * np.sin(2 * np.pi * freq * t)
            + 7e-4 * np.sin(2 * np.pi * 2 * freq * t)
            + 3e-4 * np.sin(2 * np.pi * 3 * freq * t)
            + np.random.normal(0, 2e-5, n))
    cols = [base * (1.0 if c == 0 else 0.985) for c in range(channels)]  # tiny L/R imbalance
    return np.column_stack(cols)


def analyse(x, fs):
    """analyze_tone per channel -> list of result dicts."""
    return [analyze_tone(x[:, c], fs) for c in range(x.shape[1])]


def _fmt(v, d=2, u=""):
    return "n/a" if v is None or (isinstance(v, float) and (v != v)) else ("%.*f%s" % (d, v, u))


# --------------------------------------------------------------------------- measurements
def do_check(gen, args, rep, fs):
    gen.both()
    gen.tone(1000.0, args.vin)
    x, mode = record(args.device, fs, args.dwell, 2, args.bits, args.dry_run, 1000.0)
    rr = analyse(x, fs)
    rows = []
    for c, r in enumerate(rr):
        rows.append(["CH%d" % (c + 1), _fmt(r["level_dBFS"], 2, " dBFS"), _fmt(r["f0_Hz"], 1, " Hz"),
                     _fmt(r["THD_dB"], 1, " dB"), _fmt(r["THDN_dB"], 1, " dB")])
    rep.table(["Channel", "Level", "Frequency", "THD", "THD+N"], rows,
              title="Quick check @ %d Hz (%s)" % (fs, mode))
    rep.csv("check_%d.csv" % fs, ["channel", "level_dBFS", "freq_Hz", "THD_dB", "THDN_dB"],
            [(c + 1, r["level_dBFS"], r["f0_Hz"], r["THD_dB"], r["THDN_dB"]) for c, r in enumerate(rr)])
    for row in rows:
        print("  " + "  ".join(row))
    lv = rr[0]["level_dBFS"]
    if lv > -0.5:
        rep.info("WARNING @ %d" % fs, "input near clipping (%.1f dBFS) - lower --vin" % lv)
    elif lv < -20:
        rep.info("note @ %d" % fs, "input low (%.1f dBFS) - raise --vin for best THD+N" % lv)
    if len(rr) == 2:
        rep.info("L-R balance @ %d Hz" % fs, _fmt(rr[0]["level_dBFS"] - rr[1]["level_dBFS"], 3, " dB"))
    return preflight.adc([r["level_dBFS"] for r in rr], [r["f0_Hz"] for r in rr],
                         [r["THDN_dB"] for r in rr], fs)


def do_fr(gen, args, rep, fs):
    gen.both()
    freqs = np.geomspace(args.start, min(args.stop, fs * 0.45), args.points)
    xs, c1, c2 = [], [], []
    for f in freqs:
        gen.tone(float(f), args.vin)
        x, _ = record(args.device, fs, args.dwell, 2, args.bits, args.dry_run, float(f))
        rr = analyse(x, fs)
        xs.append(float(f)); c1.append(rr[0]["level_dBFS"]); c2.append(rr[1]["level_dBFS"] if len(rr) > 1 else None)
        print("  %8.1f Hz : CH1 %s  CH2 %s" % (f, _fmt(c1[-1], 2), _fmt(c2[-1], 2)))
    ref1 = _nearest(xs, c1, 1000.0)
    ref2 = _nearest(xs, c2, 1000.0)
    n1 = [v - ref1 if v is not None else None for v in c1]
    n2 = [v - ref2 if (v is not None and ref2 is not None) else None for v in c2]
    rep.csv("fr_%d.csv" % fs, ["freq_Hz", "ch1_dB", "ch2_dB"], list(zip(xs, n1, n2)))
    rep.plot("fr_%d" % fs, [("CH1", xs, n1)] + ([("CH2", xs, n2)] if any(v is not None for v in n2) else []),
             xlabel="Frequency (Hz)", ylabel="dB re 1 kHz", logx=True, title="Frequency response @ %d Hz" % fs)


def do_thdn(gen, args, rep, fs):
    gen.both()
    freqs = np.geomspace(args.start, min(args.stop, fs * 0.45), max(8, args.points // 2))
    xs, t1, t2 = [], [], []
    for f in freqs:
        gen.tone(float(f), args.vin)
        x, _ = record(args.device, fs, args.dwell, 2, args.bits, args.dry_run, float(f))
        rr = analyse(x, fs)
        xs.append(float(f)); t1.append(rr[0]["THDN_dB"]); t2.append(rr[1]["THDN_dB"] if len(rr) > 1 else None)
        print("  %8.1f Hz : THD+N CH1 %s  CH2 %s" % (f, _fmt(t1[-1], 1), _fmt(t2[-1], 1)))
    rep.csv("thdn_%d.csv" % fs, ["freq_Hz", "ch1_thdn_dB", "ch2_thdn_dB"], list(zip(xs, t1, t2)))
    rep.plot("thdn_%d" % fs, [("CH1", xs, t1)] + ([("CH2", xs, t2)] if any(v is not None for v in t2) else []),
             xlabel="Frequency (Hz)", ylabel="THD+N (dB)", logx=True, title="THD+N vs frequency @ %d Hz" % fs)


def do_noise(gen, args, rep, fs):
    gen.mute()
    x, mode = record(args.device, fs, max(1.0, args.dwell * 2), 2, args.bits, args.dry_run, 0.0)
    rows, raw = [], []
    for c in range(x.shape[1]):
        ch = x[:, c] - np.mean(x[:, c])
        rms = float(np.sqrt(np.mean(ch ** 2)))
        dbfs = 20 * np.log10(rms / (1.0 / np.sqrt(2)) + 1e-30)
        rows.append(["CH%d" % (c + 1), _fmt(dbfs, 1, " dBFS"), _fmt(-dbfs, 1, " dB")])
        raw.append((c + 1, dbfs))
        print("  idle noise CH%d : %.1f dBFS" % (c + 1, dbfs))
    rep.csv("noise_%d.csv" % fs, ["channel", "noise_dBFS"], raw)
    rep.table(["Channel", "Idle noise", "Dynamic range (est.)"], rows,
              title="Noise floor @ %d Hz (%s)" % (fs, mode))


def do_fft(gen, args, rep, fs):
    gen.both()
    gen.tone(1000.0, args.vin)
    x, _ = record(args.device, fs, max(0.5, args.dwell), 2, args.bits, args.dry_run, 1000.0)
    ch = x[:, 0] - np.mean(x[:, 0])
    w = np.hanning(len(ch))
    X = np.abs(np.fft.rfft(ch * w))
    fr = np.fft.rfftfreq(len(ch), 1 / fs)
    db = 20 * np.log10(X / (np.max(X) + 1e-30) + 1e-30)
    rep.plot("fft_%d" % fs, [("CH1", list(fr[1:]), list(db[1:]))],
             xlabel="Frequency (Hz)", ylabel="dB re peak", logx=True, title="Spectrum @ %d Hz" % fs)


def _at(y, fs, f):
    """Amplitude of the part of y at f."""
    w = np.hanning(len(y))
    return abs(np.sum((y - np.mean(y)) * w * np.exp(-2j * np.pi * f * np.arange(len(y)) / fs))) * 2 / np.sum(w)


def do_xtalk(gen, args, rep, fs):
    rows, raw = [], []
    for driven, label in ((1, "CH1"), (2, "CH2")):
        gen.tone(1000.0, args.vin, chan="CH%d" % driven)
        x, _ = record(args.device, fs, args.dwell, 2, args.bits, args.dry_run, 1000.0)
        rr = analyse(x, fs)
        if len(rr) < 2:
            rows.append([label, "n/a (mono)"]); continue
        f0 = rr[driven - 1]["f0_Hz"]             # the tone only: the other channel's noise isn't crosstalk
        amp = [_at(x[:, c], fs, f0) for c in (0, 1)]
        db = 20 * np.log10((amp[2 - driven] + 1e-12) / (amp[driven - 1] + 1e-12))
        rows.append(["drive " + label, _fmt(db, 1, " dB")])
        raw.append((driven, db))
        print("  drive %s : other channel %.1f dB" % (label, db))
    gen.both()
    rep.csv("xtalk_%d.csv" % fs, ["driven_channel", "crosstalk_dB"], raw)
    rep.table(["Driven channel", "Crosstalk to the other"], rows, title="Crosstalk @ %d Hz" % fs)


MEAS = {"check": do_check, "fr": do_fr, "thdn": do_thdn, "noise": do_noise, "fft": do_fft, "xtalk": do_xtalk}
ALL = ["check", "fr", "thdn", "noise", "xtalk"]


def _nearest(xs, ys, target):
    best, bv = None, None
    for x, y in zip(xs, ys):
        if y is None:
            continue
        d = abs(x - target)
        if best is None or d < best:
            best, bv = d, y
    return bv


# --------------------------------------------------------------------------- main
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", help="UPL port: a VISA GPIB resource or a COM port (not needed with --dry-run)")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--dry-run", action="store_true", help="no instrument, no recording; synthesise it")
    p.add_argument("--device", type=int, help="sounddevice INPUT index (the ADC under test)")
    p.add_argument("--fs", default="48000", help="comma-separated record sample rates (e.g. 44100,48000)")
    p.add_argument("--bits", type=int, default=24, choices=(16, 24), help="record word length (24 -> int32)")
    p.add_argument("--vin", type=float, default=0.5, help="UPL generator level into the ADC, V rms")
    p.add_argument("--vmax", type=float, default=10.0, help="never drive the input above this, V rms")
    p.add_argument("--unbal", action="store_true", help="unbalanced output, on both the BNC and the XLR sockets (default XLR BAL). Use it for RCA inputs, "
                        "adapters included: balanced, the shared ground leaked one channel into the other at -10 dB")
    p.add_argument("--dwell", type=float, default=0.6, help="seconds recorded per point")
    p.add_argument("--settle", type=float, default=0.3, help="seconds after each generator change")
    p.add_argument("--start", type=float, default=20.0, help="fr/thdn: start frequency")
    p.add_argument("--stop", type=float, default=20000.0, help="fr/thdn: stop frequency")
    p.add_argument("--points", type=int, default=31, help="fr: number of points")
    p.add_argument("--no-reset", action="store_true", help="skip the initial *RST")
    preflight.add_arg(p)
    add_output_args(p, default_label="adc")
    sub = p.add_subparsers(dest="test", required=True)
    for name in MEAS:
        sub.add_parser(name)
    sub.add_parser("all")
    a = p.parse_args()

    if not a.dry_run and a.device is None:
        p.error("--device (the ADC's input index) is required unless --dry-run")
    rates = [int(r) for r in str(a.fs).split(",") if r.strip()]
    tests = ALL if a.test == "all" else [a.test]
    upl = DryRunUPL() if a.dry_run else connect(a.port, a.baud, a.timeout)
    gen = Gen(upl, bal=not a.unbal, settle=a.settle, vmax=a.vmax)

    with Run("adc", label=a.label, outdir=a.outdir, title="ADC test") as rep:
        rep.info("Source", "UPL analog generator, %s output, %g V rms" % ("UNBAL/BNC" if a.unbal else "BAL/XLR", a.vin))
        rep.info("Recorder", "input #%s, %d-bit, rates %s" % (a.device, a.bits, ",".join(map(str, rates))))
        try:
            if not a.no_reset:
                gen.reset()
            go = True
            if a.test in preflight.WHEN:                 # check every rate first
                stops, notes = [], []
                for fs in rates:
                    rep.heading("%d Hz" % fs)
                    s, n = do_check(gen, a, rep, fs)
                    stops += s
                    notes += n
                go = preflight.decide(rep, print, (list(dict.fromkeys(stops)), list(dict.fromkeys(notes))), a)
                tests = [t for t in tests if t != "check"]
            for fs in rates if go else []:
                rep.heading("%d Hz" % fs)
                for t in tests:
                    MEAS[t](gen, a, rep, fs)
        finally:                                         # never leave a tone on the device
            gen.mute()
            if gen.rejected:
                rep.heading("Commands the UPL rejected")
                rep.table(["command", "error"], gen.rejected)
            go_local(upl)
            upl.close()
    if rep.status == "stopped":
        sys.exit(preflight.EXIT)


if __name__ == "__main__":
    main()
