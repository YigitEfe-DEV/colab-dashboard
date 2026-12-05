"""Minimal Coqui TTS.api double verifying TTS_HOME and returning valid audio."""

from __future__ import annotations

from typing import Any

import numpy as np
from _common import maybe_load_delay, record_ml_event


class TTS:
    def __init__(self, model_name: str, **kwargs: Any) -> None:  # noqa: ARG002
        self.model_name = model_name
        record_ml_event("coqui_tts_init", model_name=model_name)
        maybe_load_delay()

    def to(self, device: str) -> "TTS":  # noqa: ARG002
        return self

    def tts(self, text: str, **kwargs: Any) -> np.ndarray:  # noqa: ARG002
        record_ml_event("coqui_tts_synthesize", text_len=len(text))
        t = np.linspace(0, 0.25, 6000, dtype=np.float32)
        return 0.2 * np.sin(2 * np.pi * 330.0 * t)
