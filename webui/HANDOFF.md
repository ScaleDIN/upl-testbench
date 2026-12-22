# Web UI handoff

Where the work stands, for picking it up in a new session. Updated as each part is finished.
How it works: `README.md` here. Why things are the way they are: `../CLAUDE.md`.

**Updated:** 2026-12-22 · **Branch:** `webui-fixes-ai-prompts` (not pushed, not merged into `master`)

## Done
- Commit "webui: safe Stop, live output, AI prompts, and form/save fixes": dry-run tested.

- Device tiles, saved setups (`setups.py`), "Run again" on past runs, "Advanced" folding in the forms:
  tested with dry runs, by script and in the browser.

## In progress
- Nothing.

## Not tested on the real UPL
- Everything on this branch. First: run a short `check`, press Stop partway, and confirm on the UPL's
  screen that the generator is muted (`graceful_stop.py` sends the mute).
- `measurements/adc_test.py` has never run live.
- The AI prompts have not been tried with a real AI's reply.

## Suggested next, not decided
- Quick connection and level check before a long run.
- One-line results in the run history for DAC and analog runs (`rep.headline` is never set there), then
  comparing two runs.

## Practical
- Python: `%LOCALAPPDATA%\Python\bin\python.exe`. Start with `python -m webui --open`.
- Test POST features from the browser too, not only by script.
