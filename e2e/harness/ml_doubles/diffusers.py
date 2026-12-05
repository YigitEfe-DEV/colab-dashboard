"""Minimal diffusers double tracking T4 offload, strict validation, thread-safe LoRA, and valid PNGs."""

from __future__ import annotations

import os
import threading
from types import SimpleNamespace
from typing import Any

from PIL import Image
from _common import maybe_load_delay, record_ml_event


class BitsAndBytesConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs


class FluxTransformer2DModel:
    @staticmethod
    def from_pretrained(*args: Any, **kwargs: Any) -> Any:
        return SimpleNamespace()


class FluxPipeline:
    def __init__(self) -> None:
        self.safety_checker = object()
        self.requires_safety_checker = True
        self.active_lora: str | None = None
        self._lora_lock = threading.Lock()

    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "FluxPipeline":
        record_ml_event("flux_from_pretrained")
        maybe_load_delay()
        return cls()

    def enable_model_cpu_offload(self) -> None:
        record_ml_event("flux_enable_model_cpu_offload")

    def enable_sequential_cpu_offload(self) -> None:
        record_ml_event("flux_enable_sequential_cpu_offload")

    def to(self, device: str) -> "FluxPipeline":
        record_ml_event("flux_pipeline_to", device=device)
        return self

    def load_lora_weights(self, lora_repo: str, **kwargs: Any) -> None:  # noqa: ARG002
        if not isinstance(lora_repo, str) or not lora_repo.strip():
            raise ValueError("lora_repo must be a non-empty string")
        with self._lora_lock:
            self.active_lora = lora_repo
        record_ml_event("flux_load_lora", lora_repo=lora_repo)

    def unload_lora_weights(self) -> None:
        with self._lora_lock:
            self.active_lora = None

    def __call__(self, **kwargs: Any) -> Any:
        if os.environ.get("E2E_ML_FAIL_GENERATE") == "oom":
            raise RuntimeError("CUDA out of memory")
        prompt = kwargs.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")

        raw_n = kwargs.get("num_images_per_prompt", 1)
        if isinstance(raw_n, bool) or not isinstance(raw_n, int) or raw_n < 1:
            raise ValueError("num_images_per_prompt must be an integer >= 1")
        n = raw_n

        for dim_name in ("width", "height"):
            dim_val = kwargs.get(dim_name)
            if dim_val is not None:
                if isinstance(dim_val, bool) or not isinstance(dim_val, int) or dim_val < 1:
                    raise ValueError(f"{dim_name} must be an integer >= 1")

        with self._lora_lock:
            _ = self.active_lora

        seed = getattr(kwargs.get("generator"), "seed", 0) or 0
        color = ((seed * 37) % 255, (seed * 73) % 255, 180)
        imgs = [Image.new("RGB", (64, 64), color=color) for _ in range(n)]
        return SimpleNamespace(images=imgs)


class DiffusionPipeline(FluxPipeline):
    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "DiffusionPipeline":
        record_ml_event("diffusion_pipeline_from_pretrained", model=str(args[0]) if args else "")
        maybe_load_delay()
        return cls()


class Flux2Pipeline(FluxPipeline):
    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "Flux2Pipeline":
        record_ml_event("flux2_from_pretrained", model=str(args[0]) if args else "")
        maybe_load_delay()
        return cls()


class Flux2KleinPipeline(FluxPipeline):
    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "Flux2KleinPipeline":
        record_ml_event("flux2_klein_from_pretrained", model=str(args[0]) if args else "")
        maybe_load_delay()
        return cls()


class ZImagePipeline(FluxPipeline):
    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "ZImagePipeline":
        record_ml_event("z_image_from_pretrained", model=str(args[0]) if args else "")
        maybe_load_delay()
        return cls()


class ChromaPipeline(FluxPipeline):
    @classmethod
    def from_pretrained(cls, *args: Any, **kwargs: Any) -> "ChromaPipeline":
        record_ml_event("chroma_from_pretrained", model=str(args[0]) if args else "")
        maybe_load_delay()
        return cls()


class Flux2Transformer2DModel(FluxTransformer2DModel):
    pass
