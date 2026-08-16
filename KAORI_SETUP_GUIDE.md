# Kaori Personal Desktop Assistant: Setup Guide

## Introduction

Welcome to **Kaori**, your personal AI desktop assistant, inspired by Kaori Miyazono from *Your Lie in April*. Kaori is a lively, music-loving, and privacy-focused assistant that brings a touch of passion to your Windows desktop.

## 1. Key Features

*   **Animated Character HUD**: Kaori replaces the traditional orb. She bobs, pulses, and tilts based on her state (idle, listening, thinking, speaking).
*   **Female Voice**: Kaori uses a natural-sounding female voice (Windows Zira or similar).
*   **Hybrid Input**: Interact with Kaori via voice (wake word: "Kaori") or by typing in the message box that appears when you hover over her.
*   **100% Offline**: All processing happens locally on your machine.

## 2. Installation & Running

### 2.1. Prerequisites
Ensure you have the required dependencies installed:
```powershell
pip install -r requirements.txt
```

### 2.2. Running Kaori
Launch the application from the project directory:
```powershell
python main.py
```

## 3. Interaction

*   **Wake Word**: Say **"Hey April"** to get her attention. She will bob more energetically and wait for your command.
*   **Text Input**: Hover your mouse over Kaori. A pink text box will appear. Type your command and press Enter.
*   **States**:
    *   **Idle**: Gentle bobbing.
    *   **Listening**: Rapid, excited bobbing.
    *   **Thinking**: Slight thoughtful tilt.
    *   **Speaking**: Vibrant pulsing and bobbing.

## 4. Commands & Customization

You can customize Kaori's responses and actions in `config/commands.json`. She already understands many system commands:
*   "Volume up/down"
*   "Take a screenshot"
*   "Open Chrome/Notepad"
*   "What time is it?"
*   "Take a note [content]"

## 5. Settings

Adjust her behavior in `config/settings.yaml`:
*   `wake_word`: Set to "kaori" by default.
*   `ollama`: Enable for more complex, personality-driven conversations if you have Ollama installed locally.

Enjoy your time with Kaori!
