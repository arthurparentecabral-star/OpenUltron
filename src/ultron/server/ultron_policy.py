"""Ultron permission levels: one place that decides how much trust each action needs.

Every tool call from the model passes through classify() in ultron_brain before
it runs. The tool modules keep their own, more specific checks (risky clicks,
password fields, unnamed websites); this layer adds what they can't see:

  0 READ       only looks (screen, files list, mail, weather)      -> runs
  1 SAFE       changes little and is easy to undo (open an app)    -> runs
  2 CONFIRM    may lose work or reach outside (close app, move)    -> asks "yes?"
  3 CRITICAL   money or deleting things (pay, buy, transfer,       -> asks; only
               delete, uninstall, empty the recycle bin)              "confirmo" or
                                                                      "I confirm" counts
  4 FORBIDDEN  never through Ultron (format a disk, turn off the   -> refused
               antivirus, wipe shadow copies, rm -rf ...)

Defaults live here; ~/.openjarvis/ultron-policy.json can change them, e.g.
{"levels": {"open_app": 2}, "critical_words": ["leilão"],
 "forbidden_patterns": ["regedit"]}.
A tool nobody listed (a new MCP tool, say) defaults to CONFIRM.
ponytail: word/regex based, like the module checks. It catches the common
wordings in Portuguese and English; an unusual button label can slip through,
which is why the module-level checks stay in place underneath.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from ultron.core.paths import get_config_dir
from ultron.ultron_lang import lang, t  # noqa: F401 -- t is used by the callers too

log = logging.getLogger(__name__)

POLICY_FILE = get_config_dir() / "ultron-policy.json"


class Level(IntEnum):
    READ = 0
    SAFE = 1
    CONFIRM = 2
    CRITICAL = 3
    FORBIDDEN = 4


@dataclass(frozen=True)
class Decision:
    level: Level
    reason: str = ""


_DEFAULT_LEVELS: dict[str, Level] = {
    # look only
    **dict.fromkeys(
        (
            "get_weather web_search check_email app_usage system_status startup_apps "
            "browser_read desktop_elements recall list_reminders calendar_events "
            "morning_brief read_screen find_files read_clipboard bugbounty_findings "
            "screen_read screen_find window_list files_list list_procedures"
        ).split(),
        Level.READ,
    ),
    **dict.fromkeys(
        "screen_click window_action mouse_scroll mouse_drag files_create_folder "
        "files_copy".split(),
        Level.SAFE,
    ),
    # small, reversible, or already guarded inside the module
    **dict.fromkeys(
        (
            "open_app open_website browser_open browser_click browser_type browser_key "
            "browser_devtools desktop_click desktop_type desktop_keys remember "
            "set_reminder cancel_reminder add_calendar_event media_control "
            "set_brightness open_file lock_pc draft_email bugbounty_scope "
            "bugbounty_recon bugbounty_report"
        ).split(),
        Level.SAFE,
    ),
    # these modules always ask first with their own, more precise wording
    **dict.fromkeys(
        "close_app clean_temp_files set_startup_app move_file power".split(),
        Level.CONFIRM,
    ),
    "files_rename": Level.CONFIRM,
    # teaching changes what Ultron will do later: read back, then a "yes"
    **dict.fromkeys(
        "learn_procedure learn_procedure_from_file forget_procedure".split(),
        Level.CONFIRM,
    ),
    # deletes something the user saved, and the module doesn't ask
    "forget": Level.CONFIRM,
    # deleting files: only to the Recycle Bin, and only after "I confirm"
    "files_delete": Level.CRITICAL,
}
# Tools whose module always returns {"confirm": ...} itself, before acting: let
# it word the question (a CRITICAL one still needs "I confirm" to run).
MODULE_CONFIRMS = frozenset(
    "close_app clean_temp_files set_startup_app move_file power files_rename "
    "files_delete learn_procedure learn_procedure_from_file forget_procedure".split()
)

# Money and deleting, in the label of what is about to be clicked or pressed.
_CRITICAL_WORDS = [
    # money (pt)
    r"pag(ar|amento|ue)",
    r"compr(ar|a|e)",
    r"finalizar (pedido|compra)",
    r"fechar pedido",
    r"assinar",
    r"transfer(ir|ência|encia)",
    r"pix",
    r"boleto",
    r"invest(ir|imento)",
    r"resgat(ar|e)",
    r"sac(ar|que)",
    r"deposit(ar|o)",
    r"apost(ar|a)",
    r"cripto\w*",
    r"bitcoin",
    # money (en)
    r"pay( now)?",
    r"payment",
    r"buy( now)?",
    r"purchase",
    r"check ?out",
    r"place order",
    r"subscribe",
    r"transfer",
    r"wire",
    r"invest",
    r"withdraw",
    r"deposit",
    r"trade",
    r"bet",
    # deleting (pt + en)
    r"exclu(ir|a|a permanentemente)",
    r"apag(ar|ue)",
    r"delet(ar|e)",
    r"remov(er|a)",
    r"esvaziar( a)? lixeira",
    r"formatar",
    r"desinstalar",
    r"delete",
    r"remove",
    r"erase",
    r"empty (the )?recycle bin",
    r"uninstall",
    r"format (the )?(disk|drive|partition)",  # not Word's "Format" menu
    r"shift\+delete",
]
# Typed text that runs a command which deletes, stops, reconfigures or runs code
# downloaded from the internet: allowed, but only after "I confirm". Matched only
# where a command starts (line start or after ; | &), so prose rarely trips it.
_CRITICAL_COMMANDS = re.compile(
    r"(?:^|[;&|\n]\s*|\b(?:cmd|powershell|pwsh)(?:\.exe)?\s+(?:/c|-c(?:ommand)?)\s+)"
    r"(?:del|erase|rd|rmdir|rm|ri|remove-item|move-item|mv|shutdown|restart-computer|"
    r"stop-computer|taskkill|stop-process|kill|format|cipher|takeown|icacls|wmic|"
    r"schtasks|set-executionpolicy|net\s+(?:user|localgroup)|reg(?:\.exe)?\s+add|"
    r"sc(?:\.exe)?\s+(?:delete|stop|config))\b"
    r"|\b(?:iex|invoke-expression)\b"
    r"|\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n]*\|\s*"
    r"(?:iex|sh|bash|powershell|pwsh|cmd)\b"
    r"|\bstart-process\b[^\n]*-verb\s+runas",
    re.I | re.M,
)

_KEY_ALIASES = {
    "del": "delete",
    "control": "ctrl",
    "return": "enter",
    "escape": "esc",
    "windows": "win",
    "cmd": "win",
    "super": "win",
}
_MODIFIERS = ("ctrl", "alt", "shift", "win")


def canonical_keys(combo: str) -> str:
    """'Del + Shift' -> 'shift+delete': one spelling per key combination, so a
    risky combination can't slip through in another order or alias."""
    keys = [k.strip().lower() for k in str(combo).split("+") if k.strip()]
    keys = [_KEY_ALIASES.get(k, k) for k in keys]
    mods = [m for m in _MODIFIERS if m in keys]
    rest = [k for k in keys if k not in _MODIFIERS]
    return "+".join(mods + rest)


