"""Which language Ultron listens and speaks in: Brazilian Portuguese or English.

ULTRON_LANG ("pt", "pt-BR", "en") decides. Unset, it follows the Windows
display language, so a PC set to Portuguese gets a Portuguese Ultron with no
configuration. Everything user-facing picks its wording with t(en, pt).
"""

from __future__ import annotations

import functools
import os
import sys
from typing import Literal

Lang = Literal["pt", "en"]

_MONTHS_PT = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro "
    "novembro dezembro"
).split()
_DAYS_PT = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


@functools.lru_cache(maxsize=1)
def _system_lang() -> Lang:
    if sys.platform == "win32":
        try:
            import ctypes

            primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            return "pt" if primary == 0x16 else "en"  # 0x16 = LANG_PORTUGUESE
        except Exception:
            return "en"
    return "pt" if os.environ.get("LANG", "").lower().startswith("pt") else "en"


def lang() -> Lang:
    raw = os.environ.get("ULTRON_LANG", "").strip().lower()
    if raw:
        return "pt" if raw.startswith("pt") else "en"
    return _system_lang()


def is_pt() -> bool:
    return lang() == "pt"


def t(en: str, pt: str) -> str:
    """The wording for the current language."""
    return pt if is_pt() else en


def whisper_code() -> str:
    return "pt" if is_pt() else "en"


def edge_voice() -> str:
    """Deep male Edge neural voice for the current language."""
    return "pt-BR-AntonioNeural" if is_pt() else "en-US-ChristopherNeural"


def long_date(d) -> str:
    """'segunda-feira, 29 de dezembro de 2026' / 'Monday, 29 December 2026'."""
    if is_pt():
        return (
            f"{_DAYS_PT[d.weekday()]}, {d.day} de {_MONTHS_PT[d.month - 1]} de {d.year}"
        )
    return f"{d:%A, %d %B %Y}"


def clock(d) -> str:
    """'14:05' in Portuguese, '2:05 PM' in English."""
    if is_pt():
        return f"{d:%H:%M}"
    return f"{d:%I:%M %p}".lstrip("0")


def reply_rule() -> str:
    """System-prompt line that sets the answer language."""
    if is_pt():
        return (
            " Always answer in Brazilian Portuguese (pt-BR), even if tool results are "
            "in English, and address the user as 'senhor'. Tool names and their "
            "arguments stay exactly as defined."
        )
    return ""
