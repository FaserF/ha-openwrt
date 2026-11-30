"""Every option a flow offers in a translated select selector needs a label.

Without one, the frontend shows the raw option value (e.g. "discovery").
"""

import ast
import json
from pathlib import Path

import pytest

from custom_components.openwrt.const import (
    CONNECTION_TYPE_LUCI_RPC,
    CONNECTION_TYPE_SSH,
    CONNECTION_TYPE_UBUS,
)

INTEGRATION_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "openwrt"
)
FLOW_FILES = [INTEGRATION_DIR / "config_flow.py", *INTEGRATION_DIR.glob("flows/*.py")]
TRANSLATION_FILES = [
    INTEGRATION_DIR / "strings.json",
    *(INTEGRATION_DIR / "translations").glob("*.json"),
]

# Options built at runtime, which the source can't tell us.
DYNAMIC_OPTIONS = {
    # Discovered capabilities plus "manual" (async_step_confirm_discovery)
    "connection_type": {
        CONNECTION_TYPE_UBUS,
        CONNECTION_TYPE_LUCI_RPC,
        CONNECTION_TYPE_SSH,
        "manual",
    },
    # Discovered routers keep their own labels (async_step_select_device)
    "device": {"manual"},
}


def _literal_strings(node: ast.AST) -> set[str] | None:
    """Return the strings of a list/tuple literal, or None if it isn't one."""
    if isinstance(node, (ast.List, ast.Tuple)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts
    ):
        return {e.value for e in node.elts}  # type: ignore[attr-defined]
    return None


def _resolve_options(func: ast.AST, options: ast.AST, key: str) -> set[str]:
    """Collect the values an `options=` argument can take inside `func`."""
    if (values := _literal_strings(options)) is not None:
        return values
    assert isinstance(options, ast.Name), (
        f"{key}: can't read options {ast.dump(options)}"
    )

    values, dynamic = set(), False
    for node in ast.walk(func):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == options.id for t in targets):
                literal = _literal_strings(node.value) if node.value else None
                dynamic |= literal is None
                values |= literal or set()
        elif (  # options.append("x")
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "append"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == options.id
            and isinstance(node.args[0], ast.Constant)
        ):
            values.add(node.args[0].value)
    if dynamic:
        assert key in DYNAMIC_OPTIONS, (
            f"{key}: options are built at runtime, list them in DYNAMIC_OPTIONS"
        )
        values |= DYNAMIC_OPTIONS[key]
    return values


def _offered_options() -> dict[str, set[str]]:
    """Map each selector translation_key to every option value the flows offer."""
    offered: dict[str, set[str]] = {}
    for path in FLOW_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(func):
                if not (
                    isinstance(call, ast.Call)
                    and getattr(call.func, "attr", None) == "SelectSelectorConfig"
                ):
                    continue
                kwargs = {kw.arg: kw.value for kw in call.keywords}
                key_node = kwargs.get("translation_key")
                if not isinstance(key_node, ast.Constant):
                    continue
                key = key_node.value
                offered.setdefault(key, set()).update(
                    _resolve_options(func, kwargs["options"], key)
                )
    return offered


OFFERED = _offered_options()


def test_flows_offer_translated_selectors() -> None:
    """Guard against the AST scan silently finding nothing."""
    assert {
        "flow_type",
        "connection_type",
        "provision_mode",
        "dhcp_software",
        "device",
    } <= OFFERED.keys()


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_every_offered_option_is_translated(path: Path) -> None:
    """Each offered option has a label under selector.<key>.options."""
    selectors = json.loads(path.read_text(encoding="utf-8")).get("selector", {})
    missing = {
        f"selector.{key}.options.{value}"
        for key, values in OFFERED.items()
        for value in values
        if value not in selectors.get(key, {}).get("options", {})
    }
    assert not missing, f"{path.name} has no label for: {sorted(missing)}"
