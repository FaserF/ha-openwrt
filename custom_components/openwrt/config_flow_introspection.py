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
    "0.0.0.0",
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
        try:
            st = manifest_p.stat()
            parts.append(f"m:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            pass
    try:
        for pyf in sorted(pkg.rglob("*.py")):
            if "__pycache__" in pyf.parts or pyf.name in _SKIP_PY_FILES:
                continue
            try:
                st = pyf.stat()
                parts.append(
                    f"{pyf.relative_to(pkg).as_posix()}:{st.st_mtime_ns}:{st.st_size}"
                )
            except OSError:
                continue
    except OSError:
        pass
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


def _registrable_root(host: str) -> str:
    """Reduce a hostname to its registrable root domain for clean grouping."""
    clean = host.lower().lstrip("*.")
    if clean.startswith("www."):
        clean = clean[4:]
    parts = clean.split(".")
    if len(parts) <= 2:
        return clean
    tail2 = ".".join(parts[-2:])
    if tail2 in _TWO_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:])
    return tail2


def format_external_apis(
    hosts: list[str],
    *,
    selected_hosts: list[str] | None = None,
    lang: str = "en",
    max_items: int = 10,
) -> str:
    """Format discovered external API hosts cleanly, grouping large multi-provider hubs."""
    is_de = lang.lower().startswith("de")
    ordered_selected = list(
        dict.fromkeys(h.strip().lower() for h in (selected_hosts or []) if h.strip())
    )
    remaining = [h for h in hosts if h.lower() not in ordered_selected]
    combined = ordered_selected + remaining
    if not combined:
        return (
            "Keine (100 % lokales Netzwerk / nur Home Assistant)"
            if is_de
            else "None (100% local network / Home Assistant only)"
        )
    if len(combined) <= max_items:
        return ", ".join(f"`{h}`" for h in combined)

    items = [f"`{h}`" for h in ordered_selected[:max_items]]
    groups: dict[str, list[str]] = {}
    for host in remaining:
        groups.setdefault(_registrable_root(host), []).append(host)
    labels = [
        f"`{m[0]}`" if len(m) == 1 else f"`{root}` ({len(m)})"
        for root, m in sorted(groups.items())
    ]
    budget = max(1, max_items - len(items))
    items.extend(labels[:budget])
    overflow = len(labels) - budget
    if overflow > 0:
        items.append(f"… (+{overflow} weitere)" if is_de else f"… (+{overflow} more)")
    return ", ".join(items)


def _extract_entry_hosts(
    entry_data: dict[str, Any], extra_hosts: list[str] | None
) -> list[str]:
    """Extract clean hostnames from user-configured entry_data and extra_hosts."""
    hosts: list[str] = []
    for key, val in entry_data.items():
        if isinstance(val, str) and any(
            tok in key.lower()
            for tok in ("url", "host", "endpoint", "server", "issuer")
        ):
            host = _extract_host(val)
            if host and host not in hosts:
                hosts.append(host)
    for h in extra_hosts or []:
        host = _extract_host(h)
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def _extract_destinations(
    package_dir: Path | None,
    manifest: dict[str, Any],
    entry_data: dict[str, Any],
    extra_hosts: list[str] | None,
    *,
    lang: str = "en",
) -> str:
    """Determine truthful data destination string combining entry_data, code, and iot_class."""
    selected = _extract_entry_hosts(entry_data, extra_hosts)
    discovered = introspect_integration_package(package_dir)["external_hosts"]
    iot_class = str(manifest.get("iot_class") or "").lower()
    is_de = lang.lower().startswith("de")

    if selected and iot_class.startswith("local"):
        host_str = ", ".join(selected[:3])
        if discovered:
            ext_str = format_external_apis(discovered, lang=lang, max_items=6)
            return (
                f"Lokaler Host ({host_str}) + optionale externe APIs ({ext_str})"
                if is_de
                else f"Local host ({host_str}) + optional external APIs ({ext_str})"
            )
        return (
            f"Lokaler Host ({host_str}) — keine externe Cloud"
            if is_de
            else f"Local host ({host_str}) — no external cloud"
        )
    if selected or discovered:
        formatted = format_external_apis(
            discovered, selected_hosts=selected, lang=lang, max_items=10
        )
        if iot_class.startswith("local"):
            return (
                f"Lokales Netzwerk + optionale externe APIs ({formatted})"
                if is_de
                else f"Local network + optional external APIs ({formatted})"
            )
        return f"Externe API ({formatted})" if is_de else f"External API ({formatted})"
    if iot_class.startswith("local"):
        return (
            "Lokales Netzwerk / Home Assistant Supervisor (keine externe Cloud)"
            if is_de
            else "Local network / Home Assistant Supervisor (no external cloud)"
        )
    if iot_class == "calculated":
        return (
            "Nur lokal in Home Assistant (keine externen Netzwerkanfragen)"
            if is_de
            else "Local Home Assistant only (no external network requests)"
        )
    if iot_class.startswith("cloud"):
        return "Externe Dienst-API (HTTPS)" if is_de else "External service API (HTTPS)"
    return "Konfigurierter Dienst-Endpunkt" if is_de else "Configured service endpoint"


