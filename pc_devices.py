"""pc_devices.py - the serial and GPIB ports and the audio outputs this PC has."""

import os

CANDIDATE_RATES = [44100, 48000, 88200, 96000, 176400, 192000]


def list_serial_ports():
    """[(name, description), ...] for every serial port, newest driver names and all."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [(p.device, (p.description or "").strip()) for p in list_ports.comports()]


def visa_manager():
    """pyvisa's ResourceManager. Python doesn't search PATH for the DLLs a library needs, so Keysight's
    VISA can fail with "library ... could not be located" (seen 2026-12-24); its own folder fixes that."""
    import pyvisa
    try:
        return pyvisa.ResourceManager()
    except (pyvisa.errors.VisaIOError, OSError, ValueError):
        folder = os.path.join(os.environ.get("ProgramFiles", ""), "Keysight", "IO Libraries Suite", "bin")
        if not (hasattr(os, "add_dll_directory") and os.path.isdir(folder)):
            raise
        os.add_dll_directory(folder)
        return pyvisa.ResourceManager()


def list_gpib_resources():
    """VISA resource names that look like GPIB instruments, or [] if no VISA."""
    try:
        return [r for r in visa_manager().list_resources() if r.upper().startswith("GPIB")]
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
