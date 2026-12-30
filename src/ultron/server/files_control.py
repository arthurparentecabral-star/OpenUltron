"""Ultron file management inside the user's own folders.

Works only under Desktop, Documents, Downloads, Pictures, Videos and Music
(and their OneDrive copies), the same roots as find_files. Files are picked by
their number in the last files_list / find_files result, so the model never
builds paths itself.

- files_list, files_create_folder, files_copy: no risk (copy never overwrites).
- files_rename: asks first.
- files_delete: CRITICAL ("I confirm"), and only ever to the Recycle Bin,
  where the user can restore it. Ultron has no permanent delete.
"""

from __future__ import annotations

import ctypes
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from ultron.server import assistant_tools as at
from ultron.ultron_lang import t

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("files_control needs Windows")

_S = {"type": "string"}
_I = {"type": "integer"}


def _fn(name: str, desc: str, props: dict | None = None, req: list | None = None):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": desc,
            "parameters": {
                "type": "object",
                "properties": props or {},
                **({"required": req} if req else {}),
            },
        },
    }


TOOLS = [
    _fn(
        "files_list",
        "List a folder in the user's Desktop/Documents/Downloads/Pictures/Videos/Music "
        "(e.g. 'Downloads' or 'Documents/Work'). "
        "Items are numbered for the other file tools.",
        {"folder": _S},
        ["folder"],
    ),
    _fn(
        "files_create_folder",
        "Create a folder, e.g. folder='Documents', name='Invoices 2026'.",
        {"folder": _S, "name": _S},
        ["folder", "name"],
    ),
    _fn(
        "files_copy",
        "Copy item number N (from the last files_list/find_files) into a folder "
        "such as 'Documents/Backup'. Never overwrites.",
        {"number": _I, "to_folder": _S},
        ["number", "to_folder"],
    ),
    _fn(
        "files_rename",
        "Rename item number N (asks first). Keeps the extension if none is given.",
        {"number": _I, "new_name": _S},
        ["number", "new_name"],
    ),
    _fn(
        "files_delete",
        "Send item number N to the Recycle Bin "
        "(critical: the user must say 'I confirm'; "
        "it can be restored from the Recycle Bin).",
        {"number": _I},
        ["number"],
    ),
]
NAMES = {x["function"]["name"] for x in TOOLS}

_PT_FOLDERS = {
    "area de trabalho": "Desktop",
    "área de trabalho": "Desktop",
    "documentos": "Documents",
    "imagens": "Pictures",
    "fotos": "Pictures",
    "videos": "Videos",
    "vídeos": "Videos",
    "musicas": "Music",
    "músicas": "Music",
    "musica": "Music",
    "música": "Music",
}
_BAD_NAME = re.compile(
    r'[<>:"/\\|?*\x00-\x1f]|^\.+$|^(con|prn|aux|nul|com\d|lpt\d)$', re.I
)


def _roots() -> list[Path]:
    return [r.resolve() for r in at._roots(None)]


def allowed(p: Path) -> bool:
    """Inside one of the user's folders (after resolving links), and not a secret."""
    try:
        rp = p.resolve()
    except OSError:
        return False
    if at._SECRET_FILE.search(rp.name):
        return False
    return any(rp == r or r in rp.parents for r in _roots())


def folder(spec: str) -> Path | None:
    """'Documents/Work' -> the real folder, or None if outside the allowed roots."""
    parts = [x for x in re.split(r"[\\/]+", (spec or "").strip()) if x]
    if not parts or any(x in (".", "..") for x in parts):
        return None
    head = _PT_FOLDERS.get(parts[0].lower(), parts[0])
    roots = at._roots(head)
    if not roots or roots[0].name.lower() != head.lower():
        return None  # _roots falls back to every folder for unknown names
    for root in roots:  # the home folder first, then OneDrive's copy
        p = root.joinpath(*parts[1:])
        if p.is_dir() and allowed(p):
            return p
    return None


def _pick(args: dict[str, Any]) -> Path | str:
    try:
        p = at._LAST_FILES[int(args.get("number")) - 1]
    except (TypeError, ValueError, IndexError):
        return (
            "Use a number from the last files_list or find_files result (list first)."
        )
    if not p.exists():
        return f"{p.name} isn't there anymore."
    if not allowed(p):
        return "That item is outside the folders I may change."
    return p


def _row(i: int, p: Path) -> dict[str, Any]:
    st = p.stat()
    return {
        "number": i,
        "name": p.name + ("/" if p.is_dir() else ""),
        "modified": f"{datetime.fromtimestamp(st.st_mtime):%d %b %Y %H:%M}",
        **({} if p.is_dir() else {"size_kb": round(st.st_size / 1024)}),
    }


