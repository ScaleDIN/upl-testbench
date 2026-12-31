# Plugins: the tests, one folder each

Every kind of test is a plugin. Delete a folder and that test is gone; add one and it appears in the web UI the
next time the page is loaded. The scripts also run by themselves: `python plugins/dac/dac_test.py --dry-run all`.

| Folder | Tests |
|---|---|
| `dac/` | DACs: USB, S/PDIF, AES |
| `analog/` | preamps, line and phono stages, the DCX2496 |
| `adc/` | ADCs and audio interface inputs |
| `filter/` | the UPL's own filters |
| `upacd/` | R&S's UPA-CD test disc, or generated test files |
| `dcx/` | one DCX2496 output, balanced against single-ended |

## Getting one from GitHub

In the web UI, open **Plugins** at the bottom and press **Look on GitHub**. It lists the plugins in this project's
repository, with **Install** next to the ones you don't have. Nothing is installed until you press it. Other
repositories are never searched, because a plugin is a program that runs on your PC and controls the UPL.

**Update** replaces the plugin's folder and keeps the old one in `plugins/.old/`. If you got the project with
`git clone`, update with `git pull` instead.

## Writing one

For a single quick test you don't need a plugin: put the script in `measurements/`, or use **+ New test**.

```
plugins/mytest/
  plugin.json
  mytest_test.py      the script
  plugin.py           optional: tiles, guided questions, one-line result, comparison
```

`plugin.json`:

```json
{
  "key": "mytest",
  "title": "My test",
  "about": "One line on what it measures.",
  "version": "1.0",
  "api": 2,
  "order": 70,
  "tests": [{"script": "mytest_test.py", "title": "My test"}]
}
```

- `key`: the same as the folder. Lower-case letters, digits and `_`.
- `version`: raise it with every change you publish. That's what offers people the update.
- `api`: the plugin API it was written for, now 2 (`API` in `plugin_host.py`). A higher number is refused, 1 still works.
  2 has `reset_upl()`: use it instead of a bare `*RST`, which puts 0.5 V on the generator outputs. It leaves the generator silent.
- `order`: where it is shown; the project's own use 10 to 60.
- `tests`: one or more scripts, each with a title and, if you like, a `group`.

**The script** builds its options with `argparse`; the web UI makes the form from those. Start it like this, so
that it finds the shared code from its own folder:

```python
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from upl_capture import connect, DryRunUPL, reset_upl     # the link to the UPL
from report import Run, add_output_args        # the results folder and report
from rig import Rig, fmt, db                   # optional: the checked set-up, sweeps and spectrum analysis
```

Give it a `--dry-run` that uses `DryRunUPL`, so it can be tried without a UPL.

**`plugin.py`** can define any of these. `dac/plugin.py` and `analog/plugin.py` are the examples to copy from:

| Name | What |
|---|---|
| `TILES` | tiles for "What are you testing?": label, hint and the answers they imply |
| `DOMAINS`, `GUIDED` | an entry for the first guided question, and `{its value: function(answers)}` returning the next question or the plan (`question`, `measurements` and `plan` in `plugin_host.py`) |
| `HEADLINE` | `{test: function(run folder)}` returning the parts of the one-line result; `test` is the name given to `Run` |
| `COMPARE` | `{test: {"files": CSV names, "read": function(run)}}` for the Compare button. A file name ending in `_` matches one file per sample rate (`fr_` for `fr_48000.csv`); add `"volts": True` if levels are the input in V instead of dBFS |

`headline.py` has the pieces for the last two: `read_csv`, `number`, `worst`, `span`, `thdn_text`, `common`, `signal`.

`plugin.py` is loaded into the web UI's own process, so keep it quick and don't open ports or audio devices there. If it fails,
the plugin is listed with the error, its scripts still run, and the other plugins aren't affected.

`python tools/checks.py` checks that every plugin loads.
