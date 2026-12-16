"""Every form field, select option, progress dialog and menu choice needs a label.

Without one, the frontend shows the raw key or value (e.g. "connection_type" or
"discovery").
"""

import ast
import importlib
import json
from functools import cache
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


def _loop_keys(func: ast.AST, name: str, module: object) -> set[str]:
    """Keys a loop variable takes in `for name, ... in mapping.items()`.

    The mapping must be a dict literal assigned in func, as the packages step
    builds its toggles.
    """
    dicts = {
        target.id: node.value
        for node in ast.walk(func)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    for node in ast.walk(func):
        for gen in getattr(node, "generators", []):
            target = (
                gen.target.elts[0] if isinstance(gen.target, ast.Tuple) else gen.target
            )
            source = gen.iter
            if isinstance(source, ast.Call) and isinstance(source.func, ast.Attribute):
                source = source.func.value
            if (
                getattr(target, "id", None) == name
                and getattr(source, "id", None) in dicts
            ):
                return {
                    getattr(module, ast.unparse(key)) for key in dicts[source.id].keys
                }
    raise AssertionError(f"cannot resolve the form field key {name}")


def _field_keys(
    func: ast.AST,
    funcs: dict[str, ast.AST],
    module: object,
    bindings: dict[str, ast.expr] | None = None,
) -> set[str]:
    """Keys of every vol.Required/Optional in func and the self._helpers it calls.

    bindings maps a helper's parameters to the arguments of the call being
    followed, so a key passed in by the caller resolves to the caller's constant.
    """
    keys = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            # A schema built by a module-level helper, e.g. mqtt_presence_schema
            if found := _module_functions().get(node.func.id):
                helper, helper_module = found
                keys |= _field_keys(helper, {}, helper_module)
            continue
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        owner = getattr(node.func.value, "id", None)
        if owner == "vol" and node.func.attr in ("Required", "Optional"):
            arg = node.args[0]
            arg = (bindings or {}).get(ast.unparse(arg), arg)
            if isinstance(arg, ast.Constant):
                keys.add(arg.value)
            elif isinstance(arg, ast.Name) and not hasattr(module, arg.id):
                keys |= _loop_keys(func, arg.id, module)
            else:
                keys.add(getattr(module, ast.unparse(arg)))
        elif owner == "self" and not node.func.attr.startswith("async_step"):
            if helper := funcs.get(node.func.attr):
                params = [a.arg for a in helper.args.args[1:]]
                keys |= _field_keys(
                    helper, funcs, module, dict(zip(params, node.args, strict=False))
                )
    return keys


def _import(path: Path) -> object:
    """Import a flow file as a module of the integration."""
    return importlib.import_module(
        ".".join(path.relative_to(INTEGRATION_DIR.parent.parent).with_suffix("").parts)
    )


@cache
def _module_functions() -> dict[str, tuple[ast.AST, object]]:
    """Map each module-level function of the flow files to its node and module."""
    return {
        node.name: (node, _import(path))
        for path in FLOW_FILES
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef)
    }


def _form_fields() -> dict[tuple[str, str], set[str]]:
    """Map (section, step_id) to the field keys the step's form shows."""
    fields: dict[tuple[str, str], set[str]] = {}
    for path in FLOW_FILES:
        module = _import(path)
        section = "options" if path.name.startswith("options") else "config"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        funcs: dict[str, ast.AST] = {
            f.name: f
            for f in ast.walk(tree)
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for func in funcs.values():
            for call in ast.walk(func):
                if not (
                    isinstance(call, ast.Call)
                    and getattr(call.func, "attr", None) == "async_show_form"
                ):
                    continue
                kwargs = {kw.arg: kw.value for kw in call.keywords}
                if "data_schema" not in kwargs:
                    continue
                for step_id in _step_ids(func, kwargs.get("step_id")):
                    fields.setdefault((section, step_id), set()).update(
                        _field_keys(func, funcs, module)
                    )
    return fields


def _step_ids(func: ast.AST, step: ast.expr | None) -> list[str]:
    """The step IDs a form can show: a literal, or the literals a variable gets."""
    if isinstance(step, ast.Constant):
        return [step.value]
    if not isinstance(step, ast.Name):
        return []
    return [
        node.value.value
        for node in ast.walk(func)
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Constant)
        and any(getattr(target, "id", None) == step.id for target in node.targets)
    ]


