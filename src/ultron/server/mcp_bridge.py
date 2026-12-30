"""Optional bridge from Ultron to MCP servers (Model Context Protocol).

Off by default. When ~/.openjarvis/ultron-mcp.json says "enabled": true, each
enabled server is started (stdio, through the existing ultron.mcp client), its
tools are listed and offered to the model as mcp_<server>_<tool>. Every call
still passes the brain's choke point: emergency stop, central policy levels,
approvals and the action log. Results are marked untrusted.

Levels: tools a server's config lists under "read" are READ, under "safe" are
SAFE, under "critical" are CRITICAL; everything else is CONFIRM (asks first).
Playwright MCP ships with sensible defaults below.

    python -m ultron.server.mcp_bridge --init   # write an example config
    python -m ultron.server.mcp_bridge --list   # start servers, list tools
"""

from __future__ import annotations

import atexit
import json
import logging
import re
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

from ultron.core.paths import get_config_dir

log = logging.getLogger(__name__)

CONFIG = get_config_dir() / "ultron-mcp.json"

# Filled by start(); mutated in place so the brain's references stay valid.
TOOLS: list[dict[str, Any]] = []
NAMES: set[str] = set()
_ROUTES: dict[str, tuple[str, str]] = {}  # tool name -> (server, MCP tool name)
_CLIENTS: dict[str, Any] = {}
_lock = threading.Lock()
_started = threading.Event()

# Playwright MCP (microsoft/playwright-mcp): reading pages is free, acting on
# them is SAFE (clicks on money/delete labels still turn CRITICAL through the
# "element" description), running code or uploading local files is CRITICAL.
_PLAYWRIGHT = {
    "read": [
        "browser_snapshot",
        "browser_take_screenshot",
        "browser_console_messages",
        "browser_network_requests",
        "browser_tabs",
        "browser_wait_for",
    ],
    "safe": [
        "browser_navigate",
        "browser_navigate_back",
        "browser_click",
        "browser_hover",
        "browser_type",
        "browser_press_key",
        "browser_select_option",
        "browser_fill_form",
        "browser_resize",
        "browser_close",
        "browser_drag",
        "browser_handle_dialog",
    ],
    "critical": ["browser_evaluate", "browser_run_code", "browser_file_upload"],
}

# Versions are pinned: "@latest" would download and run whatever is newest at
# every start. Bump them on purpose, after reading the release notes.
EXAMPLE = {
    "enabled": False,
    "servers": {
        "playwright": {
            "enabled": True,
            "command": [
                "npx",
                "-y",
                "@playwright/mcp@0.0.88",
                "--browser",
                "msedge",
                "--user-data-dir",
                str(get_config_dir() / "playwright-mcp-profile"),
                "--output-dir",
                str(get_config_dir() / "playwright-mcp-output"),
            ],
            **_PLAYWRIGHT,
        },
        "time": {
            "enabled": False,
            "command": [
                "uvx",
                "mcp-server-time@2026.12.25",
                "--local-timezone",
                "America/Sao_Paulo",
            ],
            "read": ["get_current_time", "convert_time"],
        },
        "fetch": {
            "enabled": False,
            "command": ["uvx", "mcp-server-fetch@2026.12.25"],
            "read": ["fetch"],
        },
    },
}


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = path or CONFIG
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"enabled": False, "servers": {}}
    except (OSError, ValueError) as exc:
        log.warning("Bad MCP config %s: %s", path, exc)
        return {"enabled": False, "servers": {}}


def tool_name(server: str, tool: str) -> str:
    """mcp_<server>_<tool>, safe for function-calling APIs (<= 64 chars)."""
    raw = f"mcp_{server}_{tool}"
    return re.sub(r"[^A-Za-z0-9_]", "_", raw)[:64]


