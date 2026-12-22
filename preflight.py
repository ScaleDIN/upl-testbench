"""
preflight.py - is it worth starting a long test? Used by dac_test, analog_test and adc_test.

Before `all` and `thdn` those scripts run `check` plus one THD+N reading, and stop if the result means
the rest would be wasted: no signal, a DAC that isn't locked, a volume control left down, one channel
missing, a badly distorted signal, or a large DC voltage on the output. --no-preflight skips the
decision (not the measurement), for a device that really is like that.

The functions here only judge numbers; they send nothing. Each returns (stops, notes): reasons not to
start, and things worth knowing that don't stop the run.
"""
import math

EXIT = 3                    # exit code of a run the pre-flight stopped (webui/server.py knows it)
WHEN = ("all", "thdn")      # the tests that get a pre-flight

LOW_FS_V = 0.3              # a DAC below this at 0 dBFS: volume down (the laptop's was 0.09 V, 2026-09-25)
THDN_MAX = -40.0            # 1 %: clipping, or a broken signal (the Apple dongle read -13 dB)
DEAD_DB = 20.0              # one channel this far below the other
DC_STOP, DC_NOTE = 0.1, 0.01    # V; an unlocked DAC here put out 2.5 V
LR_NOTE = 0.5               # dB
MIN_GAIN = -30.0            # dB, analog device


def add_arg(p):
    p.add_argument("--no-preflight", action="store_true",
                   help="all/thdn: start even if the quick level and signal check finds a problem")


def _khz(rates):
    return ", ".join("%g" % (r / 1000) for r in rates) + " kHz"


def _v(v):
    return "%.0f mV" % (v * 1000) if abs(v) < 0.1 else "%.2f V" % v


def _pair(l, r, names=("left", "right")):
    """Faults that show from comparing the channels. l, r in volts (or any linear unit)."""
    if not l and not r:
        return [], []
    if not l or not r or abs(20 * math.log10(l / r)) > DEAD_DB:
        return ["The %s channel is missing or far too quiet: check its cable."
                % (names[0] if (l or 0) < (r or 0) else names[1])], []
    d = 20 * math.log10(l / r)
    return [], (["The channels differ by %.1f dB." % abs(d)] if abs(d) > LR_NOTE else [])


def _dc(vals):
    worst = max((abs(v) for v in vals if v is not None), default=0)
    if worst > DC_STOP:
        return ["%s DC on the output: disconnect any amplifier or headphones." % _v(worst)], []
    return [], (["%s DC on the output." % _v(worst)] if worst > DC_NOTE else [])


def _distorted(vals, hint):
    worst = max((v for v in vals if v is not None), default=None)
    if worst is not None and worst > THDN_MAX:
        return ["THD+N is only %.0f dB (%.0f %%): %s" % (worst, 100 * 10 ** (worst / 20), hint)]
    return []


def dac(rows, thdn, source, volume_set=False):
    """rows: t_check's rows, one per sample rate. thdn: {fs: (L, R) dB at -1 dBFS}."""
    stops, notes = [], []
    good = [r for r in rows if r[1]]
    bad = [r for r in rows if not r[1]]
    if bad:
        quiet = [r[0] for r in bad if max(r[3] or 0, r[4] or 0) < 1.2e-3]
        odd = [r for r in bad if r[0] not in quiet]
        if quiet:
            stops.append("No signal at %s: check the cables, %s." % (
                _khz(quiet), "the audio device and its volume" if source == "pc" else
                "the DAC's input selection, and that it accepts this rate"))
        if odd:
            got = odd[0][2]
            stops.append("The tone is wrong at %s: 997 Hz was sent, %s came back. The DAC isn't locked "
                         "or its clock is unstable." % (_khz([r[0] for r in odd]),
                                                       "%.0f Hz" % got if got else "no clear tone"))
        if good:
            stops.append("It works at %s, so you can also leave the other rates out."
                         % _khz([r[0] for r in good]))
    if good:
        s, n = _pair(good[0][3], good[0][4])
        stops += s
        notes += n
        level = max(max(r[3] or 0, r[4] or 0) for r in good)
        if level < LOW_FS_V and not volume_set:
            stops.append("Only %s at full scale, so noise and distortion would read far too high. Turn the "
                         "volume up%s." % (_v(level), " (Windows volume to 100 %)" if source == "pc" else ""))
        stops += _distorted([v for r in good for v in thdn.get(r[0], ())],
                            "the output is clipping or the signal is broken.")
    s, n = _dc([v for r in rows for v in (r[6], r[7])])
    return stops + s, notes + n


def analog(row, thdn, vin, mono=False):
    """row: t_check's row. thdn: (L, R) dB at vin."""
    _, ok, _, v1, v2, g1, g2, _, d1, d2 = row[:10]
    stops, notes = [], []
    if not ok:
        stops.append("No signal comes back: check the cables, the device's power, input selection and "
                     "volume.")
    else:
        if not mono:
            stops, notes = _pair(v1, v2)
        gain = max(g for g in (g1, g2) if g is not None)
        if gain < MIN_GAIN:
            stops.append("The device turns the signal down by %.0f dB: turn its volume up." % -gain)
        stops += _distorted(thdn, "it is clipping or nearly all noise. %s V in may be the wrong level "
                                  "for this input." % ("%g" % vin))
    s, n = _dc([d1] if mono else [d1, d2])
    return stops + s, notes + n


def adc(levels, freqs, thdn, fs):
    """levels: dBFS per channel; freqs: Hz found (1 kHz sent); thdn: dB."""
    top = max(levels)
    if top < -60 or not any(abs(f - 1000) < 10 for f in freqs):
        return ["No 1 kHz tone recorded at %s (%.0f dBFS): check the cable, that this is the right input, "
                "and its gain." % (_khz([fs]), top)], []
    stops, notes = [], []
    if len(levels) == 2:
        stops, notes = _pair(*[10 ** (v / 20) for v in levels], names=("first", "second"))
    if top > -0.5:
        stops.append("The input is clipping at %s: lower --vin or the input gain." % _khz([fs]))
    elif top < -40:
        stops.append("The recording is very quiet at %s (%.0f dBFS): raise --vin or the input gain."
                     % (_khz([fs]), top))
    elif top < -20:
        notes.append("The recording is quiet (%.0f dBFS); more level would lower the noise figures." % top)
    heard = [t for t, v in zip(thdn, levels) if v > top - DEAD_DB]      # not a missing channel's noise
    return stops + _distorted(heard, "the input is clipping or the recording is broken."), notes


def decide(rep, log, result, args):
    """Report the verdict. True = go on. A dry run's readings are made up, so it always goes on."""
    stops, notes = result
    if args.dry_run:
        log("\n# pre-flight: skipped in a dry run (nothing was measured)")
        return True
    for n in notes:
        log("# pre-flight note: " + n)
        rep.note("Pre-flight check: " + n)
    if not stops:
        log("# pre-flight: OK, going on")
        return True
    for s in stops:
        log("# pre-flight: " + s)
    if args.no_preflight:
        log("# pre-flight: going on anyway (--no-preflight)")
        for s in stops:
            rep.note("Pre-flight check: " + s, warn=True)
        return True
    log("# pre-flight: stopped before the long test. Fix this, or add --no-preflight to run it anyway.")
    rep.stop(stops)
    return False
