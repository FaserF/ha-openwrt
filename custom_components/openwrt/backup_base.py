# mypy: ignore-errors
"""Unified backup storage, retention pruning, and event helpers for FaserF HA integrations."""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

CONF_AUTO_BACKUP = "auto_backup"
CONF_BACKUP_RETENTION_DAYS = "backup_retention_days"
DEFAULT_AUTO_BACKUP = True
DEFAULT_BACKUP_RETENTION_DAYS = 30
SERVICE_CREATE_BACKUP = "create_backup"
EVENT_BACKUP_CREATED = "faserf_backup_created"

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

BACKUP_TRANSLATIONS: dict[str, dict[str, Any]] = {
    "en": {
        "options": {
            "step": {
                "init": {
                    "data": {
                        CONF_AUTO_BACKUP: "Automatic Backup before Update",
                        CONF_BACKUP_RETENTION_DAYS: "Backup retention period (days)",
                    },
                    "data_description": {
                        CONF_AUTO_BACKUP: "Saves a local backup under /config/backups before applying an update.",
                        CONF_BACKUP_RETENTION_DAYS: "Number of days to keep local backups before pruning older files.",
                    },
                }
            }
        },
        "services": {
            SERVICE_CREATE_BACKUP: {
                "name": "Create Backup",
                "description": "Create a configuration or state backup archive under /config/backups.",
            }
        },
    },
    "de": {
        "options": {
            "step": {
                "init": {
                    "data": {
                        CONF_AUTO_BACKUP: "Automatisches Backup vor Update",
                        CONF_BACKUP_RETENTION_DAYS: "Backup-Vorhaltezeit (Tage)",
                    },
                    "data_description": {
                        CONF_AUTO_BACKUP: "Speichert vor einem Update ein lokales Backup unter /config/backups.",
                        CONF_BACKUP_RETENTION_DAYS: "Anzahl Tage, wie lange lokale Backups aufbewahrt werden.",
                    },
                }
            }
        },
        "services": {
            SERVICE_CREATE_BACKUP: {
                "name": "Backup erstellen",
                "description": "Erstellt ein Konfigurations- oder Zustands-Backup unter /config/backups.",
            }
        },
    },
}


def sanitize_backup_stem(value: str, fallback: str = "backup") -> str:
    """Return a filesystem-safe backup filename stem."""
    cleaned = _SAFE_NAME_RE.sub("_", str(value or "").strip()).strip("._-")
    return cleaned[:80] or fallback


def resolve_backup_dir(hass: Any, domain: str) -> Path:
    """Resolve <config_dir>/backups/<domain> safely."""
    safe_domain = sanitize_backup_stem(domain, fallback="integration")
    cfg = getattr(hass, "config", None)
    path_fn = getattr(cfg, "path", None)
    if callable(path_fn):
        candidate = path_fn("backups", safe_domain)
        if isinstance(candidate, (str, Path)):
            return Path(candidate)
    raw_dir = getattr(cfg, "config_dir", None)
    base = Path(str(raw_dir)) if raw_dir else Path(".")
    return base / "backups" / safe_domain


