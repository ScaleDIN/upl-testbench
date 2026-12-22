# Web UI handoff

Where the work stands, for picking it up in a new session. Updated as each part is finished.
How it works: `README.md` here. Why things are the way they are: `../CLAUDE.md`.

**Updated:** 2026-12-22 · `master` is the only branch; the update check and plugins are committed but may not be pushed yet (`git status`).
Quick start page: https://scaledin.github.io/upl-testbench/

## Next: try it on the real UPL
Everything below was checked with dry runs, old results and the browser only.
1. **Stop:** run a short `check`, press Stop partway, and confirm on the UPL's screen that the generator
   is muted (`graceful_stop.py` sends the mute). Most important: new users are told to rely on it.
2. **Pre-flight:** run `thdn` on a good DAC (should say "pre-flight: OK"), then with the volume well down
   (should stop). The limits, at the top of `../preflight.py`, come from past runs and may need adjusting.
3. **`plugins/adc/adc_test.py`** has never run live. The user has a Behringer UCA202 to try, both as DAC
   and as ADC.
4. **FFT:** watch for "NOTE the tone is at ...". Two old runs played 1000 Hz with 997 set, cause unknown.
5. **AI prompts:** not tried with a real AI's reply yet. Needs no UPL.

Once Stop and pre-flight are confirmed, remove the "are new" warning from `../docs/index.html`; likewise its
"not yet tried" note on the ADC row.

## Done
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
- **Plugins aren't on GitHub until this is pushed**, so the real list is empty now. After pushing, press "Look on
  GitHub" once: all six should say "installed". A real install from GitHub has not been tried.
- **No release exists yet**, so the check says "no version has been released on GitHub yet". After pushing, make
  release `v1.0`, then press the button once: it should say "You're up to date".

## Small things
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
