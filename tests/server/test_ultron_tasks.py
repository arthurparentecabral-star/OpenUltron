"""Stage 7: plan -> act -> verify tasks, and procedures learned from the user."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from ultron.server import assistant_tools  # noqa: E402
from ultron.server import ultron_brain as brain  # noqa: E402
from ultron.server import ultron_emergency as emergency  # noqa: E402
from ultron.server import ultron_policy as policy  # noqa: E402
from ultron.server import ultron_procedures as procs  # noqa: E402
from ultron.server import ultron_tasks as tasks  # noqa: E402


def call(tool, **args):
    return {"id": "c1", "function": {"name": tool, "arguments": json.dumps(args)}}


class Script:
    """A fake model: answers plans from `plans` and step rounds from `rounds`."""

    def __init__(self, plans, rounds):
        self.plans = list(plans)
        self.rounds = list(rounds)
        self.prompts: list[str] = []

    def __call__(self, convo, tools):
        self.prompts.append(convo[0]["content"])
        if not tools:
            return {"content": json.dumps({"steps": self.plans.pop(0)})}
        return self.rounds.pop(0)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("ULTRON_LANG", "en")
    monkeypatch.setattr(procs, "DIR", tmp_path / "procs")
    monkeypatch.setattr(brain, "_instant", lambda conv, said: None)
    monkeypatch.setattr(brain, "_prefetch", lambda conv, said: None)
    monkeypatch.setattr(brain, "log_action", lambda *a, **k: None)
    monkeypatch.setattr("ultron.server.ultron_safety.log_action", lambda *a, **k: None)
    monkeypatch.setattr(assistant_tools, "memory_facts", lambda: [])
    monkeypatch.setattr(policy, "_policy", policy.Policy(overrides={}))
    monkeypatch.setattr(policy, "get", lambda: policy._policy)
    monkeypatch.setattr(emergency, "FLAG", tmp_path / "EMERGENCY_STOP")
    monkeypatch.setattr(tasks, "_tool_names", lambda: "open_app, desktop_type")
    monkeypatch.setattr(tasks, "verify", lambda step, acted: (None, ""))
    emergency._event.clear()
    brain._DRAFTS.clear()
    tasks._TASKS.clear()
    ran: list[tuple[str, dict]] = []

    def run_tool(conv, name, args, said=""):
        ran.append((name, args))
        if name == "files_delete":
            brain._DRAFTS[conv] = {
                "kind": "pc",
                "mod": "fake",
                "say": "Recycle x?",
                "action": "recycle",
                "args": {},
                "level": 3,
            }
            return brain._HELD
        return f"did {name}"

    monkeypatch.setattr(brain, "_run_tool", run_tool)
    return ran


def say(text):
    return [
        i
        for i in brain.reply_events("c", [{"role": "user", "content": text}])
        if isinstance(i, str)
    ]


TWO = [
    {"do": "Open Notepad", "check": "Notepad"},
    {"do": "Type hello", "check": "hello"},
]


@pytest.mark.parametrize(
    "text",
    [
        "abre o bloco de notas e depois digita olá",
        "open notepad, then type hello and save it",
        "abra o Chrome, em seguida pesquise o clima",
    ],
)
def test_multistep_requests_are_detected(text):
    assert tasks.is_multistep(text)


@pytest.mark.parametrize(
    "text",
    [
        "abre a calculadora",
        "what's the weather and then the news?",
        "aprenda: para fazer backup abra a pasta e depois copie",
        "esqueça o procedimento de backup",
    ],
)
def test_single_or_meta_requests_are_not_tasks(text):
    assert not tasks.is_multistep(text)


def test_task_plans_acts_and_reports(env, monkeypatch):
    model = Script(
        [TWO],
        [
            {"content": "", "tool_calls": [call("open_app", name="notepad")]},
            {"content": "OK: opened Notepad"},
            {"content": "", "tool_calls": [call("desktop_type", text="hello")]},
            {"content": "OK: typed"},
        ],
    )
    monkeypatch.setattr(brain, "_chat", model)
    out = " ".join(say("open notepad and then type hello"))
    assert "2 steps" in out and "Step 1 of 2: Open Notepad" in out
    assert "Step 2 of 2: Type hello" in out and out.endswith("Done, sir.")
    assert [n for n, _ in env] == ["open_app", "desktop_type"]
    assert not tasks.pending("c")


def test_failed_verification_retries_with_the_reason(env, monkeypatch):
    model = Script(
        [[{"do": "Open Notepad", "check": "Notepad"}]],
        [
            {"content": "", "tool_calls": [call("open_app", name="notepad")]},
            {"content": "OK: opened"},
            {"content": "", "tool_calls": [call("open_app", name="notepad.exe")]},
            {"content": "OK: opened again"},
        ],
    )
    monkeypatch.setattr(brain, "_chat", model)
    checks = iter([(False, "no Notepad window"), (True, "")])
    monkeypatch.setattr(tasks, "verify", lambda step, acted: next(checks))
    out = " ".join(say("open notepad and then type hello"))
    assert "trying again" in out and out.endswith("Done, sir.")
    assert "no Notepad window" in model.prompts[-1]  # the retry knows why


def test_replans_once_then_stops_with_the_failed_step(env, monkeypatch):
    model = Script(
        [TWO, [{"do": "Open Notepad from Start", "check": ""}]],
        [
            {"content": "FAILED: not installed"},
            {"content": "FAILED: still not"},
            {"content": "FAILED: no Start menu"},
            {"content": "FAILED: nope"},
        ],
    )
    monkeypatch.setattr(brain, "_chat", model)
    out = " ".join(say("open notepad and then type hello"))
    assert "Changing the plan" in out
    assert "I stopped at step 1" in out and "0 of 1 steps are done" in out
    assert not tasks.pending("c")


def test_held_step_pauses_and_resumes_after_i_confirm(env, monkeypatch):
    model = Script(
        [[{"do": "Delete x.txt", "check": ""}, {"do": "Open Notepad", "check": ""}]],
        [
            {"content": "", "tool_calls": [call("files_delete", number=1)]},
            {"content": "", "tool_calls": [call("open_app", name="notepad")]},
            {"content": "OK: opened"},
        ],
    )
    monkeypatch.setattr(brain, "_chat", model)
    executed = []
    import sys
    import types

    fake = types.ModuleType("fake")
    fake.execute = lambda action, args: (
        executed.append(action) or "Sent to the Recycle Bin."
    )
    monkeypatch.setitem(sys.modules, "fake", fake)
    out = " ".join(say("delete x.txt and then open notepad"))
    assert "Recycle x?" in out and tasks.pending("c") and "Open Notepad" not in out
    assert "isn't enough" in " ".join(say("yes")) and executed == []
    out = " ".join(say("I confirm"))
    assert executed == ["recycle"]
    assert "Step 2 of 2: Open Notepad" in out and out.endswith("Done, sir.")


def test_talk_without_tools_is_never_done(env, monkeypatch):
    # The local fallback model has no tools: it only describes the action.
    model = Script([TWO], [{"content": "Claro, vou abrir o Bloco de Notas."}])
    monkeypatch.setattr(brain, "_chat", model)
    out = " ".join(say("open notepad and then type hello"))
    assert "Done" not in out
    assert "couldn't use my tools" in out and "0 of 2 steps" in out
    assert len(model.prompts) == 2  # plan + one round: no pointless retries


def test_no_cancels_a_paused_task(env, monkeypatch):
    model = Script(
        [[{"do": "Delete x.txt", "check": ""}, {"do": "Open Notepad", "check": ""}]],
        [{"content": "", "tool_calls": [call("files_delete", number=1)]}],
    )
    monkeypatch.setattr(brain, "_chat", model)
    say("delete x.txt and then open notepad")
    out = " ".join(say("no"))
    assert "Task cancelled" in out and not tasks.pending("c")


def test_emergency_stops_the_task(env, monkeypatch):
    def chat(convo, tools):
        if not tools:
            return {"content": json.dumps({"steps": TWO})}
        emergency._event.set()  # the switch is pulled while the model works
        return {"content": "", "tool_calls": [call("open_app", name="notepad")]}

    monkeypatch.setattr(brain, "_chat", chat)
    out = " ".join(say("open notepad and then type hello"))
    assert "mergenc" in out.lower() and not tasks.pending("c")
    assert env == []  # the brain refused the tool call
    emergency._event.clear()


# -- procedures --------------------------------------------------------------------


def test_learn_asks_with_readback_then_saves_skill_md(env):
    out = procs.run(
        "learn_procedure",
        {
            "name": "Backup do relatório",
            "steps": ["1. Abra Documentos", "- Copie relatorio.docx para Backup"],
            "triggers": ["faz o backup do relatório"],
        },
        "",
    )
    assert "2 steps" in out["confirm"] and "Copie relatorio.docx" in out["confirm"]
    assert not procs.DIR.exists()  # nothing saved before the yes
    procs.execute(out["action"], out["args"])
    md = procs.DIR / "backup-do-relatorio" / "SKILL.md"
    assert md.read_text(encoding="utf-8").startswith("---\nname: backup-do-relatorio")
    p = procs.all_procedures()[0]
    assert p["steps"] == ["Abra Documentos", "Copie relatorio.docx para Backup"]


def test_procedure_file_loads_with_the_projects_skill_loader(env):
    from ultron.skills.loader import load_skill_markdown

    path = procs.save("Limpar downloads", ["Liste Downloads", "Apague instaladores"])
    manifest = load_skill_markdown(path)
    assert manifest.name == "limpar-downloads"


def test_match_by_trigger_or_title(env):
    procs.save("Backup do relatório", ["a"], triggers=["faz o backup"])
    assert procs.match("Ultron, faz o backup agora")["title"] == "Backup do relatório"
    assert procs.match("rode o backup do relatorio")["title"] == "Backup do relatório"
    assert procs.match("abre a calculadora") is None


def test_learned_procedure_guides_the_plan(env, monkeypatch):
    procs.save(
        "Backup do relatório",
        ["Abra Documentos", "Copie o relatório"],
        triggers=["faz o backup"],
    )
    model = Script(
        [[{"do": "Abra Documentos", "check": ""}]],
        [{"content": "OK: aberto"}],
    )
    monkeypatch.setattr(brain, "_chat", model)
    ask = " ".join(say("faz o backup"))
    assert "Run your procedure “Backup do relatório” (2 steps" in ask
    assert model.prompts == []  # nothing planned or run before the yes
    out = " ".join(say("sim"))
    assert "Following your procedure “Backup do relatório”" in out
    assert "1. Abra Documentos" in model.prompts[0]


def test_a_procedure_offer_can_be_declined_or_lapse(env, monkeypatch):
    procs.save("Backup do relatório", ["Abra Documentos"], triggers=["faz o backup"])
    monkeypatch.setattr(brain, "_chat", lambda *a, **k: pytest.fail("must not run"))
    say("faz o backup")
    assert "won't run" in " ".join(say("não"))
    say("faz o backup")
    tasks.take_offer("c")  # e.g. the user moved on to something else
    assert not tasks._OFFERS


def test_learn_from_document_reads_back_extracted_steps(env, monkeypatch, tmp_path):
    doc = tmp_path / "manual.md"
    doc.write_text(
        "Como emitir nota: 1. Abra o site 2. Clique em Emitir", encoding="utf-8"
    )
    monkeypatch.setattr(assistant_tools, "_LAST_FILES", [doc])
    monkeypatch.setattr(
        brain,
        "_chat",
        lambda convo, tools: {
            "content": json.dumps(
                {"name": "Emitir nota", "steps": ["Abra o site", "Clique em Emitir"]}
            )
        },
    )
    out = procs.run("learn_procedure_from_file", {"number": 1}, "")
    assert "“Emitir nota” with 2 steps" in out["confirm"]
    assert out["args"]["source"] == "document manual.md"


def test_forget_asks_first(env):
    procs.save("Limpar downloads", ["x"])
    out = procs.run("forget_procedure", {"name": "limpar downloads"}, "")
    assert "forget" in out["confirm"] and procs.all_procedures()
    procs.execute(out["action"], out["args"])
    assert procs.all_procedures() == []


def test_policy_levels_for_stage_7():
    p = policy.Policy(overrides={})
    assert p.classify("list_procedures", {}).level == policy.Level.READ
    assert p.classify("learn_procedure", {"name": "x"}).level == policy.Level.CONFIRM
    assert "learn_procedure" in policy.MODULE_CONFIRMS


def test_verify_only_checks_steps_that_acted(monkeypatch):
    monkeypatch.setattr(tasks, "_screen_text", lambda: 1 / 0)  # must not be called
    assert tasks.verify(tasks.Step("x", ""), acted=True) == (None, "")
    assert tasks.verify(tasks.Step("x", "Notepad"), acted=False) == (None, "")


def test_verify_survives_a_locked_screen(monkeypatch):
    def locked():
        raise OSError("screen grab failed")

    monkeypatch.setattr(tasks, "_screen_text", locked)
    assert tasks.verify(tasks.Step("x", "Notepad"), acted=True) == (None, "")


@pytest.mark.parametrize(
    ("answer", "want"), [("yes", True), ("no", False), ("unsure", None), ("", None)]
)
def test_judge_maps_answers(monkeypatch, answer, want):
    import httpx

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": json.dumps({"answer": answer, "why": "w"})}}

    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    assert tasks._judge("Notepad", "Bloco de notas")[0] is want
