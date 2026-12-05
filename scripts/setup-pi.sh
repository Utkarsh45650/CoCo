#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -m)" != aarch64 ]]; then
  echo "Use 64-bit Raspberry Pi OS for the voice setup." >&2
  exit 1
fi
missing=()
for pkg in python3-venv alsa-utils curl unzip; do
  if ! dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -qx 'install ok installed'; then
    missing+=("$pkg")
  fi
done
if (( ${#missing[@]} )); then
  sudo apt-get update
  sudo apt-get install -y "${missing[@]}"
fi
python3 -m venv .web-venv
py=.web-venv/bin/python
"$py" -m pip install 'python-dotenv>=1,<2' 'piper-tts==1.4.1' pathvalidate 'vosk==0.3.45' 'luma.oled>=3.13,<4'
mkdir -p models/piper models/vosk
if [[ ! -s models/piper/en_US-amy-medium.onnx || ! -s models/piper/en_US-amy-medium.onnx.json ]]; then
  "$py" -m piper.download_voices --data-dir models/piper en_US-amy-medium
fi
for model in vosk-model-small-en-us-0.15 vosk-model-en-us-0.22-lgraph; do
  if [[ ! -s "models/vosk/$model/am/final.mdl" ]]; then
    archive=".web-venv/$model.zip"
    if ! unzip -tq "$archive" >/dev/null 2>&1; then
      curl --fail --location --retry 3 --continue-at - "https://alphacephei.com/vosk/models/$model.zip" -o "$archive"
    fi
    unzip -tq "$archive"
    unzip -oq "$archive" -d models/vosk
  fi
done
echo "Voice setup complete. Start with .web-venv/bin/python -m coco.web.server"

