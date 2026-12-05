"""Optional Pi OLED. Only the animation thread touches the I²C bus."""
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from contextlib import contextmanager
from typing import NamedTuple

from coco.faces import DEMO, render_face

EMOJI_POSES = {"❤️": "heart", "❤": "heart", "💛": "heart", "⭐": "star", "🌟": "star",
              "😊": "happy", "🙂": "happy", "🎉": "star", "🤔": "curious", "😢": "sad", "😔": "sad", "😠": "angry",
              "😮": "surprised", "😴": "sleepy", "😄": "happy"}


class SpokenReply(NamedTuple):
    text: str
    pose: str


def reply_parts(text):
    if isinstance(text, SpokenReply):
        return text
    pose = next((pose for symbol, pose in EMOJI_POSES.items() if symbol in text), None)
    for symbol in EMOJI_POSES:
        text = text.replace(symbol, "")
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27bf\ufe0f\u200d]", "", text)
    text = re.sub(r"(?m)^\s*#{1,6}\s+", "", text).replace("**", "").replace("__", "")
    text = re.sub(r"\s*[\[(]?\b(?:emotion|mood|expression)\s*[:=]\s*"
                  r"(?:happy|sad|angry|caring|curious|proud|surprised|sleepy|indignant|heart|star)"
                  r"\s*[\])]?\s*[.!]?\s*$", "", text, flags=re.I)
    text = "\n".join(line.strip() for line in text.splitlines()).strip()
    return text, pose or speaking_pose(text)

def speaking_pose(text):
    if re.search(r"\b(nice work|well done|finished all|great job)\b", text, re.I):
        return "proud"
    for mood, words in (("sad", r"\b(sad|lonely|that sounds hard|sorry to hear)\b"),
                        ("angry", r"\b(angry|furious|unfair|frustrating)\b"),
                        ("sleepy", r"\b(sleepy|good night|bedtime)\b"),
                        ("surprised", r"\b(wow|whoa|surprise)\b")):
        if re.search(words, text, re.I):
            return mood
    if "?" in text:
        return "curious"
    if re.search(r"\b(hi|hello|welcome)\b", text, re.I):
        return "happy"
    return "speaking"


class OledFace:
    def __init__(self):
        self.lock = threading.Lock()
        self.poses = {}
        self.worker = None
        self.connected = False
        self.demo_started = None
        self.reply_pose = ("idle", 0)
        self.listening = (None, 0)

    def show_reply(self, pose):
        self.start()
        with self.lock:
            self.reply_pose = (pose, time.monotonic() + 3)

    def microphone(self, recording, active):
        self.start()
        with self.lock:
            if active:
                self.listening = (recording, time.monotonic() + 32)
            elif self.listening[0] == recording:
                self.listening = (None, 0)

    def diagnostic(self, demo=False):
        driver = os.getenv("COCO_OLED_DRIVER", "ssd1306")
        address = os.getenv("COCO_OLED_ADDRESS", "0x3c")
        with self.lock:
            if self.connected:
                if demo:
                    self.demo_started = time.monotonic()
                message = f"Display responding at {address} ({driver})."
                if demo:
                    message += f" Watch Coco cycle through {len(DEMO)} animated faces over {len(DEMO)*2} seconds."
            elif driver == "off":
                message = "OLED support is turned off in Coco’s configuration."
            elif not Path("/dev/i2c-1").exists():
                message = "GPIO I²C bus unavailable. Enable I²C on the Pi, then power it down before wiring."
            else:
                message = f"Bus 1 is available. Waiting for a {driver} at {address}. Check wiring and the address, then retry in 10 seconds."
            return {"connected": self.connected, "message":message}

    def start(self):
        if sys.platform != "linux" or os.getenv("COCO_OLED_DRIVER") == "off":
            return
        with self.lock:
            if self.worker is None:
                self.worker = threading.Thread(target=self._run, name="coco-oled", daemon=True)
                self.worker.start()

    @contextmanager
    def showing(self, pose):
        self.start()
        token = object()
        with self.lock:
            self.poses[token] = pose
        try:
            yield
        finally:
            with self.lock:
                self.poses.pop(token)

    def _run(self):
        driver = os.getenv("COCO_OLED_DRIVER", "ssd1306").lower()
        height = os.getenv("COCO_OLED_HEIGHT", "64")
        address = os.getenv("COCO_OLED_ADDRESS", "0x3c").lower()
        if (driver not in ("ssd1306", "sh1106") or height not in ("32", "64")
                or (driver == "sh1106" and height != "64") or address not in ("0x3c", "0x3d")):
            logging.warning("Unsupported Coco OLED configuration")
            return
        while True:
            if Path("/dev/i2c-1").exists():
                try:
                    self._animate(driver, int(height), int(address, 16))
                except ImportError:
                    logging.warning("Install luma.oled in the Coco environment to enable the face")
                    return
                except Exception as exc:
                    # Detached, unpowered or temporarily busy displays must not stop speech.
                    logging.debug("OLED waiting for display: %s", exc)
            time.sleep(10)

    def _animate(self, driver, height, address):
        from luma.core.interface.serial import i2c
        from luma.oled.device import sh1106, ssd1306
        serial = i2c(port=1, address=address)
        try:
            serial.command(0xe3)  # Controller NOP. Check presence before constructing a display.
            controller = ssd1306 if driver == "ssd1306" else sh1106
            device = controller(serial, width=128, height=height)
            logging.info("Coco OLED connected at %#x", address)
            previous = None
            tick = 0
            while True:
                with self.lock:
                    pose, until = self.reply_pose
                    if self.poses:
                        pose = self.poses[next(reversed(self.poses))]
                    elif time.monotonic() < self.listening[1]:
                        pose = "listening"
                    elif time.monotonic() >= until:
                        pose = "idle"
                    if self.demo_started is not None:
                        sequence = DEMO
                        stage = int((time.monotonic()-self.demo_started)//2)
                        if stage < len(sequence):
                            pose = sequence[stage]
                        else:
                            self.demo_started = None
                frame = render_face(pose, tick, height)
                pixels = frame.tobytes()
                # Recover if the panel was put to sleep or cleared outside this process.
                if tick % 64 == 0:
                    device.show()
                    previous = None
                if pixels != previous:
                    device.display(frame)
                    with self.lock:
                        self.connected = True
                    previous = pixels
                tick += 1
                time.sleep(0.13)
        finally:
            with self.lock:
                self.connected = False
                self.demo_started = None
            serial.cleanup()


face = OledFace()


def probe_bus():
    """Probe only the two OLED addresses using the controllers' no-op command."""
    import errno
    from smbus2 import SMBus
    found = []
    try:
        with SMBus(1) as bus:
            for address in (0x3c, 0x3d):
                try:
                    bus.write_byte_data(address, 0x00, 0xe3)
                except OSError as exc:
                    if exc.errno not in (errno.ENXIO, errno.EREMOTEIO, errno.EIO):
                        raise
                else:
                    found.append(hex(address))
    except FileNotFoundError:
        return "Bus /dev/i2c-1 is unavailable. Enable I²C and boot the Pi again."
    except OSError as exc:
        return f"Could not access the OLED bus: {exc}"
    return "Responding at " + ", ".join(found) if found else "Bus 1 is present. No response at 0x3c or 0x3d."


if __name__ == "__main__":
    print(probe_bus())
