# Web UI handoff

Where the work stands, for picking it up in a new session. Updated as each part is finished.
How it works: `README.md` here. Why things are the way they are: `../CLAUDE.md`.

**Updated:** 2026-12-22 · Everything is on `master` (the only branch) and on GitHub.
Quick start page: https://scaledin.github.io/upl-testbench/

## Next: try it on the real UPL
Everything below was checked with dry runs, old results and the browser only.
1. **Stop:** run a short `check`, press Stop partway, and confirm on the UPL's screen that the generator
   is muted (`graceful_stop.py` sends the mute). Most important: new users are told to rely on it.
2. **Pre-flight:** run `thdn` on a good DAC (should say "pre-flight: OK"), then with the volume well down
   (should stop). The limits, at the top of `../preflight.py`, come from past runs and may need adjusting.
3. **`measurements/adc_test.py`** has never run live. The user has a Behringer UCA202 to try, both as DAC
   and as ADC.
4. **FFT:** watch for "NOTE the tone is at ...". Two old runs played 1000 Hz with 997 set, cause unknown.
5. **AI prompts:** not tried with a real AI's reply yet. Needs no UPL.

Once Stop and pre-flight are confirmed, remove the "are new" warning from `../docs/index.html`; likewise its
"not yet tried" note on the ADC row.

## Done (pull request 1, merged 2026-12-22)
- Safe Stop, live output, answer box, AI prompts, form and save fixes.
- Device tiles, saved setups (`setups.py`), "Run again", "Advanced" folding.
- Pre-flight check (`../preflight.py`) before `all` and `thdn`.
- One-line results (`../headline.py`) for every DAC, analog and ADC test, checked against the printed results.
  Old rog14 multitone figure (-57.8 dBc) was a script artifact; the line gives -83.
- Run comparison (`../compare.py`).
- Quick start (`../docs/`), published by GitHub Pages from `master`, `/docs`. A push updates it.
- `../requirements.txt`, MIT `../LICENSE`, and automatic checks (`../tools/checks.py`), run by GitHub on each push.

## In progress
- Nothing.

## Ideas, not decided
- Faster `fr`: send only the sweep settings that changed (each takes the UPL 2-3 s). Needs live testing.
- Compare more than two runs, or impulse, jitter and filter results.
- An installer (PyInstaller + Inno Setup, like the hub): on hold.

## Practical
- Python: `%LOCALAPPDATA%\Python\bin\python.exe`. Start with `python -m webui --open`.
- Before pushing: `python tools/checks.py` (about 10 s). The repo is public: no serial number, names or local
  paths in commits.
- Test POST features from the browser too, not only by script.
