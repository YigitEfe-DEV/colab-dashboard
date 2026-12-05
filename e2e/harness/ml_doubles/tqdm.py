"""Minimal tqdm.auto double."""

from __future__ import annotations

from typing import Any


class _Tqdm:
    def __init__(self, *args: Any, total: int = 100, desc: str = "", **kwargs: Any) -> None:  # noqa: ARG002
        self.total = total
        self.desc = desc
        self.n = 0

    def update(self, n: float = 1) -> bool:
        self.n += n
        return True

    def close(self) -> None:
        return


class _Auto:
    tqdm = _Tqdm


auto = _Auto()
tqdm = _Tqdm
