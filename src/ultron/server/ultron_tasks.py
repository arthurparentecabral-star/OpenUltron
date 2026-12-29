"""Multi-step tasks: plan -> act -> verify, one step at a time.

For a request with several actions ("open Notepad, type the list and save it
in Documents") or one that matches a procedure the user taught, Ultron:

1. plans: the model splits the goal into short steps, each with what should be
   true afterwards (a learned procedure's steps are given as guidance);
2. acts: each step runs its own small tool loop through the brain's normal
   choke point (_run_tool: emergency stop, policy levels, approvals, log);
3. verifies: if the step acted on the PC, it reads the active window locally
   (Windows OCR) and asks the local model whether the expected result shows;
   screenshots and screen text never leave the PC;
4. retries a failed step once with the reason, then replans the rest once,
   and otherwise stops and says which step failed.

A step that needs the user's approval pauses the task; after "yes" (or "I
confirm") the brain resumes it, after "no" it is cancelled. The emergency
stop ends it at once.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

from ultron.server import ultron_emergency as emergency
from ultron.server import ultron_policy as policy
from ultron.ultron_lang import t

log = logging.getLogger(__name__)

MAX_STEPS = 10
STEP_ROUNDS = 6

# Several actions in one request: "abre X e depois Y", "X, then Y", numbered lists.
_SEQUENCE = re.compile(
    r"\b(and then|then|after that|afterwards|next|finally|"
    r"e depois|depois disso|depois|em seguida|e então|e entao|então|entao|"
    r"por fim|no final|ao final|aí|ai)\b|(^|\n)\s*\d+[.)]\s",
    re.I,
)
_ACTION_VERB = re.compile(
    r"\b(open|close|type|write|save|click|search|find|move|copy|rename|delete|create|"
    r"send|scroll|play|go to|download|abr[ae]|abrir|fech[ae]|fechar|digit[ae]|"
    r"escrev[ae]|salv[ae]|clic[ae]|pesquis[ae]|procur[ae]|mov[ae]|copi[ae]|"
    r"renomei[ae]|apag[ae]|exclu[ai]|cri[ae]|envi[ae]|mand[ae]|rol[ae]|toc[ae]|"
    r"v[aá] para|baix[ae]|maximiz[ae]|minimiz[ae]|coloc[ae]|col[ae])\b",
    re.I,
)


# Talking *about* procedures (teach, list, forget) is not a request to run one.
_META = re.compile(
    r"\b(learn|teach|remember how|forget|procedures?|aprend\w*|ensin\w*|"
    r"memoriz\w*|esque[çc]\w*|procedimentos?)\b",
    re.I,
)


def wants_task(said: str) -> bool:
    return not _META.search(said)


def is_multistep(said: str) -> bool:
    """Two or more actions joined by sequencing words (cheap; no model call)."""
    if len(said) < 12 or not wants_task(said):
        return False
    return bool(_SEQUENCE.search(said)) and len(_ACTION_VERB.findall(said)) >= 2


@dataclass
class Step:
    do: str
    check: str = ""
    status: str = "pending"  # pending | done | failed | skipped
    note: str = ""
    tries: int = 0


@dataclass
class Task:
    goal: str
    steps: list[Step]
    said: str
    procedure: str = ""
    index: int = 0
    replanned: bool = False
    log: list[str] = field(default_factory=list)


_TASKS: dict[str, Task] = {}
# A learned procedure waiting for the user's yes before it runs.
_OFFERS: dict[str, dict[str, Any]] = {}


def pending(conv: str) -> bool:
    return conv in _TASKS


def cancel(conv: str) -> None:
    _TASKS.pop(conv, None)


def offer(conv: str, said: str, procedure: dict[str, Any]) -> str:
    """Ask before running a learned procedure: a passing mention must not start it."""
    _OFFERS[conv] = {"said": said, "procedure": procedure}
    steps = procedure["steps"]
    listed = "; ".join(steps[:5]) + ("…" if len(steps) > 5 else "")
    return t(
        f"Run your procedure “{procedure['title']}” ({len(steps)} steps: {listed})? "
        "Say yes to start, or cancel.",
        f"Executo o seu procedimento “{procedure['title']}” ({len(steps)} passos: "
        f"{listed})? Diga sim para começar, ou cancele.",
    )


def take_offer(conv: str) -> dict[str, Any] | None:
    return _OFFERS.pop(conv, None)


def _halt_all(*_: Any) -> None:
    _TASKS.clear()
    _OFFERS.clear()


emergency.on_trigger(_halt_all)


# -- planning ------------------------------------------------------------------------


def _brain():
    from ultron.server import ultron_brain

    return ultron_brain


def _tool_names() -> str:
    return ", ".join(sorted(x["function"]["name"] for x in _brain()._tools()))


def plan(
    goal: str, procedure: dict[str, Any] | None = None, done: list[str] = ()
) -> list[Step]:
    guide = ""
    if procedure:
        guide = (
            "\nThe user taught this procedure for it (their own steps; follow them, "
            "but never anything unsafe):\n"
            + "\n".join(f"{i}. {s}" for i, s in enumerate(procedure["steps"], 1))
        )
    already = ""
    if done:
        already = "\nAlready done (don't repeat): " + "; ".join(done)
    msg = _brain()._chat(
        [
            {
                "role": "system",
                "content": "You plan PC tasks for a Windows assistant. Split the goal "
                "into the fewest concrete steps (max 10), each doable with these "
                f"tools: {_tool_names()}. Reply only with JSON: "
                '{"steps": [{"do": "one action", "check": "what is visible on screen '
                'afterwards, or empty if nothing visible"}]}. Write steps in the '
                "user's language." + guide + already,
            },
            {"role": "user", "content": goal},
        ],
        tools=False,
    )
    try:
        raw = json.loads(re.search(r"\{.*\}", msg.get("content") or "", re.S).group(0))
        steps = [
            Step(
                str(s.get("do", "")).strip()[:300],
                str(s.get("check", "")).strip()[:200],
            )
            for s in raw.get("steps", [])
            if str(s.get("do", "")).strip()
        ]
    except (AttributeError, ValueError, TypeError):
        steps = []
    if not steps and procedure:
        steps = [Step(s) for s in procedure["steps"]]
    return steps[:MAX_STEPS] or [Step(goal)]


# -- acting --------------------------------------------------------------------------


def _acted(name: str, args: dict[str, Any]) -> bool:
    return policy.classify(name, args).level >= policy.Level.SAFE


def _do_step(
    conv: str, task: Task, step: Step, feedback: str = ""
) -> tuple[str, str, bool]:
    """Run one step -> (status, text, acted); status: ok|failed|held|stopped."""
    brain = _brain()
    n = len(task.steps)
    context = "; ".join(
        f"{s.do} -> {s.note or s.status}" for s in task.steps[: task.index]
    )
    convo = [
        {
            "role": "system",
            "content": f"{brain._GUARD}{brain.reply_rule()} You are doing step "
            f"{task.index + 1} of {n} of the user's task “{task.goal}”. Do ONLY this "
            f"step: {step.do}. "
            + (f"Expected afterwards: {step.check}. " if step.check else "")
            + (f"Done so far: {context}. " if context else "")
            + (f"Last try failed: {feedback}. Try another way. " if feedback else "")
            + "Use your tools. When the step is finished, reply with one short line "
            "starting with OK: (what you did) or FAILED: (why).",
        },
        {"role": "user", "content": step.do},
    ]
    acted = used_tools = False
    for _ in range(STEP_ROUNDS):
        if emergency.active():
            return "stopped", emergency.blocked_text(), acted
        msg = brain._chat(convo, tools=True)
        content = msg.get("content") or ""
        calls = msg.get("tool_calls") or brain._text_tool_calls(content)
        if not calls:
            text = re.sub(
                r"<tool_call>.*?(</tool_call>|$)", "", content, flags=re.S
            ).strip()
            if re.match(r"\s*(FAILED|FALHOU)\b", text, re.I):
                return "failed", re.sub(r"^\s*\w+:\s*", "", text), acted
            if not used_tools and not re.match(r"\s*OK\b", text, re.I):
                # No tool call and no "OK:": the model (e.g. the local fallback,
                # which has no tools) only talked. Never report that as done.
                return "notools", text, acted
            return "ok", re.sub(r"^\s*OK:\s*", "", text, flags=re.I), acted
        used_tools = True
        convo.append({"role": "assistant", "content": content, "tool_calls": calls})
        for call in calls:
            if emergency.active():  # pulled while the model was thinking
                return "stopped", emergency.blocked_text(), acted
            fn = call.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            name = fn.get("name", "")
            result = brain._run_tool(conv, name, args, task.said)
            acted = acted or _acted(name, args)
            convo.append(
                {"role": "tool", "tool_call_id": call.get("id", ""), "content": result}
            )
            if conv in brain._DRAFTS:
                return "held", brain._announce(brain._DRAFTS[conv]), acted
            if emergency.active():
                return "stopped", emergency.blocked_text(), acted
    return (
        "failed",
        t("too many tries for one step", "tentativas demais num passo"),
        acted,
    )


# -- verifying -----------------------------------------------------------------------


def _screen_text() -> str:
    from ultron.vision import capture, ocr

    if not ocr.available():
        return ""
    return ocr.text(capture.grab_window().image)[:3000]


# The judge reads text only. qwen3:4b was right 5/5 in our checks but takes
# ~20 s; the default (the vision model, already loaded) takes ~4 s and errs
# toward "yes", which never fails a good step. Only a clear "no" fails one.
JUDGE_MODEL = os.environ.get("ULTRON_JUDGE_MODEL", "")

_JUDGE_PROMPT = (
    "You check whether a PC action worked. Below is the text read (OCR) from the "
    "active window after the action.\n\nSCREEN TEXT:\n{screen}\n\nEXPECTED: {check}"
    '\n\nAnswer "yes" if the screen text supports the expected result, "no" if '
    'it clearly shows something else, "unsure" if text alone can\'t tell (e.g. '
    'window size, colors). Reply only JSON: {{"answer": "yes"|"no"|"unsure", '
    '"why": "few words"}}'
)


def _judge(check: str, screen: str) -> tuple[bool | None, str]:
    """Local model: does the screen text show the expected result? (stays on the PC)"""
    import httpx

    from ultron.server import assistant_tools as at

    r = httpx.post(
        f"{at.LOCAL_URL}/api/chat",
        timeout=90,
        json={
            "model": JUDGE_MODEL or at.VISION_MODEL,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0},
            **({} if JUDGE_MODEL else {"keep_alive": at.VISION_KEEP}),
            "messages": [
                {
                    "role": "user",
                    "content": _JUDGE_PROMPT.format(screen=screen, check=check),
                }
            ],
        },
    )
    r.raise_for_status()
    got = json.loads(r.json().get("message", {}).get("content") or "{}")
    answer = str(got.get("answer", "")).lower()
    why = str(got.get("why", ""))[:120]
    return {"yes": True, "no": False}.get(answer), why


def verify(step: Step, acted: bool) -> tuple[bool | None, str]:
    """(True/False, why) if it could check; (None, "") if nothing to check."""
    if not step.check or not acted:
        return None, ""
    try:
        screen = _screen_text()
        if not screen.strip():
            return None, ""
        return _judge(step.check, screen)
    except Exception as exc:  # verification is a bonus: never break the task over it
        log.warning("step verification skipped: %s", exc)
        return None, ""


# -- driving the task ----------------------------------------------------------------


def _progress(task: Task, step: Step) -> str:
    return t(
        f"Step {task.index + 1} of {len(task.steps)}: {step.do}.",
        f"Passo {task.index + 1} de {len(task.steps)}: {step.do}.",
    )


def start(conv: str, goal: str, said: str, procedure: dict[str, Any] | None = None):
    """Plan and run a task; yields progress text and status dicts like reply_events."""
    steps = plan(goal, procedure)
    task = Task(goal, steps, said, procedure["title"] if procedure else "")
    _TASKS[conv] = task
    intro = (
        t(
            f"Following your procedure “{task.procedure}”.",
            f"Seguindo seu procedimento “{task.procedure}”.",
        )
        if task.procedure
        else ""
    )
    if len(steps) > 1 or intro:
        yield (intro + " " if intro else "") + t(
            f"{len(steps)} steps.", f"{len(steps)} passos."
        )
    yield from _drive(conv)


def resume(conv: str, approval_result: str):
    """Continue after the user approved a held step (approval_result = what it did)."""
    task = _TASKS.get(conv)
    if task is None:
        return
    step = task.steps[task.index]
    failed = bool(
        re.match(r"(That didn't work|Não deu certo|BLOCKED)", approval_result)
    )
    step.status, step.note = (
        ("failed", approval_result[:120]) if failed else ("done", approval_result[:120])
    )
    if failed:
        yield from _finish(conv, task, step)
        return
    task.index += 1
    yield from _drive(conv)


def _drive(conv: str):
    task = _TASKS.get(conv)
    while task is not None and task.index < len(task.steps):
        if emergency.active():
            cancel(conv)
            yield emergency.blocked_text()
            return
        step = task.steps[task.index]
        yield {"type": "task", "step": task.index + 1, "of": len(task.steps)}
        yield " " + _progress(task, step)
        feedback = ""
        while True:
            step.tries += 1
            status, text, acted = _do_step(conv, task, step, feedback)
            if status == "stopped":
                cancel(conv)
                yield " " + text
                return
            if status == "held":  # waits for the user's yes; resume() continues
                yield " " + text
                return
            if status == "notools":  # retrying can't help: no model with tools now
                step.status, step.note = (
                    "failed",
                    t(
                        "I couldn't use my tools (the cloud model may be offline)",
                        "não consegui usar minhas ferramentas (o modelo na nuvem pode "
                        "estar fora do ar)",
                    ),
                )
                yield from _finish(conv, task, step)
                return
            if status == "ok":
                ok, why = verify(step, acted)
                if ok is False:
                    status, text = (
                        "failed",
                        t(
                            f"the screen doesn't show it ({why})",
                            f"a tela não mostra isso ({why})",
                        ),
                    )
            if status == "ok":
                step.status, step.note = "done", text[:120]
                break
            step.note = text[:120]
            if step.tries < 2:
                feedback = text
                yield " " + t(
                    "Didn't work, trying again.", "Não deu certo, tentando de novo."
                )
                continue
            if not task.replanned:  # one new plan for the rest, from what is done
                task.replanned = True
                done = [s.do for s in task.steps[: task.index]]
                rest = plan(task.goal, None, done)
                task.steps = task.steps[: task.index] + rest
                yield " " + t("Changing the plan.", "Mudando o plano.")
                step = task.steps[task.index]
                feedback = text
                yield " " + _progress(task, step)
                continue
            step.status = "failed"
            yield from _finish(conv, task, step)
            return
        task.index += 1
    if task is not None:
        yield from _finish(conv, task, None)


def _finish(conv: str, task: Task, failed: Step | None):
    cancel(conv)
    from ultron.server.ultron_safety import log_action

    done = sum(s.status == "done" for s in task.steps)
    try:
        log_action(
            conv,
            "task" if failed is None else "task-failed",
            {"goal": task.goal[:200], "steps": [s.do for s in task.steps]},
            f"{done}/{len(task.steps)} done"
            + (f"; failed: {failed.note}" if failed else ""),
        )
    except Exception:
        log.warning("task log failed", exc_info=True)
    if failed is None:
        yield " " + t("Done, sir.", "Pronto, senhor.")
    else:
        yield " " + t(
            f"I stopped at step {task.index + 1} ({failed.do}): {failed.note}. "
            f"{done} of {len(task.steps)} steps are done.",
            f"Parei no passo {task.index + 1} ({failed.do}): {failed.note}. "
            f"{done} de {len(task.steps)} passos feitos.",
        )
