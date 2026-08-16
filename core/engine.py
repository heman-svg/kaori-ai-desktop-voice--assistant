import json
import logging
import os
import subprocess
import ctypes
import pyautogui
import screen_brightness_control as sbc
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
from comtypes import CLSCTX_ALL
import psutil
import requests
import yaml
from datetime import datetime
from rapidfuzz import process, fuzz
from core.brain import Brain

logger = logging.getLogger(__name__)

class CommandEngine:
    def __init__(self, commands_path, settings_path):
        self.commands_path = commands_path
        self.settings_path = settings_path
        self.notes_path = os.path.join(os.path.dirname(commands_path), 'notes.json')
        self.commands = self.load_commands()
        self.settings = self.load_settings()
        self.dev_mode = False
        
        # Identity
        self.name = "Kaori"
        self.personality_prefix = "Every day is a new sheet of music! "

        # AI backend (Gemini primary + Ollama fallback)
        self.brain = Brain(self.settings)

    def load_commands(self):
        if not os.path.exists(self.commands_path):
            return {}
        with open(self.commands_path, 'r') as f:
            return json.load(f)

    def load_settings(self):
        if not os.path.exists(self.settings_path):
            return {}
        with open(self.settings_path, 'r') as f:
            return yaml.safe_load(f)

    def find_match(self, text, threshold=70):
        text_lower = text.lower().strip()
        
        # 1. Identity Check
        identity_phrases = ["who are you", "what is your name", "introduce yourself"]
        if any(phrase in text_lower for phrase in identity_phrases):
            return "IDENTITY", {"action": "speak", "target": "I'm Kaori Miyazono! I believe music is freedom, and I'm here to bring some of that passion to your desktop!"}

        # 2. Time/Date Dynamic Intents (exact phrase check to prevent greedy matching)
        time_phrases = ["what time is it", "tell me the time", "current time", "what's the time"]
        if any(phrase in text_lower for phrase in time_phrases):
            return "TIME", {"action": "speak_time", "target": "The time is {time}. A beautiful moment for a melody!"}
            
        date_phrases = ["what is the date", "what day is it", "today's date", "tell me the date"]
        if any(phrase in text_lower for phrase in date_phrases):
            return "DATE", {"action": "speak", "target": f"Today is {datetime.now().strftime('%A, %B %d')}. Let's make it a masterpiece!"}

        # 3. Developer Mode Toggle
        if "dev mode" in text_lower or "developer mode" in text_lower:
            if any(word in text_lower for word in ["on", "enable", "activate", "start"]):
                self.dev_mode = True
                return "DEV_ON", {"action": "speak", "target": "Developer mode active! The stage is set for some technical composition."}
            elif any(word in text_lower for word in ["off", "disable", "deactivate", "stop"]):
                self.dev_mode = False
                return "DEV_OFF", {"action": "speak", "target": "Developer mode resting. Back to the soft melodies!"}

        # 4. Note Taking Dynamic Intent
        if text_lower.startswith("take a note") or text_lower.startswith("write down"):
            note_content = text_lower.replace("take a note", "").replace("write down", "").strip()
            if note_content:
                return "DYNAMIC_NOTE", {"action": "take_note", "content": note_content}

        # 5. Fuzzy Match from commands.json
        choices = list(self.commands.keys())
        result = process.extractOne(text_lower, choices, scorer=fuzz.token_set_ratio)
        
        if result and result[1] >= threshold:
            match_key = result[0]
            return match_key, self.commands[match_key]
            
        # 6. AI Fallback (Gemini / Ollama)
        ai_cfg = self.settings.get("ai", {})
        if ai_cfg.get("primary", "none") != "none":
            return "AI_QUERY", {"action": "ai_query", "query": text}
            
        return None, None

    def execute(self, command_key, command_data):
        action = command_data.get("action")
        target = command_data.get("target")
        confirmation = command_data.get("confirmation", "Done!")

        try:
            if action == "launch_app":
                subprocess.Popen(f"start {target}", shell=True)
                return f"{self.personality_prefix} I'm opening {command_key} for you. Let's get creative!"

            elif action == "speak_time":
                now = datetime.now().strftime("%I:%M %p")
                return target.replace("{time}", now)

            elif action == "lock_pc":
                ctypes.windll.user32.LockWorkStation()
                return "Locking the stage! Don't let the music stop while I'm gone."

            elif action == "volume_control":
                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                volume = ctypes.cast(interface, ctypes.POINTER(IAudioEndpointVolume))
                current_vol = volume.GetMasterVolumeLevelScalar()
                if target == "up":
                    volume.SetMasterVolumeLevelScalar(min(1.0, current_vol + 0.1), None)
                    return "Turning up the volume! Let the music fill the room!"
                elif target == "down":
                    volume.SetMasterVolumeLevelScalar(max(0.0, current_vol - 0.1), None)
                    return "Lowering the volume for a softer melody."
                elif target == "mute":
                    volume.SetMute(1, None)
                    return "Silence... for a dramatic pause."
                elif target == "unmute":
                    volume.SetMute(0, None)
                    return "And the music returns!"

            elif action == "brightness_control":
                current_brightness = sbc.get_brightness()[0]
                if target == "up":
                    sbc.set_brightness(min(100, current_brightness + 10))
                    return "Brightening the stage for a better performance!"
                elif target == "down":
                    sbc.set_brightness(max(0, current_brightness - 10))
                    return "Dimming the lights for a cozy vibe."

            elif action == "screenshot":
                desktop = os.path.join(os.path.expanduser("~"), "Desktop")
                filename = f"Kaori_Snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                path = os.path.join(desktop, filename)
                pyautogui.screenshot(path)
                return "Snapshot captured! I've saved this beautiful moment to your desktop."

            elif action == "list_processes":
                processes = sorted(psutil.process_iter(['name', 'cpu_percent']), key=lambda x: x.info['cpu_percent'], reverse=True)[:5]
                proc_list = ", ".join([f"{p.info['name']} ({p.info['cpu_percent']}%)" for p in processes])
                return f"Here's what's performing on your system right now: {proc_list}"

            elif action == "close_window":
                pyautogui.hotkey('alt', 'f4')
                return "Closing that window! Time for a new scene."

            elif action == "take_note":
                content = command_data.get("content")
                if not os.path.exists(self.notes_path):
                    notes = []
                else:
                    with open(self.notes_path, 'r') as f:
                        notes = json.load(f)
                notes.append({"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "content": content})
                with open(self.notes_path, 'w') as f:
                    json.dump(notes, f, indent=4)
                return f"I've jotted that down in my music sheets: {content}"

            elif action == "read_notes":
                if not os.path.exists(self.notes_path):
                    return "My music sheets are empty! You haven't given me any notes yet."
                with open(self.notes_path, 'r') as f:
                    notes = json.load(f)
                if not notes:
                    return "No notes found. Let's write something new!"
                return f"Your last note says: {notes[-1]['content']}. Every word is a beautiful note!"

            elif action == "ai_query":
                result = self.brain.get_response(command_data.get("query"))
                if result:
                    return result
                return "I tried to think about that, but all my musical notes are jumbled right now!"

            elif action == "speak":
                return target

            elif action == "stop_listening":
                return "__STOP_LISTENING__"

            elif action == "stop_speaking":
                return "__STOP_SPEAKING__"

        except Exception as e:
            return f"Oops! I hit a wrong note: {str(e)}"

        return "I heard you, but I'm not sure how to play that song yet. Try asking me something else!"

if __name__ == "__main__":
    pass
