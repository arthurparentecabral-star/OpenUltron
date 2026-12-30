"""Emergency stop: latched, shared via the flag file, halts tools and approvals."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from ultron.server import assistant_tools, ultron_brain  # noqa: E402
from ultron.server import ultron_emergency as emergency  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("ULTRON_LANG", "en")  # wording checks below are in English
    monkeypatch.setattr(emergency, "FLAG", tmp_path / "EMERGENCY_STOP")
    monkeypatch.setattr(emergency, "_audit", lambda *a: None)
    emergency._event.clear()
    yield
    emergency._event.clear()


def test_trigger_is_latched_until_cleared():
    assert not emergency.active()
    emergency.trigger("test")
    assert emergency.active() and emergency.FLAG.exists()
    with pytest.raises(emergency.EmergencyStop):
        emergency.check()
    assert emergency.status()["source"] == "test"
    emergency.clear("test")
    assert not emergency.active() and not emergency.FLAG.exists()
    emergency.check()  # no raise


def test_flag_from_other_process_counts():
    emergency.FLAG.write_text("{}", encoding="utf-8")
    assert emergency.active()


def test_callbacks_run_on_trigger(monkeypatch):
    seen = []
    monkeypatch.setattr(emergency, "_callbacks", [seen.append])
    emergency.trigger("hotkey")
    assert seen == ["hotkey"]


@pytest.mark.parametrize(
    "said",
    [
        "para tudo",
        "Ultron, parar tudo!",
        "stop everything",
        "emergency stop",
        "emergência",
        "aborta tudo",
    ],
)
def test_panic_phrases(said):
    assert emergency.PANIC.match(said)


@pytest.mark.parametrize(
    "said", ["stop", "para", "stop the music", "para de tocar", "abra o chrome"]
)
def test_plain_stop_is_not_panic(said):
    assert not emergency.PANIC.match(said)


@pytest.mark.parametrize(
    "said", ["retomar", "Ultron, pode retomar", "resume", "liberar"]
)
def test_resume_phrases(said):
    assert emergency.RESUME.match(said)


def test_parse_keys():
    assert emergency.parse_keys("ctrl+alt+end") == [0x11, 0x12, 0x23]
    with pytest.raises(ValueError):
        emergency.parse_keys("end")
    with pytest.raises(ValueError):
        emergency.parse_keys("ctrl+banana")


# -- through the brain ------------------------------------------------------------


@pytest.fixture
def brain(monkeypatch):
    monkeypatch.setattr(ultron_brain, "_instant", lambda conv, said: None)
    monkeypatch.setattr(ultron_brain, "_prefetch", lambda conv, said: None)
    monkeypatch.setattr(assistant_tools, "memory_facts", lambda: [])
    ultron_brain._DRAFTS.clear()
    ultron_brain._FINAL.clear()
    return ultron_brain


def _say(brain, text, conv="e"):
    return "".join(
        i
        for i in brain.reply_events(conv, [{"role": "user", "content": text}])
        if isinstance(i, str)
    )


def test_panic_phrase_pulls_switch_and_blocks_everything(brain, monkeypatch):
    called = []
    monkeypatch.setattr(brain, "_chat_stream", lambda convo: called.append(1))
    out = _say(brain, "para tudo")
    assert emergency.active() and "mergenc" in out
    out = _say(brain, "abra a calculadora")
    assert not called, "the model must not even be asked while stopped"
    assert "resume" in out or "retomar" in out
    out = _say(brain, "retomar")
    assert "Resumed" in out or "Retomado" in out
    assert not emergency.active()


def test_tools_refuse_while_stopped(brain):
    emergency.trigger("test")
    out = brain._run_tool_raw("e", "open_app", {"name": "notepad"}, "open notepad")
    assert "mergenc" in out


def test_pending_approval_is_dropped_by_stop(brain):
    brain._DRAFTS["e"] = {
        "kind": "pc",
        "mod": "x",
        "say": "?",
        "action": "a",
        "args": {},
    }
    emergency.trigger("test")  # the brain registered a callback that clears drafts
    assert "e" not in brain._DRAFTS


def test_stop_mid_task_ends_the_tool_loop(brain, monkeypatch):
    ran = []

    def chat_stream(_convo):
        calls = [
            {
                "id": f"c{i}",
                "function": {"name": "open_app", "arguments": '{"name":"calc"}'},
            }
            for i in range(3)
        ]
        return {"content": "", "tool_calls": calls}
        yield  # pragma: no cover

    def run_tool(conv, name, args, said=""):
        ran.append(name)
        emergency.trigger("hotkey")  # pulled while the first step runs
        return "ok"

    monkeypatch.setattr(brain, "_chat_stream", chat_stream)
    monkeypatch.setattr(brain, "_run_tool", run_tool)
    out = _say(brain, "open the calculator three times")
    assert ran == ["open_app"]
    assert "mergenc" in out
