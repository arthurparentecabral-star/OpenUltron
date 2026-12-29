"""Offline Piper voice and the Edge -> Piper voice chain."""

from __future__ import annotations

import numpy as np
import pytest

from ultron import ultron_piper, ultron_voice


def test_deepen_lowers_pitch_by_stretching():
    sr = 16000
    tone = np.sin(2 * np.pi * 200 * np.arange(sr) / sr).astype(np.float32)
    low = ultron_piper._deepen(tone, 0.8)
    assert len(low) == int(sr / 0.8)
    # zero crossings per second drop with the pitch (200 Hz -> 160 Hz)
    crossings = np.count_nonzero(np.diff(np.signbit(low))) / (len(low) / sr) / 2
    assert 150 < crossings < 170
    assert ultron_piper._deepen(tone, 1.0) is tone


def test_voice_follows_language(monkeypatch):
    monkeypatch.delenv("ULTRON_PIPER_VOICE", raising=False)
    monkeypatch.setenv("ULTRON_LANG", "pt")
    assert ultron_piper.voice_name() == "pt_BR-cadu-medium"
    monkeypatch.setenv("ULTRON_LANG", "en")
    assert ultron_piper.voice_name() == "en_US-ryan-medium"
    monkeypatch.setenv("ULTRON_PIPER_VOICE", "pt_BR-jeff-medium")
    assert ultron_piper.voice_name() == "pt_BR-jeff-medium"


def test_not_available_without_the_voice_file(monkeypatch, tmp_path):
    monkeypatch.setattr(ultron_piper, "VOICES_DIR", tmp_path)
    assert not ultron_piper.available()


def _fake(sr):
    return lambda text, *a, **k: (np.zeros(10, np.float32), sr)


def test_chain_prefers_edge(monkeypatch):
    monkeypatch.setattr(ultron_voice, "synth", _fake(24000))
    monkeypatch.setattr(ultron_piper, "available", lambda: True)
    monkeypatch.setattr(ultron_piper, "synth", _fake(22050))
    assert ultron_voice.synth_best("oi")[1] == 24000


def test_chain_falls_back_to_piper_when_offline(monkeypatch):
    def boom(*a, **k):
        raise OSError("no internet")

    monkeypatch.setattr(ultron_voice, "synth", boom)
    monkeypatch.setattr(ultron_piper, "available", lambda: True)
    monkeypatch.setattr(ultron_piper, "synth", _fake(22050))
    assert ultron_voice.synth_best("oi")[1] == 22050


def test_private_voice_never_goes_online(monkeypatch):
    called = []
    monkeypatch.setattr(ultron_voice, "synth", lambda *a, **k: called.append(1))
    monkeypatch.setattr(ultron_piper, "available", lambda: True)
    monkeypatch.setattr(ultron_piper, "synth", _fake(22050))
    assert ultron_voice.synth_best("oi", offline=True)[1] == 22050
    assert not called


def test_chain_raises_when_nothing_works(monkeypatch):
    monkeypatch.setattr(ultron_piper, "available", lambda: False)
    with pytest.raises(RuntimeError):
        ultron_voice.synth_best("oi", offline=True)


@pytest.mark.skipif(not ultron_piper.available(), reason="Piper voice not downloaded")
def test_real_piper_synthesis(monkeypatch):
    monkeypatch.setenv("ULTRON_LANG", "pt")
    audio, sr = ultron_piper.synth("Olá, senhor.")
    assert sr > 8000 and len(audio) / sr > 0.4
    assert np.max(np.abs(audio)) <= 0.91  # fx() normalizes
