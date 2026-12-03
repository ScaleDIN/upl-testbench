"""Enumerate control ports and audio outputs, in a subprocess so a missing optional dependency
(pyvisa, sounddevice) or a flaky driver can't take the server down. Reuses dac_oneshot's own
helpers, so the UI lists exactly what that script would use.

    python webui/_devices_boot.py ports            -> {"serial":[[name,desc]...],"gpib":[...]}
    python webui/_devices_boot.py audio            -> {"outputs":[[index,name,rate]...]}
    python webui/_devices_boot.py rates <device>   -> {"rates":[...]}
Output is JSON between markers (same convention as _introspect_boot.py).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "measurements"))
MARK_A, MARK_B = "<<<UPLDEV>>>", "<<<ENDUPLDEV>>>"


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "ports"
    out = {}
    try:
        import dac_oneshot as d
    except Exception as e:
        out = {"error": str(e)}
        return _emit(out)
    try:
        if what == "ports":
            out = {"serial": [list(x) for x in d.list_serial_ports()],
                   "gpib": list(d.list_gpib_resources())}
        elif what == "audio":
            out = {"outputs": [list(x) for x in d.list_wasapi_outputs()]}
        elif what == "audioin":
            import sounddevice as sd
            ins = []
            for i, dev in enumerate(sd.query_devices()):
                if dev["max_input_channels"] <= 0:
                    continue
                if "WASAPI" in sd.query_hostapis(dev["hostapi"])["name"]:
                    ins.append([i, dev["name"].strip(), dev["default_samplerate"]])
            out = {"inputs": ins}
        elif what == "rates":
            out = {"rates": list(d.supported_rates(int(sys.argv[2])))}
    except Exception as e:
        out = {"error": str(e)}
    _emit(out)


def _emit(out):
    sys.stdout.write("\n" + MARK_A + "\n" + json.dumps(out) + "\n" + MARK_B + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
