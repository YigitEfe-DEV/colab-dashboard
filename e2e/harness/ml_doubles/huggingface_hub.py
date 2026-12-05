"""Minimal huggingface_hub double simulating snapshot_download and hf_hub_download."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from _common import maybe_load_delay, record_ml_event


def _resolve_repo_dir(repo_id: str, cache_dir: Optional[str] = None) -> Path:
    if cache_dir:
        hub_base = Path(cache_dir)
    elif os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE"):
        hub_base = Path(os.environ.get("HF_HUB_CACHE") or os.environ["HUGGINGFACE_HUB_CACHE"])
    elif os.environ.get("HF_HOME"):
        hub_base = Path(os.environ["HF_HOME"]) / "hub"
    else:
        hub_base = Path.cwd() / ".e2e_hf_cache" / "hub"
    repo_dir = hub_base / f"models--{repo_id.replace('/', '--')}"
    repo_dir.mkdir(parents=True, exist_ok=True)
    return repo_dir


def snapshot_download(
    repo_id: str,
    token: Optional[str] = None,  # noqa: ARG001
    tqdm_class: Any = None,
    **kwargs: Any,
) -> str:
    explicit_cache = kwargs.get("cache_dir")
    hf_home_env = os.environ.get("HF_HOME")
    repo_dir = _resolve_repo_dir(repo_id, cache_dir=str(explicit_cache) if explicit_cache else None)
    sentinel = repo_dir / ".e2e_weights_complete"
    cache_hit = sentinel.is_file()

    record_ml_event(
        "snapshot_download",
        repo_id=repo_id,
        cache_hit=cache_hit,
        hf_home_set=bool(hf_home_env),
        cache_dir=str(repo_dir),
    )
    if not cache_hit:
        if tqdm_class is not None:
            bar = tqdm_class(total=100, desc=repo_id)
            bar.update(50)
            bar.update(50)
            bar.close()
        maybe_load_delay()
        sentinel.write_text("ok\n", encoding="utf-8")
    return str(repo_dir)


def hf_hub_download(
    repo_id: str,
    filename: str,
    token: Optional[str] = None,  # noqa: ARG001
    **kwargs: Any,
) -> str:
    explicit_cache = kwargs.get("cache_dir")
    repo_dir = _resolve_repo_dir(repo_id, cache_dir=str(explicit_cache) if explicit_cache else None)
    target = repo_dir / Path(filename).name
    cache_hit = target.is_file()
    record_ml_event(
        "hf_hub_download",
        repo_id=repo_id,
        filename=filename,
        cache_hit=cache_hit,
        hf_home_set=bool(os.environ.get("HF_HOME")),
    )
    if not cache_hit:
        maybe_load_delay()
        target.write_text("mock-artifact", encoding="utf-8")
    return str(target)
