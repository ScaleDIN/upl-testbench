# UPL web UI

A local web page for running the UPL test scripts without the command line: pick a test, fill in a
form that is **built automatically from the script's own `argparse`**, press **Run**, watch the
output live, and read the finished report inline. New tests load with no code changes, and a wizard
builds new ones.

Run these in the project's main folder, not in `webui`:

```powershell
python -m pip install -r requirements.txt
python -m webui            # http://localhost:8787/
python -m webui --open     # and open it in a browser
python -m webui --port 8080 --host 0.0.0.0   # reachable from another machine
```

Only one test runs at a time (there is one instrument).

## Connection

The bar at the top is a dropdown of what's actually plugged in, scanned with **⟳ ports**:

- **Serial (COM):** picking a COM port shows the fixed UPL settings — **115200 · 8 data · no
  parity · 1 stop** — and a handshake choice: **RTS/CTS** for a full null-modem cable (the
  standard), or **XON/XOFF** for a 3-wire cable (this just appends `,xon` to the port, which
  `upl_capture` understands).
- **GPIB:** a single **GPIB — address…** entry with an address box (default **20**). VISA lists a
  device at every address when the UPL is in the wrong remote mode, so the UI collapses that to one
  entry rather than 30; discovered resources are listed individually only when there are a few.
- **Enter manually…** for anything else.

**Probe** sends `*IDN?` to confirm the UPL is listening on the chosen port. The choice is
remembered between sessions.

## Live control

**Live control** (top right, or http://localhost:8787/live) is for working the UPL by hand from the PC: set the generator, watch the
result, change something, watch again. Choose **Simulator** to try it without a UPL.

| Page | What it shows |
|---|---|
| **Meters** | level, THD+N, THD, DC and frequency of both channels, against time, with lowest, middle and highest |
| **Spectrum** | FFT of 234 to 3744 lines, zoom 2x to 16x, average and highest; harmonics, hum and highest lines in tables |
| **Waveform** | both channels, 0.1 to 150 ms |
| **Response** | level, gain and THD+N against frequency; -3 dB points |
| **Level sweep** | THD+N and gain against level; the output at 0.1 % and 1 % distortion |
| **UPL** | options, a console for single commands, and every command that was sent |

**Store these** keeps curves to compare with later ones (in this browser). **Save as report** makes a normal results folder in
`results/live/`. Keys: F4 generator, F5 run/stop, F7 single, F8 store, Esc all off.

Good to know:
- Connecting resets the UPL, which sets its generator to 0.5 V. The outputs are switched off meanwhile (`OUTP OFF`), but **that hasn't been measured on a
  real UPL yet**, so connect delicate things afterwards. Its setup is saved
  first and put back on **Disconnect**.
- The generator stays off until you switch it on, and never goes above **Highest level**.
- The UPL belongs to one page at a time: while Live control is connected, tests and **Probe** are refused.
- Measuring stops by itself 2 minutes after the last page was closed. The generator then stays as it was, so switch it off first.
- Close the server with Ctrl-C, not by closing its window: only then is the generator switched off and the setup put back.
- The waveform needs at least 1 mV on input 1. If the signal disappears just as the UPL waits for it, the UPL stops answering: press STOP on it.

How it works: `live.py` has one thread that owns the instrument and sends only settings that changed; `simupl.py` is the simulated UPL; the page is
`ui/live.html`, `live.js`, `plot.js`, `live.css`. Test: `python tools/test_live.py`, also with `--port socket://localhost:5025` for the firmware emulator.
The idea comes from Wim Huyghe's [CMU 200 Control](https://github.com/wimhuyghe/CMU200Control); no code was taken from it.

## Running a USB DAC test

The UPL measures a USB DAC by having **this PC play the test tones into it** (`dac_test.py
--source pc`) while the UPL's analog analyzer reads the DAC's output:

1. Wire the **DAC's analog out → the UPL analyzer input**, and connect the UPL for control (COM or
   GPIB, above). Plug the USB DAC into this PC.
