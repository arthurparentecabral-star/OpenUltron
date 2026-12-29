"""Permission levels: what runs, what asks, what needs "I confirm", what is refused."""

from __future__ import annotations

import pytest

from ultron.server import ultron_policy as policy
from ultron.server.ultron_policy import Level, Policy


@pytest.fixture
def p() -> Policy:
    return Policy(overrides={})  # defaults only, never the user's policy file


@pytest.mark.parametrize(
    ("tool", "args", "level"),
    [
        ("read_screen", {"question": "what is open?"}, Level.READ),
        ("find_files", {"name": "report"}, Level.READ),
        ("open_app", {"name": "notepad"}, Level.SAFE),
        ("desktop_click", {"name": "OK", "app": "Notepad"}, Level.SAFE),
        ("close_app", {"name": "chrome"}, Level.CONFIRM),
        ("forget", {"fact": "x"}, Level.CONFIRM),
        ("some_new_mcp_tool", {}, Level.CONFIRM),  # unknown tools ask first
    ],
)
def test_default_levels(p, tool, args, level):
    assert p.classify(tool, args).level == level


@pytest.mark.parametrize(
    "label",
    [
        "Comprar agora",
        "Finalizar compra",
        "Pagar com Pix",
        "Transferir",
        "Excluir",
        "Esvaziar Lixeira",
        "Buy now",
        "Place order",
        "Delete",
        "Empty Recycle Bin",
        "Uninstall",
    ],
)
def test_money_and_deleting_are_critical(p, label):
    d = p.classify("desktop_click", {"name": label})
    assert d.level == Level.CRITICAL and d.reason
    assert p.classify("browser_click", {"text": label}).level == Level.CRITICAL


@pytest.mark.parametrize(
    "label",
    ["Compartilhar", "Format Painter", "Payload viewer", "Settings", "Removido"],
)
def test_lookalike_words_are_not_critical(p, label):
    assert p.classify("desktop_click", {"name": label}).level == Level.SAFE


def test_typed_text_with_money_words_is_not_a_click(p):
    # Typing "comprar pão" into a note is content, not pressing a Buy button.
    assert p.classify("desktop_type", {"text": "comprar pão"}).level == Level.SAFE


def test_risky_keys_are_critical(p):
    assert p.classify("desktop_keys", {"keys": "shift+delete"}).level == Level.CRITICAL


@pytest.mark.parametrize(
    "cmd",
    [
        "format c: /q",
        "rm -rf /",
        "del /s /q C:\\Users",
        "rd /s /q C:\\data",
        "Remove-Item C:\\ -Recurse -Force",
        "vssadmin delete shadows /all",
        "Set-MpPreference -DisableRealtimeMonitoring $true",
        "reg delete HKLM\\Software\\X",
        "bcdedit /set safeboot",
    ],
)
def test_destructive_commands_are_forbidden(p, cmd):
    d = p.classify("desktop_type", {"text": cmd, "app": "Terminal"})
    assert d.level == Level.FORBIDDEN, cmd


def test_harmless_commands_are_not_forbidden(p):
    for cmd in ("dir C:\\Users", "git status", "ipconfig /all", "del report.tmp"):
        assert p.classify("desktop_type", {"text": cmd}).level < Level.FORBIDDEN, cmd


def test_policy_file_overrides():
    p = Policy(
        overrides={
            "levels": {"open_app": 2, "lock_pc": 4},
            "critical_words": ["leil[aã]o"],
            "forbidden_patterns": [r"\bregedit\b"],
        }
    )
    assert p.classify("open_app", {"name": "x"}).level == Level.CONFIRM
    assert p.classify("lock_pc", {}).level == Level.FORBIDDEN
    assert (
        p.classify("browser_click", {"text": "Dar lance no leilão"}).level
        == Level.CRITICAL
    )
    assert p.classify("desktop_type", {"text": "regedit"}).level == Level.FORBIDDEN


def test_bad_level_in_file_is_ignored():
    p = Policy(overrides={"levels": {"open_app": "nope"}})
    assert p.classify("open_app", {}).level == Level.SAFE


@pytest.mark.parametrize(
    "said",
    [
        "confirmo",
        "Sim, confirmo.",
        "eu confirmo, senhor",
        "I confirm",
        "confirm",
        "autorizo",
    ],
)
def test_critical_yes(said):
    assert policy.CRITICAL_YES.match(said)


@pytest.mark.parametrize(
    "said", ["sim", "yes", "ok", "pode", "confirmo que não", "não confirmo"]
)
def test_plain_yes_is_not_critical_yes(said):
    assert not policy.CRITICAL_YES.match(said)


def test_wording_follows_language(monkeypatch):
    d = policy.Decision(Level.CRITICAL, "“pagar” involves money or deleting")
    monkeypatch.setenv("ULTRON_LANG", "pt-BR")
    assert "confirmo" in policy.ask_text("browser_click", {"text": "Pagar"}, d)
    monkeypatch.setenv("ULTRON_LANG", "en")
    assert "I confirm" in policy.ask_text("browser_click", {"text": "Pay"}, d)
