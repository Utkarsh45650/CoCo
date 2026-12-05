from __future__ import annotations

import shutil
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from coco.display import face, speaking_pose


class Speaker:
    """
    Generates speech with Piper and plays it through the selected system output.

    If speech generation or playback fails, the caller can
    still display the AI response as text.
    """

    def __init__(
        self,
        model_path: Path,
        enabled: bool = True,
    ):
        self.model_path = Path(model_path)
        self.enabled = enabled
        self.engine = None

    def synthesize(self, text, path):
        from piper import PiperVoice
        if self.engine is None:
            self.engine = PiperVoice.load(str(self.model_path))
        with wave.open(str(path), "wb") as output:
            self.engine.synthesize_wav(text, output)

    def check_ready(self) -> None:
        if not self.enabled:
            return

        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"Piper model not found: {self.model_path}"
            )

        if not Path(
            str(self.model_path) + ".json"
        ).is_file():
            raise FileNotFoundError(
                "Piper model configuration is missing: "
                f"{self.model_path}.json"
            )

        if not (shutil.which("pw-play") or shutil.which("aplay")):
            raise RuntimeError(
                "Install a PipeWire or ALSA playback utility."
            )

    def speak(self, text: str, pose=None) -> None:
        if not self.enabled:
            return

        text = text.strip()

        if not text:
            return

        self.check_ready()

        # Use a temporary file so playback begins after synthesis.
        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            prefix="coco_",
            delete=False,
        ) as temp_file:
            wav_path = Path(temp_file.name)

        try:
            with face.showing("thinking"):
                self.synthesize(text, wav_path)
            with face.showing("talk:" + (pose or speaking_pose(text))):
                self._play(wav_path)

        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                "Speech generation or playback timed out."
            ) from exc

        except subprocess.CalledProcessError as exc:
            details = (exc.stderr or "").strip()

            raise RuntimeError(
                "Piper or audio playback failed. "
                f"Details: {details or exc}"
            ) from exc

        finally:
            wav_path.unlink(missing_ok=True)

    @staticmethod
    def _play(path: Path) -> None:
        if shutil.which("pw-play"):
            try:
                subprocess.run(["pw-play", str(path)], check=True, timeout=120,
                               capture_output=True, text=True)
                return
            except subprocess.CalledProcessError:
                if not shutil.which("aplay"):
                    raise

        def play(device: str) -> None:
            subprocess.run(["aplay", "-q", "-D", device, str(path)], check=True,
                           timeout=120, capture_output=True, text=True)

        try:
            play("default")
            return
        except subprocess.CalledProcessError as default_error:
            devices = subprocess.run(["aplay", "-l"], check=True, timeout=5,
                                     capture_output=True, text=True)
            for card, device in re.findall(r"card (\d+):.*?device (\d+):", devices.stdout):
                try:
                    play(f"plughw:{card},{device}")
                    return
                except subprocess.CalledProcessError:
                    continue
            raise default_error
