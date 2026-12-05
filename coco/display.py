"""Optional Pi OLED. Only the animation thread touches the I²C bus."""
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from contextlib import contextmanager


def speaking_pose(text):
    if re.search(r"\b(nice work|well done|finished all|great job)\b", text, re.I):
        return "proud"
    if "?" in text:
        return "curious"
    if re.search(r"\b(hi|hello|welcome)\b", text, re.I):
        return "happy"
    return "speaking"


def render_face(pose, tick, height=64):
    from PIL import Image, ImageDraw
    image = Image.new("1", (128, 64))
    draw = ImageDraw.Draw(image)
    for x in (40, 88):
        if pose in ("happy", "proud"):
            draw.arc((x-10, 19, x+10, 40), 195, 345, fill=1, width=4)
        elif pose == "idle" and tick % 36 == 35:
            draw.line((x-7, 31, x+7, 31), fill=1, width=3)
        else:
            shift = 4 if pose == "thinking" else 0
            top = 18 if pose == "curious" and x == 88 else 23
            draw.rounded_rectangle((x-6+shift, top, x+6+shift, 38), radius=5, fill=1)
        if pose == "proud":
            for dx in (-3, 2):
                draw.line((x+dx, 39, x+dx-2, 42), fill=1, width=2)
    if pose == "thinking":
        draw.line((57, 48, 68, 47), fill=1, width=2)
        for i in range(1 + tick % 3):
            draw.ellipse((100+i*7, 11, 103+i*7, 14), fill=1)
    elif pose != "idle" and tick % 4 in (1, 2):
        depth = 4 if tick % 4 == 1 else 9
        draw.ellipse((54, 45, 74, 46+depth), outline=1, width=2)
    else:
        draw.arc((51, 37, 77, 51), 10, 170, fill=1, width=3)
    if height == 32:
        return image.resize((128, 32), Image.Resampling.NEAREST)
    return image


class OledFace:
    def __init__(self):
        self.lock = threading.Lock()
        self.poses = {}
        self.worker = None
        self.connected = False
        self.demo_started = None

    def diagnostic(self, demo=False):
        driver = os.getenv("COCO_OLED_DRIVER", "ssd1306")
        address = os.getenv("COCO_OLED_ADDRESS", "0x3c")
        with self.lock:
            if self.connected:
                if demo:
                    self.demo_started = time.monotonic()
                message = f"Display responding at {address} ({driver})."
                if demo:
                    message += " Watch for idle, thinking, happy, curious, proud and speaking faces over 12 seconds."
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
                    pose = self.poses[next(reversed(self.poses))] if self.poses else "idle"
                    if self.demo_started is not None:
                        sequence = ("idle","thinking","happy","curious","proud","speaking")
                        stage = int((time.monotonic()-self.demo_started)//2)
                        if stage < len(sequence):
                            pose = sequence[stage]
                        else:
                            self.demo_started = None
                frame = render_face(pose, tick, height)
                pixels = frame.tobytes()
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