# Commands Ultron must never type or run, whatever the user says.
_FORBIDDEN_PATTERNS = [
    r"\bformat(\.com)?\s+[a-z]:",
    r"\bdiskpart\b",
    r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r",
    r"\b(del|erase)\s+(/[a-z]\s+)*/[sq]\b",
    r"\b(rd|rmdir)\s+(/[a-z]\s+)*/s\b",
    r"remove-item\b.*-recurse",
    r"\bbcdedit\b",
    r"\breg\s+delete\b",
    r"\bvssadmin\b.*\bdelete\b",
    r"\bwmic\b.*shadowcopy.*delete",
    r"\bcipher\s+/w",
    r"set-mppreference\b.*-disable",
    r"netsh\s+advfirewall\s+set\s+\w+\s+state\s+off",
    r"\btakeown\b.*\\windows",
    r"\bicacls\b.*\\windows",
]

# Arguments that name the *target* of an action (what gets clicked/pressed/opened).
_TARGET_ARGS = ("name", "text", "keys", "action", "target", "to_target", "element")
# Arguments that hold text to be typed or run.
_TYPED_ARGS = ("text", "command", "code")
_TYPING_TOOLS = frozenset(
    {"desktop_type", "browser_type", "mcp_playwright_browser_type"}
)


def _load() -> dict[str, Any]:
    try:
        return json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("Ignoring %s: %s", POLICY_FILE, exc)
        return {}


def _compile(words: list[str]) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)(" + "|".join(words) + r")(?!\w)", re.I)


