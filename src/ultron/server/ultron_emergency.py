"""Ultron emergency stop: one switch that halts every action, in every Ultron process.

Ways to pull it (any of them, at any time):
  * the hotkey Ctrl+Alt+End (ULTRON_PANIC_KEYS changes it, e.g. "ctrl+shift+f12")
  * the mouse pushed into the top-left corner of the main screen for ~0.6 s
    (the PyAutoGUI fail-safe idea, without the dependency;
    ULTRON_CORNER_STOP=0 turns it off)
  * the tray menu item "EMERGENCY STOP"
  * saying "stop everything" / "para tudo" / "emergency stop"
  * POST /v1/ultron/emergency {"action": "stop"}

What it does: speech is cut, pending approvals are thrown away, the tool loop
ends before its next step, and every tool (and every real key press, mouse
click and typed character in desktop_control) is refused until the user
resumes ("resume" / "retomar", the tray item, or the API). The switch is
latched on purpose: after a panic, nothing starts again by itself.

The desktop app and the API server are separate processes, so the switch is a
small flag file in ~/.openjarvis; each process also keeps its own fast Event and
a watcher thread that notices the other process pulling the switch.
ponytail: the hotkey is read by polling GetAsyncKeyState every 40 ms (no hook,
no extra package). Both processes poll, so either one alone is enough.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable

from ultron.core.paths import get_config_dir

log = logging.getLogger(__name__)

FLAG = get_config_dir() / "EMERGENCY_STOP"
_event = threading.Event()
_callbacks: list[Callable[[str], None]] = []
_lock = threading.Lock()
_started = False

# Spoken/typed phrases. Plain "stop" only cuts speech (ultron_desktop);
# these halt everything.
PANIC = re.compile(
    r"^\W*(ultron\W+)?(stop everything|stop all|emergency( stop)?|"
    r"abort( everything| all)?|para tudo|parar tudo|pare tudo|"
    r"parada de emerg[eê]ncia|emerg[eê]ncia|aborta(r)?( tudo)?|cancela tudo)\b\W*$",
    re.I,
)
RESUME = re.compile(
    r"^\W*(ultron\W+)?(resume|carry on|continue operations|unlock|"
    r"retomar|retoma|pode retomar|liberar|libera|destravar|continuar)\b\W*$",
    re.I,
)


class EmergencyStop(RuntimeError):
    """Raised inside a running action when the switch is pulled."""


def active() -> bool:
    # The flag file covers a switch pulled by the other process before our
    # watcher has noticed it (it then runs this process's callbacks).
    return _event.is_set() or FLAG.exists()


def check() -> None:
    """Call between small steps of a long action (typing, clicking)."""
    if active():
        raise EmergencyStop("emergency stop is on")


def on_trigger(callback: Callable[[str], None]) -> None:
    """Run callback(source) in this process whenever the switch is pulled."""
    with _lock:
        _callbacks.append(callback)


def _fire(source: str) -> None:
    for cb in list(_callbacks):
        try:
            cb(source)
        except Exception:
            log.warning("Emergency callback failed", exc_info=True)


def trigger(source: str) -> None:
    """Pull the switch. Safe to call many times and from any thread."""
    first = not active()
    _event.set()
    try:
        FLAG.parent.mkdir(parents=True, exist_ok=True)
        FLAG.write_text(
            json.dumps({"ts": time.time(), "source": source, "pid": os.getpid()}),
            encoding="utf-8",
        )
    except OSError:
        log.warning("Couldn't write %s; stop holds in this process only", FLAG)
    if first:
        log.warning("EMERGENCY STOP pulled (%s)", source)
        _audit("emergency_stop", source)
    _fire(source)


def clear(source: str) -> None:
    """Release the switch (only ever because the user asked)."""
    was = active()
    _event.clear()
    try:
        FLAG.unlink(missing_ok=True)
    except OSError:
        log.warning("Couldn't remove %s", FLAG)
    if was:
        log.warning("Emergency stop released (%s)", source)
        _audit("emergency_resume", source)


def status() -> dict[str, object]:
    info: dict[str, object] = {"active": active()}
    try:
        info.update(json.loads(FLAG.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return info


def _audit(tool: str, source: str) -> None:
    try:
        from ultron.server.ultron_safety import log_action

        log_action("emergency", tool, {"source": source}, "ok")
    except Exception:
        log.warning("Couldn't write the emergency to the action log", exc_info=True)


# -- watchers -----------------------------------------------------------------------

_VK = {
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "end": 0x23,
    "pause": 0x13,
    "esc": 0x1B,
    "home": 0x24,
    "insert": 0x2D,
    "delete": 0x2E,
    "scrolllock": 0x91,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}


def parse_keys(combo: str) -> list[int]:
    keys = [k.strip().lower() for k in combo.split("+") if k.strip()]
    out = []
    for k in keys:
        if k in _VK:
            out.append(_VK[k])
        elif len(k) == 1 and k.isalnum():
            out.append(ord(k.upper()))
        else:
            raise ValueError(f"Unknown key in ULTRON_PANIC_KEYS: {k}")
    if len(out) < 2:
        raise ValueError("The panic hotkey needs at least two keys")
    return out


def _watch(keys: list[int], corner: bool) -> None:
    import ctypes.wintypes as w

    user32 = ctypes.windll.user32
    pt = w.POINT()
    in_corner_since: float | None = None
    seen_flag = FLAG.exists()
    while True:
        time.sleep(0.04)
        try:
            if all(user32.GetAsyncKeyState(vk) & 0x8000 for vk in keys):
                trigger("hotkey")
            if corner and user32.GetCursorPos(ctypes.byref(pt)):
                if pt.x <= 1 and pt.y <= 1:
                    in_corner_since = in_corner_since or time.monotonic()
                    if time.monotonic() - in_corner_since > 0.6:
                        trigger("mouse corner")
                        in_corner_since = float("inf")  # once per visit to the corner
                else:
                    in_corner_since = None
            flag = FLAG.exists()
            if flag and not seen_flag and not _event.is_set():
                _event.set()  # the other process pulled it (ours already fired)
                _fire("other process")
            elif not flag and seen_flag:
                _event.clear()  # released elsewhere (e.g. "resume" said to the server)
            seen_flag = flag
        except Exception:
            log.warning("Emergency watcher hiccup", exc_info=True)
            time.sleep(1)


def start_watchers() -> None:
    """Start the hotkey / mouse-corner / flag watcher once per process (Windows)."""
    global _started
    with _lock:
        if _started or sys.platform != "win32":
            return
        _started = True
    combo = os.environ.get("ULTRON_PANIC_KEYS", "ctrl+alt+end")
    try:
        keys = parse_keys(combo)
    except ValueError as exc:
        log.warning("%s; using ctrl+alt+end", exc)
        keys = parse_keys("ctrl+alt+end")
    corner = os.environ.get("ULTRON_CORNER_STOP", "1") != "0"
    threading.Thread(
        target=_watch, args=(keys, corner), daemon=True, name="ultron-emergency"
    ).start()
    log.info("Emergency stop armed: %s%s", combo, " + mouse corner" if corner else "")


def blocked_text() -> str:
    from ultron.server.ultron_policy import t

    return t(
        "Emergency stop is on, so I won't do anything. "
        "Say “resume” when you want me to act again.",
        "A parada de emergência está ativa, então não vou fazer nada. "
        "Diga “retomar” quando quiser que eu volte a agir.",
    )
