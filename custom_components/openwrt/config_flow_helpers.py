# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Discovery, parallel probing, caching, selector, and translation helpers for ConfigFlow."""

from __future__ import annotations

import asyncio
import importlib
import ipaddress
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

try:
    from homeassistant.helpers import selector as _ha_selector
except ImportError:
    _ha_selector = None  # type: ignore[assignment]

try:
    from homeassistant.data_entry_flow import section as _ha_section
except ImportError:
    _ha_section = None  # type: ignore[assignment]

if __package__:
    from . import config_flow_introspection as _cf_introspect
else:
    import importlib.util as _importlib_util
    import sys as _sys

    _intro_path = Path(__file__).with_name("config_flow_introspection.py")
    _intro_spec = _importlib_util.spec_from_file_location(
        "config_flow_introspection", _intro_path
    )
    if _intro_spec is None or _intro_spec.loader is None:
        raise ImportError(f"Could not load {_intro_path}")
    _cf_introspect = _importlib_util.module_from_spec(_intro_spec)
    _sys.modules["config_flow_introspection"] = _cf_introspect
    _intro_spec.loader.exec_module(_cf_introspect)

_extract_destinations = _cf_introspect._extract_destinations
_extract_frequency = _cf_introspect._extract_frequency
_extract_host = _cf_introspect._extract_host
_extract_storage = _cf_introspect._extract_storage
_format_interval = _cf_introspect._format_interval
_read_manifest = _cf_introspect._read_manifest
build_privacy_summary = _cf_introspect.build_privacy_summary
build_start_screen_summary = _cf_introspect.build_start_screen_summary
format_external_apis = _cf_introspect.format_external_apis
introspect_integration_package = _cf_introspect.introspect_integration_package

CONF_PRIVACY_ACCEPTED = "privacy_accepted"
_FALLBACK_CACHE: dict[str, tuple[float, Any]] = {}

STANDARD_FLOW_TRANSLATIONS: dict[str, dict[str, Any]] = {
    "en": {
        "step": {
            "privacy": {
                "title": "Data Processing & Privacy",
                "description": (
                    "**{integration_name}** — Transparency Summary:\n\n"
                    "- **Data processed:** {data_scope}\n"
                    "- **External APIs / Data sources:** {external_apis}\n"
                    "- **Destination:** {destination}\n"
                    "- **Update frequency:** {frequency}\n"
                    "- **Local storage:** {storage}"
                ),
                "data": {
                    "privacy_accepted": "I understand and accept this data processing"
                },
            }
        },
        "progress": {
            "connecting": "Connecting and validating configuration...",
            "discovering": "Searching for local services and devices...",
            "searching": "Searching available entries...",
            "validating": "Validating credentials and fetching metadata...",
            "authenticating": "Authenticating with service...",
            "loading": "Loading options and service capabilities...",
        },
        "error": {
            "privacy_required": "Please confirm the data processing notice to continue.",
            "cannot_connect": "Failed to connect. Please check host, network, or service availability.",
            "invalid_auth": "Invalid authentication credentials.",
            "timeout": "Connection timed out. Please try again.",
            "invalid_url": "Invalid URL format.",
            "no_results": "No matching results found. Please adjust your search.",
            "unknown": "Unexpected error occurred.",
        },
        "abort": {
            "already_configured": "This service is already configured.",
            "reauth_successful": "Re-authentication succeeded.",
            "reconfigure_successful": "Configuration updated successfully.",
            "single_instance_allowed": "Only a single instance is supported.",
            "unknown": "Unexpected error occurred.",
        },
    },
    "de": {
        "step": {
            "privacy": {
                "title": "Datenverarbeitung & Datenschutz",
                "description": (
                    "**{integration_name}** — Transparenz-Übersicht:\n\n"
                    "- **Verarbeitete Daten:** {data_scope}\n"
                    "- **Externe APIs / Datenquellen:** {external_apis}\n"
                    "- **Ziel:** {destination}\n"
                    "- **Aktualisierung:** {frequency}\n"
                    "- **Lokale Speicherung:** {storage}"
                ),
                "data": {
                    "privacy_accepted": "Ich habe die Datenverarbeitung verstanden und akzeptiere sie"
                },
            }
        },
        "progress": {
            "connecting": "Verbindung wird hergestellt und Konfiguration wird geprüft...",
            "discovering": "Suche nach lokalen Diensten und Geräten...",
            "searching": "Suche verfügbare Einträge...",
            "validating": "Zugangsdaten werden geprüft und Metadaten geladen...",
            "authenticating": "Authentifizierung läuft...",
            "loading": "Optionen und Dienstfunktionen werden geladen...",
        },
        "error": {
            "privacy_required": "Bitte bestätige den Datenschutzhinweis, um fortzufahren.",
            "cannot_connect": "Verbindung fehlgeschlagen. Bitte Host, Netzwerk oder Dienst prüfen.",
            "invalid_auth": "Ungültige Zugangsdaten.",
            "timeout": "Zeitüberschreitung bei der Verbindung. Bitte erneut versuchen.",
            "invalid_url": "Ungültiges URL-Format.",
            "no_results": "Keine passenden Ergebnisse gefunden. Bitte Suche anpassen.",
            "unknown": "Ein unerwarteter Fehler ist aufgetreten.",
        },
        "abort": {
            "already_configured": "Dieser Dienst ist bereits eingerichtet.",
            "reauth_successful": "Erneute Authentifizierung erfolgreich.",
            "reconfigure_successful": "Konfiguration erfolgreich aktualisiert.",
            "single_instance_allowed": "Es wird nur eine Instanz unterstützt.",
            "unknown": "Ein unerwarteter Fehler ist aufgetreten.",
        },
    },
}
PRIVACY_TRANSLATIONS = STANDARD_FLOW_TRANSLATIONS


