# 🤖 Kaori - AI Desktop Assistant

Kaori is a voice-controlled AI desktop assistant developed using Python and modern Artificial Intelligence technologies. It combines speech recognition, voice activity detection, intelligent command routing, AI-powered conversation, text-to-speech, and desktop automation into a single desktop application.

The project is designed as a final-year B.E. Computer Science and Engineering (Artificial Intelligence & Machine Learning) project.

---

## ✨ Features

### 🎙️ Voice Interaction

- Wake-word based activation
- Local speech-to-text using Faster-Whisper
- Voice Activity Detection using Silero VAD
- Continuous conversation mode
- Text input fallback when a microphone is unavailable

### 🧠 AI Conversation

- Google Gemini integration
- General knowledge question answering
- Conversational responses
- Intelligent routing between local commands and AI responses
- Graceful fallback when an AI backend is unavailable

### 🎯 Intelligent Command Routing

Kaori distinguishes between different types of user requests and routes them to the appropriate handler.

Examples:

- Time and date queries
- Application launching
- System commands
- Volume control
- Brightness control
- Screenshot commands
- Note-taking
- General knowledge questions
- Conversational requests

The command engine uses exact matching and fuzzy token-based matching to reduce incorrect command detection.

### 🖥️ Desktop Automation

Kaori can perform several desktop operations:

- Open applications
- Open URLs
- Increase/decrease volume
- Mute/unmute volume
- Increase/decrease screen brightness
- Take screenshots
- List system processes
- Lock the workstation
- Close the active window

### 📝 Notes

Kaori provides a simple local note-taking system.

Notes are stored locally and can be:

- Created using voice or text
- Read back through the assistant

### 🔊 Text-to-Speech

Kaori provides offline voice output using:

- `pyttsx3`
- Microsoft SAPI5 voices

If the optional Piper TTS engine is unavailable, the system gracefully falls back to pyttsx3.

### 🎨 Desktop HUD

The application includes a PyQt6-based animated desktop interface featuring:

- Frameless window
- Transparent HUD
- Animated assistant character
- Listening state
- Thinking state
- Speaking state
- Draggable interface
- Text input mode
- System tray integration

---

## 🏗️ System Architecture

```text
                 ┌─────────────────────┐
                 │       User          │
                 └──────────┬──────────┘
                            │
                     Voice / Text
                            │
                            ▼
                 ┌─────────────────────┐
                 │   Input Manager     │
                 └──────────┬──────────┘
                            │
                 ┌──────────▼──────────┐
                 │ Wake Word / VAD     │
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │   Faster-Whisper    │
                 │    Speech-to-Text   │
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Intent & Command   │
                 │      Engine         │
                 └───────┬─────┬───────┘
                         │     │
              Local Cmd  │     │ General Question
                         │     │
                         ▼     ▼
                ┌──────────┐ ┌──────────┐
                │ Desktop  │ │  Gemini  │
                │ Actions  │ │    AI    │
                └────┬─────┘ └────┬─────┘
                     │             │
                     └──────┬──────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │   Response Manager  │
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │      pyttsx3        │
                 │   Text-to-Speech    │
                 └──────────┬──────────┘
                            │
                            ▼
                    Spoken Response
