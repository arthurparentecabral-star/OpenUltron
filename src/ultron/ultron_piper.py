"""Ultron's offline voice: Piper neural TTS (OHF-Voice/piper1-gpl), no internet needed.

Used when the online Edge voice fails or "Private voice" is on, before falling
back to the robotic Windows SAPI voice. The same metallic Ultron effect from
ultron_voice.fx() is applied on top.

Piper has no pitch control, so the voice is made deeper by synthesizing it a
little faster (length_scale) and then resampling it slower: the pitch drops by
ULTRON_PIPER_PITCH (0.88 = 12 % lower) while the speed comes back to normal.

Optional: piper-tts is GPL-3.0, installed as the "voice-piper" extra and only
called through its public API. Voices (~60 MB each) live in
~/.openjarvis/piper-voices; get them with:

    python -m ultron.ultron_piper --download            # voices for Ultron's language
    python -m ultron.ultron_piper --sample out.wav "Olá, senhor."
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path

import numpy as np

from ultron.core.paths import get_config_dir
from ultron.ultron_lang import is_pt

log = logging.getLogger(__name__)

VOICES_DIR = get_config_dir() / "piper-voices"
# Deepest male voice of each language (pt-BR measured: cadu 128 Hz, jeff 139 Hz,
# faber 155 Hz median pitch; cadu synthesizes 6 s of speech in ~0.5 s on CPU).
DEFAULT_VOICE = {"pt": "pt_BR-cadu-medium", "en": "en_US-ryan-medium"}

_lock = threading.Lock()
_loaded: dict[str, object] = {}


def voice_name() -> str:
    return (
        os.environ.get("ULTRON_PIPER_VOICE") or DEFAULT_VOICE["pt" if is_pt() else "en"]
    )


def model_path(name: str | None = None) -> Path:
    return VOICES_DIR / f"{name or voice_name()}.onnx"


def installed() -> bool:
    try:
        import piper_tts  # noqa: F401
    except ImportError:
        return False
    return True


def available() -> bool:
    """Piper is installed and the voice for Ultron's language is downloaded."""
    return installed() and model_path().is_file()


def _voice(name: str):
    with _lock:
        if name not in _loaded:
            from piper_tts import PiperVoice

            _loaded[name] = PiperVoice.load(model_path(name))
        return _loaded[name]


def _deepen(audio: np.ndarray, factor: float) -> np.ndarray:
    """Stretch the audio by 1/factor: every frequency (the pitch) drops by factor."""
    if factor >= 0.999:
        return audio
    n = int(len(audio) / factor)
    return np.interp(
        np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio
    ).astype(np.float32)


def synth_raw(text: str, name: str | None = None) -> tuple[np.ndarray, int]:
    """Text -> (mono float32 audio without the Ultron effect, sample rate)."""
    from piper_tts import SynthesisConfig

    voice = _voice(name or voice_name())
    factor = float(os.environ.get("ULTRON_PIPER_PITCH", "0.88"))
    speed = float(os.environ.get("ULTRON_PIPER_SPEED", "1.0"))
    cfg = SynthesisConfig(length_scale=factor / speed, normalize_audio=True)
    chunks = list(voice.synthesize(text, syn_config=cfg))
    if not chunks:
        return np.zeros(1, np.float32), voice.config.sample_rate
    audio = np.concatenate([c.audio_float_array for c in chunks]).astype(np.float32)
    return _deepen(audio, factor), chunks[0].sample_rate


def synth(text: str, name: str | None = None) -> tuple[np.ndarray, int]:
    """Text -> (mono float32 audio with the Ultron effect, sample rate). Offline."""
    from ultron.ultron_voice import fx

    audio, sr = synth_raw(text, name)
    return fx(audio, sr), sr


def download(names: list[str] | None = None) -> list[str]:
    """Fetch voices from the official Piper list (Hugging Face rhasspy/piper-voices)."""
    import subprocess

    names = names or [voice_name()]
    VOICES_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "piper_tts.download_voices",
            "--data-dir",
            str(VOICES_DIR),
            *names,
        ],
        check=True,
    )
    return names


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--download"]:
        print("downloaded:", download(args[1:] or None))
    elif args[:1] == ["--sample"]:
        from ultron.ultron_lang import t
        from ultron.ultron_voice import wav_bytes

        out = args[1] if len(args) > 1 else "piper-sample.wav"
        text = (
            args[2]
            if len(args) > 2
            else t(
                "I am Ultron. How can I help, sir?",
                "Eu sou Ultron. Como posso ajudar, senhor?",
            )
        )
        a, sr = synth(text)
        Path(out).write_bytes(wav_bytes(a, sr))
        print(f"wrote {out} ({len(a) / sr:.1f}s, voice {voice_name()})")
    else:
        tone = np.sin(np.arange(1000, dtype=np.float32))
        assert len(_deepen(tone, 0.5)) == 2000 and _deepen(tone, 1.0) is tone
        print(
            "piper installed:", installed(), "| voice ready:", available(), model_path()
        )
