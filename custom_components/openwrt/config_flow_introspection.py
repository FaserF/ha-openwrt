# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Package-scoped AST & runtime external API / privacy introspection for HA integrations.

Scans strictly inside ``custom_components/<domain>/**/*.py`` (never tests, docs, or repo
root files) to dynamically list every external API and data source on the start screen
and privacy confirmation step.
"""

from __future__ import annotations

import ast
import functools
import json
import re
from contextlib import suppress
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_URL_RE = re.compile(
    r"(?:https?|wss?)://([A-Za-z0-9._-]+(?:\.[A-Za-z]{2,}))(?::\d+)?(/[^\s\"'<>`{}\[\]]*)?"
)
_TEMPLATE_URL_RE = re.compile(r"(?:https?|wss?)://[^\s\"'<>`]*\{[^}]+\}")
_BARE_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"(?:de|com|net|org|io|eu|at|ch|uk|fr|es|nl|be|it|pl|app|dev|cloud|ai|co\.uk)$",
    re.IGNORECASE,
)
_TIMEDELTA_RE = re.compile(
    r"(?:DEFAULT_SCAN_INTERVAL|SCAN_INTERVAL)\s*=\s*timedelta\(\s*(seconds|minutes|hours)\s*=\s*(\d+)"
)
_INT_INTERVAL_RE = re.compile(
    r"(?:DEFAULT_SCAN_INTERVAL|DEFAULT_UPDATE_INTERVAL|SCAN_INTERVAL)\s*[:=][^0-9\n]*(\d+)"
)
_REDACT_RE = re.compile(r"(?:ISSUE_KEYS_TO_REDACT|TO_REDACT)\s*[=:]")

_SKIP_PY_FILES = frozenset(
    {
        "config_flow_base.py",
        "config_flow_helpers.py",
        "config_flow_introspection.py",
        "update_base.py",
        "demo_fixtures.py",
    }
)
_IGNORED_HOSTS = (
    "githubusercontent.com",
    "home-assistant.io",
    "hacs.xyz",
    "example.com",
    "localhost",
    "127.0.0.1",
    "0.0.0.0",  # nosec B104 - denylist entry, not a socket bind
    "w3.org",
    "schemas.xmlsoap.org",
    "json-schema.org",
    "ietf.org",
    "rfc-editor.org",
    "pypi.org",
    "python.org",
    "faserf.github.io",
    "homeassistant.local",
)
_XML_NS_PATH_MARKERS = ("/gateway-data", "/soap/", "/xmlschema")
_PRIVATE_PREFIXES = (
    "192.168.",
    "10.",
    "100.64.",
    *(f"172.{i}." for i in range(16, 32)),
)
_PRIVATE_SUFFIXES = (".tailnet.", ".local", ".lan", ".home.arpa")
_SDK_HOST_MAP = {
    "oci": ("*.oraclecloud.com",),
    "pytado": ("my.tado.com",),
    "python-tado": ("my.tado.com",),
    "pygithub": ("api.github.com",),
    "cloudflare": ("api.cloudflare.com",),
}
_TWO_PART_TLDS = frozenset({"co.uk", "org.uk", "com.au", "co.jp", "co.nz", "com.br"})


def _read_manifest(package_dir: Path | None) -> dict[str, Any]:
    """Read manifest.json from integration package directory safely."""
    if package_dir is None:
        return {}
    manifest_path = package_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as err:
        if not isinstance(err, (OSError, ValueError)):
            raise
        return {}


def _is_ignored_host(host: str, path: str = "") -> bool:
    """Return True if host/path is docs, XML namespace, loopback, or private placeholder."""
    low = host.strip().lower().rstrip(".")
    if not low or "." not in low:
        return True
    if low == "github.com":
        return not path.startswith(("/login/device", "/login/oauth"))
    if any(bad == low or low.endswith("." + bad) for bad in _IGNORED_HOSTS):
        return True
    if low.startswith(_PRIVATE_PREFIXES) or any(s in low for s in _PRIVATE_SUFFIXES):
        return True
    return any(marker in path.lower() for marker in _XML_NS_PATH_MARKERS)


def _extract_host(raw: str) -> str | None:
    """Extract clean hostname from a URL or host string without credentials/paths."""
    val = raw.strip()
    if not val:
        return None
    if "://" not in val:
        val = f"https://{val}"
    try:
        parsed = urlparse(val)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or any(
        bad == host or host.endswith("." + bad)
        for bad in ("github.com", *_IGNORED_HOSTS)
    ):
        return None
    return host


def _package_fingerprint(pkg: Path) -> str:
    """Build a lightweight mtime+size fingerprint strictly for files inside pkg."""
    parts: list[str] = []
    manifest_p = pkg / "manifest.json"
    if manifest_p.is_file():
        with suppress(OSError):
            st = manifest_p.stat()
            parts.append(f"m:{st.st_mtime_ns}:{st.st_size}")
    with suppress(OSError):
        for pyf in sorted(pkg.rglob("*.py")):
            if "__pycache__" in pyf.parts or pyf.name in _SKIP_PY_FILES:
                continue
            with suppress(OSError):
                st = pyf.stat()
                parts.append(
                    f"{pyf.relative_to(pkg).as_posix()}:{st.st_mtime_ns}:{st.st_size}"
                )
    return "|".join(parts)


def _collect_code_strings(tree: ast.AST) -> tuple[list[str], list[str]]:
    """Return (all_code_strings, container_string_values) excluding docstrings."""
    doc_ids = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(
            n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        )
        and n.body
        and isinstance(n.body[0], ast.Expr)
        and isinstance(n.body[0].value, ast.Constant)
        and isinstance(n.body[0].value.value, str)
    }
    all_strings: list[str] = []
    container_strings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in doc_ids:
                all_strings.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            parts = [
                v.value
                if isinstance(v, ast.Constant) and isinstance(v.value, str)
                else None
                for v in node.values
            ]
            all_strings.append("".join(p if p is not None else " " for p in parts))
            all_strings.append("".join(p if p is not None else "{var}" for p in parts))
        elif isinstance(node, (ast.Dict, ast.List, ast.Tuple, ast.Set)):
            items: list[Any] = (
                [*(k for k in node.keys if k is not None), *node.values]
                if isinstance(node, ast.Dict)
                else list(node.elts)
            )
            container_strings.extend(
                i.value
                for i in items
                if isinstance(i, ast.Constant) and isinstance(i.value, str)
            )
    return all_strings, container_strings


def _sdk_hosts_from_manifest(manifest: dict[str, Any]) -> list[str]:
    """Infer cloud API endpoints from well-known SDK requirements in manifest.json."""
    reqs = manifest.get("requirements")
    if not isinstance(reqs, list):
        return []
    hosts: list[str] = []
    for req in reqs:
        if not isinstance(req, str):
            continue
        pkg_name = re.split(r"[<>=!~;\[\s]", req.strip(), maxsplit=1)[0].lower()
        for host in _SDK_HOST_MAP.get(pkg_name, ()):
            if host not in hosts:
                hosts.append(host)
    return hosts


@functools.lru_cache(maxsize=64)
def _introspect_cached(pkg_str: str, _fingerprint: str) -> dict[str, Any]:
    """Scan custom_components/<domain>/**/*.py and manifest.json (cached)."""
    pkg = Path(pkg_str)
    manifest = _read_manifest(pkg)
    external_hosts: set[str] = set()
    has_template_url = False
    candidate_domains: set[str] = set()

    if pkg.is_dir():
        for pyf in sorted(pkg.rglob("*.py")):
            if (
                "__pycache__" in pyf.parts
                or pyf.name in _SKIP_PY_FILES
                or pyf.name.startswith("test_")
                or pyf.name.endswith("_test.py")
            ):
                continue
            try:
                text = pyf.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            try:
                code_strings, container_strings = _collect_code_strings(ast.parse(text))
            except SyntaxError:
                code_strings, container_strings = [text], []

            for raw in code_strings:
                if "xmlns" in raw.lower():
                    continue
                if _TEMPLATE_URL_RE.search(raw):
                    has_template_url = True
                for match in _URL_RE.finditer(raw):
                    host = match.group(1).lower().rstrip(".")
                    path = match.group(2) or ""
                    if not _is_ignored_host(host, path):
                        external_hosts.add(host)

            for val in container_strings:
                stripped = val.strip().lower()
                if _BARE_DOMAIN_RE.match(stripped) and not _is_ignored_host(stripped):
                    candidate_domains.add(stripped)

    if has_template_url and candidate_domains:
        external_hosts.update(candidate_domains)
    external_hosts.update(_sdk_hosts_from_manifest(manifest))
    return {"manifest": manifest, "external_hosts": sorted(external_hosts)}


def introspect_integration_package(package_dir: Path | str | None) -> dict[str, Any]:
    """Return cached external API hosts and manifest metadata strictly for package_dir."""
    if package_dir is None:
        return {"manifest": {}, "external_hosts": []}
    pkg = Path(package_dir).resolve()
    if not pkg.is_dir():
        return {"manifest": {}, "external_hosts": []}
    return _introspect_cached(str(pkg), _package_fingerprint(pkg))


if __package__:
    from .config_flow_privacy import (
        _extract_destinations,
        _extract_entry_hosts,
        _extract_frequency,
        _extract_storage,
        _format_interval,
        _registrable_root,
        build_privacy_summary,
        build_start_screen_summary,
        format_external_apis,
    )
else:
    import importlib.util as _iu
    import sys as _sys

    _priv_path = Path(__file__).with_name("config_flow_privacy.py")
    _priv_spec = _iu.spec_from_file_location("config_flow_privacy", _priv_path)
    if _priv_spec is None or _priv_spec.loader is None:
        raise ImportError(f"Could not load {_priv_path}")
    _priv_mod = _iu.module_from_spec(_priv_spec)
    _sys.modules["config_flow_privacy"] = _priv_mod
    _priv_spec.loader.exec_module(_priv_mod)
    _extract_destinations = _priv_mod._extract_destinations
    _extract_entry_hosts = _priv_mod._extract_entry_hosts
    _extract_frequency = _priv_mod._extract_frequency
    _extract_storage = _priv_mod._extract_storage
    _format_interval = _priv_mod._format_interval
    _registrable_root = _priv_mod._registrable_root
    build_privacy_summary = _priv_mod.build_privacy_summary
    build_start_screen_summary = _priv_mod.build_start_screen_summary
    format_external_apis = _priv_mod.format_external_apis


__all__ = [
    "_extract_destinations",
    "_extract_frequency",
    "_extract_host",
    "_extract_storage",
    "_format_interval",
    "_read_manifest",
    "build_privacy_summary",
    "build_start_screen_summary",
    "format_external_apis",
    "introspect_integration_package",
]
