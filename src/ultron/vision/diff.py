"""Did the screen change? The cheap check behind "verify each step"."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Change:
    fraction: float  # share of the picture that changed, 0..1
    box: tuple[int, int, int, int] | None  # (left, top, right, bottom) of the change

    @property
    def changed(self) -> bool:
        return self.fraction >= 0.002  # ~0.2 %: a caret blink is below this


def _small(image: Any, step: int) -> np.ndarray:
    g = np.asarray(image.convert("L"), dtype=np.int16)
    return g[::step, ::step]


def compare(before: Any, after: Any, step: int = 4, threshold: int = 24) -> Change:
    """Compare two same-size PIL images (downsampled by step)."""
    if before.size != after.size:
        return Change(1.0, (0, 0, after.width, after.height))
    a, b = _small(before, step), _small(after, step)
    mask = np.abs(a - b) > threshold
    frac = float(mask.mean())
    if not mask.any():
        return Change(0.0, None)
    ys, xs = np.nonzero(mask)
    box = (
        int(xs.min() * step),
        int(ys.min() * step),
        int((xs.max() + 1) * step),
        int((ys.max() + 1) * step),
    )
    return Change(frac, box)


def wait_for_change(
    before: Any, grab, timeout: float = 4.0, interval: float = 0.25
) -> Change:
    """Poll grab() until it differs from before or timeout; returns the last Change."""
    deadline = time.monotonic() + timeout
    last = Change(0.0, None)
    while time.monotonic() < deadline:
        time.sleep(interval)
        last = compare(before, grab())
        if last.changed:
            return last
    return last
