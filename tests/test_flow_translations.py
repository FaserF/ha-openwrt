"""Translation completeness tests for OpenWrt config and options flows."""

import ast
import inspect
import json
import re
from pathlib import Path

import pytest

from tests.flow_translations_helpers import (
    FIELDS,
    FLOW_FILES,
    INTEGRATION_DIR,
    MENUS,
    OFFERED,
    PROGRESS,
    TRANSLATION_FILES,
    _flows,
    _unlabelled_choices,
)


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
def test_same_keys_as_strings(path: Path) -> None:
    """A translation has every text strings.json has, and nothing else."""
    strings = _leaves(
        json.loads((INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8"))
    ).keys()
    translated = _leaves(json.loads(path.read_text(encoding="utf-8"))).keys()
    assert strings == translated, (
        f"{path.name} lacks {sorted(strings - translated)} "
        f"and has extra {sorted(translated - strings)}"
    )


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
# Core translates all of them except already_configured.
HA_REASONS = {"already_configured": "_abort_if_unique_id_configured"}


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
    assert HA_REASONS.keys() <= translations["config"]["abort"].keys()


def _raised() -> set[tuple[str, str, str]]:
    """(section, error or abort, key) for each literal reason the flows raise."""
    raised = set()
    for path in FLOW_FILES:
        section = "options" if path.name.startswith("options") else "config"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            # The connection test's errors: return "invalid_auth"
            if isinstance(node, ast.FunctionDef) and node.name in (
                "_handle_test_error",
                "map_test_error",
            ):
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