async def _probe_single_tcp(host: str, port: int, timeout: float) -> bool:
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, TimeoutError):
        return False


async def probe_candidate_hosts(
    candidates: list[str], port: int, timeout: float = 0.5
) -> str | None:
    """Probe candidate hostnames in parallel and return the highest-priority reachable host."""
    cleaned = [c.strip() for c in candidates if c and c.strip()]
    if not cleaned:
        return None
    results = await asyncio.gather(
        *(_probe_single_tcp(host, port, timeout) for host in cleaned),
        return_exceptions=True,
    )
    for host, ok in zip(cleaned, results, strict=False):
        if ok is True:
            return host
    return None


async def probe_candidate_urls(
    session: Any, urls: list[str], *, health_path: str = "", timeout: float = 1.5
) -> list[str]:
    """Probe candidate HTTP(S) base URLs in parallel and return reachable URLs in priority order."""
    if session is None or not urls:
        return []
    import aiohttp

    cleaned = [parse_url_input(u) for u in urls if u and u.strip()]

    async def _check(base_url: str) -> str | None:
        target = (
            f"{base_url.rstrip('/')}/{health_path.lstrip('/')}"
            if health_path
            else base_url
        )
        try:
            async with session.get(
                target, timeout=aiohttp.ClientTimeout(total=timeout)
            ) as resp:
                if resp.status < 500:
                    return base_url
        except Exception:  # noqa: BLE001
            return None
        return None

    results = await asyncio.gather(
        *(_check(u) for u in cleaned), return_exceptions=True
    )
    return [r for r in results if isinstance(r, str)]


def parse_url_input(raw: str, default_scheme: str = "http") -> str:
    """Normalize a user-entered host or URL string without trailing slash."""
    val = raw.strip()
    if not val:
        return ""
    if "://" not in val:
        val = f"{default_scheme}://{val}"
    return val.rstrip("/")


async def async_get_lan_gateways(hass: Any) -> list[str]:
    """Return likely LAN gateway IPv4 addresses (.1 / .254) from enabled HA adapters."""
    if hass is None:
        return []
    try:
        net_mod = importlib.import_module("homeassistant.components." + "network")
        adapters = await net_mod.async_get_adapters(hass)
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError, RuntimeError)):
            raise
        return []
    gateways: list[str] = []
    for adapter in adapters or []:
        if not isinstance(adapter, dict) or not adapter.get("enabled"):
            continue
        for ipv4 in adapter.get("ipv4") or []:
            try:
                iface = ipaddress.IPv4Interface(
                    f"{ipv4['address']}/{ipv4['network_prefix']}"
                )
            except (KeyError, ValueError):
                continue
            net = iface.network
            if iface.is_loopback or iface.is_link_local or net.prefixlen > 30:
                continue
            for cand in (str(net[1]), str(net[-2])):
                if cand != str(iface.ip) and cand not in gateways:
                    gateways.append(cand)
    return gateways


