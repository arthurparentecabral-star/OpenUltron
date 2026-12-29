"""Ultron's eyes: matching, change detection, icons, OCR, click safety."""

from __future__ import annotations

import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from ultron.vision import diff, icons, locate


def test_norm_ignores_case_and_accents():
    assert locate.norm("  Configurações!  ") == "configuracoes"


@pytest.mark.parametrize(
    ("want", "label", "low", "high"),
    [
        ("Salvar", "Salvar", 1.0, 1.0),
        ("salvar", "Salvar como", 0.9, 0.9),
        ("Configuracoes", "Configurações", 1.0, 1.0),
        ("Exibir", "Exbir", 0.6, 0.8),  # an OCR slip still matches
        ("Salvar", "Abrir", 0.0, 0.5),
    ],
)
def test_match_score(want, label, low, high):
    assert low <= locate.match_score(want, label) <= high


def test_short_word_inside_long_label_is_weak():
    # "ok" inside a long sentence must not beat a real "OK" button
    assert locate.match_score("ok", "Look at the book shelf") < 0.75
    assert locate.match_score("ok", "OK") == 1.0


def _img(color=(255, 255, 255)):
    return Image.new("RGB", (400, 300), color)


def test_same_image_is_unchanged():
    a = _img()
    c = diff.compare(a, a.copy())
    assert not c.changed and c.box is None


def test_change_is_found_with_its_box():
    a = _img()
    b = a.copy()
    ImageDraw.Draw(b).rectangle((100, 50, 199, 149), fill=(0, 0, 0))
    c = diff.compare(a, b)
    assert c.changed
    x0, y0, x1, y1 = c.box
    assert (
        abs(x0 - 100) <= 4
        and abs(y0 - 50) <= 4
        and abs(x1 - 200) <= 4
        and abs(y1 - 150) <= 4
    )


def test_tiny_flicker_is_not_a_change():
    a = _img()
    b = a.copy()
    ImageDraw.Draw(b).rectangle((10, 10, 11, 20), fill=(0, 0, 0))  # a caret
    assert not diff.compare(a, b).changed


def test_wait_for_change_returns_when_screen_reacts():
    a = _img()
    frames = iter([a, a, _img((0, 0, 0))])
    c = diff.wait_for_change(a, lambda: next(frames), timeout=2, interval=0.01)
    assert c.changed


def test_nms_drops_overlapping_boxes():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], np.float32)
    scores = np.array([0.9, 0.8, 0.7], np.float32)
    assert icons.nms(boxes, scores, 0.5) == [0, 2]


def test_letterbox_keeps_aspect_ratio():
    x, r, px, py = icons._letterbox(Image.new("RGB", (1280, 640)))
    assert x.shape == (1, 3, 640, 640) and r == 0.5 and px == 0 and py == 160


@pytest.mark.skipif(not icons.available(), reason="OmniParser detector not prepared")
def test_icon_detector_runs():
    img = _img()
    ImageDraw.Draw(img).rectangle((180, 130, 220, 170), outline=(0, 0, 0), width=3)
    assert isinstance(icons.detect(img), list)


def _ocr_ready() -> bool:
    if sys.platform != "win32":
        return False
    from ultron.vision import ocr

    return ocr.available()


@pytest.mark.skipif(not _ocr_ready(), reason="Windows OCR not available")
def test_windows_ocr_reads_and_locates_text():
    from ultron.vision import capture, ocr

    img = Image.new("RGB", (600, 160), (255, 255, 255))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("segoeui.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    d.text((20, 20), "Arquivo  Editar  Exibir", fill=(0, 0, 0), font=font)
    d.text((20, 90), "Salvar como", fill=(0, 0, 0), font=font)
    text = ocr.text(img)
    assert "Editar" in text and "Salvar" in text
    shot = capture.Shot(img, 1000, 500)  # pretend it sits at (1000, 500) on screen
    best = locate.ocr_candidates(shot, "Exibir")[0]
    assert best.label.startswith("Arquivo")  # the line it was found in
    assert 1000 + 200 < best.x < 1000 + 600 and 500 < best.y < 500 + 70


def test_risky_pt_click_asks_first(monkeypatch):
    pytest.importorskip("uiautomation")
    from ultron.server import vision_control
    from ultron.vision import locate as loc

    monkeypatch.setattr(
        loc,
        "find",
        lambda target, app="", use_vision=True: loc.Target(5, 5, target, "ocr"),
    )
    clicked = []
    monkeypatch.setattr(vision_control, "execute", lambda a, args: clicked.append(args))
    for label in ("Excluir", "Comprar agora", "Esvaziar Lixeira", "Delete"):
        out = vision_control.run("screen_click", {"target": label}, "")
        assert isinstance(out, dict) and "confirm" in out, label
    vision_control.run("screen_click", {"target": "Exibir"}, "")
    assert len(clicked) == 1  # only the harmless one ran


def test_policy_knows_vision_tools():
    from ultron.server.ultron_policy import Level, Policy

    p = Policy(overrides={})
    assert p.classify("screen_read", {}).level == Level.READ
    assert p.classify("screen_click", {"target": "Exibir"}).level == Level.SAFE
    assert p.classify("screen_click", {"target": "Pagar"}).level == Level.CRITICAL
