# COCO — AI Desk Companion

## Family web app

### Optional OLED face on Raspberry Pi 4

After wiring and powering up, open **Parent → Test OLED expressions**. The response reports whether Coco successfully sent a frame to the display. When connected, the panel cycles through 12 animations for two seconds each. If it stays blank, run `cd ~/coco && .web-venv/bin/python -m coco.display` on the Pi. Coco checks bus 1 and the two OLED addresses (0x3C and 0x3D). An address confirms a responding device; use the module listing to identify its controller.

### Task timers and the progress tracker

In Child mode, tap **Start timer** beside today's task and **Pause timer** when taking a break. Starting another task, completing the task, signing out, or pausing the account stops its timer. A timer continues while the app is closed and counts at most through local midnight. In either workspace, **Progress tracker** charts the seven days ending on the selected date. Switch between timed minutes and messages sent to Coco, inspect per-task totals, or tap **Refresh totals**. Historical activities remain visible; earlier tasks have no inferred duration. The offline companion recognizes common conversational cues and remembers the last topic briefly for follow-ups within that session.

### OLED wiring and configuration

Coco defaults to a **3.3 V-compatible, four-pin SSD1306 I²C OLED, 128×64, address 0x3C**. Enable the header bus once on the Pi with `sudo raspi-config nonint do_i2c 0`. Shut down with `sudo poweroff`, disconnect power, and wire by the labels printed on the module:

| OLED | Pi signal | Physical header pin |
| --- | --- | --- |
| VCC or VDD | 3.3 V | 1 |
| GND | Ground | 6 |
| SDA | GPIO2 / SDA1 | 3 |
| SCL or SCK (I²C clock) | GPIO3 / SCL1 | 5 |

Restore power. The Coco service starts the face and retries a missing display every 10 seconds. Coco blinks at rest, shows listening waves while the phone records, and looks thoughtful during recognition and reply preparation. During playback its mouth moves with a happy, caring, sad, indignant, surprised, curious, proud or sleepy expression chosen for the conversation. Hearts and stars appear beside the face.

For a four-pin SH1106 128×64 display, an SSD1306 128×32, or a module strapped to address 0x3D, use `systemctl --user edit coco` on the Pi and add a `[Service]` section with the relevant overrides, such as `Environment=COCO_OLED_DRIVER=sh1106`, `Environment=COCO_OLED_HEIGHT=32` (SSD1306 only), or `Environment=COCO_OLED_ADDRESS=0x3d`. Restart with `systemctl --user restart coco`. Use `COCO_OLED_DRIVER=off` to disable the display. Check your board’s datasheet if it has SPI or additional control pins.

Open **Unit admin** from the parent workspace. The first setup requires the signed-in parent’s current password and a separate admin password for that Pi. Subsequent admin sign-ins also work from the parent sign-in screen. The portal shows children under their parent. To delete an account, review the affected accounts and type its username. Parent deletion removes its children, tasks, activity history and family sessions in the same transaction. The unit admin password remains available when a new family is set up. Admin sessions expire after 15 minutes or when you select **Lock portal**.

### Connect to the installed Pi

On Android 8 or later, install the signed `data/android/Coco.apk` from the paired computer once. Open **Coco** while connected to the Pi’s Wi-Fi. The app resolves the Pi’s name or discovers its Wi-Fi service and trusts the Pi’s public certificate inside the app. At first-parent setup, tap **Hear setup code on Coco** and enter the digits spoken by the Pi. Later sign-ins use the family accounts. A successful child sign-in plays a welcome on the Pi if the parent has enabled voice.

The build uses the public certificate in `data/phone/Coco-WiFi-CA.crt`. Run `python android/build.py --help` for the Android SDK and JDK paths. Keep the signing key and password in `data/android` private for future updates. Only distribute `Coco.apk`. The Pi advertises the app with the enabled user unit `scripts/coco-discovery.service`, using the system Python packages for D-Bus and GLib and the Avahi daemon.

