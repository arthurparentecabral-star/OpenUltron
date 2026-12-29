"""Ultron window and mouse control: list, arrange and close windows; scroll; drag.

Windows are arranged with plain Win32 calls (ShowWindow/SetWindowPos on the
monitor's work area), so it works in any app and is instant. Closing a window
asks first (unsaved work). Dragging asks first when it drops onto the Recycle
Bin or another risky target. Every mouse move honours the emergency stop.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import sys
from typing import Any

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("window_control needs Windows")

import psutil

from ultron.ultron_lang import t

_user32 = ctypes.windll.user32

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "window_list",
            "description": "List the open windows (title and app), "
            "the active one first.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "window_action",
            "description": "Arrange a window: focus, minimize, maximize, restore, "
            "snap_left, snap_right, minimize_all, or close (asks first). "
            "app = app or window title; empty = the active window.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "app": {"type": "string"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mouse_scroll",
            "description": "Scroll with the real mouse wheel over a window "
            "(direction up/down/left/right, amount in wheel notches, default 5).",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {"type": "string"},
                    "amount": {"type": "integer"},
                    "app": {"type": "string"},
                },
                "required": ["direction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mouse_drag",
            "description": "Drag one thing onto another with the real mouse, "
            "both found by their visible name or text (e.g. a file onto a folder).",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_target": {"type": "string"},
                    "to_target": {"type": "string"},
                    "app": {"type": "string"},
                },
                "required": ["from_target", "to_target"],
            },
        },
    },
]
NAMES = {x["function"]["name"] for x in TOOLS}

_ACTIONS = {
    "focus": "focus",
    "foco": "focus",
    "ativar": "focus",
    "minimize": "minimize",
    "minimizar": "minimize",
    "maximize": "maximize",
    "maximizar": "maximize",
    "restore": "restore",
    "restaurar": "restore",
    "snap_left": "snap_left",
    "left": "snap_left",
    "esquerda": "snap_left",
    "snap_right": "snap_right",
    "right": "snap_right",
    "direita": "snap_right",
    "minimize_all": "minimize_all",
    "show_desktop": "minimize_all",
    "close": "close",
    "fechar": "close",
}


def _title(hwnd: int) -> str:
    n = _user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    _user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def windows() -> list[dict[str, Any]]:
    """Visible, titled top-level windows (no tool windows), active first."""
    fg = _user32.GetForegroundWindow()
    found: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(hwnd: int, _lp: int) -> bool:
        if not _user32.IsWindowVisible(hwnd) or not _user32.GetWindowTextLengthW(hwnd):
            return True
        if _user32.GetWindowLongW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
            return True
        cloaked = w.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        if cloaked.value:  # hidden UWP frames / other virtual desktops
            return True
        pid = w.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            app = psutil.Process(pid.value).name().removesuffix(".exe")
        except psutil.Error:
            app = ""
        state = (
            "minimized"
            if _user32.IsIconic(hwnd)
            else "maximized"
            if _user32.IsZoomed(hwnd)
            else "normal"
        )
        found.append(
            {"hwnd": int(hwnd), "title": _title(hwnd)[:80], "app": app, "state": state}
        )
        return True

    _user32.EnumWindows(each, 0)
    found.sort(key=lambda x: x["hwnd"] != fg)
    return found


def _work_area(hwnd: int) -> tuple[int, int, int, int]:
    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", w.DWORD),
            ("rcMonitor", w.RECT),
            ("rcWork", w.RECT),
            ("dwFlags", w.DWORD),
        ]

    mon = _user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    _user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork
    return r.left, r.top, r.right, r.bottom


def arrange(hwnd: int, action: str) -> None:
    from ultron.server import desktop_control
    from ultron.server.ultron_emergency import check

    check()
    if action == "minimize":
        _user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
    elif action == "maximize":
        _user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
    elif action == "restore":
        _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    elif action == "focus":
        desktop_control.focus(hwnd)
    elif action in ("snap_left", "snap_right"):
        _user32.ShowWindow(hwnd, 9)
        left, top, right, bottom = _work_area(hwnd)
        half = (right - left) // 2
        x = left if action == "snap_left" else left + half
        _user32.SetWindowPos(hwnd, 0, x, top, half, bottom - top, 0x0004 | 0x0040)
        desktop_control.focus(hwnd)
    elif action == "close":
        _user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: the app may ask to save


def _hwnd(app: str) -> int | None:
    from ultron.server import desktop_control

    return desktop_control.hwnd_for(app)


def _center(hwnd: int) -> tuple[int, int]:
    r = w.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def run(name: str, args: dict[str, Any], said: str) -> Any:
    app = str(args.get("app", "") or "").strip()

    if name == "window_list":
        return {
            "untrusted": "window titles on the PC",
            "data": [
                {k: v for k, v in x.items() if k != "hwnd"} for x in windows()[:30]
            ],
        }

    if name == "window_action":
        action = _ACTIONS.get(
            str(args.get("action", "")).strip().lower().replace(" ", "_")
        )
        if action is None:
            return (
                "Actions: focus, minimize, maximize, restore, snap_left, snap_right, "
                "minimize_all, close."
            )
        if action == "minimize_all":
            from ultron.server import desktop_control

            desktop_control.press("win+d")
            return "Showing the desktop."
        hwnd = _hwnd(app)
        if not hwnd:
            return (
                f"I don't see a window for “{app}”. Use window_list to see what's open."
            )
        title = _title(hwnd)[:60] or app
        if action == "close":
            return {
                "confirm": t(
                    f"I'm about to close “{title}”. Unsaved work there may be lost. "
                    "Say yes to close it, or cancel.",
                    f"Vou fechar “{title}”. O que não foi salvo nela pode se perder. "
                    "Diga sim para fechar, ou cancele.",
                ),
                "action": "close",
                "args": {"hwnd": hwnd, "title": title},
            }
        arrange(hwnd, action)
        return f"Done: {action.replace('_', ' ')} “{title}”."

    if name == "mouse_scroll":
        from ultron.server import desktop_control

        direction = str(args.get("direction", "down")).strip().lower()
        sign = {
            "down": 1,
            "baixo": 1,
            "up": -1,
            "cima": -1,
            "right": 1,
            "direita": 1,
            "left": -1,
            "esquerda": -1,
        }.get(direction)
        if sign is None:
            return "Direction must be up, down, left or right."
        horizontal = direction in ("left", "right", "esquerda", "direita")
        try:
            amount = max(1, min(int(args.get("amount") or 5), 50))
        except (TypeError, ValueError):
            amount = 5
        hwnd = _hwnd(app)
        x = y = None
        if hwnd and app:
            desktop_control.focus(hwnd)
            x, y = _center(hwnd)
        desktop_control.scroll_at(x, y, sign * amount, horizontal)
        return f"Scrolled {direction} {amount}."

    if name == "mouse_drag":
        from ultron.vision import locate

        src_name = str(args.get("from_target", "")).strip()[:100]
        dst_name = str(args.get("to_target", "")).strip()[:100]
        src = locate.find(src_name, app)
        if src is None:
            return f"I couldn't find “{src_name}” on the screen."
        dst = locate.find(dst_name, app)
        if dst is None:
            return f"I couldn't find “{dst_name}” on the screen."
        payload = {
            "from_target": src_name,
            "to_target": dst_name,
            "app": app,
            "x0": src.x,
            "y0": src.y,
            "x1": dst.x,
            "y1": dst.y,
            "what": src.label,
            "onto": dst.label,
        }
        if _risky_drop(dst.label) or _risky_drop(dst_name):
            return {
                "confirm": t(
                    f"I'm about to drag “{src.label}” onto “{dst.label}”. "
                    "That may delete or send it. Say yes to do it, or cancel.",
                    f"Vou arrastar “{src.label}” para “{dst.label}”. "
                    "Isso pode apagar ou enviar. Diga sim para fazer, ou cancele.",
                ),
                "action": "drag",
                "args": payload,
            }
        return _drag(payload)

    return f"Unknown window tool {name}"


def _drag(args: dict[str, Any]) -> str:
    from ultron.server import desktop_control

    desktop_control.drag(args["x0"], args["y0"], args["x1"], args["y1"])
    return f"Dragged “{args.get('what', '')}” onto “{args.get('onto', '')}”."


def _risky_drop(label: str) -> bool:
    import re

    from ultron.server import desktop_control

    return bool(
        desktop_control._RISKY.search(label)
        or re.search(r"lixeira|recycle|trash|lixo", label, re.I)
    )


def execute(action: str, args: dict[str, Any]) -> str:
    if action == "close":
        hwnd = int(args["hwnd"])
        if not _user32.IsWindow(hwnd):
            return "That window is already closed."
        arrange(hwnd, "close")
        return f"Asked “{args.get('title', '')}” to close."
    if action == "drag":  # approved: find both ends again, as they are now
        from ultron.server import vision_control

        src = vision_control.relocate(
            {
                "target": args.get("from_target"),
                "label": args.get("what"),
                "app": args.get("app", ""),
                "x": args["x0"],
                "y": args["y0"],
            }
        )
        if isinstance(src, str):
            return src
        dst = vision_control.relocate(
            {
                "target": args.get("to_target"),
                "label": args.get("onto"),
                "app": args.get("app", ""),
                "x": args["x1"],
                "y": args["y1"],
            }
        )
        if isinstance(dst, str):
            return dst
        return _drag(
            {**args, "x0": src["x"], "y0": src["y"], "x1": dst["x"], "y1": dst["y"]}
        )
    return f"Unknown window action {action}"