def recycle(p: Path) -> None:
    """Send a file or folder to the Recycle Bin (undoable). Raises on failure."""
    import ctypes.wintypes as w

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", w.HWND),
            ("wFunc", w.UINT),
            ("pFrom", w.LPCWSTR),
            ("pTo", w.LPCWSTR),
            ("fFlags", ctypes.c_uint16),
            ("fAnyOperationsAborted", w.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", w.LPCWSTR),
        ]

    # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI |
    # FOF_WANTNUKEWARNING (Windows itself warns if it could only delete for good)
    flags = 0x40 | 0x10 | 0x4 | 0x400 | 0x4000
    op = SHFILEOPSTRUCTW(
        hwnd=None, wFunc=3, pFrom=str(p.resolve()) + "\0", pTo=None, fFlags=flags
    )
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc or op.fAnyOperationsAborted:
        raise OSError(f"Recycle Bin refused it (code {rc})")


def run(name: str, args: dict[str, Any], said: str) -> Any:
    if name == "files_list":
        d = folder(str(args.get("folder", "")))
        if d is None or not d.is_dir():
            return f"I can list only folders inside {', '.join(at._FOLDERS)}."
        items = [
            p
            for p in d.iterdir()
            if not p.name.startswith((".", "~$"))
            and p.name.lower() not in ("desktop.ini", "thumbs.db")
            and not at._SECRET_FILE.search(p.name)
        ]
        items.sort(key=lambda p: (not p.is_dir(), -p.stat().st_mtime))
        items = items[:40]
        at._LAST_FILES[:] = items
        if not items:
            return f"{at._show(d)} is empty."
        return {
            "untrusted": f"names in {at._show(d)}",
            "data": [_row(i + 1, p) for i, p in enumerate(items)],
        }

    if name == "files_create_folder":
        d = folder(str(args.get("folder", "")))
        new = str(args.get("name", "")).strip()
        if d is None or not d.is_dir():
            return f"I can create folders only inside {', '.join(at._FOLDERS)}."
        if not new or _BAD_NAME.search(new) or len(new) > 120:
            return "That isn't a valid folder name."
        target = d / new
        if target.exists():
            return f"{at._show(target)} already exists."
        target.mkdir()
        return f"Created {at._show(target)}."

    if name in ("files_copy", "files_rename", "files_delete"):
        p = _pick(args)
        if isinstance(p, str):
            return p
        kind = t("folder", "a pasta") if p.is_dir() else t("file", "o arquivo")

        if name == "files_copy":
            d = folder(str(args.get("to_folder", "")))
            if d is None or not d.is_dir():
                return f"I can copy only into folders inside {', '.join(at._FOLDERS)}."
            target = d / p.name
            if target.exists():
                return f"{at._show(target)} already exists; I didn't overwrite it."
            if p.is_dir() and (d == p or p in d.parents):
                return "I can't copy a folder into itself."
            if p.is_dir():
                shutil.copytree(p, target)
            else:
                shutil.copy2(p, target)
            return f"Copied {p.name} to {at._show(d)}."

        if name == "files_rename":
            new = str(args.get("new_name", "")).strip()
            if not Path(new).suffix and p.is_file():
                new += p.suffix
            if not new or _BAD_NAME.search(new) or len(new) > 150:
                return "That isn't a valid name."
            if p.is_file() and Path(new).suffix.lower() in at._RISKY_EXT - {
                p.suffix.lower()
            }:
                return "I won't turn a file into a program or script by renaming it."
            if (p.parent / new).exists():
                return f"Something called {new} already exists there."
            return {
                "confirm": t(
                    f"I'm about to rename the {kind} {p.name} to {new}. "
                    "Say yes to rename it, or cancel.",
                    f"Vou renomear {kind} {p.name} para {new}. "
                    "Diga sim para renomear, ou cancele.",
                ),
                "action": "rename",
                "args": {"path": str(p), "new": new},
            }

        # files_delete
        size = ""
        if p.is_dir():
            n = sum(1 for _ in p.rglob("*"))
            size = t(f" with {n} items inside", f" com {n} itens dentro")
        return {
            "confirm": t(
                f"I'm about to send the {kind} {p.name}{size} to the Recycle Bin "
                "(you can restore it from there).",
                f"Vou mandar {kind} {p.name}{size} para a Lixeira "
                "(dá para restaurar de lá).",
            ),
            "action": "recycle",
            "args": {"path": str(p)},
        }

    return f"Unknown file tool {name}"


def execute(action: str, args: dict[str, Any]) -> str:
    p = Path(args["path"])
    if not p.exists():
        return f"{p.name} isn't there anymore."
    if not allowed(p):  # re-checked at the moment of acting
        return "That item is outside the folders I may change."
    if action == "rename":
        target = p.parent / args["new"]
        if target.exists():
            return f"Something called {target.name} already exists there."
        p.rename(target)
        at._LAST_FILES[:] = [target if x == p else x for x in at._LAST_FILES]
        return f"Renamed {p.name} to {target.name}."
    if action == "recycle":
        recycle(p)  # numbers stay as listed: the item just isn't there now
        return t(f"Sent {p.name} to the Recycle Bin.", f"{p.name} foi para a Lixeira.")
    return f"Unknown file action {action}"
