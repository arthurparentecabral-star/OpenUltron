"""Stage 8: every Ultron module together, as the brain sees them."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("fastapi")
if sys.platform != "win32":
    pytest.skip("Ultron's PC modules are Windows-only", allow_module_level=True)

from ultron.server import ultron_brain as brain  # noqa: E402
from ultron.server import ultron_policy as policy  # noqa: E402


@pytest.fixture(autouse=True)
def plain_policy(monkeypatch):
    monkeypatch.setattr(policy, "_policy", policy.Policy(overrides={}))
    monkeypatch.setattr(policy, "get", lambda: policy._policy)


def _all_tools():
    return brain._tools()


def test_tool_names_are_unique_across_modules():
    names = [t["function"]["name"] for t in _all_tools()]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, dupes


def test_every_tool_has_a_valid_schema():
    for t in _all_tools():
        fn = t["function"]
        assert t["type"] == "function" and fn["name"] and fn["description"], fn
        params = fn.get("parameters") or {}
        assert params.get("type") == "object", fn["name"]
        for req in params.get("required", []):
            assert req in params.get("properties", {}), (fn["name"], req)
        assert len(fn["name"]) <= 64 and fn["name"].replace("_", "").isalnum()


def test_every_module_tool_has_an_explicit_policy_level():
    """A new tool must be classified on purpose, not fall to the default."""
    missing = [
        n
        for m in brain._modules()
        for n in m.NAMES
        if n not in policy._DEFAULT_LEVELS and not n.startswith("mcp_")
    ]
    assert not missing, missing


def test_module_confirm_tools_exist_and_each_tool_routes_to_one_module():
    names = {n for m in brain._modules() for n in m.NAMES}
    assert policy.MODULE_CONFIRMS <= names | {"forget"}
    for n in names:
        owners = [m.__name__ for m in brain._modules() if n in m.NAMES]
        assert len(owners) == 1, (n, owners)


@pytest.mark.parametrize(
    ("tool", "args", "level"),
    [
        ("screen_read", {}, policy.Level.READ),
        ("screen_click", {"target": "Exibir"}, policy.Level.SAFE),
        ("screen_click", {"target": "Finalizar compra"}, policy.Level.CRITICAL),
        ("desktop_click", {"name": "Excluir"}, policy.Level.CRITICAL),
        ("window_action", {"action": "close"}, policy.Level.SAFE),  # module asks
        ("files_delete", {"number": 1}, policy.Level.CRITICAL),
        ("learn_procedure", {"name": "x"}, policy.Level.CONFIRM),
        ("desktop_type", {"text": "rm -rf /"}, policy.Level.FORBIDDEN),
        ("desktop_type", {"text": "Pagamento recebido, obrigado"}, policy.Level.SAFE),
        ("never_heard_of_it", {}, policy.Level.CONFIRM),
    ],
)
def test_levels_across_stages(tool, args, level):
    assert policy.classify(tool, args).level == level


def test_guard_prompt_mentions_the_new_tools():
    for name in ("screen_click", "window_action", "files_delete", "learn_procedure"):
        assert name in brain._GUARD, name