async def async_discover_local_service(
    hass: Any,
    *,
    addon_slugs: tuple[str, ...] = (),
    candidate_hosts: tuple[str, ...] = (),
    port: int | None = None,
    health_path: str = "",
    companion_domains: dict[str, tuple[str, ...]] | None = None,
    timeout: float = 1.0,
) -> dict[str, Any]:
    """Run Supervisor add-on lookup, companion discovery, and parallel host probing concurrently."""
    companions = discover_companion_entries(hass, companion_domains)

    async def _find_addon() -> dict[str, Any] | None:
        token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
        if not addon_slugs or not token or hass is None:
            return None
        try:
            import aiohttp
            from homeassistant.helpers.aiohttp_client import async_get_clientsession

            session = async_get_clientsession(hass)
            async with session.get(
                "http://supervisor/addons",
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=min(timeout + 1.5, 4.0)),
            ) as resp:
                if resp.status != 200:
                    return None
                payload = await resp.json()
            addons = (payload.get("data") or {}).get("addons") or []
            slug_low = {s.lower() for s in addon_slugs}
            for addon in addons:
                slug = str(addon.get("slug") or "").lower()
                if any(
                    slug == s or slug.endswith((f"_{s}", f"-{s}")) for s in slug_low
                ):
                    return {
                        "slug": addon.get("slug"),
                        "name": addon.get("name") or addon.get("slug"),
                        "host": str(addon.get("slug") or "").replace("_", "-"),
                        "state": addon.get("state", "unknown"),
                    }
        except Exception:  # noqa: BLE001
            return None
        return None

    async def _probe() -> str | None:
        if not candidate_hosts or port is None:
            return None
        return await probe_candidate_hosts(list(candidate_hosts), port, timeout=timeout)

    addon_info, reachable_host = await asyncio.gather(_find_addon(), _probe())
    suggested_url, source = "", ""
    if addon_info and port is not None:
        suggested_url, source = (
            f"http://{addon_info['host']}:{port}",
            f"supervisor:{addon_info['slug']}",
        )
    elif reachable_host and port is not None:
        suggested_url, source = f"http://{reachable_host}:{port}", "probe"
    elif companions:
        first_domain, fields = next(iter(companions.items()))
        for key in ("api_url", "url", "host"):
            if fields.get(key):
                suggested_url, source = str(fields[key]), f"companion:{first_domain}"
                break
    return {
        "addon": addon_info,
        "reachable_host": reachable_host,
        "companions": companions,
        "suggested_url": suggested_url,
        "source": source,
        "health_path": health_path,
    }


async def async_cached_lookup(
    hass: Any,
    domain: str,
    key: str,
    fetcher: Callable[[], Awaitable[Any]],
    *,
    ttl: float = 300.0,
) -> Any:
    """Cache slow flow lookups (station catalogs, games, stores) in memory with TTL."""
    now = time.monotonic()
    store = (
        hass.data.setdefault(f"_{domain}_flow_lookup_cache", {})
        if hass is not None and isinstance(getattr(hass, "data", None), dict)
        else _FALLBACK_CACHE
    )
    cache_key = f"{domain}:{key}"
    cached = store.get(cache_key)
    if cached is not None and (now - cached[0]) < ttl:
        return cached[1]
    result = await fetcher()
    store[cache_key] = (now, result)
    return result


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
    """Normalize Hass.io Supervisor discovery info across HA versions."""
    config = getattr(discovery_info, "config", None)
    if config is None and isinstance(discovery_info, dict):
        config = discovery_info.get("config", discovery_info)
    return dict(config) if isinstance(config, dict) else {}


def is_hassio_environment(hass: Any) -> bool:
    """Return True when Home Assistant is running under Supervisor (Hass.io)."""
    if hass is None:
        return False
    try:
        hassio_mod = importlib.import_module("homeassistant.components." + "hassio")
        fn = getattr(hassio_mod, "is_hassio", None)
        return bool(fn(hass)) if callable(fn) else False
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError)):
            raise
        return False


def discover_companion_entries(
    hass: Any, domain_fields: dict[str, tuple[str, ...]] | None = None
) -> dict[str, dict[str, Any]]:
    """Auto-discover configured companion integrations from hass.config_entries."""
    if hass is None:
        return {}
    targets = domain_fields or {
        "mcphub": ("api_url", "api_key"),
        "paseo": ("url", "api_key"),
        "agy_headless": ("url", "api_key"),
        "omniroute": ("api_url", "api_key"),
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
    hass: Any, domain: str, client_id: str, client_secret: str, name: str = ""
) -> bool:
    """Import OAuth2 client credentials into HA Application Credentials when available."""
    if hass is None or not client_id or not client_secret:
        return False
    try:
        mod = importlib.import_module(
            "homeassistant.components." + "application_credentials"
        )
        await mod.async_import_client_credential(
            hass,
            domain,
            mod.ClientCredential(client_id, client_secret, name=name or domain),
        )
        return True
    except Exception as err:
        if not isinstance(err, (ImportError, AttributeError, ValueError)):
            raise
        return False


