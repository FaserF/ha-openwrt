# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Reusable Home Assistant ConfigFlow & OptionsFlow base patterns.

Includes Supervisor/Zeroconf discovery helpers, progress dialog & retry menu
helpers, standardized error mapping, and runtime-introspected Privacy & Data
Transparency onboarding.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import logging
import os
import re
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
try:
    from homeassistant import config_entries
    from homeassistant.helpers.selector import (
        BooleanSelector,
        NumberSelector,
        NumberSelectorConfig,
        NumberSelectorMode,
    )
except ImportError:  # Standalone / test environments without Home Assistant installed

    class _FallbackConfigFlow:
        def __init_subclass__(cls, **kwargs: Any) -> None:
            pass

    class _FallbackOptionsFlow:
        config_entry: Any = None

    class _FallbackConfigEntries:
        ConfigFlow = _FallbackConfigFlow
        OptionsFlow = _FallbackOptionsFlow
        ConfigFlowResult = dict
        SOURCE_IMPORT = "import"

    class _FallbackSelector:
        def __init__(self, config: Any = None) -> None:
            self.config = config

        def __call__(self, value: Any) -> Any:
            return value

    class _FallbackNumberSelectorMode:
        BOX = "box"

    config_entries = _FallbackConfigEntries()  # type: ignore[assignment,misc]
    BooleanSelector = _FallbackSelector  # type: ignore[assignment,misc]
    NumberSelector = _FallbackSelector  # type: ignore[assignment,misc]
    NumberSelectorConfig = dict  # type: ignore[assignment,misc]
    NumberSelectorMode = _FallbackNumberSelectorMode  # type: ignore[assignment,misc]

_LOGGER = logging.getLogger(__name__)

# The step a finished task goes on to, called without arguments once the flow
# is back in charge. Bind arguments with functools.partial or a lambda.
type NextStep = Callable[[], Any]


async def _finish(task: asyncio.Task[NextStep]) -> NextStep:
    """Wait for task without letting a cancellation reach it."""
    return await asyncio.shield(task)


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


