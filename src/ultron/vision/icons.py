"""OmniParser v2 icon detector (microsoft/OmniParser), run with onnxruntime.

OmniParser finds interactable icons/buttons on a screenshot with a YOLO model.
Ultron uses only that detector (the Florence-2 captioner doesn't fit next to the
vision model in 4 GB of VRAM); the local vision model names the boxes instead.

The weights are AGPL-3.0, so they are not shipped with Ultron: prepare()
downloads them from Hugging Face and converts them once to ONNX (in a
temporary `uv run --with ultralytics` overlay), after which only onnxruntime,
already a dependency, is needed:

    python -m ultron.vision.icons --prepare
"""

from __future__ import annotations

import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np

from ultron.core.paths import get_config_dir

DIR = get_config_dir() / "omniparser" / "icon_detect"
ONNX = DIR / "model.onnx"
SIZE = 640

_session: Any = None
_lock = threading.Lock()


@dataclass(frozen=True)
class Box:
    left: int  # in the image's pixels
    top: int
    width: int
    height: int
    score: float

    @property
    def center(self) -> tuple[int, int]:
        return self.left + self.width // 2, self.top + self.height // 2


def available() -> bool:
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return ONNX.is_file()


def _sess() -> Any:
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort

            _session = ort.InferenceSession(
                str(ONNX), providers=["CPUExecutionProvider"]
            )
        return _session


def _letterbox(image: Any) -> tuple[np.ndarray, float, int, int]:
    w, h = image.size
    r = SIZE / max(w, h)
    nw, nh = int(round(w * r)), int(round(h * r))
    canvas = np.full((SIZE, SIZE, 3), 114, np.uint8)
    px, py = (SIZE - nw) // 2, (SIZE - nh) // 2
    canvas[py : py + nh, px : px + nw] = np.asarray(image.resize((nw, nh)))
    x = canvas.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
    return x, r, px, py


def nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    """Greedy non-maximum suppression on (x0, y0, x1, y1) boxes."""
    order = scores.argsort()[::-1]
    keep: list[int] = []
    area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    while order.size:
        i = int(order[0])
        keep.append(i)
        rest = order[1:]
        xx0 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy0 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx1 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy1 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(xx1 - xx0, 0, None) * np.clip(yy1 - yy0, 0, None)
        overlap = inter / (area[i] + area[rest] - inter + 1e-9)
        order = rest[overlap < iou]
    return keep


def detect(
    image: Any, conf: float = 0.1, iou: float = 0.5, limit: int = 120
) -> list[Box]:
    """Icon/button boxes on a PIL image, best first."""
    x, r, px, py = _letterbox(image)
    out = _sess().run(None, {_sess().get_inputs()[0].name: x})[0][0]  # (5, 8400)
    cx, cy, bw, bh, score = out
    m = score >= conf
    if not m.any():
        return []
    cx, cy, bw, bh, score = cx[m], cy[m], bw[m], bh[m], score[m]
    boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], 1)
    boxes[:, [0, 2]] = (boxes[:, [0, 2]] - px) / r
    boxes[:, [1, 3]] = (boxes[:, [1, 3]] - py) / r
    w, h = image.size
    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w)
    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h)
    found = []
    for i in nms(boxes, score, iou)[:limit]:
        x0, y0, x1, y1 = boxes[i]
        if x1 - x0 >= 4 and y1 - y0 >= 4:
            found.append(
                Box(int(x0), int(y0), int(x1 - x0), int(y1 - y0), float(score[i]))
            )
    return found


def prepare() -> None:
    """Download the OmniParser v2 detector and convert it to ONNX (one time)."""
    from huggingface_hub import hf_hub_download

    root = DIR.parent.parent
    for f in (
        "icon_detect/model.pt",
        "icon_detect/model.yaml",
        "icon_detect/train_args.yaml",
    ):
        hf_hub_download(
            "microsoft/OmniParser-v2.0", f, local_dir=str(root / "omniparser")
        )
    code = (
        "import sys; from ultralytics import YOLO; "
        "YOLO(sys.argv[1]).export(format='onnx', imgsz=640, simplify=True)"
    )
    subprocess.run(
        [
            "uv",
            "run",
            "--no-sync",
            "--with",
            "ultralytics",
            "--with",
            "onnx",
            "--with",
            "onnxslim",
            "python",
            "-c",
            code,
            str(DIR / "model.pt"),
        ],
        check=True,
    )


if __name__ == "__main__":
    if "--prepare" in sys.argv:
        prepare()
    print("icon detector ready:", available(), ONNX)
