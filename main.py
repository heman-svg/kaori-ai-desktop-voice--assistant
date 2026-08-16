import sys
import logging
import threading
import time
import os
import yaml
from PyQt6.QtWidgets import QApplication
from ui.hud import OrbWidget
from ui.tray import JarvisTray
from core.listener import Listener
from core.engine import CommandEngine
from core.speaker import Speaker

# ---------------------------------------------------------------------------
# Module-level logger — session lifecycle events are logged here.
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)


class KaoriApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.hud = OrbWidget()
        self.tray = JarvisTray(os.path.join(os.path.dirname(__file__), 'ui', 'icon.png'))
        
        base_dir = os.path.dirname(__file__)
        commands_path = os.path.join(base_dir, 'config', 'commands.json')
        settings_path = os.path.join(base_dir, 'config', 'settings.yaml')
        
        self.engine = CommandEngine(commands_path, settings_path)
        self.speaker = Speaker()
        self.listener = Listener()
        self.listener.on_partial_transcription = lambda text: self.hud.partial_transcription.emit(text)
        self.paused = False

        # ── Continuous Conversation configuration ─────────────────────────
        with open(settings_path, 'r') as f:
            settings = yaml.safe_load(f)
        cc_cfg = settings.get('continuous_conversation', {})
        self.cc_enabled: bool = cc_cfg.get('enabled', True)
        self.cc_active_timeout: float = float(cc_cfg.get('active_timeout', 5.0))
        self.cc_max_commands: int = int(cc_cfg.get('max_consecutive_commands', 10))
        self.cc_extend_on_interaction: bool = cc_cfg.get('extend_on_interaction', True)
        logger.info(
            "Continuous conversation — enabled=%s, timeout=%.1fs, "
            "max_commands=%d, extend=%s",
            self.cc_enabled, self.cc_active_timeout,
            self.cc_max_commands, self.cc_extend_on_interaction,
        )
        
        # Position Kaori in bottom right corner
        screen = self.app.primaryScreen().geometry()
        self.hud.move(screen.width() - self.hud.width() - 20, screen.height() - self.hud.height() - 60)
        self.hud.show()
        
        # Connect text input signal
        self.hud.command_entered.connect(self.handle_text_command)

        # Text box stays visible at all times, mic or no mic, so you can
        # always type to Kaori even while voice is also active.
        self.hud.show_input_always()
        
        # Start the main loop immediately
        threading.Thread(target=self.run_kaori, daemon=True).start()

    def run_kaori(self):
        # Initial greeting
        self.hud.state_changed.emit('speaking')
        if self.listener.mic_available:
            self.speaker.speak("Hello! I'm Kaori! Talk to me out loud, or type in the box below — whatever you like!")
            self.hud.state_changed.emit('idle')
            self.voice_loop()
        else:
            self.speaker.speak("Hello! I'm Kaori! I didn't find a microphone, so just type to me using the box below.")
            self.hud.state_changed.emit('idle')
            # No mic: nothing to poll for, the text box (already connected
            # to handle_text_command) drives everything from here.

    def handle_text_command(self, text):
        print(f"Text Input: {text}")
        threading.Thread(target=self.process_command, args=(text,), daemon=True).start()

    def process_command(self, command):
        """Process a single command through the engine and speak the response.

        Returns
        -------
        str or None
            The raw engine response string (e.g. ``"__STOP_LISTENING__"``),
            so callers can react to sentinel values.  Returns ``None`` when
            no match was found.
        """
        self.hud.state_changed.emit('thinking')
        key, data = self.engine.find_match(command)
        
        if key:
            response = self.engine.execute(key, data)
        else:
            response = "I'm not sure how to help with that, but let's keep playing!"

        if response == "__STOP_LISTENING__":
            self.paused = True
            self.hud.state_changed.emit('speaking')
            self.speaker.speak("Standing by, sir.")
            self.hud.state_changed.emit('idle')
            return response

        if response == "__STOP_SPEAKING__":
            self.speaker.stop()
            self.hud.state_changed.emit('idle')
            return response
        
        self.hud.state_changed.emit('speaking')
        self.speaker.speak(response)
        self.hud.state_changed.emit('idle')
        return response

    # ── Voice interaction loop ─────────────────────────────────────────────

    def voice_loop(self):
        while True:
            self.hud.state_changed.emit('idle')
            if self.listener.listen_for_wake_word():
                if self.paused:
                    # Wake word itself resumes Kaori after a "stop" command
                    self.paused = False
                    self.hud.state_changed.emit('speaking')
                    self.speaker.speak("I'm back, sir!")
                    self.hud.state_changed.emit('idle')
                    continue

                # ── First command (always requires wake word) ──────────
                self.hud.state_changed.emit('listening')
                command = self.listener.transcribe_command()
                self.hud.partial_transcription.emit("")  # clear live text
                
                if command:
                    print(f"Voice User: {command}")
                    response = self.process_command(command)

                    # If the user asked to stop, skip the session loop
                    if response in ("__STOP_LISTENING__", "__STOP_SPEAKING__"):
                        continue

                    # ── Continuous conversation session ────────────────
                    if self.cc_enabled:
                        self._run_conversation_session()
                
            time.sleep(0.1)

    def _run_conversation_session(self):
        """Run an active-listening session for follow-up commands.

        After the first wake-word-triggered command has been handled, this
        method keeps Kaori in listening mode for up to
        ``cc_active_timeout`` seconds, allowing the user to issue follow-up
        commands without repeating the wake word.

        The session ends when:
        • No speech is detected within the timeout.
        • ``cc_max_commands`` consecutive commands have been processed.
        • The user issues a "stop listening" / "stop speaking" command.
        • An unexpected error occurs (logged and swallowed).
        """
        consecutive = 0
        logger.info(
            "Continuous conversation session started "
            "(timeout=%.1fs, max=%d, extend=%s).",
            self.cc_active_timeout, self.cc_max_commands,
            self.cc_extend_on_interaction,
        )
        print("Session active — listening for follow-up commands...")

        try:
            while consecutive < self.cc_max_commands:
                # Visual + console feedback: Kaori is still listening
                self.hud.state_changed.emit('listening')
                print(f"Waiting for follow-up ({self.cc_active_timeout:.0f}s timeout)...")

                command = self.listener.transcribe_command(
                    initial_wait_timeout=self.cc_active_timeout,
                )
                self.hud.partial_transcription.emit("")  # clear live text

                if not command:
                    # Timeout — no speech detected
                    logger.info(
                        "Session ended — no follow-up speech within %.1fs.",
                        self.cc_active_timeout,
                    )
                    print("No follow-up detected — session ended.")
                    break

                consecutive += 1
                logger.info(
                    "Follow-up command %d/%d: %s",
                    consecutive, self.cc_max_commands, command,
                )
                print(f"Voice User (follow-up #{consecutive}): {command}")

                response = self.process_command(command)

                # Sentinel responses break the session immediately
                if response in ("__STOP_LISTENING__", "__STOP_SPEAKING__"):
                    logger.info("Session ended — user issued stop command.")
                    print("Session ended — stop command received.")
                    return  # skip the "returning to sleep" message below

            else:
                # Exhausted max consecutive commands
                logger.info(
                    "Session ended — reached max consecutive commands (%d).",
                    self.cc_max_commands,
                )
                print(f"Session ended — max commands ({self.cc_max_commands}) reached.")

        except Exception as exc:
            logger.error(
                "Unexpected error during conversation session: %s", exc,
                exc_info=True,
            )
            print(f"Session error: {exc}")

        # Return to wake-word mode
        self.hud.state_changed.emit('idle')
        print("Returning to wake-word detection...")

    def run(self):
        sys.exit(self.app.exec())

if __name__ == '__main__':
    print("Kaori is ready!")
    kaori = KaoriApp()
    kaori.run()