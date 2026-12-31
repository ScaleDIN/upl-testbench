# Web UI handoff

Where the work stands, for picking it up in a new session. Updated as each part is finished.
How it works: `README.md` here. Why things are the way they are: `../CLAUDE.md`.

**Updated:** 2026-12-31 · `master` is the only branch; everything up to release `v1.1` is on GitHub.
Quick start page: https://scaledin.github.io/upl-testbench/

## The user's UPL right now (2026-12-31, evening)
Two analyzer faults that come and go, details and suspects in `../CLAUDE.md` ("Full test on the real UPL"). Check both channels in the internal loop before trusting a reading:
- **Channel 1:** noise and drift on the ranges below about 1 V (input or range amplifier, sheet 3; not traced).
- **Channel 2:** distortion at low level until it has carried 1.5-3 V (relay K21 first, then K20). While it is bad, compare the 3 V and 10 V ranges and don't raise the level.
Old `dac_test` THD+N and SINAD at every rate after the first are 1.5-2.5 dB too good: rerun the M51 and Elektor ones if they are still used.

## Next: try it on the real UPL
Tried live on 2026-12-24 over GPIB, nothing connected to the front panel, started from the web UI's server:
- **Stop works:** with a 0.5 V sine or polarity signal on, the generator read back as muted (1e-20 V) about 0.4 s after Stop. Three runs, two with a signal on,
  setup saved and restored each time, no UPL errors. Not tried: serial, the digital generator, a stop inside a long sweep.
- **Pre-flight stops `analog_test thdn`** when no signal comes back.
- **Pre-flight with a Behringer UCA202** (USB, 16-bit, 44.1/48k): "OK" at 100 % Windows volume; at 10 % (0.15 V) it stopped and said why.
  As a DAC: 1.24/1.22 V at 0 dBFS, THD+N at -1 dBFS about -81/-79 dB (L/R), dynamic range 94/91 dB A, no commands rejected.
- **ADC test, first live run** (UCA202 line inputs, 16-bit, 44.1/48k, `--unbal --vin 0.9`): works. Fixed on the way: `OUTP:SEL BOTH` was rejected, so after
  the crosstalk test only output 2 stayed on; rejected commands are now reported; THD+N read -600 dB at 20 Hz and 20 kHz (`audio_tests.analyze_tone`);
  crosstalk now measures the tone, not the noise; the guided setup asks for balanced or RCA. Not tried: 24-bit, a balanced input.

Still to try:
0. **Live control over RS-232** (waiting for a cable, 2026-12-31). Over GPIB everything on the page works, except that saving a result and stored curves weren't tried there.
   - **First, in `live.py` `_open()`:** wait (`*OPC?`) between `*RST` and `SOUR:VOLT 1e-20 V`. They go out back to back, and the Prolific adapter can garble a command sent while the UPL is busy
     (`../CLAUDE.md`, "Live bring-up results"). If the mute got lost, `OUTP ON` would put 0.5 V on the outputs. Not seen, only read in the code; over GPIB it can't happen.
   - Cable: full null modem with RTS/CTS crossed (`../README.md`, "Serial cable"). UPL: OPTIONS, Remote via COM2, 115200 8N1, RTS/CTS. Then `python upl_capture.py --port COM2 probe`.
   - Nothing on the generator outputs. `python tools/test_live.py --port COM2`, then the page with Input = its own generator: every tab, Stop during a sweep, Esc, Disconnect.
   - Look for `-113` in the console (doubled letters = the adapter), and how long a spectrum of both channels takes (about 10 kB/s). For a 3-wire cable: `COM2,xon`.
   - Afterwards set Remote via back to IEC for GPIB.
1. **Stop** with the digital generator (`dac_test --source upl`), over serial, and during a long sweep.
2. **FFT:** watch for "NOTE the tone is at ...". Two old runs played 1000 Hz with 997 set, cause unknown.
3. **AI prompts:** not tried with a real AI's reply yet. Needs no UPL.

