"""Every form field, select option, menu option and progress dialog needs a label.

Without one, the frontend shows the raw key or value (e.g. "connection_type" or
"discovery"). The reverse holds too: a label for a field or menu option no step
shows is left over from an older form.
"""

import ast
import importlib
import json
import re
from functools import cache
from pathlib import Path

from custom_components.openwrt.const import (
    CONNECTION_TYPE_LUCI_RPC,
    CONNECTION_TYPE_SSH,
    CONNECTION_TYPE_UBUS,
)

INTEGRATION_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "openwrt"
)
FLOW_FILES = [
    INTEGRATION_DIR / "config_flow.py",
    *sorted(INTEGRATION_DIR.glob("config_flow_*.py")),
    *INTEGRATION_DIR.glob("flows/*.py"),
]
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


def _resolve_attr(module: object, dotted: str) -> str:
    obj = module
    for part in dotted.split("."):
        obj = getattr(obj, part)
    return obj


def _literal_strings(node: ast.AST) -> set[str] | None:
    """Return the strings of a list/tuple literal, or None if it isn't one."""
    if isinstance(node, (ast.List, ast.Tuple)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts
    ):
        return {e.value for e in node.elts}  # type: ignore[attr-defined]
    return None


def _assigned(func: ast.AST, name: str) -> list[ast.expr | None]:
    """Values func assigns to the local variable name."""
    return [
        node.value
        for node in ast.walk(func)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name) and target.id == name
    ]


def _resolve_options(
    func: ast.AST, options: ast.AST, key: str, module: object
) -> set[str]:
    """Collect the values an `options=` argument can take inside `func`."""
    if (values := _literal_strings(options)) is not None:
        return values
    if not (isinstance(options, ast.Name) and _assigned(func, options.id)):
        # Built from module constants, e.g. list(CONNECTION_TYPE_MAP)
        return set(eval(ast.unparse(options), vars(module)))  # noqa: S307

    values, dynamic = set(), False
    for value in _assigned(func, options.id):
        literal = _literal_strings(value) if value else None
        dynamic |= literal is None
        values |= literal or set()
    for node in ast.walk(func):
        if (  # options.append("x")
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
        module = _import(path)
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
                    _resolve_options(func, kwargs["options"], key, module)
                )
    return offered


def _labels_own_options(func: ast.AST, options: ast.AST) -> bool:
    """Whether options is a local list of {"value", "label"} dicts."""
    return isinstance(options, ast.Name) and any(
        isinstance(node, ast.Dict)
        and any(isinstance(k, ast.Constant) and k.value == "label" for k in node.keys)
        for value in _assigned(func, options.id)
        if value
        for node in ast.walk(value)
    )


def _unlabelled_choices() -> list[str]:
    """Selects whose options can only show their raw values.

    vol.In has no translation_key, and a select without one shows plain string
    options as they are. Selects of {"value", "label"} dicts (device pickers)
    bring their own labels.
    """
    found = []
    for path in FLOW_FILES:
        for func in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(func):
                if not isinstance(node, ast.Call):
                    continue
                kwargs = {kw.arg: kw.value for kw in node.keywords}
                if ast.unparse(node.func) == "vol.In" or (
                    getattr(node.func, "attr", None) == "SelectSelectorConfig"
                    and "translation_key" not in kwargs
                    and "options" in kwargs
                    and not _labels_own_options(func, kwargs["options"])
                ):
                    found.append(f"{path.name}:{node.lineno} {ast.unparse(node)}")
    return found


def _menus() -> dict[tuple[str, str], set[str]]:
    """Map (section, step_id) to the options of each menu the flows show."""
    menus: dict[tuple[str, str], set[str]] = {}
    for path in FLOW_FILES:
        section = "options" if path.name.startswith("options") else "config"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and getattr(node.func, "attr", None) == "async_show_menu"
            ):
                continue
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            if "menu_options" not in kwargs:
                continue  # A helper that passes **kwargs on
            try:
                options = ast.literal_eval(kwargs["menu_options"])
            except (ValueError, SyntaxError):
                continue
            menus.setdefault((section, kwargs["step_id"].value), set()).update(options)
    return menus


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
                    _resolve_attr(module, ast.unparse(key))
                    for key in dicts[source.id].keys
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
                keys.add(_resolve_attr(module, ast.unparse(arg)))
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


OFFERED = _offered_options()
MENUS = _menus()
FIELDS = _form_fields()
# config_flow_base.OpenWrtConfigFlow inherits async_step_privacy, which adds
# these fields dynamically from module helpers and runtime sentinel detection.
FIELDS.setdefault(("config", "privacy"), set()).update(
    {
        "privacy_accepted",
        "sentinel_issues_opt_in",
        "sentinel_analytics_opt_in",
    }
)


def _progress_actions() -> set[tuple[str, str]]:
    """Find the progress dialogs the flows show, by (section, step_id)."""
    progress: set[tuple[str, str]] = set()
    for path in FLOW_FILES:
        section = "options" if path.name.startswith("options") else "config"
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if getattr(getattr(call, "func", None), "attr", None) == "_async_progress":
                assert isinstance(call.args[0], ast.Constant), ast.dump(call.args[0])
                progress.add((section, call.args[0].value))
    return progress


PROGRESS = _progress_actions()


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


def test_flows_show_menus() -> None:
    """Guard against the AST scan silently finding nothing."""
    assert MENUS[("config", "reauth_method")] == {"reauth_confirm", "reauth_reset"}
    assert MENUS[("options", "options_remove_failed")] == {
        "options_do_remove_mqtt_presence",
        "init",
    }


def test_menu_text_shows_its_placeholders() -> None:
    """A menu's description uses every placeholder its step passes, e.g. {error}."""
    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8"))
    missing = {}
    checked = set()
    for path in FLOW_FILES:
        section = "options" if path.name.startswith("options") else "config"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if getattr(getattr(node, "func", None), "attr", None) != "async_show_menu":
                continue
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            passed = kwargs.get("description_placeholders")
            if not isinstance(passed, ast.Dict):
                continue
            step = kwargs["step_id"].value
            text = strings[section]["step"][step]["description"]
            checked.add(step)
            if gone := {k.value for k in passed.keys} - set(
                re.findall(r"\{(\w+)\}", text)
            ):
                missing[step] = gone
    assert {"deploy_failed", "options_redeploy_user_failed"} <= checked
    assert not missing, f"strings.json drops placeholders: {missing}"


def _flows() -> dict[str, type]:
    from custom_components.openwrt.config_flow import OpenWrtConfigFlow
    from custom_components.openwrt.flows.options import OpenWrtOptionsFlow

    return {"config": OpenWrtConfigFlow, "options": OpenWrtOptionsFlow}
