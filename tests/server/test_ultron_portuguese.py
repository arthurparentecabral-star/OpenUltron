"""Ultron in Brazilian Portuguese: language, instant commands, live data, ears."""

from __future__ import annotations

import sys
from datetime import date, datetime

import pytest

pytest.importorskip("fastapi")

from ultron import ultron_lang  # noqa: E402
from ultron.server import pc_control, ultron_brain  # noqa: E402


@pytest.fixture
def pt(monkeypatch):
    monkeypatch.setenv("ULTRON_LANG", "pt-BR")


@pytest.fixture
def en(monkeypatch):
    monkeypatch.setenv("ULTRON_LANG", "en")


# -- language ---------------------------------------------------------------------


def test_env_decides_language(monkeypatch):
    monkeypatch.setenv("ULTRON_LANG", "pt")
    assert ultron_lang.lang() == "pt" and ultron_lang.t("a", "b") == "b"
    monkeypatch.setenv("ULTRON_LANG", "en-US")
    assert ultron_lang.lang() == "en" and ultron_lang.t("a", "b") == "a"


def test_unset_follows_system_language(monkeypatch):
    monkeypatch.delenv("ULTRON_LANG", raising=False)
    monkeypatch.setattr(ultron_lang, "_system_lang", lambda: "pt")
    assert ultron_lang.is_pt()


def test_portuguese_dates_and_voice(pt):
    d = datetime(2026, 12, 29, 14, 5)
    assert ultron_lang.long_date(d) == "terça-feira, 29 de dezembro de 2026"
    assert ultron_lang.clock(d) == "14:05"
    assert ultron_lang.edge_voice() == "pt-BR-AntonioNeural"
    assert ultron_lang.whisper_code() == "pt"
    assert "Brazilian Portuguese" in ultron_lang.reply_rule()


def test_english_unchanged(en):
    assert ultron_lang.clock(datetime(2026, 1, 1, 9, 5)) == "9:05 AM"
    assert ultron_lang.edge_voice() == "en-US-ChristopherNeural"
    assert ultron_lang.reply_rule() == ""
    assert ultron_lang.long_date(date(2026, 12, 29)).startswith("Tuesday")


# -- instant commands ---------------------------------------------------------------


@pytest.fixture
def calls(monkeypatch):
    seen: list[tuple[str, dict]] = []

    def run_tool(conv, name, args, said=""):
        seen.append((name, args))
        return "ok"

    monkeypatch.setattr(ultron_brain, "_run_tool", run_tool)
    monkeypatch.setattr(pc_control, "_start_menu_shortcuts", lambda: {})
    return seen


@pytest.mark.parametrize(
    ("said", "tool", "args"),
    [
        (
            "Ultron, coloca o volume em 40%",
            "media_control",
            {"action": "set_volume", "level": 40},
        ),
        (
            "põe o volume para 70 por cento",
            "media_control",
            {"action": "set_volume", "level": 70},
        ),
        ("aumenta o volume", "media_control", {"action": "volume_up"}),
        ("abaixa o volume, por favor", "media_control", {"action": "volume_down"}),
        ("muta o som", "media_control", {"action": "mute"}),
        ("pausa a música", "media_control", {"action": "play_pause"}),
        ("próxima música", "media_control", {"action": "next"}),
        ("música anterior", "media_control", {"action": "previous"}),
        ("ajusta o brilho da tela para 30", "set_brightness", {"level": 30}),
        ("bloqueia o computador", "lock_pc", {}),
        (
            "o que tem na minha tela?",
            "read_screen",
            {"question": "O que há nesta tela?"},
        ),
        ("Ô Ultron, abre a calculadora", "open_app", {"name": "calculadora"}),
        ("pode abrir o bloco de notas", "open_app", {"name": "bloco de notas"}),
        ("abre, calculadora.", "open_app", {"name": "calculadora"}),  # Whisper's commas
    ],
)
def test_portuguese_instant_commands(calls, said, tool, args):
    assert ultron_brain._instant("c", said) == "ok"
    assert calls == [(tool, args)]


def test_portuguese_time_and_date_answers(calls, pt):
    assert ultron_brain._instant("c", "que horas são?").startswith("Agora são ")
    assert ultron_brain._instant("c", "que dia é hoje").startswith("Hoje é ")
    assert not calls