def map_connection_error(exc: Exception) -> str:
    """Map common network/auth exceptions to standard HA config_flow error keys."""
    msg = str(exc).lower()
    if any(
        k in msg
        for k in ("401", "403", "unauthorized", "invalid_auth", "authentication")
    ):
        return "invalid_auth"
    if isinstance(exc, (TimeoutError, OSError)) or any(
        k in msg for k in ("timeout", "connect", "unreachable")
    ):
        return "cannot_connect"
    return "unknown"


def build_text_selector(*, multiline: bool = False, text_type: str = "text") -> Any:
    """Return a HA TextSelector (with standalone fallback to str)."""
    if _ha_selector is None or not hasattr(_ha_selector, "TextSelector"):
        return str
    enum = getattr(_ha_selector, "TextSelectorType", None)
    resolved = getattr(enum, text_type.upper(), text_type) if enum else text_type
    return _ha_selector.TextSelector(
        _ha_selector.TextSelectorConfig(multiline=multiline, type=resolved)
    )


def build_password_selector() -> Any:
    """Return a masked HA Password TextSelector."""
    return build_text_selector(text_type="password")


def build_url_selector() -> Any:
    """Return a HA URL TextSelector."""
    return build_text_selector(text_type="url")


def build_boolean_selector() -> Any:
    """Return a HA BooleanSelector (with standalone fallback to bool)."""
    if _ha_selector is None or not hasattr(_ha_selector, "BooleanSelector"):
        return bool
    return _ha_selector.BooleanSelector()


def build_number_selector(
    min_val: float,
    max_val: float,
    *,
    step: float = 1,
    unit: str | None = None,
    mode: str = "box",
) -> Any:
    """Return a HA NumberSelector with optional unit_of_measurement."""
    if _ha_selector is None or not hasattr(_ha_selector, "NumberSelector"):
        return float if isinstance(step, float) and not step.is_integer() else int
    enum = getattr(_ha_selector, "NumberSelectorMode", None)
    cfg: dict[str, Any] = {
        "min": min_val,
        "max": max_val,
        "step": step,
        "mode": getattr(enum, mode.upper(), mode) if enum else mode,
    }
    if unit:
        cfg["unit_of_measurement"] = unit
    return _ha_selector.NumberSelector(_ha_selector.NumberSelectorConfig(**cfg))


def build_select_selector(
    options: list[Any],
    *,
    mode: str = "dropdown",
    multiple: bool = False,
    custom_value: bool = False,
    translation_key: str | None = None,
) -> Any:
    """Return a HA SelectSelector (with standalone fallback)."""
    if _ha_selector is None or not hasattr(_ha_selector, "SelectSelector"):
        return list if multiple else str
    enum = getattr(_ha_selector, "SelectSelectorMode", None)
    cfg: dict[str, Any] = {
        "options": options,
        "mode": getattr(enum, mode.upper(), mode) if enum else mode,
        "multiple": multiple,
        "custom_value": custom_value,
    }
    if translation_key:
        cfg["translation_key"] = translation_key
    return _ha_selector.SelectSelector(_ha_selector.SelectSelectorConfig(**cfg))


def build_section(schema: Any, *, collapsed: bool = True) -> Any:
    """Wrap a vol.Schema in a collapsible HA data_entry_flow.section (safe fallback)."""
    return (
        _ha_section(schema, {"collapsed": collapsed})
        if _ha_section is not None
        else schema
    )


def build_panel_deep_link(
    url_path: str,
    *,
    tab: str = "settings",
    entry_id: str | None = None,
    step_id: str | None = None,
) -> str:
    """Build a canonical deep link into an embedded HA-UI panel section."""
    params: dict[str, str] = {"tab": tab}
    if entry_id:
        params["config_entry"] = entry_id
    if step_id:
        params["step"] = step_id
    return f"/{url_path.strip('/')}?{urlencode(params)}"


__all__ = [
    "CONF_PRIVACY_ACCEPTED",
    "PRIVACY_TRANSLATIONS",
    "STANDARD_FLOW_TRANSLATIONS",
    "_extract_destinations",
    "_extract_frequency",
    "_extract_host",
    "_extract_storage",
    "_format_interval",
    "_read_manifest",
    "async_cached_lookup",
    "async_discover_local_service",
    "async_ensure_application_credentials",
    "async_get_lan_gateways",
    "build_boolean_selector",
    "build_number_selector",
    "build_panel_deep_link",
    "build_password_selector",
    "build_privacy_summary",
    "build_section",
    "build_select_selector",
    "build_start_screen_summary",
    "build_text_selector",
    "build_url_selector",
    "discover_companion_entries",
    "format_external_apis",
    "introspect_integration_package",
    "is_hassio_environment",
    "map_connection_error",
    "normalize_hassio_discovery",
    "parse_url_input",
    "probe_candidate_hosts",
    "probe_candidate_urls",
    "read_local_api_token",
]