FIELDS = _form_fields()


def _progress_and_menus() -> tuple[
    set[tuple[str, str]], dict[tuple[str, str], set[str]]
]:
    """Find the progress dialogs and menus the flows show, by (section, step_id)."""
    progress: set[tuple[str, str]] = set()
    menus: dict[tuple[str, str], set[str]] = {}
    for path in FLOW_FILES:
        section = "options" if path.name.startswith("options") else "config"
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call):
                continue
            name = getattr(call.func, "attr", None)
            if name == "_async_progress":
                assert isinstance(call.args[0], ast.Constant), ast.dump(call.args[0])
                progress.add((section, call.args[0].value))
            elif name == "async_show_menu":
                kwargs = {kw.arg: kw.value for kw in call.keywords}
                options = _literal_strings(kwargs["menu_options"])
                assert isinstance(kwargs["step_id"], ast.Constant), ast.dump(call)
                assert options is not None, ast.dump(kwargs["menu_options"])
                menus[(section, kwargs["step_id"].value)] = options
    return progress, menus


PROGRESS, MENUS = _progress_and_menus()


def test_flows_offer_translated_selectors() -> None:
    """Guard against the AST scan silently finding nothing."""
    assert {
        "flow_type",
        "connection_type",
        "provision_mode",
        "dhcp_software",
    } <= OFFERED.keys()


def test_flows_show_forms_with_fields() -> None:
    """Guard against the AST scan silently finding nothing."""
    assert FIELDS[("config", "confirm_discovery")] == {"connection_type"}
    assert {"username", "password"} <= FIELDS[("config", "credentials")]
    assert {"track_devices", "enable_sqm"} <= FIELDS[("config", "packages")]
    assert "mqtt_broker" in FIELDS[("options", "options_mqtt_presence")]
    # Step IDs picked at runtime from a variable
    for key in (
        ("config", "permissions"),
        ("config", "permissions_ubus"),
        ("options", "options_permissions"),
        ("options", "options_permissions_ubus"),
    ):
        assert FIELDS[key] == {"acknowledge"}


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_every_form_field_is_labelled(path: Path) -> None:
    """Each form field has a label under <section>.step.<step_id>.data."""
    translations = json.loads(path.read_text(encoding="utf-8"))
    missing = {
        f"{section}.step.{step}.data.{key}"
        for (section, step), keys in FIELDS.items()
        for key in keys
        if key not in translations[section]["step"].get(step, {}).get("data", {})
    }
    assert not missing, f"{path.name} has no label for: {sorted(missing)}"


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


def test_flows_show_progress_and_menus() -> None:
    """Guard against the AST scan silently finding nothing."""
    assert {
        ("config", "test_connection"),
        ("options", "options_do_redeploy_user"),
    } <= PROGRESS
    assert MENUS[("config", "deploy_failed")] == {
        "do_deploy_mqtt_presence",
        "mqtt_presence",
    }


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_every_progress_step_and_menu_is_labelled(path: Path) -> None:
    """Progress dialogs have a title and text, and each menu choice a label."""
    translations = json.loads(path.read_text(encoding="utf-8"))
    missing = set()
    for section, action in PROGRESS:
        if action not in translations[section].get("progress", {}):
            missing.add(f"{section}.progress.{action}")
        if "title" not in translations[section]["step"].get(action, {}):
            missing.add(f"{section}.step.{action}.title")
    for (section, step), options in MENUS.items():
        labels = translations[section]["step"].get(step, {}).get("menu_options", {})
        missing |= {
            f"{section}.step.{step}.menu_options.{option}"
            for option in options
            if option not in labels
        }
    assert not missing, f"{path.name} has no label for: {sorted(missing)}"
