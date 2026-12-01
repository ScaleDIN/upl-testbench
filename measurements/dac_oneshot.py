#!/usr/bin/env python3
"""
dac_oneshot.py -- interactive front-end for dac_test.py --source pc (USB DACs).

Walks you through a USB-DAC measurement with the UPL as analyzer, so you don't
have to remember port names, device indices and sample rates:

  1. lists the control ports it can find -- serial (COMn) and GPIB (VISA) -- and
     asks which one the UPL is on, then confirms with *IDN?
  2. lists the PC's WASAPI output devices and asks which is the DAC under test
  3. probes which sample rates that device accepts in WASAPI exclusive mode
     (the Apple USB-C dongle, for one, takes only 44.1 and 48 kHz) and offers
     to run at all of them or a subset
  4. reminds you to set the DAC to full output (see below), then runs dac_test.py

DAC analog out (L, R) -> UPL analog analyzer, exactly as dac_test.py --source pc.

Why the reminders matter (comparing with Audio Science Review):
  - Windows volume is applied even in WASAPI exclusive mode -- ASR says so, and
    it's why a dongle measured at low volume reads ~20 dB worse. Set the device's
    Windows volume to 100 % and turn off any "enhancements" before measuring; ASR
    measures dongles at maximum volume.
  - This front-end passes --aes17 (a 20 kHz measurement bandwidth) by default, so
    a sigma-delta DAC's ultrasonic noise doesn't inflate THD+N/SINAD versus ASR.
  - The UPL's own THD+N floor is ~ -104 dB, so any SINAD approaching 100 dB is
    partly the analyzer, not the DAC; the number will read a couple of dB low.

Usage:
  python measurements/dac_oneshot.py                 # full interactive run
  python measurements/dac_oneshot.py --probe-only    # just list ports/devices/rates
  python measurements/dac_oneshot.py --label apple_dongle
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DAC_TEST = os.path.join(HERE, "dac_test.py")
sys.path.insert(0, os.path.join(HERE, ".."))

CANDIDATE_RATES = [44100, 48000, 88200, 96000, 176400, 192000]


# ---------------------------------------------------------------- discovery

def list_serial_ports():
    """[(name, description), ...] for every serial port, newest driver names and all."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [(p.device, (p.description or "").strip()) for p in list_ports.comports()]


def list_gpib_resources():
    """VISA resource names that look like GPIB instruments, or [] if no VISA."""
    try:
        import pyvisa
    except ImportError:
        return []
    try:
        rm = pyvisa.ResourceManager()
        return [r for r in rm.list_resources() if r.upper().startswith("GPIB")]
    except Exception:
        return []


def list_wasapi_outputs():
    """[(index, name, default_rate), ...] for WASAPI output devices only.

    WASAPI is what dac_test.py --source pc needs for bit-exact exclusive playback;
    the same device also appears under MME and DirectSound, which we hide to avoid
    picking a host API that can't do exclusive mode."""
    import sounddevice as sd
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] <= 0:
            continue
        api = sd.query_hostapis(d["hostapi"])["name"]
        if "WASAPI" in api:
            out.append((i, d["name"].strip(), d["default_samplerate"]))
    return out


def supported_rates(device):
    """Which of CANDIDATE_RATES the device accepts in WASAPI exclusive, 2ch int32.

    check_output_settings catches a rate the driver refuses outright (what we want
    here); note it does NOT catch the callback-open quirk dac_test.py works around
    at 44.1/88.2k on some Realtek codecs, so a rate listed here can still need the
    50 ms latency fallback -- which dac_test.py applies automatically."""
    import sounddevice as sd
    extra = sd.WasapiSettings(exclusive=True)
    ok = []
    for r in CANDIDATE_RATES:
        try:
            sd.check_output_settings(device=device, samplerate=r, channels=2,
                                     dtype="int32", extra_settings=extra)
            ok.append(r)
        except Exception:
            pass
    return ok


# ---------------------------------------------------------------- prompts

