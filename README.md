# HomeGPT

HomeGPT runs **Badi**, a voice assistant for a model house. A Windows PC handles speech recognition, spoken replies, music, and the optional Android dashboard. Two USB boards control the house.

| Board | Role | Firmware |
| --- | --- | --- |
| Seeed Studio XIAO ESP32-S3 | Four lights, house microphone, speaker, and talk button | [V4 sketch](HomeGPT_ESP32_V4/HomeGPT_ESP32_V4.ino) |
| Arduino Uno | LCD, DHT11 temperature and humidity, fan, and kitchen IR demo | [Uno sketch](HomeGPT_Arduino/HomeGPT_Arduino.ino) |

**Moving the same house to another PC?** Keep the existing V4 and Uno firmware. Set up Python and the speech model once, then connect both boards. The controllers detect USB devices automatically, so the COM numbers can change. Both boards are required, even when using the laptop microphone.

## 1. Set up a Windows PC

1. Clone this repository or use **Code → Download ZIP** on GitHub and extract it. Open the folder containing `START_HOMEGPT.cmd` and `racul.py`. Type `cmd` in File Explorer's address bar and press Enter. Run the commands below in that **Command Prompt**.
2. Install **64-bit Python 3.10** with pip and the Python launcher. The [Python 3.10.11 release page](https://www.python.org/downloads/release/python-31011/) includes a Windows installer. Both launchers explicitly select Python 3.10. Reopen Command Prompt after installation.
3. Verify the interpreter and install the packages for the controllers, Windows speech, dashboard, and optional online features.

```bat
py -3.10 --version
py -3.10 -m pip install pyserial vosk pywin32 Flask openai
py -3.10 -c "import serial, vosk, win32com.client, flask, openai; print('Imports OK')"
```

4. Check for `vosk-model-small-en-us-0.15\am\final.mdl`. If missing, download **vosk-model-small-en-us-0.15** from the [Vosk model list](https://alphacephei.com/vosk/models) and extract it beside `racul.py`. The model is required even when using online speech. Avoid nesting two folders with the same model name.

```text
HomeGPT/
├── START_HOMEGPT.cmd
├── START_EXHIBIT.cmd
├── racul.py
├── racul_exhibit.py
└── vosk-model-small-en-us-0.15/
    ├── am/
    ├── conf/
    ├── graph/
    └── ivector/
```

## 2. Get the configuration files

Cloning the repository or extracting **Code → Download ZIP** includes [`.env.example`](.env.example) and [`.gitignore`](.gitignore) alongside `START_HOMEGPT.cmd`. If you downloaded individual files, open each link and choose **Download raw file** on GitHub. Keep the leading dots. Run `dir /a` in Command Prompt to check the filenames. In File Explorer, enable **View → Show → File name extensions** to spot an accidental `.txt` ending.

| File | Purpose | Include in Git? |
| --- | --- | --- |
| `.env.example` | Shared template with blank API key fields | Yes |
| `.gitignore` | Rules that exclude local secrets, generated apps, and other private files | Yes |
| `.env` | Optional private settings for this PC, stored as plain text | No |

**Already using Windows environment variables?** Keep them. You can skip creating `.env` if Windows already supplies your settings or you only want offline defaults.

To create a private copy on a new PC, run these commands from the project folder in **Command Prompt**. The first command preserves any existing file.

```bat
if not exist .env copy .env.example .env
notepad .env
```

Fill in only the settings you need. Save as UTF-8 and restart HomeGPT when safe. Use one `NAME=value` per line. Quotes around a value are optional. Put comments on separate lines starting with `#`. No extra Python package is required.

**Settings priority** runs from Windows environment variables to `.env` to local fallback files and built-in defaults. Blank entries in `.env` are ignored. If you change Windows user variables, open a new Command Prompt. Both launchers read the same project file, regardless of the working directory.

| Setting | Where to get it or what to enter |
| --- | --- |
| `OPENAI_API_KEY` | Create your own key on the [OpenAI API keys page](https://platform.openai.com/api-keys). Copy it only into your private settings. [OpenAI key guide](https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key) |
| `HOMEGPT_MODEL` | Optional model ID available to your OpenAI account. Leave blank for the project default. |
| `GOOGLE_MAPS_API_KEY` | For Maps and weather, follow the [Google key guide](https://developers.google.com/maps/documentation/weather/get-api-key) and [voice setup](START_HERE.txt). Leave blank to use the protected key saved by `SETUP_GOOGLE.cmd`. |
| `HOMEGPT_LOCATION` | Optional city and country for local searches. Leave blank to use `location.local.txt` or specify a city when asking. |
| `HOMEGPT_HOST` | Leave blank for automatic network selection. If needed, use the active adapter's private IPv4 address from `ipconfig`. The Android generator reads the same setting. |
| `HOMEGPT_VOLUME`, `HOMEGPT_SPEECH_RATE` | House speech and beep volume (1–100, default 100) and Windows voice rate (−10 to 10, default 0). |
| `HOMEGPT_VOICE` | Optional setting for the standalone `badi_voice.py` helper. Both controllers use Windows speech. |

### Check Git privacy before pushing

In a Git checkout, run the following commands. A downloaded ZIP has no Git history or repository metadata. For a new repository created from a ZIP, run `git init -b main` first.

```bat
git check-ignore -v .env
git ls-files -- .env
git status --short -- .env .env.example .gitignore
```

The first command should show an ignore rule. The second should print nothing. The third can show changes to the two shared files. If `.env` is tracked, stop before pushing. Run `git rm --cached -- .env` to keep it on disk and remove it from the Git index. [Git's ignore rules](https://git-scm.com/docs/gitignore) only apply to untracked files. Rotate any exposed keys. Never paste secrets into the template, commit a private app archive, or share a ZIP of your working folder.

## 3. Connect the house

Use two USB data cables. Close Arduino Serial Monitor, Serial Plotter, and any other program using either port. Check that Windows sees both boards without starting HomeGPT.

```bat
py -3.10 -m serial.tools.list_ports -v
```

For **new or unprogrammed boards**, match the wiring to the sketches before uploading firmware in Arduino IDE. Uploading replaces the existing sketch. The Windows launchers do not flash either board.

- **ESP32-S3** — Select XIAO ESP32S3, Hardware CDC and JTAG, and enable USB CDC On Boot. See the [V4 build notes](HomeGPT_ESP32_V4/README.md) for the tested ESP32 core and compile command.
- **Uno** — Select Arduino Uno. Install the `hd44780` and `DHT sensor library` libraries and their dependencies through Library Manager. The sketch uses D2 for the DHT11, D4 for fan control, A0 for the IR sensor, and I²C for the LCD.

## 4. First run

**Run only one controller at a time.** Badi's voice and beep default to 100% volume. Start with the following command to use local recognition and disable the phone server. No API key is required.

```bat
START_HOMEGPT.cmd --offline --no-phone
```

Look for both COM ports, `V4 audio handshake confirmed`, `House microphone ready`, and `BADI READY`. Say **“Badi”**, wait for the beep, then ask **“What's the current room condition?”** Compare the reply with the LCD. You can also hold the house talk button while speaking and release it when finished.

Keep the console open. **Ctrl+C requests that all four lights and the fan switch off.** Stop only when that is safe, including before switching controllers.

## Which launcher should I use?

| Goal | Run from the project folder |
| --- | --- |
| Everyday V4 use with the house mic and speaker | `START_HOMEGPT.cmd` |
| Exhibit with Windows and house speakers | `START_EXHIBIT.cmd` |
| Exhibit with the house mic, local speech, and no dashboard | `START_EXHIBIT.cmd --mic house --offline --no-phone` |
| V3 compatibility or laptop mic for music controls | `START_HOMEGPT.cmd --dual-mic` |
| House button only, without wake detection or music | `py -3.10 racul.py --button-only --offline --no-phone` |

In Exhibit Mode, choose **L** for laptop, **H** for house, or **A** for automatic selection. The prompt defaults to laptop after 10 seconds. Passing arguments skips the menu, so specify `--mic laptop`, `--mic house`, or `--mic auto`. Allow microphone access for Windows desktop apps when using laptop or automatic input. The physical button always uses the house microphone.

Both launchers enable the phone server by default. Use `--no-phone` to disable it. Use `--offline` to disable OpenAI calls. These switches are independent. Add `--no-follow-up` to require a wake phrase or button for each turn.

## Optional features

### Online speech and chat

Set `OPENAI_API_KEY` in Windows or your private `.env` and launch without `--offline`. If needed, set `HOMEGPT_MODEL` to a model your account can access that supports the Responses API and structured JSON output. Check the console for the selected model or offline status.

Wake detection runs locally. In online mode, activated recordings, transcripts, and recent conversation context may go to OpenAI. Follow-up beeps open another listening window. Console output can include transcripts. API use may incur charges.

### Android dashboard

The MIT App Inventor dashboard controls devices and displays sensor readings and foreground kitchen alerts. It does not supply a phone microphone.

1. Connect the phone and PC to the same trusted private network. Launch without `--no-phone`. Allow private-network firewall access if prompted. Keep the pairing code private.
2. Open a second Command Prompt in the project folder under the same Windows account. The generator and controller automatically select the PC address and share a per-user pairing code. If Windows selects the wrong adapter, set the user variable `HOMEGPT_HOST` to the PC's private IPv4 address and restart both terminals.
3. **Back up any App Inventor edits first.** Running `py -3.10 build_homegpt_app.py` overwrites `HomeGPTAlerts.aia`.
4. Only if you trust MIT App Inventor with the embedded pairing code, import that private archive into [MIT App Inventor](https://ai2.appinventor.mit.edu/). Use AI Companion or build and install an APK. Tap **Connect** and verify temperature and humidity. Rebuild and reimport if the PC address or pairing code changes.

The dashboard uses unencrypted HTTP on TCP port 5000. Keep it on a trusted LAN and never forward that port to the internet. The archive and APK contain pairing information. See [phone setup](PHONE_SETUP.txt) for pairing resets and network troubleshooting. Kitchen alerts are a foreground demonstration only.

### Music, custom phrases, and Google services

- Put your own MP3 files in `music/` or its subfolders and restart. See the [music guide](music/README.txt) for aliases and playback commands.
- For personal phrases, copy `local_commands.json` to `local_commands.local.json` if the private copy does not already exist. Edit the private copy and restart. It replaces the entire public list in both modes. See [voice setup](START_HERE.txt) for routines, speaker settings, and follow-ups.
- For Maps and weather, configure Places API (New), Routes API, and Weather API as described in the voice guide. Use one key source. If you prefer Windows-protected storage, leave `GOOGLE_MAPS_API_KEY` unset in Windows and blank in `.env`, then run `SETUP_GOOGLE.cmd`. Setup performs live lookups that may incur charges.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Python 3.10 missing or import fails | Run `py -3.10 --version` and use `py -3.10 -m pip` for installation. A different default Python can have different packages. |
| A board prints as `None` | Check USB data cables and Device Manager. Compare the port listing with ESP32 `303A:1001` and Uno vendor `2341` or `2A03` with product `0043` or `0001`. Clones with other USB IDs may need detection changes. |
| Access denied on a COM port | Close Serial Monitor and check for another running controller. |
| V4 handshake fails | Verify the ESP32 firmware and USB settings. For an existing V3 board, use the standard launcher with `--dual-mic` as the first argument. |
| Vosk cannot load the model | Check the extracted directory tree above. The controllers also search one level above the project folder. |
| Dashboard cannot connect | Check the PC address, private firewall profile, pairing code, and whether guest Wi-Fi blocks device communication. |

## Check a fresh installation

Run `py -3.10 -m unittest test_app_project` to check the dashboard generator, simulated device routes, and shared voice commands. The test creates a temporary archive with dummy pairing data. It does not require the model, connected boards, or an existing Android project.

## Before publishing a fork or project copy

Keep per-PC overrides in the ignored files described above. Copy only the public defaults to another PC and generate a new paired app there. Never share the controller console output without removing pairing data and transcripts.

- Review the staged file list and diff before pushing. Keep API keys, pairing codes, `*.key`, `*.aia`, and `*.apk` private, including copies inside backups. Remove local addresses and personal details from public files.
- Prefer downloading Vosk separately. Exclude any nested `vosk-model-small-en-us-0.15/HomeGPT/` project copy, which can contain private Android archives.
- Review custom commands, handoff notes, recordings, music, firmware backups, and build artifacts. Publish only files you intend to share and have rights to distribute.
