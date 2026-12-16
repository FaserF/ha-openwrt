"""Every form field, select option, menu option and progress dialog needs a label.

Without one, the frontend shows the raw key or value (e.g. "connection_type" or
"discovery"). The reverse holds too: a label for a field or menu option no step
shows is left over from an older form.
"""

import ast
import importlib
import inspect
import json
import re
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
FLOW_FILES = [
    INTEGRATION_DIR / "config_flow.py",
    INTEGRATION_DIR / "config_flow_base.py",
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
            options = ast.literal_eval(kwargs["menu_options"])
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


OFFERED = _offered_options()
MENUS = _menus()
FIELDS = _form_fields()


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


def test_every_menu_step_exists() -> None:
    """Home Assistant shows a menu only if its step exists, and runs each option
    as async_step_<option>(None)."""
    flows = _flows()
    broken = []
    for (section, menu), options in MENUS.items():
        for step in (menu, *options):
            method = getattr(flows[section], f"async_step_{step}", None)
            try:
                inspect.signature(method).bind(None, None)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                broken.append(f"{flows[section].__name__}.async_step_{step}")
    assert not broken, f"missing or takes no user_input: {sorted(broken)}"


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_no_step_without_a_flow_step(path: Path) -> None:
    """Every translated step is one the flows still have."""
    translations = json.loads(path.read_text(encoding="utf-8"))
    flows = _flows()
    orphans = [
        f"{section}.step.{step}"
        for section, flow in flows.items()
        for step in translations[section]["step"]
        if not hasattr(flow, f"async_step_{step}")
    ]
    assert not orphans, f"{path.name} has labels for steps no flow has: {orphans}"


def test_no_select_shows_raw_values() -> None:
    """Choices use a translated select or a menu step, never bare values."""
    assert not _unlabelled_choices()


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_every_menu_option_is_labelled(path: Path) -> None:
    """Each menu option has a label under <section>.step.<step_id>.menu_options."""
    translations = json.loads(path.read_text(encoding="utf-8"))
    missing = {
        f"{section}.step.{step}.menu_options.{option}"
        for (section, step), options in MENUS.items()
        for option in options
        if option
        not in translations[section]["step"].get(step, {}).get("menu_options", {})
    }
    assert not missing, f"{path.name} has no label for: {sorted(missing)}"


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_no_label_without_a_field(path: Path) -> None:
    """Field and menu option labels belong to something a step still shows."""
    translations = json.loads(path.read_text(encoding="utf-8"))
    unused = {
        f"{section}.step.{step}.{part}.{key}"
        for section in ("config", "options")
        for step, strings in translations[section]["step"].items()
        for part, shown in (
            ("data", FIELDS.get((section, step), set())),
            ("data_description", FIELDS.get((section, step), set())),
            ("menu_options", MENUS.get((section, step), set())),
            ("menu_option_descriptions", MENUS.get((section, step), set())),
        )
        for key in strings.get(part, {})
        if key not in shown
    } | {
        f"selector.{key}.options.{value}"
        for key, strings in translations.get("selector", {}).items()
        for value in strings.get("options", {})
        if value not in OFFERED.get(key, set())
    }
    assert not unused, f"{path.name} labels what no step shows: {sorted(unused)}"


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


def _leaves(node: object, prefix: str = "") -> dict[str, str]:
    """Flatten nested translations to {"a.b.c": text}."""
    if not isinstance(node, dict):
        return {prefix: node}  # type: ignore[dict-item]
    return {
        key: text
        for name, child in node.items()
        for key, text in _leaves(child, f"{prefix}.{name}" if prefix else name).items()
    }


def test_en_matches_strings() -> None:
    """translations/en.json is strings.json; edit strings.json and copy it."""
    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8"))
    en = json.loads(
        (INTEGRATION_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )
    assert en == strings


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_same_placeholders_as_strings(path: Path) -> None:
    """A translation fills the same {placeholders} as the English text."""
    strings = _leaves(
        json.loads((INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8"))
    )
    translated = _leaves(json.loads(path.read_text(encoding="utf-8")))
    wrong = [
        key
        for key, text in strings.items()
        if key in translated
        and set(re.findall(r"\{(\w+)\}", text))
        != set(re.findall(r"\{(\w+)\}", translated[key]))
    ]
    assert not wrong, f"{path.name} has other placeholders in: {wrong}"


# Abort reasons Home Assistant raises itself, inside the helper that names them.
# Since 2026.10 it translates all but already_configured itself, but older
# versions show the key raw without these strings.
# TODO: drop already_in_progress, reauth_successful and reconfigure_successful
# once the integration supports only Home Assistant 2026.10 and newer
# (https://github.com/home-assistant/core/pull/181147,
# https://github.com/home-assistant/core/pull/181154,
# https://github.com/home-assistant/core/pull/180723).
HA_REASONS = {
    "already_configured": "_abort_if_unique_id_configured",
    "already_in_progress": "async_set_unique_id",
    "reauth_successful": "async_update_reload_and_abort",
    "reconfigure_successful": "async_update_reload_and_abort",
}


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_no_unused_error_or_abort(path: Path) -> None:
    """Every error and abort reason is one the integration can raise."""
    names = set()
    for source in FLOW_FILES:
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                names.add(node.value)
            elif isinstance(node, ast.Attribute):
                names.add(node.attr)
    translations = json.loads(path.read_text(encoding="utf-8"))
    unused = [
        f"{section}.{kind}.{key}"
        for section in ("config", "options")
        for kind in ("error", "abort")
        for key in translations.get(section, {}).get(kind, {})
        if key not in names and HA_REASONS.get(key) not in names
    ]
    assert not unused, f"{path.name} has reasons nothing raises: {unused}"
    # Kept for releases before 2026.10, see the TODO above
    assert HA_REASONS.keys() <= translations["config"]["abort"].keys()


def _raised() -> set[tuple[str, str, str]]:
    """(section, error or abort, key) for each literal reason the flows raise."""
    raised = set()
    for path in FLOW_FILES:
        section = "options" if path.name.startswith("options") else "config"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            # The connection test's errors: return "invalid_auth"
            if isinstance(node, ast.FunctionDef) and node.name == "_handle_test_error":
                raised |= {
                    (section, "error", ret.value.value)
                    for ret in ast.walk(node)
                    if isinstance(ret, ast.Return)
                    and isinstance(ret.value, ast.Constant)
                }
            # entry, reason = self._get_reconfigure_entry(), "wrong_router"
            if (
                isinstance(node, ast.Assign)
                and isinstance(target := node.targets[0], ast.Tuple)
                and isinstance(node.value, ast.Tuple)
            ):
                raised |= {
                    (section, "abort", value.value)
                    for name, value in zip(target.elts, node.value.elts, strict=True)
                    if getattr(name, "id", None) == "reason"
                    and isinstance(value, ast.Constant)
                }
            # errors["base"] = "cannot_connect"
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Constant)
                and isinstance(target := node.targets[0], ast.Subscript)
                and getattr(target.value, "id", None) == "errors"
            ):
                raised.add((section, "error", node.value.value))
            if not isinstance(node, ast.Call):
                continue
            for kw in node.keywords:
                # errors={"base": "provision_failed"}
                if kw.arg == "errors" and isinstance(kw.value, ast.Dict):
                    raised |= {
                        (section, "error", v.value)
                        for v in kw.value.values
                        if isinstance(v, ast.Constant)
                    }
                # self.async_abort(reason="not_openwrt")
                elif kw.arg == "reason" and isinstance(kw.value, ast.Constant):
                    raised.add((section, "abort", kw.value.value))
    return raised


def test_every_raised_reason_is_translated() -> None:
    """Every error and abort reason the flows raise has a translation.

    strings.json is enough: other tests keep the translations in step with it.
    """
    raised = _raised()
    assert {
        ("config", "error", "ssl_error"),
        ("config", "abort", "wrong_router"),
        ("config", "error", "empty_broker"),
        ("config", "error", "provision_failed"),
        ("config", "abort", "not_openwrt"),
        ("options", "error", "mqtt_permission_missing"),
    } <= raised
    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8"))
    missing = [
        f"{section}.{kind}.{key}"
        for section, kind, key in raised
        if key not in strings.get(section, {}).get(kind, {})
    ]
    assert not missing, f"strings.json lacks a translation for: {sorted(missing)}"


def test_flows_show_progress() -> None:
    """Guard against the AST scan silently finding nothing."""
    assert {
        ("config", "test_connection"),
        ("options", "options_do_redeploy_user"),
    } <= PROGRESS


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_every_progress_step_is_labelled(path: Path) -> None:
    """Each progress dialog has a title and a text under <section>.progress."""
    translations = json.loads(path.read_text(encoding="utf-8"))
    missing = set()
    for section, action in PROGRESS:
        if action not in translations[section].get("progress", {}):
            missing.add(f"{section}.progress.{action}")
        if "title" not in translations[section]["step"].get(action, {}):
            missing.add(f"{section}.step.{action}.title")
    assert not missing, f"{path.name} has no label for: {sorted(missing)}"