def prune_backup_dir_sync(
    backup_dir: Path,
    retention_days: int,
    *,
    keep_latest: int = 1,
) -> list[str]:
    """Delete backup files older than retention_days while keeping keep_latest newest."""
    if retention_days <= 0 or not backup_dir.is_dir():
        return []
    files = sorted(
        (p for p in backup_dir.iterdir() if p.is_file() and not p.name.endswith(".tmp")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    cutoff = time.time() - (retention_days * 86400)
    removed: list[str] = []
    for idx, fpath in enumerate(files):
        if idx < max(0, keep_latest):
            continue
        try:
            if fpath.stat().st_mtime < cutoff:
                fpath.unlink(missing_ok=True)
                removed.append(fpath.name)
        except OSError as exc:
            _LOGGER.debug("Failed pruning old backup %s: %s", fpath, exc)
    return removed


def _write_backup_sync(
    backup_dir: Path,
    filename: str,
    raw_bytes: bytes,
    retention_days: int,
) -> tuple[Path, str, list[str]]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / filename
    tmp_path = backup_dir / f".{filename}.tmp"
    tmp_path.write_bytes(raw_bytes)
    tmp_path.replace(target)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    pruned = prune_backup_dir_sync(backup_dir, retention_days, keep_latest=1)
    return target, digest, pruned


def fire_backup_created_event(hass: Any, event_data: dict[str, Any]) -> None:
    """Emit EVENT_BACKUP_CREATED on the Home Assistant event bus (best-effort)."""
    bus = getattr(hass, "bus", None)
    if bus is None:
        return
    fire_fn = getattr(bus, "async_fire", None)
    if callable(fire_fn):
        try:
            fire_fn(EVENT_BACKUP_CREATED, event_data)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.debug("Could not emit %s event: %s", EVENT_BACKUP_CREATED, exc)


async def async_write_backup_file(
    hass: Any,
    domain: str,
    stem: str,
    payload: bytes | str | dict[str, Any] | list[Any],
    *,
    extension: str = "json",
    retention_days: int = DEFAULT_BACKUP_RETENTION_DAYS,
    pre_update: bool = False,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically persist a backup file under /config/backups/<domain>/ and emit event."""
    if isinstance(payload, (dict, list)):
        raw_bytes = json.dumps(payload, indent=2, sort_keys=True, default=str).encode("utf-8")
    elif isinstance(payload, str):
        raw_bytes = payload.encode("utf-8")
    else:
        raw_bytes = bytes(payload)

    now = datetime.now(UTC)
    ts = now.strftime("%Y%m%d-%H%M%S")
    ext = sanitize_backup_stem(extension.lstrip("."), fallback="bin")
    safe_stem = sanitize_backup_stem(stem, fallback=domain)
    filename = f"{safe_stem}-{ts}.{ext}"
    backup_dir = resolve_backup_dir(hass, domain)

    if hasattr(hass, "async_add_executor_job"):
        maybe = hass.async_add_executor_job(
            _write_backup_sync, backup_dir, filename, raw_bytes, int(retention_days)
        )
        target, digest, pruned = await maybe if inspect.isawaitable(maybe) else maybe
    else:
        target, digest, pruned = _write_backup_sync(
            backup_dir, filename, raw_bytes, int(retention_days)
        )

    info: dict[str, Any] = {
        "domain": domain,
        "filename": filename,
        "relative_path": f"backups/{sanitize_backup_stem(domain)}/{filename}",
        "path": str(target),
        "size_bytes": len(raw_bytes),
        "sha256": digest,
        "created_at": now.isoformat(),
        "pre_update": bool(pre_update),
        "retention_days": int(retention_days),
        "pruned": pruned,
        "cloud_native": False,
        "metadata": dict(metadata or {}),
    }
    fire_backup_created_event(hass, info)
    return info


def archive_directory_to_zip_sync(src_dir: Path, dst_zip: Path, *, prefix: str = "") -> tuple[int, str]:
    """Create a deterministic zip snapshot of src_dir at dst_zip and return (size, sha256)."""
    dst_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = dst_zip.with_suffix(dst_zip.suffix + ".tmp")
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(src_dir.rglob("*")):
            if not item.is_file() or "__pycache__" in item.parts or item.suffix == ".pyc":
                continue
            rel = item.relative_to(src_dir).as_posix()
            arcname = f"{prefix.strip('/')}/{rel}" if prefix.strip("/") else rel
            zf.write(item, arcname)
    tmp_zip.replace(dst_zip)
    raw = dst_zip.read_bytes()
    return len(raw), hashlib.sha256(raw).hexdigest()


def build_backup_options_schema(cfg: dict[str, Any]) -> dict[Any, Any]:
    """Return voluptuous schema fields for unified auto_backup & retention options."""
    try:
        import voluptuous as vol
        from homeassistant.helpers import config_validation as cv
    except ImportError:
        return {}
    return {
        vol.Optional(
            CONF_AUTO_BACKUP,
            default=bool(cfg.get(CONF_AUTO_BACKUP, DEFAULT_AUTO_BACKUP)),
        ): cv.boolean,
        vol.Optional(
            CONF_BACKUP_RETENTION_DAYS,
            default=int(cfg.get(CONF_BACKUP_RETENTION_DAYS, DEFAULT_BACKUP_RETENTION_DAYS)),
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=365)),
    }


__all__ = [
    "BACKUP_TRANSLATIONS",
    "CONF_AUTO_BACKUP",
    "CONF_BACKUP_RETENTION_DAYS",
    "DEFAULT_AUTO_BACKUP",
    "DEFAULT_BACKUP_RETENTION_DAYS",
    "EVENT_BACKUP_CREATED",
    "SERVICE_CREATE_BACKUP",
    "archive_directory_to_zip_sync",
    "async_write_backup_file",
    "build_backup_options_schema",
    "fire_backup_created_event",
    "prune_backup_dir_sync",
    "resolve_backup_dir",
    "sanitize_backup_stem",
]
