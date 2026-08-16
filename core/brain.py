"""AI backend for Kaori — provides intelligent responses to general queries.

Supports two backends with automatic fallback:

- **Google Gemini** (``primary: "gemini"``) — Cloud-based, fast,
  high-quality responses using the Gemini 2.0 Flash model.  Requires a
  free API key from `Google AI Studio <https://aistudio.google.com/>`_.
  Maintains multi-turn conversation history via the Gemini chat API.

- **Ollama** (``fallback: "ollama"``) — Local, offline LLM inference via
  the Ollama server.  Slower on CPU but fully private.

Configuration lives in ``settings.yaml`` under the ``ai`` section.  If the
primary backend fails or is unavailable, the fallback is tried
automatically.  If both fail, :meth:`Brain.get_response` returns ``None``
and the caller shows a generic fallback message.
"""

import logging
import os
from typing import Optional

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Module-level logger
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)

# Load .env for API keys (GEMINI_API_KEY, etc.)
load_dotenv()
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))
load_dotenv(os.path.join(os.path.dirname(__file__), '..', 'config', '.env'))

# ---------------------------------------------------------------------------
# Default system prompt — Kaori's personality for AI conversations
# ---------------------------------------------------------------------------
_DEFAULT_SYSTEM_PROMPT = (
    "You are Kaori Miyazono, an AI desktop assistant inspired by the "
    "passionate violinist from 'Your Lie in April'. You are energetic, warm, "
    "encouraging, and occasionally poetic. You call the user 'sir' sometimes "
    "but stay playful and bright. Keep your responses concise (2-3 sentences "
    "max) and natural — they will be spoken aloud by a text-to-speech engine. "
    "Answer questions accurately while maintaining your cheerful, music-loving "
    "personality."
)


