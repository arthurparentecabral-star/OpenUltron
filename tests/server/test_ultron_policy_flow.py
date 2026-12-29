"""The policy wired into the brain: hold, approve, critical approve, forbid."""

from __future__ import annotations

import types

import pytest

pytest.importorskip("fastapi")

from ultron.server import assistant_tools, ultron_brain  # noqa: E402
from ultron.server import ultron_emergency as emergency  # noqa: E402
from ultron.server import ultron_policy as policy  # noqa: E402


class FakeTools(types.ModuleType):
    """A tool module like desktop_control: run() may ask, execute() does it."""

    def __init__(self):
        super().__init__("fake_tools")
        self.NAMES = {"desktop_click", "desktop_type", "close_app", "mystery_tool"}
        self.TOOLS = []
        self.ran: list[tuple[str, dict]] = []
        self.executed: list[tuple[str, dict]] = []

    def run(self, name, args, said):
        self.ran.append((name, args))
        if name == "close_app":
            return {"confirm": "Close it?", "action": "close", "args": args}
        if name == "desktop_click" and args.get("name") == "Delete":
            return {"confirm": "Click Delete?", "action": "click", "args": args}
        return f"did {name}"

    def execute(self, action, args):
        self.executed.append((action, args))
        return f"executed {action}"


@pytest.fixture
def env(monkeypatch, tmp_path):
    import sys

    fake = FakeTools()
    monkeypatch.setitem(sys.modules, "fake_tools", fake)
    monkeypatch.setattr(ultron_brain, "_modules", lambda: (fake,))
    monkeypatch.setattr(ultron_brain, "_instant", lambda conv, said: None)
    monkeypatch.setattr(ultron_brain, "_prefetch", lambda conv, said: None)
    monkeypatch.setattr(ultron_brain, "log_action", lambda *a, **k: None)
    monkeypatch.setattr(assistant_tools, "memory_facts", lambda: [])
    monkeypatch.setattr(policy, "_policy", policy.Policy(overrides={}))
    monkeypatch.setattr(policy, "get", lambda: policy._policy)
    monkeypatch.setattr(emergency, "FLAG", tmp_path / "EMERGENCY_STOP")
    monkeypatch.setenv("ULTRON_LANG", "en")
    emergency._event.clear()
    ultron_brain._DRAFTS.clear()
    ultron_brain._FINAL.clear()
    return fake


def run(name, args):
    return ultron_brain._run_tool_raw("c", name, args, "please do it")


def answer(text):
    return "".join(
        i
        for i in ultron_brain.reply_events("c", [{"role": "user", "content": text}])
        if isinstance(i, str)
    )


def test_safe_tool_runs_directly(env):
    assert run("desktop_click", {"name": "OK"}) == "did desktop_click"
    assert not ultron_brain._DRAFTS


def test_module_question_kept_and_plain_yes_runs_it(env):
    assert "NOT done" in run("close_app", {"name": "chrome"})
    assert ultron_brain._DRAFTS["c"]["say"] == "Close it?"
    assert answer("yes") == "executed close"


def test_unknown_tool_is_held_by_policy_then_runs_once(env):
    assert "NOT done" in run("mystery_tool", {"x": 1})
    assert env.ran == []  # nothing ran before the yes
    assert answer("sim") == "did mystery_tool"
    assert env.ran == [("mystery_tool", {"x": 1})]


def test_critical_click_needs_i_confirm(env):
    assert "NOT done" in run("desktop_click", {"name": "Delete"})
    assert env.ran == []  # held before the module even looked
    assert "critical" in ultron_brain._DRAFTS["c"]["say"]
    out = answer("yes")
    assert "isn't enough" in out and env.executed == []
    assert "c" in ultron_brain._DRAFTS  # still waiting
    # The module's own question is skipped: the user already confirmed this click.
    assert answer("I confirm") == "executed click"
    assert env.executed == [("click", {"name": "Delete"})]


def test_critical_module_question_keeps_wording_but_needs_i_confirm(env):
    env.NAMES.add("files_delete")
    real_run = env.run

    def run_(name, args, said):
        if name == "files_delete":
            env.ran.append((name, args))
            return {
                "confirm": "Send x.txt to the Recycle Bin?",
                "action": "recycle",
                "args": {"path": "x.txt"},
            }
        return real_run(name, args, said)

    env.run = run_
    assert "NOT done" in run("files_delete", {"number": 1})
    say = ultron_brain._DRAFTS["c"]["say"]
    assert say.startswith("Send x.txt") and "I confirm" in say
    assert env.executed == []  # the module only asked
    assert "isn't enough" in answer("yes") and env.executed == []
    assert answer("I confirm") == "executed recycle"
    assert env.executed == [("recycle", {"path": "x.txt"})]


def test_critical_can_be_cancelled(env):
    run("desktop_click", {"name": "Comprar agora"})
    assert answer("cancela") == "Okay, cancelled."
    assert env.ran == [] and not ultron_brain._DRAFTS


def test_forbidden_never_runs(env):
    out = run("desktop_type", {"text": "format c: /q", "app": "Terminal"})
    assert "BLOCKED" in out and env.ran == []
    assert not ultron_brain._DRAFTS


def test_approval_after_emergency_does_nothing(env):
    run("mystery_tool", {})
    draft = ultron_brain._DRAFTS["c"]
    emergency.trigger("test")
    ultron_brain._DRAFTS["c"] = draft  # even if a draft survived somehow
    assert "mergenc" in ultron_brain._approved("c", draft, "yes")
    assert env.ran == []
    emergency.clear("test")


@pytest.mark.parametrize(
    "yes", ["sim", "pode", "claro", "confirma", "pode sim, senhor", "faça isso"]
)
def test_portuguese_yes(yes):
    assert ultron_brain._YES.match(yes), yes


@pytest.mark.parametrize("no", ["não", "nao", "cancela", "deixa pra lá", "esquece"])
def test_portuguese_no(no):
    assert ultron_brain._NO.match(no), no