2. Open **DAC test (B29 / USB)**, set **source → pc**, and pick the DAC from the **device**
   dropdown (it lists the PC's WASAPI outputs). Set that output's **Windows volume to 100 %** and
   turn off any "enhancements" — WASAPI exclusive still obeys the endpoint volume.
3. Pick a subcommand — `check` (quick lock/level sanity), `fr`, `thdn`, or `all` — optionally tick
   **aes17** (20 kHz brickwall for ASR-style THD+N), then **Run**. The report opens when it's done.

**DAC one-shot (guided)** does the same with an interactive front end (lists ports + outputs,
probes which sample rates the DAC accepts, then runs `dac_test`), and `--probe-only` just lists
everything. For a DAC with an S/PDIF or AES input instead of USB, leave **source → upl** — the UPL
generates the digital stream itself.

## Start with the device

- **Device tiles** (USB DAC, S/PDIF DAC, preamp, phono stage, ADC, DCX2496, the UPL itself) open the
  guided questions with everything that device implies already answered.
- **Save setup** is on the last guided screen, in every form and on each checked AI step. Saved setups
  appear under the tiles with **Run**, **Edit** and **Delete**. They're kept in `webui/setups.json`.
- **Compare** on a past run, then **Compare with this** on another of the same kind, makes a report of
  the two: settings that differ, the figures with their change, and both runs' graphs overlaid. The older
  run is always the reference. Works for DAC, analog, ADC and selftest runs, old ones included; only what
  both runs measured is compared. Also `python compare.py <run folder> <run folder>`; the reports go to
  `results/compare/`.
- **Run again** on a past run repeats it with the same settings, including runs started from the
  command line. Runs older than the results reports, and scripts since removed, don't offer it.
- The current UPL connection is always used; setups don't store one. Audio devices are stored by name,
  because Windows renumbers them: a setup won't run if its device isn't connected. A past run that
  recorded only a number opens in the form so you can pick the device.
- Long forms show the usual options; the rest are under **Advanced**.

## Plugins

Each kind of test is a plugin in `../plugins/`. **Plugins**, near the bottom of the page, shows the installed ones.
**Look on GitHub** lists those in this project's repository, with **Install** beside the ones you don't have; nothing
is installed until you press it, and not while a test is running. A plugin with a newer version on GitHub gets
**Update**, which keeps the old one in `plugins/.old/`; a copy made with `git clone` is told to use `git pull`. See [`plugins/README.md`](../plugins/README.md).

## Updates

At the bottom of the page: this copy's version, **Check for updates**, and **Check once a day** (off until you tick
it). It compares `VERSION` with the latest release on GitHub. When there's a newer one, the line under the page title
says so and links to what changed and how to update. It never downloads or installs anything, and sends nothing about
the PC, the UPL or your results. The daily check stays quiet when the PC is offline.

**Releasing a version** (maintainer): raise the number in `VERSION`, commit and push, then make a GitHub release with
the same number as its tag (`v1.1`) and what changed as its description. People are told only about releases, not
about every push.

## Before a long test, and afterwards

- **Pre-flight check.** `all` and `thdn` (DAC, analog and ADC tests) first measure level, frequency, DC
  and THD+N at every sample rate, and stop if the rest would be wasted: no signal, no lock, volume left
  down, a missing channel, heavy distortion, or DC on the output. The page says what to fix and offers
  **Check again**, **Change settings** and **Run anyway** (`--no-preflight`). The same check runs from the
  command line; the limits are at the top of `../preflight.py`.
- **Result in one line.** Finished runs show their main figures above the output, in the run history and
  in `results/index.html`, old runs included. Figures are the worse channel; a range means the sample
  rates differ. Impulse, spectrum, J-test, jitter,
  filter and multitone results are included when the line has room. A harmonic, hum or image is only named if it stands clear
  of the noise around it; a smeared tone reads "TONE NOT CLEAN". `python headline.py` lists them all.

## Not sure what to run? Ask your AI

No API key, and nothing is sent anywhere: you copy a prompt into any AI and paste its reply back.

