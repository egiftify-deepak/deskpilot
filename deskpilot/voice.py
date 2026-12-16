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
        """Load the Whisper model in the background so the first command is quick.
        The first time, this downloads it (base.en is about 150 MB) to the Hugging Face cache."""

        def load():
            try:
                self._load_model()
            except Exception as exc:
                log.warning("Couldn't load the speech model yet: %s", exc)

        threading.Thread(target=load, name="deskpilot-whisper-load", daemon=True).start()

    @property
    def model_ready(self) -> bool:
        return self._model is not None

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


def voice_check() -> dict:
    """Loads every voice library without recording or downloading anything. For diagnostics
    (`deskpilot --voice-check report.json`) and for checking a packaged build."""
    report: dict = {}

    def attempt(name, fn):
        try:
            report[name] = {"ok": True, "detail": fn()}
        except Exception as exc:
            report[name] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}

    def microphone():
        import sounddevice as sd

        inputs = [d for d in sd.query_devices() if d["max_input_channels"] > 0]
        return f"{sd.get_portaudio_version()[1]}; {len(inputs)} input devices"

    def recognizer():
        import ctranslate2
        import faster_whisper

        return f"faster-whisper {faster_whisper.__version__}, ctranslate2 {ctranslate2.__version__}"

    def voice_activity():
        import os

        import faster_whisper
        import onnxruntime

        assets = os.path.join(os.path.dirname(faster_whisper.__file__), "assets")
        models = [f for f in os.listdir(assets) if f.endswith(".onnx")]
        if not models:
            raise FileNotFoundError("silero VAD model missing")
        return f"onnxruntime {onnxruntime.__version__}; {models[0]}"

    def speech_output():
        import pyttsx3

        engine = pyttsx3.init()
        voices = engine.getProperty("voices") or []
        return f"{len(voices)} Windows voices"

    attempt("microphone", microphone)
    attempt("recognizer", recognizer)
    attempt("voice_activity", voice_activity)
    attempt("speech_output", speech_output)
    report["ok"] = all(v["ok"] for v in report.values() if isinstance(v, dict))
    return report