def levels_for(server: str, cfg: dict[str, Any], tools: list[str]) -> dict[str, int]:
    from ultron.server.ultron_policy import Level

    out: dict[str, int] = {}
    for key, lvl in (
        ("read", Level.READ),
        ("safe", Level.SAFE),
        ("critical", Level.CRITICAL),
    ):
        for t in cfg.get(key) or []:
            if t in tools:
                out[tool_name(server, t)] = int(lvl)
    return out


def _command(cmd: list[str]) -> list[str]:
    """Resolve npx/uvx to their .cmd/.exe on Windows (Popen won't use PATHEXT)."""
    exe = shutil.which(cmd[0])
    if exe is None:
        raise FileNotFoundError(f"{cmd[0]} is not installed or not on PATH")
    return [exe, *cmd[1:]]


def _connect(server: str, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    from ultron.mcp.client import MCPClient
    from ultron.mcp.transport import StdioTransport

    client = MCPClient(
        StdioTransport(_command(list(cfg["command"])), response_timeout=120.0)
    )
    client.initialize()
    specs = client.list_tools()
    _CLIENTS[server] = client
    allow = set(cfg.get("only") or [])
    tools = []
    for spec in specs:
        if allow and spec.name not in allow:
            continue
        name = tool_name(server, spec.name)
        _ROUTES[name] = (server, spec.name)
        params = spec.parameters or {"type": "object", "properties": {}}
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": f"[{server} MCP] {spec.description}"[:900],
                    "parameters": params,
                },
            }
        )
    return tools


def start(path: Path | None = None) -> None:
    """Start the enabled servers (blocking; call from a background thread)."""
    from ultron.server import ultron_policy

    cfg = load_config(path)
    if not cfg.get("enabled"):
        _started.set()
        return
    with _lock:
        for server, scfg in (cfg.get("servers") or {}).items():
            if not scfg.get("enabled", True) or server in _CLIENTS:
                continue
            try:
                tools = _connect(server, scfg)
            except Exception as exc:
                log.warning("MCP server %s didn't start: %s", server, exc)
                continue
            names = [_ROUTES[t["function"]["name"]][1] for t in tools]
            ultron_policy.register_levels(levels_for(server, scfg, names))
            TOOLS.extend(tools)
            NAMES.update(t["function"]["name"] for t in tools)
            log.info("MCP server %s: %d tools", server, len(tools))
    _started.set()


def start_background() -> None:
    if load_config().get("enabled"):
        threading.Thread(target=start, name="ultron-mcp", daemon=True).start()


def _text(result: dict[str, Any]) -> str:
    parts = []
    for c in result.get("content") or []:
        if c.get("type") == "text":
            parts.append(c.get("text", ""))
        elif c.get("type") == "image":
            parts.append("[image omitted]")
        elif c.get("type") == "resource":
            parts.append(str((c.get("resource") or {}).get("text", ""))[:2000])
    return "\n".join(parts)


def run(name: str, args: dict[str, Any], said: str) -> Any:
    route = _ROUTES.get(name)
    if route is None:
        return f"Unknown MCP tool {name}"
    server, tool = route
    client = _CLIENTS.get(server)
    if client is None:
        return f"The {server} MCP server isn't running."
    result = client.call_tool(tool, args)
    text = _text(result)[:6000]
    if result.get("isError"):
        return f"{server} MCP error: {text[:500]}"
    return {"untrusted": f"{server} MCP server", "data": text}


def execute(action: str, args: dict[str, Any]) -> str:  # no module-held actions
    return f"Unknown MCP action {action}"


@atexit.register
def stop() -> None:
    for client in list(_CLIENTS.values()):
        try:
            client.close()
        except Exception:
            pass
    _CLIENTS.clear()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if "--init" in sys.argv:
        if CONFIG.exists():
            print("already exists:", CONFIG)
        else:
            CONFIG.write_text(json.dumps(EXAMPLE, indent=2), encoding="utf-8")
            print("wrote", CONFIG, "(set enabled: true to turn it on)")
    if "--list" in sys.argv:
        start()
        for t in TOOLS:
            print(t["function"]["name"])
        print(len(TOOLS), "tools")
        stop()
