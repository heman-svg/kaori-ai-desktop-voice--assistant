# Jarvis Personal Desktop Assistant: Setup Guide

## Introduction

Welcome to Jarvis, your personal AI desktop assistant for Windows, inspired by the iconic AI from Iron Man. Jarvis is designed to be a fully offline, privacy-focused assistant that integrates seamlessly with your Windows environment. This guide will walk you through the setup, configuration, and usage of Jarvis, from its core voice loop to advanced PC automation, smart home integration, productivity tools, and developer assistance.

## 1. System Requirements

- **Operating System**: Windows 10/11

- **Python**: Python 3.8+ (Python 3.12.10 was used during development)

- **Microphone**: A functional microphone for voice interaction.

## 2. Installation

### 2.1. Download Jarvis

First, ensure you have the Jarvis project files on your system. If you received them as a ZIP, extract them to a convenient location, for example, `D:\desk app\jarvis`.

### 2.2. Install Python Dependencies

Navigate to the Jarvis project directory in your PowerShell or Command Prompt:

```bash
cd "D:\desk app\jarvis"
```

Then, install all required Python packages using `pip`:

```
pip install -r requirements.txt
```

This command will install:

- `PyQt6`: For the graphical user interface (HUD and system tray).

- `rapidfuzz`: For fuzzy matching of voice commands.

- `pyttsx3`: For offline Text-to-Speech using Windows SAPI5.

- `openwakeword`: For lightweight, offline wake word detection.

- `faster-whisper`: For fast, local Speech-to-Text transcription.

- `pyautogui`: For PC automation tasks like screenshots and window control.

- `screen-brightness-control`: For adjusting screen brightness.

- `pycaw`: For controlling system volume.

- `psutil`: For listing system processes.

- `requests`: For optional Home Assistant and Ollama API calls.

- `PyYAML`: For reading `settings.yaml`.

- `python-dotenv`: For managing environment variables (though not strictly used in the offline MVP).

- `pyaudio`, `sounddevice`, `numpy`, `scipy`, `pywin32`, `comtypes`, `pygame`: Core audio and system interaction libraries.

## 3. Running Jarvis (Phase 1 MVP)

Once all dependencies are installed, you can launch Jarvis:

```
python main.py
```

Jarvis will start, and you should see a glowing orb (the HUD) on your screen and a Jarvis icon in your system tray. The console will show messages indicating its status.

### Basic Interaction:

1. **Wake Word**: Say **"Hey Jarvis"**. The HUD will change from a soft cyan pulse to a rapid red pulse, indicating it's listening for your command.

1. **Speak Command**: After the wake word, speak your command clearly (e.g., "What time is it?", "Open Chrome").

1. **Processing**: The HUD will turn green while Jarvis processes your command.

1. **Response**: Jarvis will speak his response, and the HUD will pulse gold.

## 4. Configuration

Jarvis's behavior is primarily controlled by two files in the `config/` directory:

### 4.1. `config/commands.json`

This JSON file defines all the commands Jarvis understands and the actions he performs. It uses a `trigger phrase` mapped to an `action` and its `parameters`.

**Structure:**

```json
{
    "trigger phrase": {
        "action": "action_type",
        "target": "parameter_for_action",
        "confirmation": "Jarvis's spoken confirmation"
    }
}
```

**Examples:**

- **`launch_app`**: Opens an application. `target` is the executable name (e.g., `chrome.exe`).

   ```json
   "open chrome": {"action": "launch_app", "target": "chrome.exe", "confirmation": "Opening Chrome now, sir."}
   ```

- **`speak_time`**: Jarvis tells the current time. `confirmation` can use `{time}` placeholder.

   ```json
   "what time is it": {"action": "speak_time", "confirmation": "The current time is {time}, sir."}
   ```

- **`lock_pc`**: Locks your computer.

   ```json
   "lock the screen": {"action": "lock_pc", "confirmation": "Locking the workstation, sir."}
   ```

- **`speak`**: Jarvis simply speaks the `target` text.

   ```json
   "who are you": {"action": "speak", "target": "I am Jarvis...", "confirmation": "I am Jarvis..."}
   ```

**Adding New Commands**: To add a new command, simply add a new entry to this JSON file. For example, to open Firefox:

```json
    "open firefox": {"action": "launch_app", "target": "firefox.exe", "confirmation": "Launching Firefox, sir."}
```

