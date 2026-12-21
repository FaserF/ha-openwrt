# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Discovery, error-mapping, and privacy-introspection helpers for ConfigFlow bases."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

CONF_PRIVACY_ACCEPTED = "privacy_accepted"

_URL_RE = re.compile(r"https?://[^\s\"'<>`]+")
_TIMEDELTA_RE = re.compile(
    r"(?:DEFAULT_SCAN_INTERVAL|SCAN_INTERVAL)\s*=\s*timedelta\(\s*(seconds|minutes|hours)\s*=\s*(\d+)"
)
_INT_INTERVAL_RE = re.compile(
    r"(?:DEFAULT_SCAN_INTERVAL|DEFAULT_UPDATE_INTERVAL|SCAN_INTERVAL)\s*[:=][^0-9\n]*(\d+)"
)
_REDACT_RE = re.compile(r"(?:ISSUE_KEYS_TO_REDACT|TO_REDACT)\s*[=:]")

_IGNORED_HOST_SUBSTRINGS = (
    "github.com",
    "githubusercontent.com",
    "home-assistant.io",
    "example.com",
    "localhost",
    "127.0.0.1",
)

PRIVACY_TRANSLATIONS: dict[str, dict[str, Any]] = {
    "en": {
        "step": {
            "privacy": {
                "title": "Data Processing & Privacy",
                "description": (
                    "**{integration_name}** — Transparency Summary:\n\n"
                    "- **Data processed:** {data_scope}\n"
                    "- **Destination:** {destination}\n"
                    "- **Update frequency:** {frequency}\n"
                    "- **Local storage:** {storage}"
                ),
                "data": {
                    "privacy_accepted": "I understand and accept this data processing",
                },
            }
        },
        "error": {
            "privacy_required": "Please confirm the data processing notice to continue.",
            "cannot_connect": "Failed to connect. Please check host, network, or service availability.",
            "invalid_auth": "Invalid authentication credentials.",
            "unknown": "Unexpected error occurred.",
        },
        "abort": {
            "already_configured": "This service is already configured.",
        },
    },
    "de": {
        "step": {
            "privacy": {
                "title": "Datenverarbeitung & Datenschutz",
                "description": (
                    "**{integration_name}** — Transparenz-Übersicht:\n\n"
                    "- **Verarbeitete Daten:** {data_scope}\n"
                    "- **Ziel:** {destination}\n"
                    "- **Aktualisierung:** {frequency}\n"
                    "- **Lokale Speicherung:** {storage}"
                ),
                "data": {
                    "privacy_accepted": "Ich habe die Datenverarbeitung verstanden und akzeptiere sie",
                },
            }
        },
        "error": {
            "privacy_required": "Bitte bestätige den Datenschutzhinweis, um fortzufahren.",
            "cannot_connect": "Verbindung fehlgeschlagen. Bitte Host, Netzwerk oder Dienst prüfen.",
            "invalid_auth": "Ungültige Zugangsdaten.",
            "unknown": "Ein unerwarteter Fehler ist aufgetreten.",
        },
        "abort": {
            "already_configured": "Dieser Dienst ist bereits eingerichtet.",
        },
    },
}


async def probe_candidate_hosts(
    candidates: list[str], port: int, timeout: float = 0.3
) -> str | None:
    """Probe a prioritized list of candidate hostnames and return the first reachable host."""
    for candidate in candidates:
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(candidate, port),
                timeout=timeout,
            )
            writer.close()
            await writer.wait_closed()
            return candidate
        except OSError:
            continue
    return None


