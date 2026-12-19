"""Tests for OpenWrt services.yaml schema integrity."""

from pathlib import Path
from typing import Any

import yaml

SERVICES_FILE = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "openwrt"
    / "services.yaml"
)


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """YAML SafeLoader that rejects duplicate mapping keys."""


def _construct_mapping_no_duplicates(
    loader: yaml.SafeLoader, node: yaml.nodes.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ValueError(f"Duplicate YAML key: {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping_no_duplicates,
)


def test_services_yaml_has_no_duplicate_keys() -> None:
    """Verify services.yaml parses cleanly without duplicate mapping keys."""
    with SERVICES_FILE.open(encoding="utf-8") as handle:
        services = yaml.load(handle, Loader=_UniqueKeySafeLoader)

    assert isinstance(services, dict)
    assert set(services["add_static_lease"]["fields"]) == {
        "entry_id",
        "mac",
        "ip",
        "name",
    }
    assert set(services["read_file"]["fields"]) == {"entry_id", "path"}
