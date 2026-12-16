"""Push-to-talk speech input (local Whisper) and optional spoken replies (Windows SAPI).

Both are optional: install with `pip install deskpilot[voice]`. Audio never leaves the PC
and is never written to disk.
"""

from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000


class VoiceUnavailable(RuntimeError):
    pass


class VoiceInput:
    def __init__(self, model_name: str = "base.en"):
        self.model_name = model_name
        self._model = None
        self._model_lock = threading.Lock()
        self._stream = None
        self._chunks: list = []

    @staticmethod
    def available() -> bool:
        try:
            import faster_whisper  # noqa: F401
            import numpy  # noqa: F401
            import sounddevice  # noqa: F401
        except Exception:
            return False
        return True

    def preload(self) -> None:
        """Load the Whisper model in the background so the first command is quick."""
        threading.Thread(target=self._load_model, name="deskpilot-whisper-load", daemon=True).start()

    def _load_model(self):
        with self._model_lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:
                    raise VoiceUnavailable("Voice needs the extra packages: pip install deskpilot[voice]") from exc
                log.info("Loading Whisper model %s", self.model_name)
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            return self._model

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise VoiceUnavailable("Voice needs the extra packages: pip install deskpilot[voice]") from exc
        self._chunks = []

        def on_audio(indata, frames, time_info, status):
            self._chunks.append(indata.copy())

        try:
            self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=on_audio)
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise VoiceUnavailable(f"Could not open the microphone: {exc}") from exc

    def stop_and_transcribe(self) -> str:
        stream, self._stream = self._stream, None
        if stream is None:
            return ""
        stream.stop()
        stream.close()
        import numpy as np

        if not self._chunks:
            return ""
        audio = np.concatenate(self._chunks)[:, 0]
        self._chunks = []
        if audio.size < SAMPLE_RATE * 0.3:  # under 0.3 s: an accidental tap
            return ""
        model = self._load_model()
        segments, _info = model.transcribe(audio, language="en", beam_size=1, vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()


def speak(text: str) -> None:
    """Read text aloud with the Windows voice, without blocking the caller."""

    def run():
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
        except Exception as exc:
            log.warning("Text to speech failed: %s", exc)

    threading.Thread(target=run, name="deskpilot-tts", daemon=True).start()