def read_local_api_token(token_filename: str = ".api_token") -> str:
    """Read local shared API token from /data when running inside Supervisor/HA."""
    data_dir = "/data" if os.name != "nt" else os.path.abspath("data")
    token_path = os.path.join(data_dir, token_filename)
    if not os.path.isfile(token_path):
        return ""
    try:
        with open(token_path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def normalize_hassio_discovery(discovery_info: Any) -> dict[str, Any]:
    """Normalize Hass.io Supervisor discovery info across HA versions (dict or HassioServiceInfo)."""
    config = getattr(discovery_info, "config", None)
    if config is None and isinstance(discovery_info, dict):
        config = discovery_info.get("config", discovery_info)
    if not isinstance(config, dict):
        return {}
    return dict(config)


def is_hassio_environment(hass: Any) -> bool:
    """Return True when Home Assistant is running under Supervisor (Hass.io)."""
    if hass is None:
        return False
    try:
        hassio_mod = importlib.import_module("homeassistant.components." + "hassio")
        is_hassio_fn = getattr(hassio_mod, "is_hassio", None)
        return bool(is_hassio_fn(hass)) if callable(is_hassio_fn) else False
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError)):
            raise
        return False


def discover_companion_entries(
    hass: Any,
    domain_fields: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Auto-discover configured companion integrations from hass.config_entries."""
    if hass is None:
        return {}
    targets = domain_fields or {
        "mcphub": ("api_url", "api_key"),
        "paseo": ("url", "api_key"),
        "agy_headless": ("url", "api_key"),
        "oidc_provider": ("issuer_url",),
    }
    found: dict[str, dict[str, Any]] = {}
    for domain, fields in targets.items():
        for entry in hass.config_entries.async_entries(domain):
            merged = {**entry.data, **entry.options}
            extracted = {
                f: merged.get(f) for f in fields if merged.get(f) not in (None, "")
            }
            if extracted:
                found[domain] = extracted
                break
    return found


async def async_ensure_application_credentials(
    hass: Any,
    domain: str,
    client_id: str,
    client_secret: str,
    name: str = "",
) -> bool:
    """Import OAuth2 client credentials into HA Application Credentials when available."""
    if hass is None or not client_id or not client_secret:
        return False
    try:
        app_creds_mod = importlib.import_module(
            "homeassistant.components." + "application_credentials"
        )
        client_cred_cls = app_creds_mod.ClientCredential
        import_fn = app_creds_mod.async_import_client_credential

        await import_fn(
            hass,
            domain,
            client_cred_cls(client_id, client_secret, name=name or domain),
        )
        return True
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError, ValueError)):
            raise
        return False


def map_connection_error(exc: Exception) -> str:
    """Map common network/auth exceptions to standard HA config_flow error keys."""
    msg = str(exc).lower()
    if (
        "401" in msg
        or "403" in msg
        or "unauthorized" in msg
        or "invalid_auth" in msg
        or "authentication" in msg
    ):
        return "invalid_auth"
    if (
        isinstance(exc, (TimeoutError, OSError))
        or "timeout" in msg
        or "connect" in msg
        or "unreachable" in msg
    ):
        return "cannot_connect"
    return "unknown"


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


def _extract_host(raw: str) -> str | None:
    """Extract clean hostname from a URL or host string without credentials/paths."""
    val = raw.strip()
    if not val:
        return None
    if "://" not in val:
        val = f"https://{val}"
    parsed = urlparse(val)
    host = parsed.hostname
    if not host or any(bad in host.lower() for bad in _IGNORED_HOST_SUBSTRINGS):
        return None
    return host


def _extract_destinations(
    package_dir: Path | None,
    manifest: dict[str, Any],
    entry_data: dict[str, Any],
    extra_hosts: list[str] | None,
) -> str:
    """Determine truthful data destination string from entry_data, code, and iot_class."""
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

    if not hosts and package_dir is not None:
        for fname in ("const.py", "api.py", "client.py"):
            fpath = package_dir / fname
            if not fpath.is_file():
                continue
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for match in _URL_RE.findall(text):
                host = _extract_host(match)
                if host and host not in hosts:
                    hosts.append(host)
                if len(hosts) >= 3:
                    break

    iot_class = str(manifest.get("iot_class") or "").lower()
    if hosts:
        host_str = ", ".join(hosts[:3])
        if iot_class.startswith("local"):
            return f"Local host ({host_str}) — no external cloud"
        return f"External API ({host_str})"
    if iot_class.startswith("local"):
        return "Local network / Home Assistant Supervisor (no external cloud)"
    if iot_class == "calculated":
        return "Local Home Assistant only (no external network requests)"
    if iot_class.startswith("cloud"):
        return "External service API (HTTPS)"
    return "Configured service endpoint"


def _format_interval(seconds: int) -> str:
    """Format polling interval seconds into a concise human-readable string."""
    if seconds >= 3600 and seconds % 3600 == 0:
        hours = seconds // 3600
        return f"Every {hours} h (polling)"
    if seconds >= 60 and seconds % 60 == 0:
        mins = seconds // 60
        return f"Every {mins} min (polling)"
    return f"Every {seconds} s (polling)"


def _extract_frequency(
    package_dir: Path | None,
    manifest: dict[str, Any],
    entry_data: dict[str, Any],
    scan_interval_seconds: int | None,
) -> str:
    """Determine truthful update frequency from explicit arg, entry_data, or code."""
    if scan_interval_seconds and scan_interval_seconds > 0:
        return _format_interval(scan_interval_seconds)

    for key in ("scan_interval", "update_interval", "interval", "refresh_interval"):
        val = entry_data.get(key)
        if isinstance(val, (int, float)) and val > 0:
            return _format_interval(int(val))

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
                mult = {"seconds": 1, "minutes": 60, "hours": 3600}[unit]
                return _format_interval(amount * mult)
            int_match = _INT_INTERVAL_RE.search(text)
            if int_match:
                return _format_interval(int(int_match.group(1)))

    iot_class = str(manifest.get("iot_class") or "").lower()
    if "push" in iot_class:
        return "Real-time push"
    if "polling" in iot_class:
        return "Periodic polling (HA coordinator)"
    return "Event-driven / on-demand"


def _extract_storage(package_dir: Path | None) -> str:
    """Determine local storage and diagnostics redaction status."""
    has_redaction = False
    if package_dir is not None:
        diag_path = package_dir / "diagnostics.py"
        if diag_path.is_file():
            try:
                has_redaction = bool(
                    _REDACT_RE.search(
                        diag_path.read_text(encoding="utf-8", errors="ignore")
                    )
                )
            except OSError:
                has_redaction = False
    if has_redaction:
        return (
            "Home Assistant config entry only; sensitive fields redacted in diagnostics"
        )
    return "Home Assistant config entry only (no third-party telemetry)"


def build_privacy_summary(
    package_dir: Path | str | None,
    entry_data: dict[str, Any] | None = None,
    *,
    extra_hosts: list[str] | None = None,
    scan_interval_seconds: int | None = None,
    data_scope: str | None = None,
) -> dict[str, str]:
    """Build a truthful, zero-maintenance privacy summary from integration metadata and code."""
    pkg = Path(package_dir) if package_dir is not None else None
    manifest = _read_manifest(pkg)
    data = entry_data or {}
    name = str(manifest.get("name") or manifest.get("domain") or "Integration")

    scope = data_scope or f"{name} status, entities, and configured query parameters"
    return {
        "integration_name": name,
        "data_scope": scope,
        "destination": _extract_destinations(pkg, manifest, data, extra_hosts),
        "frequency": _extract_frequency(pkg, manifest, data, scan_interval_seconds),
        "storage": _extract_storage(pkg),
    }


def build_panel_deep_link(
    url_path: str,
    *,
    tab: str = "settings",
    entry_id: str | None = None,
    step_id: str | None = None,
) -> str:
    """Build a canonical deep link into an embedded HA-UI panel section."""
    from urllib.parse import urlencode

    clean_path = f"/{url_path.strip('/')}"
    params: dict[str, str] = {"tab": tab}
    if entry_id:
        params["config_entry"] = entry_id
    if step_id:
        params["step"] = step_id
    return f"{clean_path}?{urlencode(params)}"