On a phone connected to the Pi’s Wi-Fi, open [Coco on Wi-Fi](https://coco.local:8443). Copy the public `data/wifi/Coco-WiFi-CA.crt` from the Pi through a trusted channel and install it as a trusted CA on the phone once. If you already have a parent account, sign in with it. For first-time parent registration on Wi-Fi, read `~/coco/data/wifi/pairing-code.txt` on the Pi and enter that code on the signup form. An existing parent can also create the account from the paired computer during initial setup.

The Pi serves HTTPS on port 8443 for clients on the same IPv4 Wi-Fi subnet. The existing local listener is on port 8080. The TLS private keys and the database stay on the Pi. To reproduce the phone configuration on the installed system, run from `~/coco`:

    mkdir -p ~/.config/systemd/user/coco.service.d
    install -m 644 scripts/coco-wifi.conf ~/.config/systemd/user/coco.service.d/wifi.conf
    install -m 644 scripts/coco-wifi-renew.service scripts/coco-wifi-renew.timer ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user restart coco
    systemctl --user enable --now coco-wifi-renew.timer

On the paired Windows computer, open [Coco on the Pi](http://localhost:8081). If the tunnel has closed, double-click `scripts/open-coco.cmd`, keep its window open, and visit the same address. This connects to the app and database on `coco.local`. On the Pi itself, open [Coco locally](http://127.0.0.1:8080).

The launcher uses the dedicated Windows SSH key `%USERPROFILE%\.ssh\id_ed25519_coco_pi`. To install the boot service again from the Pi checkout at `~/coco`, install the voice environment first, then run:

    mkdir -p ~/.config/systemd/user
    install -m 644 scripts/coco.service ~/.config/systemd/user/coco.service
    systemctl --user daemon-reload
    systemctl --user enable --now coco

The installed Pi has user lingering enabled so Coco starts before desktop sign-in. Check service status with `systemctl --user status coco` and logs with `journalctl --user -u coco`.

### Start a local development instance

Run from this project folder with Python 3.10 or later. Accounts, tasks and activity work with the Python standard library alone.

    python -m coco.web.server

Open [the local workspace](http://127.0.0.1:8080). On first launch, create the household’s parent account. Choose **Add child** and give each child a username and password. After signing out, select **Child** to use those credentials. Each installation supports one parent and multiple children.

The parent can assign or remove dated tasks, review daily activity, save a per-child system prompt, allow voice, pause access and reset child passwords. Pausing or resetting a password revokes that child’s sessions. Children can complete their own tasks for today, review past days and ask Coco about the current task list. Dates and activity times follow the Pi’s local timezone.

### Raspberry Pi 4 voice setup

In the project folder on 64-bit Raspberry Pi OS, run these commands as your normal desktop user. The installer uses sudo for system packages and downloads the missing English speech models. It reuses the Amy voice files if present.

    bash scripts/setup-pi.sh
    .web-venv/bin/python -m coco.web.server

Open the local workspace in Chromium on the Pi. In child mode, press **Use microphone** and allow browser microphone access. Speak, then pause or press **Finish recording**. The browser sends mono PCM to Vosk on the Pi. Piper synthesizes the reply and plays it through the Pi’s default ALSA output. If opening that output fails, Coco enumerates playback devices and tries them in order. To select between multiple working outputs, set the desired one as the Pi’s default.

To use a laptop microphone with the Pi speaker, start the server on the Pi and run the following on the laptop, replacing the SSH username and hostname with yours. SSH must already be available on the Pi. Open [the forwarded workspace](http://localhost:8081) on the laptop. This supplies the localhost context browsers require for microphone access. Stop the tunnel with Ctrl+C.

    ssh -N -L 8081:127.0.0.1:8080 pi@raspberrypi.local

If the microphone is unavailable, check the browser’s site permission or type a message. If playback fails, the reply stays visible. Run `aplay -l` on the Pi to list playback devices and use the Pi’s sound settings to check volume and the selected output.

### Family chat and Groq

The web app stores credentials as salted scrypt hashes. SQLite keeps settings, dated tasks and activity in `data/family.sqlite3`. Back up the data directory with the app stopped. Voice recordings and conversation text are processed for the current request. The activity log records the interaction type.

For conversational replies, set GROQ_API_KEY in the project .env on the Pi and run `systemctl --user restart coco`. Coco uses openai/gpt-oss-20b with low reasoning effort on Groq. Typed messages and local microphone transcripts use the same conversation. Groq receives the message, up to six recent exchanges from that login, the child’s display name, parent instructions and up to 20 task titles with their completion status. Audio stays on the Pi after upload. Recent turns are held in Pi memory and expire after ten minutes of inactivity. Without a key, Coco uses its local replies. A rejected key, network failure or Groq usage limit appears in the chat.

The web server reads environment variables from the launching shell. Set `COCO_DB` to change the database path, or `COCO_PIPER_MODEL` and `COCO_VOSK_MODEL` to select other installed models. The default listener is local to the machine. Use `--port` to choose another port.

### Check the web app

    python -m unittest discover -s tests -p test_web.py -v

## Original command-line prototype

COCO is a modular Python AI companion prototype designed
for children aged 5–8.

## Features

- Groq-hosted conversational AI
- Keyboard input
- Optional microphone input using Vosk
- Local speech generation using Piper
- Temporary in-memory conversation history
- Configurable model paths and behaviour
- Graceful handling of optional audio failures

## Requirements

- Raspberry Pi 4 or compatible Linux computer
- Python 3.10 or newer
- Internet access for Groq API requests
- Groq API key
- Audio output device
- Optional compatible microphone input device

## Setup

1. Create and activate a Python virtual environment.
2. Install requirements.txt.
3. Copy .env.example to .env.
4. Add your Groq API key to .env.
5. Download the Piper voice model.
6. Download and extract the Vosk model.
7. Run the application.

## Start

    source .venv/bin/activate
    python main.py

## Commands

- /help
- /reset
- /quit

## Privacy

Conversation history is kept in memory during the session.
The application does not intentionally persist conversations.
Messages submitted to Groq are processed by a hosted service.

## Safety

This is a prototype. It is not a substitute for adult
supervision, professional advice, or emergency services.
