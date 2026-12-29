# mypy: disable-error-code="attr-defined,unused-ignore,arg-type,return-value,no-redef"
"""Privacy & start-screen summary formatting for HA ConfigFlow introspection."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_TWO_PART_TLDS = frozenset({"co.uk", "org.uk", "com.au", "co.jp", "co.nz", "com.br"})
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
        "config_flow_privacy.py",
        "update_base.py",
        "demo_fixtures.py",
    }
)


def _get_intro() -> Any:
    if __package__:
        from . import config_flow_introspection as _mod
    else:
        import config_flow_introspection as _mod  # type: ignore[import-not-found]
    return _mod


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
            host = _get_intro()._extract_host(val)
            if host and host not in hosts:
                hosts.append(host)
    for h in extra_hosts or []:
        host = _get_intro()._extract_host(h)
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
    discovered = _get_intro().introspect_integration_package(package_dir)[
        "external_hosts"
    ]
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


def build_sentinel_status_hint(
    *, sentinel_installed: bool = False, lang: str = "en"
) -> str:
    """Return a concise status hint for optional HA Sentinel community reporting."""
    is_de = lang.lower().startswith("de")
    if sentinel_installed:
        return (
            "✅ **HA Sentinel erkannt:** Optionale Einstellungen unten werden automatisch mit deiner lokalen HA-Sentinel-Instanz synchronisiert."
            if is_de
            else "✅ **HA Sentinel detected:** Optional choices below sync automatically with your local HA Sentinel instance."
        )
    return (
        "ℹ️ **Optionaler Begleiter (`FaserF/ha-sentinel`):** Keine Diagnose- oder Nutzungsdaten verlassen Home Assistant, solange du unten nicht zustimmst **und** die optionale Open-Source-Integration [HA Sentinel](https://faserf.github.io/ha-sentinel/) via HACS installiert hast."
        if is_de
        else "ℹ️ **Optional Companion (`FaserF/ha-sentinel`):** Nothing leaves Home Assistant unless you opt in below **and** install the optional open-source [HA Sentinel](https://faserf.github.io/ha-sentinel/) integration via HACS."
    )


def build_ecosystem_companion_hint(
    companions: list[tuple[str, str]],
    *,
    store_url: str = "https://faserf.github.io/hassio-addons/store/",
    lang: str = "en",
) -> str:
    """Return a concise ConfigFlow hint linking paired FaserF apps/integrations."""
    if not companions:
        return ""
    is_de = lang.lower().startswith("de")
    links = " · ".join(f"[{label}]({url})" for label, url in companions)
    if is_de:
        return f"🌐 **FaserF-Ökosystem:** {links} · [Alle HA Apps & Integrationen]({store_url})"
    return f"🌐 **FaserF Ecosystem:** {links} · [All HA Apps & Integrations]({store_url})"


def build_privacy_summary(
    package_dir: Path | str | None,
    entry_data: dict[str, Any] | None = None,
    *,
    extra_hosts: list[str] | None = None,
    scan_interval_seconds: int | None = None,
    data_scope: str | None = None,
    sentinel_installed: bool = False,
    lang: str = "en",
) -> dict[str, str]:
    """Build a truthful, zero-maintenance privacy summary from integration code."""
    pkg = Path(package_dir) if package_dir is not None else None
    info = _get_intro().introspect_integration_package(pkg)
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
        "sentinel_status_hint": build_sentinel_status_hint(
            sentinel_installed=sentinel_installed, lang=lang
        ),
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
    if discovery_status:
        badge = f"🔌 {discovery_status}"
    elif iot.startswith("local"):
        badge = (
            "🏠 Lokal (kein Cloud-Zwang)" if is_de else "🏠 Local (no cloud required)"
        )
    elif iot == "calculated":
        badge = "🧮 Lokal berechnet" if is_de else "🧮 Local calculated"
    elif iot.startswith("cloud"):
        badge = "☁️ Cloud / API" if is_de else "☁️ Cloud / external API"
    else:
        badge = "✨ Bereit zur Einrichtung" if is_de else "✨ Ready for setup"
    lbl = (
        ("Externe APIs", "Aktualisierung", "Datenschutz")
        if is_de
        else ("External APIs", "Update cadence", "Privacy")
    )
    privacy_line = (
        "🔒 Keine Telemetrie ohne aktives Opt-in"
        if is_de
        else "🔒 Zero telemetry by default (opt-in only)"
    )
    summary["discovery_status"] = badge
    summary["start_banner"] = (
        f"**{summary['integration_name']}** · {badge}\n"
        f"- **{lbl[0]}:** {summary['external_apis']}\n"
        f"- **{lbl[1]}:** {summary['frequency']}\n"
        f"- **{lbl[2]}:** {privacy_line}"
    )
    return summary
