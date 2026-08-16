import os
import logging
import threading
import numpy as np
import pyaudio
import time
import yaml
from typing import Callable, Optional

# ---------------------------------------------------------------------------
# Module-level logger — VAD and streaming events are logged here; existing
# print() statements are left untouched for backward-compatible console output.
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)


def microphone_available():
    """Check if at least one usable input device exists, without opening a stream."""
    try:
        pa = pyaudio.PyAudio()
        try:
            for i in range(pa.get_device_count()):
                info = pa.get_device_info_by_index(i)
                if info.get('maxInputChannels', 0) > 0:
                    return True
            return False
        finally:
            pa.terminate()
    except Exception as e:
        print(f"Mic check failed: {e}")
        return False


class Listener:
    def __init__(self, model_size="base"):
        # Load settings to get the wake word
        base_dir = os.path.dirname(os.path.dirname(__file__))
        settings_path = os.path.join(base_dir, 'config', 'settings.yaml')
        
        with open(settings_path, 'r') as f:
            settings = yaml.safe_load(f)
            
        self.wake_word = settings.get('user', {}).get('wake_word', 'hey kaori').lower()

        # ── VAD configuration ─────────────────────────────────────────────
        vad_cfg = settings.get('vad', {})
        self.vad_enabled = vad_cfg.get('enabled', True)
        self.silence_timeout = float(vad_cfg.get('silence_timeout', 1.5))
        self.speech_threshold = float(vad_cfg.get('speech_threshold', 0.5))
        self.max_recording_duration = float(vad_cfg.get('max_recording_duration', 30))
        self.min_recording_duration = float(vad_cfg.get('min_recording_duration', 0.5))
        # VAD model is lazy-loaded later (only when mic exists and VAD is on)
        self._vad_model = None

        # ── Streaming transcription configuration ─────────────────────────
        stt_cfg = settings.get('stt', {})
        stream_cfg = stt_cfg.get('streaming', {})
        self.streaming_enabled = stream_cfg.get('enabled', True)
        self.streaming_update_interval = float(stream_cfg.get('update_interval', 1.0))
        self.streaming_min_confidence = float(stream_cfg.get('min_confidence', 0.4))

        # Lock to prevent concurrent Whisper calls (streaming worker vs final pass)
        self._transcribe_lock = threading.Lock()

        # Optional callback for delivering partial transcription results.
        # Signature: callback(partial_text: str) -> None
        # When set (e.g. by main.py), partial text is sent here.
        # When None, partials are printed to console only.
        self.on_partial_transcription: Optional[Callable[[str], None]] = None

        self.mic_available = microphone_available()

        if not self.mic_available:
            print("No microphone detected — voice features disabled. Use the text box instead.")
            self.oww_model = None
            self.stt_model = None
            self.audio = None
            self.stream = None
            return

        # Heavy imports only happen if a mic actually exists, so machines
        # without audio drivers don't pay the cost or risk a crash here.
        from openwakeword.model import Model
        from faster_whisper import WhisperModel

        # Initialize openWakeWord
        # If wake word is 'hey kaori', we'll use 'alexa' or 'hey_jarvis' as a base 
        # since custom models for 'Kaori' might not exist in the default set.
        # However, we can use the 'alexa' or 'hey_jarvis' model and check for the word in STT 
        # or use a generic 'alexa' model for now as it's the most responsive.
        
        # For 'hey kaori', we'll use the 'alexa' model as a trigger or 'hey_jarvis' 
        from openwakeword.utils import download_models
        download_models()
        self.oww_model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        logger.info("OpenWakeWord initialized using 'hey_jarvis' ONNX model (acting as proxy trigger for wake word '%s').", self.wake_word)
        
        # Initialize Faster-Whisper (Local)
        self.stt_model = WhisperModel(model_size, device="cpu", compute_type="int8")
        
        self.chunk_size = 1280
        self.format = pyaudio.paInt16
        self.channels = 1
        self.rate = 16000
        
        self.audio = pyaudio.PyAudio()
        self.stream = self.audio.open(
            format=self.format,
            channels=self.channels,
            rate=self.rate,
            input=True,
            frames_per_buffer=self.chunk_size
        )

        # Initialise the VAD model now that we know a mic is present
        if self.vad_enabled:
            self._init_vad()

    # ── VAD helpers ────────────────────────────────────────────────────────

    def _init_vad(self):
        """Lazy-load the Silero VAD model via torch.hub.

        The model is downloaded once and cached locally by torch.  If the
        download fails (e.g. no internet on first run), VAD is disabled
        gracefully and the listener falls back to fixed-duration recording.
        """
        try:
            import torch  # heavy import — only when VAD is requested
            model, utils = torch.hub.load(
                repo_or_dir='snakers4/silero-vad',
                model='silero_vad',
                force_reload=False,
                onnx=False,
            )
            self._vad_model = model
            # We only need the model itself; utils are not used.
            logger.info("Silero VAD model loaded successfully.")
        except Exception as exc:
            logger.warning(
                "Failed to load Silero VAD — falling back to fixed-duration "
                "recording.  Error: %s", exc,
            )
            self.vad_enabled = False
            self._vad_model = None

    def _is_speech(self, audio_chunk_int16: np.ndarray) -> bool:
        """Return True if *audio_chunk_int16* contains speech.

        Parameters
        ----------
        audio_chunk_int16 : np.ndarray
            Raw 16-bit PCM samples at 16 kHz, mono.  Silero expects 512
            samples (32 ms) for optimal accuracy, but any length that is a
            multiple of 512 works.

        Returns
        -------
        bool
            ``True`` when the speech probability exceeds
            ``self.speech_threshold``.
        """
        try:
            import torch
            # Silero expects float32 in [-1, 1]
            audio_float = audio_chunk_int16.astype(np.float32) / 32768.0
            tensor = torch.from_numpy(audio_float)
            prob = self._vad_model(tensor, self.rate).item()
            return prob > self.speech_threshold
        except Exception as exc:
            logger.debug("VAD inference error: %s", exc)
            # On any error, assume speech to avoid cutting the user off
            return True

    # ── Wake-word detection (unchanged) ────────────────────────────────────

    def listen_for_wake_word(self):
        if not self.mic_available:
            # No mic: block here gently instead of busy-looping, since the
            # voice loop thread has nothing useful to do. main.py drives
            # everything via the text box in this mode.
            time.sleep(0.5)
            return False

        print(f"Kaori is listening for '{self.wake_word}'...")
        while True:
            try:
                data = self.stream.read(self.chunk_size, exception_on_overflow=False)
                audio_frame = np.frombuffer(data, dtype=np.int16)
                
                # Prediction
                prediction = self.oww_model.predict(audio_frame)
                
                for mdl in prediction:
                    # Using 'hey_jarvis' as the engine trigger for now
                    if prediction[mdl] > 0.5:
                        print(f"Wake word detected!")
                        return True
            except Exception as e:
                print(f"Audio stream error: {e}")
                time.sleep(0.1)

    # ── Command transcription ──────────────────────────────────────────────

    def transcribe_command(self, duration=4, initial_wait_timeout=None):
        """Record a voice command and transcribe it with Faster-Whisper.

        Dispatch logic (highest priority first):
        1. VAD + streaming enabled → ``_record_with_vad_streaming()`` with
           live partial transcription updates.
        2. VAD enabled, streaming disabled → ``_record_with_vad()`` then
           batch transcribe.
        3. VAD disabled → ``_record_fixed(duration)`` then batch transcribe.

        Parameters
        ----------
        duration : int, optional
            Fallback recording length in seconds when VAD is off (default 4).
        initial_wait_timeout : float or None, optional
            Maximum seconds to wait for speech to *begin* before returning
            an empty string.  ``None`` (default) means wait indefinitely,
            which preserves the original behaviour.  Used by continuous
            conversation mode to detect when the user has stopped talking.

        Returns
        -------
        str
            The transcribed text, or an empty string on failure / no mic.
        """
        if not self.mic_available:
            return ""

        # Clear stale audio from the buffer (wake-word utterance, etc.)
        while self.stream.get_read_available() > 0:
            self.stream.read(self.chunk_size, exception_on_overflow=False)

        # ── Path 1: VAD + streaming ────────────────────────────────────
        if (self.vad_enabled and self._vad_model is not None
                and self.streaming_enabled):
            audio_data, last_partial = self._record_with_vad_streaming(
                initial_wait_timeout=initial_wait_timeout,
            )
            if not audio_data:
                return ""
            # Final high-quality transcription pass on the complete audio
            audio_np = (np.frombuffer(audio_data, dtype=np.int16)
                        .astype(np.float32) / 32768.0)
            print("Final transcription pass...")
            with self._transcribe_lock:
                segments, _info = self.stt_model.transcribe(
                    audio_np, beam_size=5,
                )
                text = " ".join(seg.text for seg in segments).strip()
            logger.info("Final text: %s", text)
            return text if text else last_partial

        # ── Path 2: VAD only (no streaming) ────────────────────────────
        if self.vad_enabled and self._vad_model is not None:
            audio_data = self._record_with_vad(
                initial_wait_timeout=initial_wait_timeout,
            )
        else:
            # ── Path 3: fixed duration ─────────────────────────────────
            audio_data = self._record_fixed(duration)

        if not audio_data:
            return ""

        # Convert raw PCM bytes → float32 numpy array for Whisper
        audio_np = (np.frombuffer(audio_data, dtype=np.int16)
                    .astype(np.float32) / 32768.0)

        print("Transcribing...")
        segments, _info = self.stt_model.transcribe(audio_np, beam_size=5)
        text = " ".join(seg.text for seg in segments)
        return text.strip()

    # ── Recording strategies ───────────────────────────────────────────────

    def _record_with_vad_streaming(
        self,
        initial_wait_timeout: float | None = None,
    ) -> tuple[bytes, str]:
        """Record with VAD while streaming partial transcriptions in real time.

        A background worker thread periodically transcribes the audio
        accumulated so far and delivers partial results via
        ``self.on_partial_transcription``.  When the VAD loop ends (silence
        timeout or max duration), the worker is stopped and the full raw
        audio is returned for a final high-quality transcription pass.

        Parameters
        ----------
        initial_wait_timeout : float or None, optional
            Maximum seconds to wait for speech to *begin*.  ``None`` means
            wait indefinitely (original behaviour).  If the timeout expires
            before any speech is detected the method returns ``(b"", "")``.

        Returns
        -------
        tuple[bytes, str]
            ``(raw_pcm_bytes, last_partial_text)`` — the last partial is
            used as a fallback if the final pass produces an empty result.
        """
        print("Recording command (VAD + streaming)...")
        logger.info(
            "Streaming recording — update_interval=%.1fs, "
            "min_confidence=%.2f, silence_timeout=%.1fs, "
            "initial_wait_timeout=%s",
            self.streaming_update_interval, self.streaming_min_confidence,
            self.silence_timeout, initial_wait_timeout,
        )

        # Thread-safe shared state for the streaming worker
        buffer_lock = threading.Lock()
        shared_frames: list[bytes] = []
        stop_event = threading.Event()
        last_partial: list[str] = [""]  # mutable container for worker output

        # Start the streaming worker
        worker = threading.Thread(
            target=self._streaming_worker,
            args=(shared_frames, buffer_lock, stop_event, last_partial),
            daemon=True,
        )
        worker.start()

        # ── VAD recording loop (same logic as _record_with_vad) ────────
        speech_started = False
        silence_start: float | None = None
        recording_start = time.monotonic()

        while True:
            try:
                data = self.stream.read(self.chunk_size, exception_on_overflow=False)
            except Exception as exc:
                logger.warning("Audio read error during streaming recording: %s", exc)
                time.sleep(0.05)
                continue

            elapsed = time.monotonic() - recording_start

            # ── Pre-speech timeout (continuous conversation support) ────
            if (not speech_started
                    and initial_wait_timeout is not None
                    and elapsed >= initial_wait_timeout):
                logger.info(
                    "No speech detected within %.1fs — returning empty.",
                    initial_wait_timeout,
                )
                stop_event.set()
                worker.join(timeout=3.0)
                return b"", ""

            # Safety cap
            if elapsed >= self.max_recording_duration:
                logger.info("Max recording duration reached (%.0fs).",
                            self.max_recording_duration)
                with buffer_lock:
                    shared_frames.append(data)
                break

            chunk_np = np.frombuffer(data, dtype=np.int16)
            is_speech = self._is_speech(chunk_np)

            if is_speech:
                if not speech_started:
                    speech_started = True
                    logger.debug("Speech started at %.2fs.", elapsed)
                silence_start = None
                with buffer_lock:
                    shared_frames.append(data)
            else:
                if speech_started:
                    with buffer_lock:
                        shared_frames.append(data)
                    if silence_start is None:
                        silence_start = time.monotonic()
                    elif (time.monotonic() - silence_start >= self.silence_timeout
                          and elapsed >= self.min_recording_duration):
                        logger.info(
                            "Silence timeout after %.2fs of recording.", elapsed)
                        break

        # Signal the worker to stop and wait for it to finish
        stop_event.set()
        worker.join(timeout=5.0)

        with buffer_lock:
            frames_copy = list(shared_frames)

        if not frames_copy:
            logger.warning("Streaming recording captured no frames.")
            return b"", ""

        logger.info(
            "Streaming recording complete — captured %.2fs of audio.",
            time.monotonic() - recording_start,
        )
        return b"".join(frames_copy), last_partial[0]

    def _streaming_worker(
        self,
        shared_frames: list[bytes],
        buffer_lock: threading.Lock,
        stop_event: threading.Event,
        last_partial: list[str],
    ) -> None:
        """Background worker that periodically transcribes accumulated audio.

        Runs in a daemon thread.  Every ``streaming_update_interval`` seconds
        it snapshots the shared buffer, transcribes it with ``beam_size=1``
        (fast), filters low-confidence segments, and delivers the result via
        ``self.on_partial_transcription``.

        Parameters
        ----------
        shared_frames : list[bytes]
            Thread-safe shared list of raw PCM frames (guarded by *buffer_lock*).
        buffer_lock : threading.Lock
            Protects *shared_frames* from concurrent access.
        stop_event : threading.Event
            Set by the recording loop when VAD determines speech has ended.
        last_partial : list[str]
            Single-element mutable list; the worker writes its latest partial
            transcription here so the caller can use it as a fallback.
        """
        logger.debug("Streaming worker started.")

        while not stop_event.is_set():
            # Wait for the next update interval (or until stop is signalled)
            if stop_event.wait(timeout=self.streaming_update_interval):
                break  # stop_event was set during the wait

            # Snapshot the buffer
            with buffer_lock:
                if not shared_frames:
                    continue
                snapshot = b"".join(shared_frames)

            # Minimum audio length check (~0.3s of 16 kHz 16-bit mono)
            if len(snapshot) < self.rate * 2 * 0.3:
                continue

            audio_np = (np.frombuffer(snapshot, dtype=np.int16)
                        .astype(np.float32) / 32768.0)

            # Acquire the model lock — skip this tick if a final pass is running
            if not self._transcribe_lock.acquire(blocking=False):
                logger.debug("Streaming worker skipped tick — model busy.")
                continue

            try:
                segments, _info = self.stt_model.transcribe(
                    audio_np, beam_size=1,
                )
                # Filter low-confidence segments
                parts = []
                for seg in segments:
                    if seg.avg_logprob >= self.streaming_min_confidence * -1:
                        parts.append(seg.text)
                    else:
                        logger.debug(
                            "Dropped low-confidence segment (%.2f): %s",
                            seg.avg_logprob, seg.text,
                        )
                partial_text = " ".join(parts).strip()
            except Exception as exc:
                logger.warning("Streaming transcription error: %s", exc)
                partial_text = ""
            finally:
                self._transcribe_lock.release()

            if partial_text:
                last_partial[0] = partial_text
                logger.debug("Partial transcription: %s", partial_text)
                print(f"[Live] {partial_text}")

                # Deliver to the UI callback if one is registered
                if self.on_partial_transcription is not None:
                    try:
                        self.on_partial_transcription(partial_text)
                    except Exception as exc:
                        logger.warning("Partial transcription callback error: %s", exc)

        logger.debug("Streaming worker stopped.")

    def _record_with_vad(
        self,
        initial_wait_timeout: float | None = None,
    ) -> bytes:
        """Record audio using Silero VAD to detect speech boundaries.

        The method waits for speech to begin, then keeps recording until
        ``silence_timeout`` seconds of continuous silence are observed (or
        ``max_recording_duration`` is reached).  It also enforces
        ``min_recording_duration`` to avoid clipping very short utterances.

        Parameters
        ----------
        initial_wait_timeout : float or None, optional
            Maximum seconds to wait for speech to *begin*.  ``None`` means
            wait indefinitely (original behaviour).  If the timeout expires
            before any speech is detected the method returns ``b""``.

        Returns
        -------
        bytes
            Raw 16-bit PCM audio data, or ``b""`` if nothing was captured.
        """
        print("Recording command (VAD-assisted)...")
        logger.info(
            "VAD recording — threshold=%.2f, silence_timeout=%.1fs, "
            "max=%.0fs, min=%.1fs, initial_wait_timeout=%s",
            self.speech_threshold, self.silence_timeout,
            self.max_recording_duration, self.min_recording_duration,
            initial_wait_timeout,
        )

        frames: list[bytes] = []
        speech_started = False
        silence_start: float | None = None
        recording_start = time.monotonic()

        # Silero works best with 512 samples (32 ms at 16 kHz).  We read in
        # the existing chunk_size (1280 samples = 80 ms) and let Silero
        # handle the full buffer — it accepts any length ≥ 256.
        while True:
            try:
                data = self.stream.read(self.chunk_size, exception_on_overflow=False)
            except Exception as exc:
                logger.warning("Audio read error during VAD recording: %s", exc)
                time.sleep(0.05)
                continue

            elapsed = time.monotonic() - recording_start

            # ── Pre-speech timeout (continuous conversation support) ────
            if (not speech_started
                    and initial_wait_timeout is not None
                    and elapsed >= initial_wait_timeout):
                logger.info(
                    "No speech detected within %.1fs — returning empty.",
                    initial_wait_timeout,
                )
                return b""

            # Safety cap — never record forever
            if elapsed >= self.max_recording_duration:
                logger.info("Max recording duration reached (%.0fs).", self.max_recording_duration)
                frames.append(data)
                break

            chunk_np = np.frombuffer(data, dtype=np.int16)
            is_speech = self._is_speech(chunk_np)

            if is_speech:
                if not speech_started:
                    speech_started = True
                    logger.debug("Speech started at %.2fs.", elapsed)
                silence_start = None          # reset silence timer
                frames.append(data)
            else:
                if speech_started:
                    # Still capture silence frames so Whisper gets a natural
                    # trailing context instead of an abrupt cut.
                    frames.append(data)

                    if silence_start is None:
                        silence_start = time.monotonic()
                    elif (time.monotonic() - silence_start >= self.silence_timeout
                          and elapsed >= self.min_recording_duration):
                        logger.info(
                            "Silence timeout reached after %.2fs of recording.",
                            elapsed,
                        )
                        break
                # else: silence before the user starts talking — keep waiting

        if not frames:
            logger.warning("VAD recorded no frames.")
            return b""

        logger.info(
            "VAD recording complete — captured %.2fs of audio.",
            time.monotonic() - recording_start,
        )
        return b"".join(frames)

    def _record_fixed(self, duration: int) -> bytes:
        """Record a fixed *duration* seconds of audio (original behaviour).

        Parameters
        ----------
        duration : int
            Number of seconds to record.

        Returns
        -------
        bytes
            Raw 16-bit PCM audio data.
        """
        print("Recording command...")
        frames: list[bytes] = []
        for _ in range(0, int(self.rate / self.chunk_size * duration)):
            data = self.stream.read(self.chunk_size, exception_on_overflow=False)
            frames.append(data)
        return b"".join(frames)


if __name__ == "__main__":
    listener = Listener()
    if listener.listen_for_wake_word():
        print(f"Transcribed: {listener.transcribe_command()}")