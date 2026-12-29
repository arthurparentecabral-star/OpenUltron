"""Screen capture in real (physical) pixels, the same space SetCursorPos clicks in."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from typing import Any

_dpi_set = False


def dpi_aware() -> None:
    """Make this process per-monitor DPI aware once, so screenshots, UI Automation
    rectangles and mouse coordinates all use the same physical pixels."""
    global _dpi_set
    if _dpi_set or sys.platform != "win32":
        return
    _dpi_set = True
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass  # already set by someone else (fine) or very old Windows


@dataclass(frozen=True)
class Shot:
    image: Any  # PIL.Image (RGB)
    left: int  # screen position of the image's top-left pixel
    top: int

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        return int(self.left + x), int(self.top + y)


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    import ctypes.wintypes as w

    r = w.RECT()
    if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    if r.right - r.left < 10 or r.bottom - r.top < 10:
        return None
    return r.left, r.top, r.right, r.bottom


def grab(bbox: tuple[int, int, int, int] | None = None) -> Shot:
    """Screenshot of bbox (left, top, right, bottom) or of every screen."""
    from PIL import ImageGrab

    dpi_aware()
    if bbox is None:
        img = ImageGrab.grab(all_screens=True)
        left = ctypes.windll.user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
        top = ctypes.windll.user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
        return Shot(img.convert("RGB"), left, top)
    img = ImageGrab.grab(bbox=bbox, all_screens=True)
    return Shot(img.convert("RGB"), bbox[0], bbox[1])


def grab_window(hwnd: int | None = None) -> Shot:
    """Screenshot of a window (default: the active one), or the whole screen."""
    dpi_aware()
    hwnd = hwnd or ctypes.windll.user32.GetForegroundWindow()
    rect = window_rect(hwnd) if hwnd else None
    return grab(rect)
