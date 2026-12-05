"""Read and adjust the Pi's selected PipeWire playback device."""
import os
import re
import subprocess
import threading

_lock = threading.Lock()
_sink = "@DEFAULT_AUDIO_SINK@"


def _wpctl(*args):
    return subprocess.run(["wpctl", *args], check=True, timeout=5,
                          capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout


def speaker_volume(percent=None):
    with _lock:
        if percent is not None:
            _wpctl("set-volume", _sink, f"{percent}%")
            if percent > 0:
                _wpctl("set-mute", _sink, "0")
        output = _wpctl("get-volume", _sink)
        value = re.fullmatch(r"Volume:\s*(\d+(?:\.\d+)?)(?:\s+(\[MUTED\]))?\s*", output)
        if not value:
            raise ValueError("Unexpected speaker volume response")
        return {"percent": round(float(value[1]) * 100), "muted": bool(value[2])}
