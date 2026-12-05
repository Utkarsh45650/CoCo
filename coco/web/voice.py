import json
import logging
import os
import threading

from coco.audio.speaker import Speaker
from coco.web.store import ROOT

_model = None
input_lock = threading.Lock()
output_lock = threading.Lock()

def transcribe(pcm):
    global _model
    from vosk import KaldiRecognizer, Model
    with input_lock:
        if _model is None:
            path = ROOT / os.getenv("COCO_VOSK_MODEL", "models/vosk/vosk-model-small-en-us-0.15")
            if not path.is_dir():
                raise RuntimeError("Missing speech recognition model")
            _model = Model(str(path))
        recognizer = KaldiRecognizer(_model, 16000)
        phrases = []
        for start in range(0, len(pcm), 8000):
            if recognizer.AcceptWaveform(pcm[start:start+8000]):
                phrases.append(json.loads(recognizer.Result()).get("text", ""))
        phrases.append(json.loads(recognizer.FinalResult()).get("text", ""))
        return " ".join(filter(None, phrases)).strip()

def speak(message):
    model = ROOT / os.getenv("COCO_PIPER_MODEL", "models/piper/en_US-amy-medium.onnx")
    with output_lock:
        Speaker(model).speak(message)


def welcome(name):
    def play():
        try:
            speak(f"Hi {name}! It’s Coco. What would you like to do together today?")
        except (OSError, RuntimeError):
            logging.warning("Child welcome audio unavailable")

    threading.Thread(target=play, daemon=True).start()

