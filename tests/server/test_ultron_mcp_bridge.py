"""Stage 6: the optional MCP bridge (off by default, policy-governed, untrusted)."""

from __future__ import annotations

import json
import types

import pytest

from ultron.server import mcp_bridge as mb
from ultron.server import ultron_policy as policy
from ultron.server.ultron_policy import Level


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(mb, "TOOLS", [])
    monkeypatch.setattr(mb, "NAMES", set())
    monkeypatch.setattr(mb, "_ROUTES", {})
    monkeypatch.setattr(mb, "_CLIENTS", {})
    saved = dict(policy._DEFAULT_LEVELS)
    monkeypatch.setattr(policy, "_load", lambda: {})
    yield
    policy._DEFAULT_LEVELS.clear()
    policy._DEFAULT_LEVELS.update(saved)
    policy._policy = None


class FakeClient:
    calls: list = []

    def __init__(self, transport):
        self.transport = transport

    def initialize(self):
        return {}

    def list_tools(self):
        spec = types.SimpleNamespace
        return [
            spec(name="browser_snapshot", description="Read the page", parameters={}),
            spec(
                name="browser_click", description="Click", parameters={"type": "object"}
            ),
            spec(name="browser_evaluate", description="Run JS", parameters={}),
            spec(name="browser_install", description="Install", parameters={}),
        ]

    def call_tool(self, name, args):
        FakeClient.calls.append((name, args))
        if name == "browser_click" and args.get("ref") == "bad":
            return {
                "content": [{"type": "text", "text": "no such ref"}],
                "isError": True,
            }
        return {
            "content": [
                {"type": "text", "text": '- button "Comprar" [ref=e2]'},
                {"type": "image", "data": "...."},
            ]
        }

    def close(self):
        pass


@pytest.fixture
def fake(monkeypatch, tmp_path):
    import ultron.mcp.client
    import ultron.mcp.transport

    monkeypatch.setattr(ultron.mcp.client, "MCPClient", FakeClient)
    monkeypatch.setattr(ultron.mcp.transport, "StdioTransport", lambda cmd, **k: cmd)
    monkeypatch.setattr(mb.shutil, "which", lambda exe: f"C:/bin/{exe}.cmd")
    cfg = json.loads(json.dumps(mb.EXAMPLE))
    cfg["enabled"] = True
    path = tmp_path / "ultron-mcp.json"
    path.write_text(json.dumps(cfg))
    FakeClient.calls = []
    return path


def test_disabled_by_default(tmp_path):
    mb.start(tmp_path / "missing.json")
    assert mb.TOOLS == [] and mb.NAMES == set()
    assert mb.load_config(tmp_path / "missing.json")["enabled"] is False


def test_bad_config_is_ignored(tmp_path):
    bad = tmp_path / "x.json"
    bad.write_text("{not json")
    assert mb.load_config(bad)["enabled"] is False


def test_tool_names_are_safe_and_short():
    assert mb.tool_name("playwright", "browser_click") == "mcp_playwright_browser_click"
    assert mb.tool_name("my-server", "a.b/c") == "mcp_my_server_a_b_c"
    assert len(mb.tool_name("s" * 40, "t" * 40)) == 64


def test_start_registers_tools_and_levels(fake):
    mb.start(fake)
    assert {
        "mcp_playwright_browser_snapshot",
        "mcp_playwright_browser_click",
    } <= mb.NAMES
    assert all(
        t["function"]["description"].startswith("[playwright MCP]") for t in mb.TOOLS
    )
    p = policy.get()
    assert p.classify("mcp_playwright_browser_snapshot", {}).level == Level.READ
    assert (
        p.classify("mcp_playwright_browser_click", {"element": "Ver"}).level
        == Level.SAFE
    )
    assert (
        p.classify("mcp_playwright_browser_click", {"element": "Comprar agora"}).level
        == Level.CRITICAL
    )
    assert p.classify("mcp_playwright_browser_evaluate", {}).level == Level.CRITICAL
    # not listed in the config: asks first
    assert p.classify("mcp_playwright_browser_install", {}).level == Level.CONFIRM


def test_user_policy_file_still_wins(fake, monkeypatch):
    mb.start(fake)
    monkeypatch.setattr(
        policy, "_load", lambda: {"levels": {"mcp_playwright_browser_click": 4}}
    )
    policy._policy = None
    assert (
        policy.get().classify("mcp_playwright_browser_click", {}).level
        == Level.FORBIDDEN
    )


def test_disabled_server_is_skipped(fake):
    cfg = json.loads(fake.read_text())
    cfg["servers"]["playwright"]["enabled"] = False
    fake.write_text(json.dumps(cfg))
    mb.start(fake)
    assert mb.TOOLS == []


def test_results_are_untrusted_text(fake):
    mb.start(fake)
    out = mb.run("mcp_playwright_browser_snapshot", {}, "")
    assert out["untrusted"] == "playwright MCP server"
    assert "Comprar" in out["data"] and "[image omitted]" in out["data"]
    assert FakeClient.calls == [("browser_snapshot", {})]


def test_errors_come_back_as_text(fake):
    mb.start(fake)
    out = mb.run("mcp_playwright_browser_click", {"ref": "bad"}, "")
    assert out.startswith("playwright MCP error")


def test_unknown_tool(fake):
    assert "Unknown" in mb.run("mcp_nope_x", {}, "")


def test_missing_program_is_reported(monkeypatch):
    monkeypatch.setattr(mb.shutil, "which", lambda exe: None)
    with pytest.raises(FileNotFoundError):
        mb._command(["npx", "-y", "x"])


def test_brain_sees_mcp_tools(fake):
    pytest.importorskip("fastapi")
    from ultron.server import ultron_brain

    mb.start(fake)
    names = {t["function"]["name"] for t in ultron_brain._tools()}
    assert "mcp_playwright_browser_snapshot" in names
