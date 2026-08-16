"""Text-to-Speech module for Kaori.

Provides two TTS backends:

- **Piper** (``engine: "piper"``) — Fast, offline, neural TTS with natural
  human-like speech.  Voice models are auto-downloaded from Hugging Face on
  first run and cached locally.  Audio is streamed chunk-by-chunk via
  ``sounddevice`` so speech begins as soon as the first synthesis chunk is
  ready.

- **pyttsx3** (``engine: "pyttsx3"``) — Legacy, robotic-sounding TTS using
  the system speech engine (SAPI5 on Windows).  Kept as an automatic
  fallback when Piper is unavailable.

The public :class:`Speaker` class reads ``settings.yaml`` to choose the
backend and delegates all calls.  Its interface is unchanged from the
original single-backend implementation, so **no changes are required in
callers** (e.g. ``main.py``).
"""

import logging
import os
import threading
from pathlib import Path
from typing import Optional

import yaml

# ---------------------------------------------------------------------------
# Module-level logger
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Hugging Face base URL for Piper voice models (v1.0.0 release)
# ---------------------------------------------------------------------------
_HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0"


# ═══════════════════════════════════════════════════════════════════════════
#  Internal backends — not imported directly; Speaker delegates to them.
# ═══════════════════════════════════════════════════════════════════════════


class _LegacySpeaker:
    """Original pyttsx3-based TTS backend (renamed from the old Speaker).

    Behaviour is identical to the previous implementation: selects a female
    system voice, honours ``tts.rate`` from settings, and supports mid-
    sentence stop via a word-event callback.
    """

    def __init__(self, settings: Optional[dict] = None):
        import pyttsx3

        self.engine = pyttsx3.init()

        # Set voice to a female one
        voices = self.engine.getProperty('voices')
        # Look for a female voice (usually index 1 or contains "Female" or "Zira")
        for voice in voices:
            if "Zira" in voice.name or "Female" in voice.name:
                self.engine.setProperty('voice', voice.id)
                break
        else:
            # Fallback to second voice if specific female voice not found
            if len(voices) > 1:
                self.engine.setProperty('voice', voices[1].id)

        tts_cfg = settings.get('tts', {}) if settings else {}
        rate = int(tts_cfg.get('rate', 175))
        self.engine.setProperty('rate', rate)

        self.is_speaking = False
        self._stop_requested = False
        logger.info("Legacy pyttsx3 TTS initialised (rate=%d).", rate)

    # ── Public interface ──────────────────────────────────────────────────

    def speak(self, text: str) -> None:
        print(f"Kaori: {text}")
        self.is_speaking = True
        self._stop_requested = False

        # Bail out mid-sentence if stop() is called while speaking.
        def on_word(name, location, length):
            if self._stop_requested:
                self.engine.stop()

        self.engine.connect('started-word', on_word)
        self.engine.say(text)
        self.engine.runAndWait()
        self.is_speaking = False

    def stop(self) -> None:
        """Interrupt whatever is currently being spoken."""
        self._stop_requested = True
        try:
            self.engine.stop()
        except Exception:
            pass
        self.is_speaking = False

    def speak_async(self, text: str) -> None:
        thread = threading.Thread(target=self.speak, args=(text,), daemon=True)
        thread.start()


