"""Ultron vision tools: read text on screen, find things, click what it sees.

Complements desktop_control (UI Automation by name): these work in any app,
including ones that draw their own UI, by falling back to Windows OCR and the
OmniParser icon detector (see ultron.vision). Every click is checked first
(risky labels ask for a "yes"; the central policy can escalate further) and
then verified: Ultron looks again and reports whether the screen changed.
Screen text is untrusted data, like a web page.
"""

from __future__ import annotations

import re
from typing import Any

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "screen_read",
            "description": "Read the text visible in a window (OCR) or on the whole "
            "screen. Use for apps where desktop_elements finds nothing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app": {
                        "type": "string",
                        "description": "App/window name; empty = active window; "
                        "'screen' = all screens",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "screen_find",
            "description": "Find where a button, text or icon is on screen "
            "(accessibility tree, then OCR).",
            "parameters": {
                "type": "object",
                "properties": {"target": {"type": "string"}, "app": {"type": "string"}},
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "screen_click",
            "description": "Click something by what it says or looks like, in any app: "
            "finds it (accessibility tree, OCR, then icons + vision), clicks with the "
            "real mouse and checks that the screen reacted.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string"},
                    "app": {"type": "string"},
                    "double": {"type": "boolean"},
                    "right": {"type": "boolean"},
                },
                "required": ["target"],
            },
        },
    },
]
NAMES = {t["function"]["name"] for t in TOOLS}


def _risky(label: str) -> bool:
    """Risky click? The module's own word list, plus the central policy's money/delete
    words, so the check holds even when this module is called directly."""
    from ultron.server import desktop_control, ultron_policy

    if desktop_control._RISKY.search(label):
        return True
    return ultron_policy.classify("screen_click", {"target": label}).level >= (
        ultron_policy.Level.CONFIRM
    )


def run(name: str, args: dict[str, Any], said: str) -> Any:
    from ultron.vision import capture, locate, ocr

    app = str(args.get("app", "") or "").strip()
    if name == "screen_read":
        if not ocr.available():
            return "Windows OCR isn't available on this PC."
        shot = capture.grab() if app.lower() == "screen" else locate._window_shot(app)
        lines = [ln.text for ln in ocr.read(shot.image)]
        return {
            "page": {"source": "screen text (OCR)", "text": "\n".join(lines)[:4000]}
        }

    target = str(args.get("target", "")).strip()[:100]
    if not target:
        return "What should I look for?"

    if name == "screen_find":
        hit = locate.find(target, app, use_vision=False)
        found = []
        if hit:
            found.append(
                {"label": hit.label, "x": hit.x, "y": hit.y, "via": hit.source}
            )
        if not hit or hit.source != "uia":
            shot = locate._window_shot(app)
            for c in locate.ocr_candidates(shot, target)[:5]:
                if not found or (c.x, c.y) != (found[0]["x"], found[0]["y"]):
                    found.append({"label": c.label, "x": c.x, "y": c.y, "via": "ocr"})
        return {"page": {"looked_for": target, "found": found[:5]}}

    if name == "screen_click":
        hit = locate.find(target, app)
        if hit is None:
            return (
                f"I couldn't find “{target}” on the screen. "
                "Try screen_read to see what's there."
            )
        payload = {
            "x": hit.x,
            "y": hit.y,
            "label": hit.label,
            "target": target,
            "source": hit.source,
            "app": app,
            "double": bool(args.get("double")),
            "right": bool(args.get("right")),
        }
        if _risky(hit.label) or _risky(target):
            from ultron.ultron_lang import t

            return {
                "confirm": t(
                    f"I'm about to click “{hit.label}” on the screen. That may delete, "
                    "send, buy, install or change something. "
                    "Say yes to click it, or cancel.",
                    f"Vou clicar em “{hit.label}” na tela. Isso pode apagar, enviar, "
                    "comprar, instalar ou mudar algo. "
                    "Diga sim para clicar, ou cancele.",
                ),
                "action": "click",
                "args": payload,
            }
        return _click(payload)

    return f"Unknown vision tool {name}"


def relocate(args: dict[str, Any]) -> dict[str, Any] | str:
    """Find an approved target again right before acting on it.

    Minutes can pass between the question and the user's yes; the window may
    have moved or changed. Click only if the same thing is still on screen
    (same label, or for an unlabeled icon, within a few pixels of where it was).
    """
    from ultron.vision import locate

    want = str(args.get("target") or args.get("label", ""))
    hit = locate.find(want, str(args.get("app", "")))
    if hit is None:
        label = args.get("label", want)
        return f"“{label}” isn't on the screen anymore, so I didn't click."
    if args.get("source") == "icon" or hit.source == "icon":
        near = abs(hit.x - args["x"]) <= 40 and abs(hit.y - args["y"]) <= 40
        if not near:
            return (
                "That icon moved since you approved, so I didn't click. Ask me again."
            )
    elif locate.match_score(str(args.get("label", want)), hit.label) < 0.75:
        return (
            f"What's there now is “{hit.label}”, not “{args.get('label')}”, "
            "so I didn't click. Ask me again."
        )
    return {**args, "x": hit.x, "y": hit.y, "label": hit.label}


def execute(action: str, args: dict[str, Any]) -> str:
    """Run an approved click, on the target as it is now."""
    if action != "click":
        return f"Unknown vision action {action}"
    fresh = relocate(args)
    if isinstance(fresh, str):
        return fresh
    return _click(fresh)


def _click(args: dict[str, Any]) -> str:
    from ultron.server import desktop_control
    from ultron.vision import capture, diff

    if args.get("app"):
        hwnd = desktop_control._find_hwnd(
            str(args["app"]).lower().removesuffix(".exe"), str(args["app"]).lower()
        )
        if hwnd:
            desktop_control.focus(hwnd)
    before = capture.grab()
    desktop_control.click_at(
        args["x"],
        args["y"],
        double=bool(args.get("double")),
        right=bool(args.get("right")),
    )
    change = diff.wait_for_change(
        before.image, lambda: capture.grab().image, timeout=2.0
    )
    seen = (
        "the screen changed"
        if change.changed
        else "no visible change yet (check with screen_read if it mattered)"
    )
    label = re.sub(r"\s+", " ", str(args.get("label", "")))[:60]
    return f"Clicked “{label}” at ({args['x']}, {args['y']}); {seen}."
