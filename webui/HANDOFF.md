# Web UI handoff

Where the work stands, for picking it up in a new session. Updated as each part is finished.
How it works: `README.md` here. Why things are the way they are: `../CLAUDE.md`.

**Updated:** 2026-12-22 · **Branch:** `webui-fixes-ai-prompts` (pushed up to the run comparison, not merged into `master`)

## Done
- Commit "webui: safe Stop, live output, AI prompts, and form/save fixes": dry-run tested.

- Device tiles, saved setups (`setups.py`), "Run again" on past runs, "Advanced" folding in the forms:
  tested with dry runs, by script and in the browser.

- Pre-flight check before `all`/`thdn` (`preflight.py`) and one-line results (`headline.py`): tested on the
  old runs' data, on simulated faulty devices and in the browser.

- Run comparison (`../compare.py`, "Compare" in Recent runs): tested on pairs of old DAC, analog and
  selftest runs, on dry-run ADC data, and in the browser.

- One-line results for impulse, FFT, images, J-test and jitter (`headline.py`): checked against the numbers
  the scripts printed on the old runs.

## In progress
- Nothing.

## Not tested on the real UPL
- Everything on this branch. First: run a short `check`, press Stop partway, and confirm on the UPL's
  screen that the generator is muted (`graceful_stop.py` sends the mute).
- Pre-flight: run `thdn` on a good DAC (should say "pre-flight: OK"), then with the volume turned down
  (should stop). The limits come from past runs and may need adjusting.
- `measurements/adc_test.py` has never run live.
- The AI prompts have not been tried with a real AI's reply.

## Suggested next, not decided
- Overlaying more than two runs, or comparing impulse, jitter and filter results.
- One-line results for filter-only and multitone-only runs, which have none.
- `dac_test.analyze_spectrum` assumes the tone is at 997 Hz, but in two old runs the UPL played 1000 Hz, so the
  printed H7-H9 are wrong there. It should find the tone in the spectrum, as `headline.py` does. Why the UPL
  was at 1000 Hz is unknown; check on the next live `fft`.

## Practical
- Python: `%LOCALAPPDATA%\Python\bin\python.exe`. Start with `python -m webui --open`.
- Test POST features from the browser too, not only by script.