class _PiperSpeaker:
    """Neural TTS backend using Piper (fully offline after first model download).

    Synthesises speech with ``PiperVoice.synthesize_stream_raw()`` and plays
    audio chunks through ``sounddevice.OutputStream`` in real time — speech
    starts as soon as the first chunk is generated, not after the whole text
    is synthesised.

    Voice models are automatically downloaded from Hugging Face on first use
    and cached under ``data_dir`` (default: ``jarvis/models/piper/``).
    """

    def __init__(self, settings: dict):
        tts_cfg = settings.get('tts', {})
        piper_cfg = tts_cfg.get('piper', {})

        self.voice_name: str = piper_cfg.get('voice', 'en_US-amy-medium')
        self.volume: float = float(tts_cfg.get('volume', 1.0))

        # Synthesis parameters (passed to synthesize_stream_raw)
        self.speaker_id: Optional[int] = piper_cfg.get('speaker_id')
        if self.speaker_id is not None:
            self.speaker_id = int(self.speaker_id)
        self.length_scale: float = float(piper_cfg.get('length_scale', 1.0))
        self.noise_scale: float = float(piper_cfg.get('noise_scale', 0.667))
        self.noise_w: float = float(piper_cfg.get('noise_w', 0.8))
        self.sentence_silence: float = float(
            piper_cfg.get('sentence_silence', 0.3)
        )

        # Resolve data directory for cached voice models
        data_dir_raw = piper_cfg.get('data_dir')
        if data_dir_raw:
            self.data_dir = Path(data_dir_raw)
        else:
            base_dir = Path(__file__).resolve().parent.parent
            self.data_dir = base_dir / 'models' / 'piper'
        self.data_dir.mkdir(parents=True, exist_ok=True)

        # Download model if needed, then load PiperVoice
        model_path = self._ensure_model()

        from piper.voice import PiperVoice
        self._voice = PiperVoice.load(str(model_path))
        self._sample_rate: int = self._voice.config.sample_rate

        self.is_speaking = False
        self._stop_requested = False

        logger.info(
            "Piper TTS initialised — voice=%s, sample_rate=%d, "
            "length_scale=%.2f, volume=%.1f",
            self.voice_name, self._sample_rate,
            self.length_scale, self.volume,
        )

    # ── Model management ──────────────────────────────────────────────────

    def _ensure_model(self) -> Path:
        """Return the path to the ``.onnx`` model, downloading if absent.

        Both the ``.onnx`` model and its ``.onnx.json`` config are required.
        If either is missing, both are downloaded from Hugging Face.

        Returns
        -------
        Path
            Absolute path to the ``.onnx`` model file.

        Raises
        ------
        RuntimeError
            If the download fails (caller catches this and falls back).
        """
        model_path = self.data_dir / f"{self.voice_name}.onnx"
        config_path = self.data_dir / f"{self.voice_name}.onnx.json"

        if model_path.exists() and config_path.exists():
            logger.info("Piper voice model found at %s", model_path)
            return model_path

        logger.info(
            "Piper voice '%s' not found locally — downloading...",
            self.voice_name,
        )
        print(f"Downloading Piper voice: {self.voice_name} (first-time setup)...")

        for suffix in (".onnx", ".onnx.json"):
            url = self._build_download_url(suffix)
            dest = self.data_dir / f"{self.voice_name}{suffix}"
            self._download_file(url, dest)

        logger.info("Piper voice download complete.")
        print("Voice download complete!")
        return model_path

    @staticmethod
    def _parse_voice_name(voice_name: str) -> tuple[str, str, str, str]:
        """Parse ``{locale}-{speaker}-{quality}`` into URL path components.

        Parameters
        ----------
        voice_name : str
            e.g. ``"en_US-amy-medium"``.

        Returns
        -------
        tuple[str, str, str, str]
            ``(lang, lang_region, speaker, quality)``
            e.g. ``("en", "en_US", "amy", "medium")``.
        """
        parts = voice_name.split("-")
        if len(parts) < 3:
            raise ValueError(
                f"Invalid Piper voice name '{voice_name}' — expected "
                f"format: locale-speaker-quality (e.g. en_US-amy-medium)"
            )
        lang_region = parts[0]           # "en_US"
        speaker = "-".join(parts[1:-1])  # handle unlikely multi-hyphen names
        quality = parts[-1]              # "medium"
        lang = lang_region.split("_")[0] # "en"
        return lang, lang_region, speaker, quality

    def _build_download_url(self, suffix: str) -> str:
        """Build the Hugging Face download URL for a voice file."""
        lang, lang_region, speaker, quality = self._parse_voice_name(
            self.voice_name
        )
        return (
            f"{_HF_BASE}/{lang}/{lang_region}/{speaker}/{quality}"
            f"/{self.voice_name}{suffix}"
        )

    @staticmethod
    def _download_file(url: str, dest: Path) -> None:
        """Download a file with console progress feedback.

        Parameters
        ----------
        url : str
            Source URL.
        dest : Path
            Local destination path.

        Raises
        ------
        RuntimeError
            If the download fails for any reason.
        """
        import urllib.request

        logger.info("Downloading %s → %s", url, dest)

        def _progress(block_num: int, block_size: int, total_size: int):
            if total_size > 0:
                pct = min(100, block_num * block_size * 100 // total_size)
                mb_done = block_num * block_size / (1024 * 1024)
                mb_total = total_size / (1024 * 1024)
                print(
                    f"\r  {dest.name}: {mb_done:.1f}/{mb_total:.1f} MB ({pct}%)",
                    end="", flush=True,
                )

        try:
            urllib.request.urlretrieve(url, str(dest), reporthook=_progress)
            print()  # newline after progress bar
        except Exception as exc:
            print()  # newline in case progress was mid-line
            # Clean up partial download
            if dest.exists():
                dest.unlink()
            raise RuntimeError(
                f"Failed to download Piper voice from {url}: {exc}"
            ) from exc

    # ── Public interface ──────────────────────────────────────────────────

    def speak(self, text: str) -> None:
        """Synthesise *text* with Piper and stream playback in real time.

        Audio begins playing as soon as the first synthesis chunk is ready,
        rather than waiting for the full text to be processed.  The
        ``_stop_requested`` flag is checked between chunks to allow
        interruption via :meth:`stop`.
        """
        print(f"Kaori: {text}")
        self.is_speaking = True
        self._stop_requested = False

        try:
            import numpy as np
            import sounddevice as sd

            stream = sd.OutputStream(
                samplerate=self._sample_rate,
                channels=1,
                dtype='int16',
            )
            stream.start()

            try:
                for audio_bytes in self._voice.synthesize_stream_raw(
                    text,
                    speaker_id=self.speaker_id,
                    length_scale=self.length_scale,
                    noise_scale=self.noise_scale,
                    noise_w=self.noise_w,
                    sentence_silence=self.sentence_silence,
                ):
                    if self._stop_requested:
                        logger.debug("Speech interrupted by stop request.")
                        break

                    audio_array = np.frombuffer(audio_bytes, dtype=np.int16)

                    # Apply volume scaling
                    if self.volume != 1.0:
                        scaled = audio_array.astype(np.float32) * self.volume
                        audio_array = np.clip(
                            scaled, -32768, 32767
                        ).astype(np.int16)

                    stream.write(audio_array)
            finally:
                stream.stop()
                stream.close()

        except Exception as exc:
            logger.error("Piper speech playback error: %s", exc, exc_info=True)

        finally:
            self.is_speaking = False

    def stop(self) -> None:
        """Request immediate interruption of current speech."""
        self._stop_requested = True
        self.is_speaking = False

    def speak_async(self, text: str) -> None:
        """Speak *text* on a background thread."""
        thread = threading.Thread(target=self.speak, args=(text,), daemon=True)
        thread.start()


# ═══════════════════════════════════════════════════════════════════════════
#  Public Speaker class — auto-selects backend, unchanged external interface
# ═══════════════════════════════════════════════════════════════════════════


class Speaker:
    """Unified TTS interface that delegates to the configured backend.

    On construction, reads ``settings.yaml`` and initialises either
    :class:`_PiperSpeaker` (neural) or :class:`_LegacySpeaker` (pyttsx3).
    If Piper initialisation fails (missing package, download error, etc.),
    the speaker automatically falls back to pyttsx3 with a logged warning.

    The public interface (``speak``, ``stop``, ``speak_async``,
    ``is_speaking``) is identical to the original single-backend ``Speaker``
    class, so callers require no changes.
    """

    def __init__(self):
        base_dir = os.path.dirname(os.path.dirname(__file__))
        settings_path = os.path.join(base_dir, 'config', 'settings.yaml')

        with open(settings_path, 'r') as f:
            settings = yaml.safe_load(f)

        tts_cfg = settings.get('tts', {})
        engine = tts_cfg.get('engine', 'pyttsx3')

        self._backend: _LegacySpeaker | _PiperSpeaker

        if engine == 'piper':
            try:
                self._backend = _PiperSpeaker(settings)
                logger.info("Active TTS engine: Piper (neural).")
            except Exception as exc:
                logger.warning(
                    "Piper TTS initialisation failed — falling back to "
                    "pyttsx3.  Error: %s", exc,
                )
                print(
                    f"[WARN] Piper TTS unavailable ({exc}); using legacy voice."
                )
                self._backend = _LegacySpeaker(settings)
        else:
            self._backend = _LegacySpeaker(settings)
            logger.info("Active TTS engine: pyttsx3 (legacy).")

    # ── Delegated interface ───────────────────────────────────────────────

    @property
    def is_speaking(self) -> bool:
        return self._backend.is_speaking

    def speak(self, text: str) -> None:
        """Synthesise and play *text* synchronously."""
        self._backend.speak(text)

    def stop(self) -> None:
        """Interrupt the current speech immediately."""
        self._backend.stop()

    def speak_async(self, text: str) -> None:
        """Synthesise and play *text* on a background thread."""
        self._backend.speak_async(text)


if __name__ == "__main__":
    speaker = Speaker()
    speaker.speak("Hello! I am Kaori, and I'm so happy to be here with you!")