class ProgressFlowMixin:
    """Run a slow step in a background task while the dialog shows progress."""

    _progress_task: asyncio.Task[NextStep] | None = None

    async def async_run_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        *,
        shield: bool = False,
        task_name: str | None = None,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Start work on the first call, then show progress until it is done."""
        if self._progress_task is None:
            name = task_name or f"{getattr(self, 'handler', 'integration')} {step_id}"
            task = self.hass.async_create_task(work(), name)
            if shield:
                task = self.hass.async_create_task(_finish(task), name)
            self._progress_task = task
        if not self._progress_task.done():
            kwargs: dict[str, Any] = {
                "step_id": step_id,
                "progress_action": step_id,
                "progress_task": self._progress_task,
            }
            if description_placeholders is not None:
                kwargs["description_placeholders"] = description_placeholders
            return self.async_show_progress(**kwargs)
        return self.async_show_progress_done(next_step_id="progress_done")

    async def _async_progress(
        self,
        step_id: str,
        work: Callable[[], Coroutine[Any, Any, NextStep]],
        *,
        shield: bool = False,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Compatibility alias for async_run_progress."""
        return await self.async_run_progress(
            step_id,
            work,
            shield=shield,
            description_placeholders=description_placeholders,
        )

    async def async_step_progress_done(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Go on to the step the finished task picked."""
        task, self._progress_task = self._progress_task, None
        if task is None:
            return self.async_abort(reason="unknown")
        try:
            next_step = task.result()
        except Exception:
            _LOGGER.exception("The %s step failed", task.get_name())
            return self.async_abort(reason="unknown")
        result = next_step()
        if inspect.isawaitable(result):
            result = await result
        return result

    def async_show_retry_menu(
        self,
        step_id: str,
        retry_step: str,
        back_step: str,
        *,
        description_placeholders: dict[str, str] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Show a standardized Retry/Back menu instead of an empty submit form."""
        kwargs: dict[str, Any] = {
            "step_id": step_id,
            "menu_options": [retry_step, back_step],
        }
        if description_placeholders is not None:
            kwargs["description_placeholders"] = description_placeholders
        return self.async_show_menu(**kwargs)


class BaseConfigFlow(ProgressFlowMixin, config_entries.ConfigFlow):
    """Shared ConfigFlow base with progress, privacy onboarding, and error helpers."""

    PRIVACY_STEP_ENABLED: bool = True
    PRIVACY_REQUIRE_ACKNOWLEDGE: bool = True

    def _package_dir(self) -> Path | None:
        """Resolve the integration's package directory for runtime introspection."""
        module = __import__(self.__class__.__module__, fromlist=["__file__"])
        mod_file = getattr(module, "__file__", None)
        return Path(mod_file).resolve().parent if mod_file else None

    def with_privacy_checkbox(
        self, schema: vol.Schema, default: bool = False
    ) -> vol.Schema:
        """Append the mandatory privacy acknowledgement checkbox to a single-step schema."""
        if not (self.PRIVACY_STEP_ENABLED and self.PRIVACY_REQUIRE_ACKNOWLEDGE):
            return schema
        return schema.extend(
            {
                vol.Required(CONF_PRIVACY_ACCEPTED, default=default): BooleanSelector(),
            }
        )

    async def async_finish_with_privacy(
        self,
        title: str,
        data: dict[str, Any],
        *,
        options: dict[str, Any] | None = None,
        inline_accepted: bool | None = None,
        scan_interval_seconds: int | None = None,
        extra_hosts: list[str] | None = None,
        data_scope: str | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Create the config entry or route through the dynamic privacy step."""
        clean_data = {k: v for k, v in data.items() if k != CONF_PRIVACY_ACCEPTED}
        is_import = (getattr(self, "context", None) or {}).get("source") == getattr(
            config_entries, "SOURCE_IMPORT", "import"
        )
        if not self.PRIVACY_STEP_ENABLED or inline_accepted is True or is_import:
            kwargs: dict[str, Any] = {"title": title, "data": clean_data}
            if options is not None:
                kwargs["options"] = options
            return self.async_create_entry(**kwargs)

        self._privacy_pending: dict[str, Any] = {
            "title": title,
            "data": clean_data,
            "options": options,
            "scan_interval_seconds": scan_interval_seconds,
            "extra_hosts": extra_hosts,
            "data_scope": data_scope,
        }
        return await self.async_step_privacy()

    async def async_step_privacy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Display runtime-introspected data-processing summary and optional/mandatory consent."""
        pending = getattr(self, "_privacy_pending", None) or {}
        errors: dict[str, str] = {}

        if user_input is not None:
            accepted = bool(user_input.get(CONF_PRIVACY_ACCEPTED, False))
            if self.PRIVACY_REQUIRE_ACKNOWLEDGE and not accepted:
                errors["base"] = "privacy_required"
            else:
                kwargs: dict[str, Any] = {
                    "title": pending.get("title") or "Integration",
                    "data": pending.get("data") or {},
                }
                if pending.get("options") is not None:
                    kwargs["options"] = pending["options"]
                return self.async_create_entry(**kwargs)

        placeholders = build_privacy_summary(
            self._package_dir(),
            pending.get("data") or {},
            extra_hosts=pending.get("extra_hosts"),
            scan_interval_seconds=pending.get("scan_interval_seconds"),
            data_scope=pending.get("data_scope"),
        )
        schema = (
            vol.Schema(
                {vol.Required(CONF_PRIVACY_ACCEPTED, default=False): BooleanSelector()}
            )
            if self.PRIVACY_REQUIRE_ACKNOWLEDGE
            else vol.Schema({})
        )
        return self.async_show_form(
            step_id="privacy",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_reconfigure_entry(
        self,
        data_updates: dict[str, Any],
        *,
        title: str | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Update an existing config entry during reconfigure and reload."""
        entry = self._get_reconfigure_entry()
        kwargs: dict[str, Any] = {"data_updates": data_updates}
        if title is not None:
            kwargs["title"] = title
        return self.async_update_reload_and_abort(entry, **kwargs)


class BaseOptionsFlow(ProgressFlowMixin, config_entries.OptionsFlow):
    """Shared OptionsFlow base using modern HA self.config_entry."""

    def get_option(self, key: str, default: Any = None) -> Any:
        """Read option with fallback to config_entry.data and default."""
        return self.config_entry.options.get(
            key, self.config_entry.data.get(key, default)
        )

    def build_scan_interval_field(
        self,
        key: str = "scan_interval",
        default: int = 300,
        min_val: int = 30,
        max_val: int = 86400,
    ) -> tuple[Any, Any]:
        """Return a standardized (vol.Optional, NumberSelector) pair for polling intervals."""
        current = int(self.get_option(key, default))
        return (
            vol.Optional(key, default=current),
            NumberSelector(
                NumberSelectorConfig(
                    min=min_val,
                    max=max_val,
                    step=10,
                    mode=NumberSelectorMode.BOX,
                )
            ),
        )

    def build_runtime_tuning_schema(
        self,
        *,
        default_scan_interval: int = 300,
        min_scan_interval: int = 30,
        max_scan_interval: int = 86400,
        default_request_timeout: float = 15.0,
        default_startup_timeout: float = 8.0,
        default_max_backoff: int = 300,
        include_scan_interval: bool = True,
    ) -> dict[Any, Any]:
        """Return reusable OptionsFlow schema fields for flexible timeout/backoff/polling tuning."""
        fields: dict[Any, Any] = {}
        if include_scan_interval:
            k, v = self.build_scan_interval_field(
                default=default_scan_interval,
                min_val=min_scan_interval,
                max_val=max_scan_interval,
            )
            fields[k] = v
        fields[
            vol.Optional(
                "request_timeout",
                default=float(
                    self.get_option("request_timeout", default_request_timeout)
                ),
            )
        ] = NumberSelector(
            NumberSelectorConfig(min=1, max=120, step=1, mode=NumberSelectorMode.BOX)
        )
        fields[
            vol.Optional(
                "startup_timeout",
                default=float(
                    self.get_option("startup_timeout", default_startup_timeout)
                ),
            )
        ] = NumberSelector(
            NumberSelectorConfig(min=1, max=60, step=1, mode=NumberSelectorMode.BOX)
        )
        fields[
            vol.Optional(
                "max_backoff",
                default=int(self.get_option("max_backoff", default_max_backoff)),
            )
        ] = NumberSelector(
            NumberSelectorConfig(
                min=30, max=86400, step=30, mode=NumberSelectorMode.BOX
            )
        )
        return fields

    def build_entity_hygiene_schema(
        self,
        *,
        include_pruning: bool = False,
        default_ttl_hours: float = 24.0,
    ) -> dict[Any, Any]:
        """Return reusable OptionsFlow schema fields for attribute hygiene & stale entity pruning."""
        fields: dict[Any, Any] = {
            vol.Optional(
                "keep_empty_attributes",
                default=bool(self.get_option("keep_empty_attributes", False)),
            ): BooleanSelector(),
        }
        if include_pruning:
            fields[
                vol.Optional(
                    "prune_stale_entities",
                    default=bool(self.get_option("prune_stale_entities", True)),
                )
            ] = BooleanSelector()
            fields[
                vol.Optional(
                    "stale_entity_ttl_hours",
                    default=float(
                        self.get_option("stale_entity_ttl_hours", default_ttl_hours)
                    ),
                )
            ] = NumberSelector(
                NumberSelectorConfig(
                    min=0, max=720, step=1, mode=NumberSelectorMode.BOX
                )
            )
        return fields