- **What do you want to find out?** Type a question ("is my dongle as good as ASR says?") and press
  **Copy AI prompt**. The prompt holds every test and option (read from the scripts), this PC's audio
  devices and the known pitfalls. Paste the AI's reply back and press **Check the plan**: each step
  is checked against the real scripts, and shown with its wiring, settings and **Run**, **Dry run** and
  **Edit in form**. A step with a made-up test, option or device says why it can't run.
- **Explain with AI** on a finished run copies its results plus the UPL's own limits as a prompt.
  Folder paths and the UPL's serial number are left out.

## Stopping, and tests that ask you something

- **Stop** waits for the current reading, mutes the generator if the test used it, and still writes a
  report (marked interrupted). **Force stop** then appears; it ends the script at once, which in the
  middle of a GPIB transfer can hang the UPL until it is switched off and on.
- When a test waits for you (`setlevel`, `tracking`, `cmrr`, the DAC one-shot), an answer box appears
  under the output.

## What you get

- **Every script in the project, grouped** (Measurements, Instrument, DUT control, Soundcard,
  Tools). The form shows each subcommand, option, choice and default with its help text, straight
  from the script — so the UI never drifts from the scripts.
- **Live run console** and, when it finishes, the script's own `results/<test>/<label>_<stamp>/`
  report opened in a frame, plus **Open report** in a new tab.
- **Recent runs** down the side, read from the `run.json` each run already writes — the same
  history `results/index.html` lists, with its pass/fail status.

## Adding a test

Two ways, both producing an ordinary `measurements/<name>.py` (for one with its own tiles, one-line result and
version, write a [plugin](../plugins/README.md)):

1. **Drop a script in.** Any `measurements/*.py` that uses `report.add_output_args` appears under
   **Custom tests** automatically (the server reads its `argparse` to build the form). Nothing here
   needs editing.
2. **The wizard** (**+ New test**):
   - **Blocks** — arrange building blocks (reset, loopback, set tone, sweep, measure, raw SCPI, …),
     reorder by dragging, then **Save & use**. It writes a real, readable script on
     `upl_capture.connect()` + `report.Run` that you can edit and commit like any other.
   - **AI assist** — for a *new* measurement the blocks don't cover, it builds a **portable prompt** (your
     description + a fixed API contract) to paste into *any* AI assistant; paste the returned
     script back to save it. Nothing is tied to one AI provider and no API key is needed.

## How it works

- `server.py` — a small `http.server`: lists tests, runs the chosen one as a subprocess, streams
  stdout over Server-Sent Events, serves `results/` read-only, saves the connection. Refuses requests
  that don't come from this page, since it runs scripts.
- `../plugin_host.py` — finds the plugins and what each adds to the page and reports.
- `plugin_store.py` — the plugin list from GitHub, and installing one.
- `updates.py` — the version check, and every request to GitHub.
- `setups.py` — saved setups, finding an audio device by name, and reading a past run's command.
- `../compare.py` — compares two runs from their CSV files; each plugin says which figures.
- `../headline.py` — a run's one-line result, read from its CSV files; each plugin puts its own together.
- `guided.py` — the guided setup; its questions come from the plugins.
- `../preflight.py` — the go/no-go rules before a long test.
- `ai.py` — the two AI prompts, and the check of the AI's plan.
- `../graceful_stop.py` — how a script started here is stopped between instrument transfers.
- `introspect.py` + `_introspect_boot.py` — read a script's `argparse` tree **without editing the
  script**, by running it in a subprocess with `parse_args` intercepted before it does any work.
- `page.py` — assembles the single page from `ui/` and the kit, gzipped, rebuilt on file change.
- `wizard/` — the block vocabulary, the script generator and the AI-prompt builder.

## Kit provenance

`kit/` (`base.css`, `core.js`, `chart.js`, `template.html`) is the **device-web-ui kit**, copied
verbatim from the [alpaca-hub](https://github.com/ScaleDIN/alpaca-hub) project (MIT). Refresh it by
re-copying those files. `ui/` and `wizard/` are this project's own.
