# UPL web UI

A local web page for running the UPL test scripts without the command line: pick a test, fill in a
form that is **built automatically from the script's own `argparse`**, press **Run**, watch the
output live, and read the finished report inline. New tests load with no code changes, and a wizard
builds new ones.

```powershell
pip install -r ..\requirements.txt
python -m webui            # http://localhost:8787/
python -m webui --open     # and open it in a browser
python -m webui --port 8080 --host 0.0.0.0   # reachable from another machine
```

Only one test runs at a time (there is one instrument). The connection (a VISA GPIB resource such
as `GPIB0::20::INSTR`, or a COM port) is set once at the top and remembered; **Probe** sends
`*IDN?` to confirm the UPL is listening.

## What you get

- **Every script in the project, grouped** (Measurements, Instrument, DUT control, Soundcard,
  Tools). The form shows each subcommand, option, choice and default with its help text, straight
  from the script — so the UI never drifts from the scripts.
- **Live run console** and, when it finishes, the script's own `results/<test>/<label>_<stamp>/`
  report opened in a frame, plus **Open report** in a new tab.
- **Recent runs** down the side, read from the `run.json` each run already writes — the same
  history `results/index.html` lists, with its pass/fail status.

## Adding a test

Two ways, both producing an ordinary `measurements/<name>.py`:

1. **Drop a script in.** Any `measurements/*.py` that uses `report.add_output_args` appears under
   **Custom tests** automatically (the server reads its `argparse` to build the form). Nothing here
   needs editing. To give it a nicer title/group, add a line to `CATALOG` in `server.py`.
2. **The wizard** (**+ New test**):
   - **Blocks** — arrange building blocks (reset, loopback, set tone, sweep, measure, raw SCPI, …),
     reorder by dragging, then **Save & use**. It writes a real, readable script on
     `upl_capture.connect()` + `report.Run` that you can edit and commit like any other.
   - **AI assist** — for anything the blocks don't cover, it builds a **portable prompt** (your
     description + a fixed API contract) to paste into *any* AI assistant; paste the returned
     script back to save it. Nothing is tied to one AI provider and no API key is needed.

## How it works

- `server.py` — a small `http.server`: lists tests, runs the chosen one as a subprocess, streams
  stdout over Server-Sent Events, serves `results/` read-only, saves the connection.
- `introspect.py` + `_introspect_boot.py` — read a script's `argparse` tree **without editing the
  script**, by running it in a subprocess with `parse_args` intercepted before it does any work.
- `page.py` — assembles the single page from `ui/` and the kit, gzipped, rebuilt on file change.
- `wizard/` — the block vocabulary, the script generator and the AI-prompt builder.

## Kit provenance

`kit/` (`base.css`, `core.js`, `chart.js`, `template.html`) is the **device-web-ui kit**, copied
verbatim from the [alpaca-hub](https://github.com/ScaleDIN/alpaca-hub) project (MIT). Refresh it by
re-copying those files. `ui/` and `wizard/` are this project's own.
