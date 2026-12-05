"""Shared helpers for ML-only test doubles."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict


def record_ml_event(event: str, **fields: Any) -> None:
    log_path = os.environ.get("E2E_ML_EVENT_LOG", "").strip()
    if not log_path:
        return
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "ts": time.time(),
        "event": event,
        "hf_home": os.environ.get("HF_HOME"),
        "tts_home": os.environ.get("TTS_HOME"),
        **fields,
    }
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def maybe_load_delay() -> None:
    ms = float(os.environ.get("E2E_ML_LOAD_DELAY_MS", "0") or "0")
    if ms > 0:
        time.sleep(ms / 1000.0)