class Policy:
    def __init__(self, overrides: dict[str, Any] | None = None):
        cfg = _load() if overrides is None else overrides
        self.levels = dict(_DEFAULT_LEVELS)
        for tool, lvl in (cfg.get("levels") or {}).items():
            try:
                self.levels[str(tool)] = Level(int(lvl))
            except (ValueError, TypeError):
                log.warning("Bad level %r for %s in policy file", lvl, tool)
        self.critical = _compile(
            _CRITICAL_WORDS + list(cfg.get("critical_words") or [])
        )
        self.forbidden = re.compile(
            "|".join(_FORBIDDEN_PATTERNS + list(cfg.get("forbidden_patterns") or [])),
            re.I,
        )

    def classify(self, tool: str, args: dict[str, Any] | None) -> Decision:
        args = dict(args or {})
        if args.get("keys"):
            args["keys"] = canonical_keys(args["keys"])
        base = self.levels.get(tool, Level.CONFIRM)
        typed = " ".join(str(args.get(k, "")) for k in _TYPED_ARGS if args.get(k))
        if typed and (m := self.forbidden.search(typed)):
            return Decision(Level.FORBIDDEN, f"dangerous command “{m.group(0)}”")
        if base >= Level.FORBIDDEN:
            return Decision(base, f"{tool} is blocked by the policy file")
        if typed and (m := _CRITICAL_COMMANDS.search(typed)):
            return Decision(
                max(base, Level.CRITICAL),
                f"“{m.group(0).strip(' ;&|')}” runs a command that deletes, stops "
                "or changes the system",
            )
        if (
            tool not in _TYPING_TOOLS
        ):  # typed text is content, not the button being pressed
            target = " ".join(str(args.get(k, "")) for k in _TARGET_ARGS if args.get(k))
            if target and (m := self.critical.search(target)):
                return Decision(
                    max(base, Level.CRITICAL),
                    f"“{m.group(0)}” involves money or deleting",
                )
        if tool not in self.levels:
            return Decision(base, f"{tool} is not in the policy yet")
        return Decision(base)


_policy: Policy | None = None
_policy_mtime: float | None = None


def get() -> Policy:
    """The active policy, reloaded when the policy file changes."""
    global _policy, _policy_mtime
    try:
        mtime: float | None = POLICY_FILE.stat().st_mtime
    except OSError:
        mtime = None
    if _policy is None or mtime != _policy_mtime:
        _policy, _policy_mtime = Policy(), mtime
    return _policy


def classify(tool: str, args: dict[str, Any] | None) -> Decision:
    return get().classify(tool, args)


# -- wording ---------------------------------------------------------------------------


def describe(tool: str, args: dict[str, Any]) -> str:
    bits = ", ".join(
        f"{k}={str(v)[:60]}" for k, v in args.items() if v not in ("", None, False)
    )
    return f"{tool}({bits})"


def register_levels(levels: dict[str, int]) -> None:
    """Default levels for tools that appear at run time (MCP servers).

    The user's policy file still overrides them: it is applied on top.
    """
    global _policy
    for tool, lvl in levels.items():
        _DEFAULT_LEVELS[tool] = Level(int(lvl))
    _policy = None  # rebuilt with the new defaults on the next get()


def critical_hint() -> str:
    """Appended to a module's own question when the action is critical."""
    return t(
        " This is critical: say “I confirm” to do it, or cancel.",
        " É uma ação crítica: diga “confirmo” para executar, ou cancele.",
    )


def ask_text(tool: str, args: dict[str, Any], d: Decision) -> str:
    what = describe(tool, args)
    if d.level >= Level.CRITICAL:
        return t(
            f"This is a critical action: {what}. {d.reason.capitalize()}. "
            "Say “I confirm” to do it, or cancel.",
            f"Esta é uma ação crítica: {what}. {d.reason.capitalize()}. "
            "Diga “confirmo” para executar, ou cancele.",
        )
    return t(
        f"I'm about to run {what}. Say yes to go ahead, or cancel.",
        f"Vou executar {what}. Diga sim para continuar, ou cancele.",
    )


def blocked_text(d: Decision) -> str:
    return t(
        f"BLOCKED by Ultron's safety policy ({d.reason}). "
        "Do not retry or work around it; tell the user it is not allowed "
        "and that they can do it by hand if they really mean to.",
        f"BLOQUEADO pela política de segurança do Ultron ({d.reason}). "
        "Não tente de novo nem contorne; diga ao usuário que isso não é permitido "
        "e que ele pode fazer manualmente se realmente quiser.",
    )


# A plain "yes" is enough for level 2; level 3 needs the word itself.
CRITICAL_YES = re.compile(
    r"^\W*((sim|yes)\W+)?((eu|i)\s+)?(confirmo|confirm|autorizo|authori[sz]e)\b"
    r"[\s.!,]*(senhor|sir|ultron)?[\s.!]*$",
    re.I,
)
