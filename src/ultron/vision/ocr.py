"""Windows' built-in OCR (Windows.Media.Ocr): local, free, uses the OCR language
packs Windows already has (pt-BR here). Needs the small winrt-* packages
(the "vision" extra). ponytail: async WinRT calls run in a private event loop.
"""

from __future__ import annotations

import asyncio
import io
import threading
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Line:
    text: str
    left: int  # in the image's pixels
    top: int
    width: int
    height: int
    words: tuple[tuple[str, int, int, int, int], ...] = ()

    @property
    def center(self) -> tuple[int, int]:
        return self.left + self.width // 2, self.top + self.height // 2


_engine: Any = None
_lock = threading.Lock()


def available() -> bool:
    try:
        from winrt.windows.media.ocr import OcrEngine  # noqa: F401
    except ImportError:
        return False
    return _get_engine() is not None


def _get_engine() -> Any:
    global _engine
    if _engine is None:
        from winrt.windows.media.ocr import OcrEngine

        _engine = OcrEngine.try_create_from_user_profile_languages()
    return _engine


async def _recognize(png: bytes) -> Any:
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    return await _get_engine().recognize_async(bitmap)


def read(image: Any) -> list[Line]:
    """OCR a PIL image into text lines with their boxes (image pixels)."""
    engine = _get_engine()
    if engine is None:
        raise RuntimeError("Windows OCR has no language installed")
    # Small UI text reads much better enlarged; boxes are scaled back below.
    scale = 2 if image.width * image.height < 2_500_000 else 1
    from winrt.windows.media.ocr import OcrEngine

    limit = OcrEngine.max_image_dimension  # a static property (10 000 px)
    if max(image.width, image.height) * scale > limit:
        scale = limit / max(image.width, image.height)
    img = image.resize((int(image.width * scale), int(image.height * scale)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    with _lock:
        result = asyncio.run(_recognize(buf.getvalue()))
    lines: list[Line] = []
    for ln in result.lines:
        words = []
        for wd in ln.words:
            r = wd.bounding_rect
            words.append(
                (
                    wd.text,
                    int(r.x / scale),
                    int(r.y / scale),
                    int(r.width / scale),
                    int(r.height / scale),
                )
            )
        if not words:
            continue
        x0 = min(w[1] for w in words)
        y0 = min(w[2] for w in words)
        x1 = max(w[1] + w[3] for w in words)
        y1 = max(w[2] + w[4] for w in words)
        lines.append(Line(ln.text, x0, y0, x1 - x0, y1 - y0, tuple(words)))
    return lines


def text(image: Any) -> str:
    return "\n".join(ln.text for ln in read(image))
