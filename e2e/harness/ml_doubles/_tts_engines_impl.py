"""Minimal Chatterbox, F5-TTS, and Piper doubles for tts_turkish_server.py."""

from __future__ import annotations

import wave
from typing import Any, Tuple

import numpy as np
import torch
from _common import maybe_load_delay, record_ml_event


class ChatterboxMultilingualTTS:
    def __init__(self) -> None:
        self.sr = 24000

    @classmethod
    def from_pretrained(cls, device: str = "cpu") -> "ChatterboxMultilingualTTS":  # noqa: ARG003
        record_ml_event("chatterbox_from_pretrained")
        maybe_load_delay()
        return cls()

    def generate(self, text: str, **kwargs: Any) -> torch.FakeTensor:  # noqa: ARG002
        t = np.linspace(0, 0.25, 6000, dtype=np.float32)
        return torch.FakeTensor(0.2 * np.sin(2 * np.pi * 440.0 * t))


class F5TTS:
    def __init__(self, **kwargs: Any) -> None:  # noqa: ARG002
        record_ml_event("f5_tts_init")
        maybe_load_delay()

    def infer(self, **kwargs: Any) -> Tuple[np.ndarray, int, None]:  # noqa: ARG002
        record_ml_event("f5_tts_infer")
        t = np.linspace(0, 0.25, 6000, dtype=np.float32)
        return 0.2 * np.sin(2 * np.pi * 520.0 * t), 24000, None


class PiperVoice:
    @classmethod
    def load(cls, onnx_path: str) -> "PiperVoice":  # noqa: ARG003
        record_ml_event("piper_load")
        maybe_load_delay()
        return cls()

    def synthesize(self, text: str, wf: wave.Wave_write) -> None:  # noqa: ARG002
        t = np.linspace(0, 0.2, 4410, dtype=np.float32)
        pcm = (0.2 * np.sin(2 * np.pi * 380.0 * t) * 32767.0).astype(np.int16)
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(22050)
        wf.writeframes(pcm.tobytes())
