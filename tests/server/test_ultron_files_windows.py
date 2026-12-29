"""Stage 5: window/mouse control and file management, with their safety rules."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("Windows-only tools", allow_module_level=True)

from ultron.server import assistant_tools as at  # noqa: E402
from ultron.server import files_control as fc  # noqa: E402
from ultron.server import window_control as wc  # noqa: E402
from ultron.server.ultron_policy import Level, Policy  # noqa: E402


@pytest.fixture
def home(monkeypatch, tmp_path):
    for name in at._FOLDERS:
        (tmp_path / name).mkdir()
    monkeypatch.setattr(at, "_HOME", tmp_path)

    def roots(folder):
        names = [f for f in at._FOLDERS if folder and f.lower() == folder.lower()]
        return [tmp_path / n for n in (names or at._FOLDERS)]

    monkeypatch.setattr(at, "_roots", roots)
    monkeypatch.setenv("ULTRON_LANG", "en")
    at._LAST_FILES.clear()
    docs = tmp_path / "Documents"
    (docs / "report.pdf").write_text("pdf")
    (docs / "notes.txt").write_text("hello")
    (docs / "Work").mkdir()
    (docs / "Work" / "plan.docx").write_text("doc")
    (docs / "passwords.txt").write_text("secret")
    return tmp_path


def _names(out):
    return [row["name"] for row in out["data"]]


def test_list_numbers_items_folders_first_and_hides_secrets(home):
    out = fc.run("files_list", {"folder": "Documents"}, "")
    names = _names(out)
    assert names[0] == "Work/"
    assert set(names) == {"Work/", "report.pdf", "notes.txt"}
    assert "untrusted" in out
    assert len(at._LAST_FILES) == 3


def test_portuguese_folder_names_and_subfolders(home):
    assert _names(fc.run("files_list", {"folder": "documentos/Work"}, "")) == [
        "plan.docx"
    ]


@pytest.mark.parametrize(
    "spec", ["Documents/../..", "..", "C:/Windows", "System32", "Documents/../../x", ""]
)
def test_paths_outside_the_user_folders_are_refused(home, spec):
    assert fc.folder(spec) is None
    assert isinstance(fc.run("files_list", {"folder": spec}, ""), str)


def test_create_folder(home):
    assert "Created" in fc.run(
        "files_create_folder", {"folder": "Documents", "name": "Invoices 2026"}, ""
    )
    assert (home / "Documents" / "Invoices 2026").is_dir()
    for bad in ("a/b", "..", "con", "x:y"):
        out = fc.run("files_create_folder", {"folder": "Documents", "name": bad}, "")
        assert "valid" in out, bad


def test_copy_never_overwrites(home):
    fc.run("files_list", {"folder": "Documents"}, "")
    n = _names(fc.run("files_list", {"folder": "Documents"}, "")).index("notes.txt") + 1
    assert "Copied" in fc.run("files_copy", {"number": n, "to_folder": "Downloads"}, "")
    assert (home / "Downloads" / "notes.txt").read_text() == "hello"
    assert "didn't overwrite" in fc.run(
        "files_copy", {"number": n, "to_folder": "Downloads"}, ""
    )


def test_copy_folder_and_refuse_into_itself(home):
    fc.run("files_list", {"folder": "Documents"}, "")
    assert "Copied" in fc.run("files_copy", {"number": 1, "to_folder": "Desktop"}, "")
    assert (home / "Desktop" / "Work" / "plan.docx").exists()
    assert "itself" in fc.run(
        "files_copy", {"number": 1, "to_folder": "Documents/Work"}, ""
    )


def test_rename_asks_then_keeps_extension(home):
    names = _names(fc.run("files_list", {"folder": "Documents"}, ""))
    n = names.index("report.pdf") + 1
    out = fc.run("files_rename", {"number": n, "new_name": "Relatório final"}, "")
    assert "confirm" in out and (home / "Documents" / "report.pdf").exists()
    assert out["args"]["new"] == "Relatório final.pdf"
    assert "Renamed" in fc.execute(out["action"], out["args"])
    assert (home / "Documents" / "Relatório final.pdf").exists()


def test_rename_into_a_program_is_refused(home):
    names = _names(fc.run("files_list", {"folder": "Documents"}, ""))
    n = names.index("notes.txt") + 1
    assert "won't" in fc.run("files_rename", {"number": n, "new_name": "notes.exe"}, "")


def test_delete_only_asks_and_then_recycles(home, monkeypatch):
    binned: list[Path] = []
    monkeypatch.setattr(fc, "recycle", binned.append)
    names = _names(fc.run("files_list", {"folder": "Documents"}, ""))
    n = names.index("Work/") + 1
    out = fc.run("files_delete", {"number": n}, "")
    assert "Recycle Bin" in out["confirm"] and "1 items" in out["confirm"]
    assert binned == []  # nothing happens before the approval
    assert "Recycle Bin" in fc.execute(out["action"], out["args"])
    assert binned == [home / "Documents" / "Work"]


def test_execute_rechecks_the_path(home, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "x.txt"
    outside.write_text("x")
    assert "outside" in fc.execute("recycle", {"path": str(outside)})
    assert outside.exists()


@pytest.mark.skipif(
    not __import__("os").environ.get("ULTRON_REAL_RECYCLE_TEST"),
    reason="puts a file in the real Recycle Bin; set ULTRON_REAL_RECYCLE_TEST=1",
)
def test_real_recycle_bin_round_trip(home):
    """The real Shell call, on a throwaway file (it lands in the Recycle Bin)."""
    victim = home / "Documents" / "ultron-recycle-test.txt"
    victim.write_text("delete me")
    fc.recycle(victim)
    assert not victim.exists()


# -- windows and mouse ------------------------------------------------------------


def test_window_list_shape():
    out = wc.run("window_list", {}, "")
    assert out["untrusted"]
    assert all({"title", "app", "state"} <= set(x) for x in out["data"])
    assert all("hwnd" not in x for x in out["data"])


def test_window_close_asks(monkeypatch):
    monkeypatch.setenv("ULTRON_LANG", "en")
    monkeypatch.setattr(wc, "_hwnd", lambda app: 1234)
    monkeypatch.setattr(wc, "_title", lambda h: "Untitled - Notepad")
    acted = []
    monkeypatch.setattr(wc, "arrange", lambda h, a: acted.append(a))
    out = wc.run("window_action", {"action": "fechar", "app": "notepad"}, "")
    assert "Unsaved" in out["confirm"] and acted == []
    assert "Done" in wc.run("window_action", {"action": "maximizar", "app": "x"}, "")
    assert acted == ["maximize"]
    assert "Actions:" in wc.run("window_action", {"action": "explode"}, "")


def test_drag_onto_recycle_bin_asks(monkeypatch):
    from ultron.vision import locate

    monkeypatch.setenv("ULTRON_LANG", "en")
    monkeypatch.setattr(
        locate,
        "find",
        lambda name, app="", use_vision=True: locate.Target(1, 2, name, "uia"),
    )
    dragged = []
    monkeypatch.setattr(wc, "execute", lambda a, args: dragged.append(args) or "ok")
    out = wc.run("mouse_drag", {"from_target": "foto.jpg", "to_target": "Lixeira"}, "")
    assert "confirm" in out and dragged == []
    assert (
        wc.run("mouse_drag", {"from_target": "foto.jpg", "to_target": "Fotos"}, "")
        == "ok"
    )


def test_scroll_rejects_unknown_direction():
    assert "Direction" in wc.run("mouse_scroll", {"direction": "sideways"}, "")


def test_policy_levels_for_stage_5():
    p = Policy(overrides={})
    assert p.classify("files_list", {"folder": "Documents"}).level == Level.READ
    assert p.classify("window_action", {"action": "maximize"}).level == Level.SAFE
    assert p.classify("files_rename", {"number": 1}).level == Level.CONFIRM
    assert p.classify("files_delete", {"number": 1}).level == Level.CRITICAL
    assert p.classify("mouse_drag", {"to_target": "Excluir"}).level == Level.CRITICAL