def _format_interval(seconds: int, *, lang: str = "en") -> str:
    """Format polling interval seconds into a concise human-readable string."""
    is_de = lang.lower().startswith("de")
    if seconds >= 3600 and seconds % 3600 == 0:
        h = seconds // 3600
        return f"Alle {h} Std. (Polling)" if is_de else f"Every {h} h (polling)"
    if seconds >= 60 and seconds % 60 == 0:
        m = seconds // 60
        return f"Alle {m} Min. (Polling)" if is_de else f"Every {m} min (polling)"
    return f"Alle {seconds} Sek. (Polling)" if is_de else f"Every {seconds} s (polling)"


def _extract_frequency(
    package_dir: Path | None,
    manifest: dict[str, Any],
    entry_data: dict[str, Any],
    scan_interval_seconds: int | None,
    *,
    lang: str = "en",
) -> str:
    """Determine truthful update frequency from explicit arg, entry_data, or code."""
    if scan_interval_seconds and scan_interval_seconds > 0:
        return _format_interval(scan_interval_seconds, lang=lang)
    for key in ("scan_interval", "update_interval", "interval", "refresh_interval"):
        val = entry_data.get(key)
        if isinstance(val, (int, float)) and val > 0:
            return _format_interval(int(val), lang=lang)
    if package_dir is not None:
        for fname in ("const.py", "coordinator.py"):
            fpath = package_dir / fname
            if not fpath.is_file():
                continue
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            td_match = _TIMEDELTA_RE.search(text)
            if td_match:
                unit, amount = td_match.group(1), int(td_match.group(2))
                return _format_interval(
                    amount * {"seconds": 1, "minutes": 60, "hours": 3600}[unit],
                    lang=lang,
                )
            int_match = _INT_INTERVAL_RE.search(text)
            if int_match:
                return _format_interval(int(int_match.group(1)), lang=lang)
    iot_class = str(manifest.get("iot_class") or "").lower()
    is_de = lang.lower().startswith("de")
    if "push" in iot_class:
        return "Echtzeit-Push" if is_de else "Real-time push"
    if "polling" in iot_class:
        return (
            "Periodisches Polling (HA-Koordinator)"
            if is_de
            else "Periodic polling (HA coordinator)"
        )
    return "Ereignisgesteuert / bei Bedarf" if is_de else "Event-driven / on-demand"


