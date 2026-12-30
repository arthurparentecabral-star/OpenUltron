"""Find where something is on screen before clicking it, trying the exact layers first.

find("Salvar", app="Bloco de Notas") ->
  1. UI Automation name           (exact, instant, most apps)
  2. Windows OCR text on screen   (apps that draw their own text)
  3. icons + local vision model   (unlabeled icons: the model picks a numbered box)
"""

from __future__ import annotations

import base64
import difflib
import io
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from ultron.vision import capture, ocr

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Target:
    x: int  # screen point to click
    y: int
    label: str
    source: str  # "uia" | "ocr" | "icon"
    score: float = 1.0


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w ]+", " ", s).strip()


def match_score(want: str, label: str) -> float:
    """1.0 exact, 0.9 whole-word containment, else fuzzy similarity (0..0.85)."""
    w, lab = norm(want), norm(label)
    if not w or not lab:
        return 0.0
    if w == lab:
        return 1.0
    if re.search(rf"\b{re.escape(w)}\b", lab):
        return 0.9 if len(w) >= 3 or len(lab) <= 6 else 0.6
    return 0.85 * difflib.SequenceMatcher(None, w, lab).ratio()


def _uia(target: str, app: str) -> Target | None:
    try:
        import uiautomation as auto

        from ultron.server import desktop_control
    except Exception:
        return None
    with auto.UIAutomationInitializerInThread():
        win = desktop_control._window(app)
        if win is None:
            return None
        # Always a fresh scan: a cached rectangle can point at a menu that has
        # since closed, and a click must land on what is there now.
        best: tuple[float, Any] | None = None
        for el in desktop_control._snapshot(win, fresh=True):
            s = match_score(target, el.name)
            if s >= 0.75 and (best is None or s > best[0]):
                best = (s, el)
        if best is None:
            return None
        return Target(best[1].x, best[1].y, best[1].name, "uia", best[0])


def ocr_candidates(shot: capture.Shot, target: str) -> list[Target]:
    out: list[Target] = []
    for ln in ocr.read(shot.image):
        s = match_score(target, ln.text)
        if s >= 0.6:
            # Inside a longer line, click the matching words, not the line's middle.
            words = [w for w in ln.words if norm(w[0]) and norm(w[0]) in norm(target)]
            if words and len(words) < len(ln.words):
                x0 = min(w[1] for w in words)
                x1 = max(w[1] + w[3] for w in words)
                cy = ln.top + ln.height // 2
                x, y = shot.to_screen((x0 + x1) // 2, cy)
            else:
                x, y = shot.to_screen(*ln.center)
            out.append(Target(x, y, ln.text, "ocr", s))
    return sorted(out, key=lambda t: -t.score)


def _vision_pick(
    shot: capture.Shot, target: str, boxes: list[tuple[int, int, int, int]]
) -> int:
    """Ask the local vision model which numbered box is the target (0 = none)."""
    import httpx
    from PIL import ImageDraw

    from ultron.server import assistant_tools as at

    img = shot.image.copy()
    d = ImageDraw.Draw(img)
    for i, (x, y, w, h) in enumerate(boxes, 1):
        d.rectangle((x, y, x + w, y + h), outline=(255, 0, 0), width=2)
        d.rectangle((x, max(0, y - 14), x + 8 * len(str(i)) + 4, y), fill=(255, 0, 0))
        d.text((x + 2, max(0, y - 14)), str(i), fill=(255, 255, 255))
    img.thumbnail((1280, 1280))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=75)
    r = httpx.post(
        f"{at.LOCAL_URL}/api/chat",
        timeout=120,
        json={
            "model": at.VISION_MODEL,
            "stream": False,
            "think": False,
            "keep_alive": at.VISION_KEEP,
            "messages": [
                {
                    "role": "user",
                    "content": "The red numbered boxes mark clickable things. "
                    f"Which number is: {target!r}? "
                    "Answer with only the number, or 0 if none matches.",
                    "images": [base64.b64encode(buf.getvalue()).decode()],
                }
            ],
        },
    )
    r.raise_for_status()
    m = re.search(r"\d+", r.json().get("message", {}).get("content") or "")
    n = int(m.group(0)) if m else 0
    return n if 0 < n <= len(boxes) else 0


def find(target: str, app: str = "", use_vision: bool = True) -> Target | None:
    target = target.strip()
    if not target:
        return None
    try:
        hit = _uia(target, app)
        if hit:
            return hit
    except Exception:
        log.warning("UIA lookup failed", exc_info=True)
    shot = _window_shot(app)
    if ocr.available():
        try:
            cands = ocr_candidates(shot, target)
            if cands and cands[0].score >= 0.75:
                return cands[0]
        except Exception:
            log.warning("OCR lookup failed", exc_info=True)
    if use_vision:
        from ultron.vision import icons

        if icons.available():
            try:
                boxes = [
                    (b.left, b.top, b.width, b.height) for b in icons.detect(shot.image)
                ]
                if boxes:
                    n = _vision_pick(shot, target, boxes[:60])
                    if n:
                        x, y, w, h = boxes[n - 1]
                        sx, sy = shot.to_screen(x + w // 2, y + h // 2)
                        return Target(sx, sy, target, "icon", 0.7)
            except Exception:
                log.warning("Icon/vision lookup failed", exc_info=True)
    return None


def _window_shot(app: str) -> capture.Shot:
    if app:
        try:
            from ultron.server import desktop_control

            hwnd = desktop_control._find_hwnd(
                app.lower().strip().removesuffix(".exe"), app.lower().strip()
            )
            if hwnd:
                return capture.grab_window(hwnd)
        except Exception:
            pass
    return capture.grab_window()