class Brain:
    """AI backend with configurable primary and fallback engines.

    Parameters
    ----------
    settings : dict
        The full parsed ``settings.yaml`` dictionary.  The ``ai`` section
        is read for backend configuration.

    Attributes
    ----------
    primary : str
        Name of the primary backend (``"gemini"``, ``"ollama"``, or
        ``"none"``).
    fallback : str
        Name of the fallback backend.
    """

    def __init__(self, settings: dict):
        ai_cfg = settings.get('ai', {})

        self.primary: str = ai_cfg.get('primary', 'gemini')
        self.fallback: str = ai_cfg.get('fallback', 'ollama')
        self.max_tokens: int = int(ai_cfg.get('max_tokens', 150))
        self.system_prompt: str = ai_cfg.get(
            'system_prompt', _DEFAULT_SYSTEM_PROMPT,
        )

        # ── Gemini configuration ──────────────────────────────────────────
        gemini_cfg = ai_cfg.get('gemini', {})
        self._gemini_model_name: str = gemini_cfg.get(
            'model', 'gemini-2.0-flash',
        )
        gemini_key_env = gemini_cfg.get('api_key_env', 'GEMINI_API_KEY')
        self._gemini_api_key: Optional[str] = os.getenv(gemini_key_env) or os.getenv('GEMINI_API_KEY')

        # ── Ollama configuration ──────────────────────────────────────────
        ollama_cfg = ai_cfg.get('ollama', {})
        self._ollama_url: str = ollama_cfg.get(
            'url', 'http://localhost:11434',
        )
        self._ollama_model: str = ollama_cfg.get('model', 'llama3.2:3b')

        # ── Initialise backends ───────────────────────────────────────────
        self._gemini_chat = None
        self._gemini_available = False
        self._gemini_error = None
        
        self._ollama_available = False
        self._ollama_error = None

        if self.primary == 'gemini' or self.fallback == 'gemini':
            self._init_gemini()
            
        if self.primary == 'ollama' or self.fallback == 'ollama':
            self._init_ollama()

        logger.info(
            "Brain initialised — primary=%s, fallback=%s, "
            "gemini_available=%s, ollama_available=%s",
            self.primary, self.fallback, self._gemini_available, self._ollama_available
        )
        
        self._print_startup_summary()

    # ── Backend initialisation ────────────────────────────────────────────

    def _init_gemini(self) -> None:
        """Initialise the Gemini chat session using modern google-genai SDK."""
        if not self._gemini_api_key:
            self._gemini_error = "Missing API key in .env file"
            logger.warning("GEMINI_API_KEY not set in .env — Gemini unavailable.")
            return

        try:
            from google import genai
            from google.genai import types

            self._genai_client = genai.Client(api_key=self._gemini_api_key)
            config = types.GenerateContentConfig(
                system_instruction=self.system_prompt,
                max_output_tokens=self.max_tokens,
            )
            self._gemini_chat = self._genai_client.chats.create(
                model=self._gemini_model_name,
                config=config,
            )
            self._gemini_available = True
            logger.info(
                "Gemini initialised via google-genai (model=%s).", self._gemini_model_name,
            )
        except Exception as exc:
            self._gemini_error = str(exc)
            logger.warning("Gemini initialisation failed: %s", exc)

    def _init_ollama(self) -> None:
        """Check if the local Ollama server is running and accessible."""
        try:
            import requests
            response = requests.get(self._ollama_url, timeout=2.0)
            if response.status_code == 200:
                self._ollama_available = True
                logger.info("Ollama server found at %s", self._ollama_url)
            else:
                self._ollama_error = f"HTTP {response.status_code}"
                logger.warning("Ollama server returned %s", self._ollama_error)
        except requests.exceptions.RequestException as exc:
            self._ollama_error = "Server unreachable (is Ollama running?)"
            logger.warning("Ollama check failed: %s", exc)
        except Exception as exc:
            self._ollama_error = str(exc)
            logger.warning("Ollama check failed: %s", exc)

    def _print_startup_summary(self) -> None:
        """Print a user-friendly diagnostic summary of AI backends."""
        print("\n" + "="*45)
        print("*** AI Backend Diagnostics ***")
        print("="*45)

        # Gemini
        if self.primary == 'gemini' or self.fallback == 'gemini':
            if self._gemini_available:
                print("[OK] Gemini (Cloud): Available and ready.")
            else:
                print("[FAIL] Gemini (Cloud): Unavailable")
                if "Missing API key" in self._gemini_error:
                    print("   -> To fix: Get a free key from https://aistudio.google.com/")
                    print("   -> Add it to your .env file as: GEMINI_API_KEY=your_key_here")
                else:
                    print(f"   -> Error: {self._gemini_error}")

        # Ollama
        if self.primary == 'ollama' or self.fallback == 'ollama':
            if self._ollama_available:
                print(f"[OK] Ollama (Local): Available at {self._ollama_url}")
            else:
                print("[FAIL] Ollama (Local): Unavailable")
                print(f"   -> Error: {self._ollama_error}")
                print("   -> To fix: Install Ollama (https://ollama.com) and start the app.")

        # Final Verdict
        if not self._gemini_available and not self._ollama_available:
            print("\n[WARN] No AI backends are available!")
            print("   Kaori will not be able to answer general knowledge questions.")
            print("   Please configure at least one backend (Gemini recommended).")
        print("="*45 + "\n")

    # ── Public interface ──────────────────────────────────────────────────

    def get_response(self, text: str) -> Optional[str]:
        """Get an AI-generated response to the user's query.

        Tries the primary backend first.  If it fails or returns ``None``,
        the fallback is attempted.  Returns ``None`` only if *all* backends
        fail, letting the caller decide what message to show.

        Parameters
        ----------
        text : str
            The user's natural-language query.

        Returns
        -------
        str or None
            The AI response, or ``None`` if no backend could answer.
        """
        # Try primary backend
        result = self._query_backend(self.primary, text)
        if result:
            return result

        # Try fallback (if different from primary)
        if self.fallback and self.fallback != self.primary:
            logger.info(
                "Primary (%s) failed — trying fallback (%s).",
                self.primary, self.fallback,
            )
            result = self._query_backend(self.fallback, text)
            if result:
                return result

        logger.warning("All AI backends failed for: %s", text[:100])
        return None

    def clear_history(self) -> None:
        """Reset conversation history for a fresh session."""
        if self._gemini_available and hasattr(self, '_genai_client'):
            try:
                from google.genai import types

                config = types.GenerateContentConfig(
                    system_instruction=self.system_prompt,
                    max_output_tokens=self.max_tokens,
                )
                self._gemini_chat = self._genai_client.chats.create(
                    model=self._gemini_model_name,
                    config=config,
                )
            except Exception as exc:
                logger.warning("Failed to reset Gemini history: %s", exc)
        logger.info("Conversation history cleared.")

    # ── Backend dispatchers ───────────────────────────────────────────────

    def _query_backend(self, backend: str, text: str) -> Optional[str]:
        """Route a query to the named backend."""
        if backend == 'gemini':
            return self._query_gemini(text)
        elif backend == 'ollama':
            return self._query_ollama(text)
        return None

    def _query_gemini(self, text: str) -> Optional[str]:
        """Send *text* to Google Gemini and return the response."""
        if not self._gemini_available or self._gemini_chat is None:
            return None
        try:
            response = self._gemini_chat.send_message(text)
            reply = response.text.strip()
            logger.info("Gemini response: %s", reply[:100])
            return reply
        except Exception as exc:
            logger.warning("Gemini query error: %s", exc)
            return None

    def _query_ollama(self, text: str) -> Optional[str]:
        """Send *text* to a local Ollama server and return the response."""
        try:
            import requests

            url = f"{self._ollama_url}/api/generate"
            payload = {
                "model": self._ollama_model,
                "prompt": (
                    f"{self.system_prompt}\n\n"
                    f"User: {text}\n\n"
                    f"Kaori:"
                ),
                "stream": False,
            }
            response = requests.post(url, json=payload, timeout=30)
            if response.status_code == 200:
                reply = response.json().get("response", "").strip()
                if reply:
                    logger.info("Ollama response: %s", reply[:100])
                    return reply
            logger.warning("Ollama returned status %d.", response.status_code)
            return None
        except Exception as exc:
            logger.warning("Ollama query error: %s", exc)
            return None


if __name__ == "__main__":
    import yaml

    base_dir = os.path.dirname(os.path.dirname(__file__))
    with open(os.path.join(base_dir, 'config', 'settings.yaml'), 'r') as f:
        settings = yaml.safe_load(f)

    brain = Brain(settings)
    print(brain.get_response("Who is the president of India?"))
