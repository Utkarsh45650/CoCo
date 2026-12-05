import json
import logging
import os
import threading
import secrets
import time
from collections import OrderedDict

from coco.audio.speaker import Speaker
from coco.display import reply_parts
from coco.web.store import ROOT

_models = {}
input_lock = threading.Lock()
output_lock = threading.Lock()
_speaker = None
_pending = OrderedDict()
_pending_lock = threading.Lock()


def offer_playback(session, message):
    ticket = secrets.token_urlsafe(16)
    with _pending_lock:
        _pending[session] = (ticket, time.monotonic() + 60, message)
        _pending.move_to_end(session)
        if len(_pending) > 128:
            _pending.popitem(last=False)
    return ticket


def take_playback(session, ticket):
    with _pending_lock:
        entry = _pending.get(session)
        if entry and entry[0] == ticket and time.monotonic() < entry[1]:
            del _pending[session]
            return entry[2]


def warm_recognition():
    try:
        transcribe(b"", quick=True)
    except Exception:
        logging.warning("Could not preload speech recognition")

def transcribe(pcm, quick=False):
    from vosk import KaldiRecognizer, Model
    with input_lock:
        preferred = ROOT / "models/vosk/vosk-model-en-us-0.22-lgraph"
        small = ROOT / "models/vosk/vosk-model-small-en-us-0.15"
        default = preferred if (preferred / "am/final.mdl").is_file() else small
        path = ROOT / os.getenv("COCO_VOSK_MODEL", str(default))
        if quick and (small / "am/final.mdl").is_file():
            path = small
        if path not in _models:
            if not path.is_dir():
                raise RuntimeError("Missing speech recognition model")
            _models[path] = Model(str(path))
        recognizer = KaldiRecognizer(_models[path], 16000)
        recognizer.SetWords(True)
        words = []
        for start in range(0, len(pcm), 8000):
            if recognizer.AcceptWaveform(pcm[start:start+8000]):
                words.extend(json.loads(recognizer.Result()).get("result", []))
        words.extend(json.loads(recognizer.FinalResult()).get("result", []))
        text = " ".join(word["word"] for word in words)
        uncertain = any(word["conf"] < 0.65 for word in words)
        return text, uncertain

def speak(message):
    global _speaker
    model = ROOT / os.getenv("COCO_PIPER_MODEL", "models/piper/en_US-amy-medium.onnx")
    with output_lock:
        if _speaker is None or _speaker.model_path != model:
            _speaker = Speaker(model)
        text, pose = reply_parts(message)
        _speaker.speak(text, pose)


def welcome(name):
    def play():
        try:
            speak(f"Hi {name}! It’s Coco. What would you like to do together today?")
        except (OSError, RuntimeError):
            logging.warning("Child welcome audio unavailable")

    threading.Thread(target=play, daemon=True).start()