def _extract_storage(package_dir: Path | None, *, lang: str = "en") -> str:
    """Determine local storage and diagnostics redaction status."""
    has_redaction = False
    if package_dir is not None and (package_dir / "diagnostics.py").is_file():
        try:
            has_redaction = bool(
                _REDACT_RE.search(
                    (package_dir / "diagnostics.py").read_text(
                        encoding="utf-8", errors="ignore"
                    )
                )
            )
        except OSError:
            has_redaction = False
    is_de = lang.lower().startswith("de")
    if has_redaction:
        return (
            "Nur Home-Assistant-Konfigurationseintrag; sensible Felder in Diagnose geschwärzt"
            if is_de
            else "Home Assistant config entry only; sensitive fields redacted in diagnostics"
        )
    return (
        "Nur Home-Assistant-Konfigurationseintrag (keine Drittanbieter-Telemetrie)"
        if is_de
        else "Home Assistant config entry only (no third-party telemetry)"
    )


def build_privacy_summary(
    package_dir: Path | str | None,
    entry_data: dict[str, Any] | None = None,
    *,
    extra_hosts: list[str] | None = None,
    scan_interval_seconds: int | None = None,
    data_scope: str | None = None,
    lang: str = "en",
) -> dict[str, str]:
    """Build a truthful, zero-maintenance privacy summary from integration code."""
    pkg = Path(package_dir) if package_dir is not None else None
    info = introspect_integration_package(pkg)
    manifest = info["manifest"]
    data = entry_data or {}
    name = str(manifest.get("name") or manifest.get("domain") or "Integration")
    iot_class = str(manifest.get("iot_class") or "")
    selected = _extract_entry_hosts(data, extra_hosts)
    external_apis = format_external_apis(
        info["external_hosts"],
        selected_hosts=selected if not iot_class.lower().startswith("local") else None,
        lang=lang,
    )
    is_de = lang.lower().startswith("de")
    return {
        "integration_name": name,
        "data_scope": data_scope
        or (
            f"{name}-Status, Entitäten und konfigurierte Abfrageparameter"
            if is_de
            else f"{name} status, entities, and configured query parameters"
        ),
        "external_apis": external_apis,
        "destination": _extract_destinations(
            pkg, manifest, data, extra_hosts, lang=lang
        ),
        "frequency": _extract_frequency(
            pkg, manifest, data, scan_interval_seconds, lang=lang
        ),
        "storage": _extract_storage(pkg, lang=lang),
        "docs_url": str(manifest.get("documentation") or ""),
        "iot_class": iot_class,
    }


def build_start_screen_summary(
    package_dir: Path | str | None,
    *,
    entry_data: dict[str, Any] | None = None,
    discovery_status: str | None = None,
    extra_hosts: list[str] | None = None,
    scan_interval_seconds: int | None = None,
    data_scope: str | None = None,
    lang: str = "en",
) -> dict[str, str]:
    """Build dynamic start-screen banner & placeholders for step_id='user'."""
    summary = build_privacy_summary(
        package_dir,
        entry_data,
        extra_hosts=extra_hosts,
        scan_interval_seconds=scan_interval_seconds,
        data_scope=data_scope,
        lang=lang,
    )
    is_de = lang.lower().startswith("de")
    iot = summary["iot_class"].lower()
    status_line = (
        discovery_status
        or (
            "Lokale Integration (kein Cloud-Zwang)"
            if is_de
            else "Local integration (no cloud required)"
        )
        if (discovery_status or iot.startswith("local"))
        else (
            ("Cloud-/API-Integration" if is_de else "Cloud / external API integration")
            if iot.startswith("cloud")
            else ("Bereit zur Einrichtung" if is_de else "Ready for setup")
        )
    )
    lbl = (
        ("Externe APIs / Datenquellen", "Aktualisierung", "Speicherung")
        if is_de
        else ("External APIs / Data sources", "Update frequency", "Storage")
    )
    summary["discovery_status"] = status_line
    summary["start_banner"] = (
        f"**{summary['integration_name']}** — {status_line}\n"
        f"- **{lbl[0]}:** {summary['external_apis']}\n"
        f"- **{lbl[1]}:** {summary['frequency']}\n"
        f"- **{lbl[2]}:** {summary['storage']}"
    )
    return summary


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