Jarvis uses **fuzzy matching** (via `rapidfuzz`), so slight variations in your spoken command will still match the `trigger phrase`.

### 4.2. `config/settings.yaml`

This YAML file controls global settings and enables/disables optional integrations.

**Default Content:**

```yaml
home_assistant:
  enabled: false
  url: "http://homeassistant.local:8123"
  token: "YOUR_LONG_LIVED_ACCESS_TOKEN_HERE"

user:
  name: "Sir"
  wake_word: "hey_jarvis"

stt:
  model_size: "base"
  device: "cpu"

tts:
  rate: 175
  volume: 1.0

ollama:
  enabled: false
  url: "http://localhost:11434"
  model: "llama3"
```

**Key Settings:**

- **`home_assistant`**: (Optional ) Enable and configure your Home Assistant integration. Set `enabled: true`, provide your Home Assistant instance URL, and a Long-Lived Access Token (generated in Home Assistant).

- **`ollama`**: (Optional) Enable and configure local LLM fallback via Ollama. Set `enabled: true`, ensure the `url` is correct (default is `http://localhost:11434` ), and specify the `model` you have downloaded (e.g., `llama3`).

- **`user`**: Customize Jarvis's address (`name`) and the `wake_word`.

- **`stt`**** / ****`tts`**: Advanced settings for Speech-to-Text and Text-to-Speech. Generally, defaults are recommended.

### 4.3. `config/notes.json`

This file stores your local notes. It's automatically managed by Jarvis when you use the note-taking commands. You can view its content directly to see your saved notes.

## 5. Phase-Specific Features & Usage

### 5.1. Phase 1: Core Voice Loop + HUD

- **Wake Word**: "Hey Jarvis"

- **STT**: Local transcription of your commands.

- **TTS**: Jarvis speaks responses using a natural Windows voice.

- **HUD**: Visual feedback for idle, listening, thinking, and speaking states.

### 5.2. Phase 2: PC Automation

These commands are added to `config/commands.json` and executed locally:

- **Volume Control**: "Volume up", "Volume down", "Mute", "Unmute"

- **Brightness Control**: "Brightness up", "Brightness down"

- **Screenshot**: "Take a screenshot" (saves to Desktop)

- **Process Management**: "List processes" (Jarvis lists top 5 CPU processes)

- **Window Management**: "Close active window" (sends Alt+F4)

### 5.3. Phase 3: Smart Home / IoT (Optional)

Requires `home_assistant: enabled: true` in `settings.yaml`.

- **Example Commands**: "Turn on the lights", "Turn off the lights" (these map to `light.all_lights` by default; customize `entity_id` in `commands.json` for specific devices).

### 5.4. Phase 4: General AI Assistant / Productivity

- **Take Notes**: "Take a note [your message]" (e.g., "Take a note to call mom at 5 PM"). Notes are saved to `config/notes.json`.

- **Read Notes**: "Read my notes" (Jarvis reads your most recent note).

### 5.5. Phase 5: Coding / Dev Assistant Mode (Optional)

- **Activate/Deactivate**: "Activate dev mode", "Disable dev mode"

- **Project Folder**: "Open project folder" (opens the directory where `main.py` is located).

- **Run Build**: "Run build" (executes `npm run build` by default; customize `target` in `commands.json` for other build commands).

- **Ollama Fallback**: If `ollama: enabled: true` in `settings.yaml` and Ollama is running locally, Jarvis will use it for questions not covered by `commands.json`.

## 6. Troubleshooting

- **Microphone Issues**: Ensure your microphone is properly connected and selected as the default input device in Windows settings. Check for `pyaudio` errors during installation; sometimes specific drivers are needed.

- **Command Not Recognized**: Check `config/commands.json` for correct phrasing. Remember fuzzy matching allows for slight variations.

- **Home Assistant/Ollama Connection**: Verify `url` and `token`/`model` in `config/settings.yaml`. Ensure Home Assistant/Ollama server is running and accessible from your machine.

- **HUD Not Appearing**: Check for PyQt6 installation issues or Python errors in the console when running `main.py`.

## 7. Future Enhancements

Jarvis is designed for extensibility. You can easily add new commands to `config/commands.json` or extend the `CommandEngine` in `core/engine.py` with new `action` types to introduce more complex functionalities.

Enjoy your personal AI assistant, sir!

