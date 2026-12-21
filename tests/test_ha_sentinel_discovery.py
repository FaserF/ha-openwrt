"""The sentinel hook must load on a Home Assistant that lacks faserf-ha-templates."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCK_AND_IMPORT = """
import importlib.util
import sys

sys.modules["faserf_ha_templates"] = None
sys.modules["faserf_ha_templates.ha_sentinel_discovery"] = None
spec = importlib.util.spec_from_file_location(
    "sentinel", "custom_components/openwrt/ha_sentinel_discovery.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert callable(module.async_register_with_ha_sentinel)
"""


def test_imports_without_faserf_ha_templates() -> None:
    """The manifest does not install that package, so importing it breaks setup."""
    result = subprocess.run(
        [sys.executable, "-c", BLOCK_AND_IMPORT],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