def ask_choice(prompt, options, allow_multi=False):
    """options: [(label, value), ...]. Returns the chosen value(s)."""
    for i, (label, _) in enumerate(options, 1):
        print(f"  {i:2d}) {label}")
    while True:
        raw = input(prompt).strip()
        if allow_multi:
            try:
                picks = [int(x) for x in raw.replace(",", " ").split()]
                if picks and all(1 <= n <= len(options) for n in picks):
                    return [options[n - 1][1] for n in picks]
            except ValueError:
                pass
            print("  enter one or more numbers from the list, e.g. 1 2")
        else:
            try:
                n = int(raw)
                if 1 <= n <= len(options):
                    return options[n - 1][1]
            except ValueError:
                pass
            print(f"  enter a number 1-{len(options)}")


def ask_yes(prompt, default=True):
    d = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{prompt} [{d}] ").strip().lower()
        if not raw:
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False


# ---------------------------------------------------------------- port + device

def choose_port():
    serial = list_serial_ports()
    gpib = list_gpib_resources()
    opts = [(f"{name}   {desc}" if desc else name, name) for name, desc in serial]
    # VISA lists a device at *every* GPIB address when the UPL is in the wrong
    # remote mode (Remote via COM2 instead of IEC) -- see CLAUDE.md. Don't spam
    # the menu with 30 phantom addresses; offer one entry that asks for the number
    # (the UPL's default is 20). Set "Remote via -> IEC" on the OPTIONS panel first.
    if len(gpib) > 5:
        opts.append(("GPIB (enter address, UPL default is 20)", "GPIB?"))
    else:
        opts += [(f"{r}   (GPIB / VISA)", r) for r in gpib]
    if not opts:
        print("No serial or GPIB ports found. Is the UPL's USB-serial or 82357B adapter plugged in?")
        manual = input("Enter a port by hand (e.g. COM7 or GPIB0::20::INSTR), or blank to quit: ").strip()
        return manual or None
    print("\nControl ports found:")
    choice = ask_choice("Which port is the UPL on? ", opts)
    if choice == "GPIB?":
        addr = input("  GPIB address [20]: ").strip() or "20"
        return f"GPIB0::{addr}::INSTR"
    return choice


def confirm_upl(port):
    """Probe *IDN?; return the id string if it looks like a UPL, else None."""
    from upl_capture import connect
    try:
        u = connect(port)
    except Exception as e:
        print(f"  could not open {port}: {e}")
        return None
    try:
        idn = u.query("*IDN?").strip()
    except Exception as e:
        print(f"  no reply from {port}: {e}")
        idn = ""
    finally:
        try:
            u.close()
        except Exception:
            pass
    if "UPL" in idn.upper():
        print(f"  OK: {idn}")
        return idn
    print(f"  {port} replied {idn!r} -- that doesn't look like the UPL.")
    return None


def choose_device():
    try:
        devs = list_wasapi_outputs()
    except Exception as e:
        print(f"Could not list audio devices ({e}). Is sounddevice installed?")
        return None
    if not devs:
        print("No WASAPI output devices found. Plug the DAC in and check Windows sound settings.")
        return None
    print("\nWASAPI output devices:")
    opts = [(f"{name}  ({rate:.0f} Hz default)", idx) for idx, name, rate in devs]
    return ask_choice("Which one is the DAC under test? ", opts)


def choose_rates(device):
    print("\nProbing sample rates the device accepts in WASAPI exclusive mode...")
    rates = supported_rates(device)
    if not rates:
        print("  none of the standard rates were accepted -- the device may already be in use,")
        print("  or need 'Exclusive Mode' allowed in Windows Sound > device Properties > Advanced.")
        return None
    print("  accepted: " + ", ".join(f"{r/1000:g} kHz" for r in rates))
    if len(rates) == 1 or ask_yes("Run at all of these?"):
        return rates
    opts = [(f"{r/1000:g} kHz", r) for r in rates]
    return ask_choice("Pick the rate(s) to run (e.g. 1 2): ", opts, allow_multi=True)