@pytest.mark.parametrize(
    "said",
    [
        "abre o youtube e procura música lo-fi",  # compound: needs the model
        "abre o chrome e aperta F12",
        "abre o programa xyzzy",  # not a known app
        "quanto tempo falta para o natal",
    ],
)
def test_portuguese_complex_requests_go_to_the_model(calls, said):
    assert ultron_brain._instant("c", said) is None
    assert not calls


def test_portuguese_app_names_resolve():
    for name in (
        "calculadora",
        "bloco de notas",
        "explorador de arquivos",
        "configurações",
    ):
        assert name in pc_control._ALIASES


# -- live data ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "tool", "arg"),
    [
        (
            "Qual é a previsão do tempo para amanhã em São Paulo?",
            "get_weather",
            "São Paulo",
        ),
        ("vai chover hoje no Rio de Janeiro?", "get_weather", "Rio de Janeiro"),
        ("qual a temperatura agora em Curitiba", "get_weather", "Curitiba"),
        ("qual a cotação do dólar hoje?", "web_search", None),
        ("Ultron, quem ganhou o jogo do Flamengo ontem?", "web_search", None),
        (
            "me diz as últimas notícias sobre inteligência artificial",
            "web_search",
            None,
        ),
    ],
)
def test_portuguese_live_questions_fetch_data(calls, said, tool, arg):
    ultron_brain._prefetch("c", said)
    assert calls and calls[0][0] == tool
    if arg:
        assert calls[0][1] == {"location": arg}


@pytest.mark.parametrize(
    "said",
    [
        "quanto tempo falta para o natal",
        "me lembra amanhã de ligar para minha mãe",
        "quais são minhas reuniões hoje",
        "abre o navegador agora",
        "como você está?",
    ],
)
def test_portuguese_personal_questions_stay_local(calls, said):
    assert ultron_brain._prefetch("c", said) is None
    assert not calls


def test_guard_asks_for_portuguese_answers(pt, monkeypatch):
    from ultron.server import assistant_tools

    seen = []

    def chat_stream(convo):
        seen.append(convo[0]["content"])
        yield "Certo."
        return {"content": "Certo."}

    monkeypatch.setattr(ultron_brain, "_instant", lambda conv, said: None)
    monkeypatch.setattr(ultron_brain, "_prefetch", lambda conv, said: None)
    monkeypatch.setattr(ultron_brain, "_chat_stream", chat_stream)
    monkeypatch.setattr(assistant_tools, "memory_facts", lambda: [])
    out = "".join(
        i
        for i in ultron_brain.reply_events("c", [{"role": "user", "content": "oi"}])
        if isinstance(i, str)
    )
    assert out == "Certo." and "Brazilian Portuguese" in seen[0]


# -- ears (desktop app) ---------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="desktop app is Windows-only")
class TestEars:
    @pytest.fixture(autouse=True)
    def mod(self):
        from ultron import ultron_desktop

        self.d = ultron_desktop

    @pytest.mark.parametrize(
        ("heard", "rest"),
        [
            ("Ô Ultron, abre a calculadora.", "abre a calculadora."),
            ("Outron, que horas são?", "que horas são?"),
            ("Oi Ultron, tudo bem?", "tudo bem?"),
            ("Ultrão, para tudo", "para tudo"),
            ("Ultram que horas são", "que horas são"),
            ("Hey Ultron, what's the time?", "what's the time?"),
        ],
    )
    def test_wake_word_is_stripped(self, heard, rest):
        assert self.d._WAKE_ANY.search(heard)
        assert self.d._WAKE_PREFIX.sub("", heard).strip() == rest

    @pytest.mark.parametrize("heard", ["Ultravioleta", "o último trem", "outro dia"])
    def test_lookalikes_do_not_wake(self, heard):
        assert not self.d._WAKE_ANY.search(heard)

    @pytest.mark.parametrize(
        "heard", ["Obrigado.", "Tchau, tchau!", "Legendas pela comunidade Amara.org"]
    )
    def test_portuguese_hallucinations_ignored(self, heard):
        assert self.d._HALLUCINATION.match(heard)

    def test_real_sentences_are_not_hallucinations(self):
        assert not self.d._HALLUCINATION.match("obrigado pela ajuda com o relatório")

    @pytest.mark.parametrize("heard", ["para", "Pare!", "chega", "silêncio"])
    def test_portuguese_stop_cuts_speech(self, heard):
        assert self.d._STOP.match(heard)

    def test_stop_with_more_words_is_a_request(self):
        assert not self.d._STOP.match("para a música")