## Done
- **Every script resets with the outputs off** (2026-12-31, `upl_capture.reset_upl()`), not only Live control and the analog test. Measured on the real outputs the same day, see `../CLAUDE.md`.
- **Leftover filters** (2026-12-31): the UPL keeps a filter per function, so `dac_test` THD+N stayed A-weighted after the first dynamic range test.
  Fixed in `../rig.py`, checked by `../tools/test_filters.py`.
- **Live control page used on the real UPL** (2026-12-31, GPIB; digital output decoded on a scope). Fixed what that showed: blank page before Connect, unlabelled tiles, wrong frequencies after a stopped sweep,
  the inside connection with the digital generator, errors that stayed, and a signal too high for a fixed range (now explained).
- **Live control on the real UPL** (2026-12-31): all analog pages, spectrum and waveform of both channels, the UPL's own sweep, the setup put back. The scope saw no more than the set level.
  Fixed: a filter that was switched off came back after the spectrum or waveform page.
- **Live control** (2026-12-29): meters, spectrum, waveform, response, level sweep, console, stored curves, simulator. See `README.md`.
Up to the automatic checks: pull request 1, merged 2026-12-22. The rest: committed to `master` after it.
- Safe Stop, live output, answer box, AI prompts, form and save fixes.
- Device tiles, saved setups (`setups.py`), "Run again", "Advanced" folding.
- Pre-flight check (`../preflight.py`) before `all` and `thdn`.
- One-line results (`../headline.py`) for every DAC, analog and ADC test, checked against the printed results.
  Old rog14 multitone figure (-57.8 dBc) was a script artifact; the line gives -83.
- Run comparison (`../compare.py`).
- Quick start (`../docs/`), published by GitHub Pages from `master`, `/docs`. A push updates it.
- `../requirements.txt`, MIT `../LICENSE`, and automatic checks (`../tools/checks.py`), run by GitHub on each push.
- Update check (`updates.py`, `ui/updates.js`, `../VERSION`, tested by `../tools/test_updates.py`): compares `VERSION`
  with the latest GitHub release. Button, plus a daily check that is off by default. How to release: `README.md`,
  "Updates".
- **Tests as plugins** (`../plugins/<key>/`, loaded by `../plugin_host.py`; how to write one: `../plugins/README.md`).
  The measuring code they share is `../rig.py`. Checked against the version before: 49 dry runs send the same commands
  in the same order and write the same CSVs; forms, guided answers, one-line results and comparisons are the same.
  Old runs and saved setups that say `measurements/dac_test.py` still work (`plugin_host.current_id`).
- **Plugins from GitHub** (`plugin_store.py`, `ui/plugins.js`, tested by `../tools/test_plugins.py` and in the browser
  against a made-up list). Only this repository is listed.

## In progress
Nothing. Release `v1.1` was made on 2026-12-31 (`v1.0` on 2026-12-22). The plugin list and an install (into a
temporary folder) were tried against the real GitHub.

## Small things
- `analog_test check` prints a polarity (and puts it in the one-line result) even when there is no signal; it means nothing then.
- `analog_test --preserve` mutes the generator again after restoring the setup, so the generator level isn't put back.
- `../docs/webui.jpg` was taken before the plugins: the DCX2496 tile now comes before the ADC one.

## Ideas, not decided
- Plugins from other people's repositories: would need the user to add the address, and a warning.
- Faster `fr`: send only the sweep settings that changed (each takes the UPL 2-3 s). Needs live testing.
- Compare more than two runs, or impulse, jitter and filter results.
- An installer (PyInstaller + Inno Setup, like the hub): on hold.

## Practical
- Python: `%LOCALAPPDATA%\Python\bin\python.exe`. Start with `python -m webui --open`.
- Before pushing: `python tools/checks.py` (under a minute). The repo is public: no serial number, names or local
  paths in commits.
- Test POST features from the browser too, not only by script.