# ---------------------------------------------------------------- run

TEST_MENU = [
    ("all -- the whole suite (~25-30 min per rate)", "all"),
    ("check -- lock, level, balance, DC (quick first look)", "check"),
    ("thdn -- THD+N / SINAD / dynamic range (the ASR headline numbers)", "thdn"),
    ("fr -- frequency response", "fr"),
    ("linearity -- level error 0 to -120 dBFS", "linearity"),
    ("imd -- SMPTE and CCIF intermodulation", "imd"),
    ("fft -- spectrum of a 997 Hz tone", "fft"),
]


def main():
    p = argparse.ArgumentParser(description="Interactive front-end for dac_test.py --source pc")
    p.add_argument("--label", default="usb_dac", help="results/dac/<label>_<timestamp>/")
    p.add_argument("--probe-only", action="store_true",
                   help="list ports, WASAPI devices and their supported rates, then exit")
    p.add_argument("--no-aes17", action="store_true",
                   help="don't add the 20 kHz measurement bandwidth (off makes ASR comparison worse)")
    p.add_argument("--python", default=sys.executable, help="python used to launch dac_test.py")
    a = p.parse_args()

    if a.probe_only:
        print("Serial ports:")
        for name, desc in list_serial_ports() or [("(none)", "")]:
            print(f"  {name}   {desc}")
        print("GPIB resources:")
        for r in list_gpib_resources() or ["  (none / no VISA)"]:
            print(f"  {r}")
        try:
            print("WASAPI output devices:")
            for idx, name, rate in list_wasapi_outputs():
                print(f"  {idx:3d}  {name}  ({rate:.0f} Hz)  rates: "
                      + ", ".join(f"{r/1000:g}k" for r in supported_rates(idx)))
        except Exception as e:
            print(f"  (audio device probe failed: {e})")
        return 0

    print("=" * 70)
    print("DAC one-shot: UPL analyzer + USB DAC (dac_test.py --source pc)")
    print("=" * 70)

    # 1) control port
    idn = None
    while idn is None:
        port = choose_port()
        if not port:
            return 1
        idn = confirm_upl(port)
        if idn is None and not ask_yes("Try another port?"):
            return 1

    # 2) audio device
    device = choose_device()
    if device is None:
        return 1

    # 3) sample rates
    rates = choose_rates(device)
    if not rates:
        return 1

    # 4) which tests
    print("\nWhat to run:")
    test = ask_choice("Choose: ", TEST_MENU)

    # 5) level -- the biggest source of disagreement with ASR
    print("\n" + "-" * 70)
    print("Level: ASR measures at maximum clean output. Windows volume applies even in")
    print("WASAPI exclusive mode, so it matters; turn off any 'enhancements' / 'spatial sound'.")
    set_level = ask_yes("Does this DAC have a volume control (a knob, or a Windows slider/number)?",
                        default=False)
    target = ""
    if set_level:
        target = input("  Target output at 0 dBFS in volts [2, or blank to just find the loudest "
                       "clean setting]: ").strip()
        print("  A guided step will play 0 dBFS and show L/R volts live. Raise the volume toward")
        print(f"  {target or 'the loudest clean level'}, or to its maximum if it can't reach that,")
        print("  then press Enter. (A dongle that tops out below 2 V: just max it and press Enter.)")
    else:
        print("  No control -> it should be a fixed / already-maxed output; nothing to set.")
    print("-" * 70)
    if not ask_yes("Ready?"):
        return 1

    cmd = [a.python, DAC_TEST, "--port", port, "--source", "pc",
           "--device", str(device), "--fs", ",".join(str(r) for r in rates),
           "--settle", "0.6", "--label", a.label]
    if not a.no_aes17:
        cmd.append("--aes17")
    if set_level:
        cmd.append("--set-level")            # dac_test runs the guided `setlevel` before the test
        if target:
            cmd += ["--target", target]
    cmd.append(test)
    print("\nRunning:\n  " + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n")
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
