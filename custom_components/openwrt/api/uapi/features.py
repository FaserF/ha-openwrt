# mypy: disable-error-code="attr-defined"
"""Firewall, SQM, MWAN3, and optional feature methods for UapiClient."""

from __future__ import annotations

import logging
from typing import Any

from ..models import (
    FirewallRedirect,
    FirewallRule,
    MwanPolicy,
    MwanStatus,
    NlbwmonTraffic,
    SqmStatus,
)

_LOGGER = logging.getLogger(__name__)


class UapiFeaturesMixin:
    """Firewall, SQM, MWAN3, and optional feature methods for UapiClient."""

    async def get_firewall_rules(self) -> list[FirewallRule]:
        """Get firewall rules from /firewall/rules."""
        data = await self._request_optional("GET", "/firewall/rules")
        if not isinstance(data, list):
            return []
        rules: list[FirewallRule] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            rule_id = str(item.get("id") or "")
            if not rule_id:
                continue
            match = item.get("match") or {}
            rules.append(
                FirewallRule(
                    section_id=rule_id,
                    name=str(item.get("name") or rule_id),
                    enabled=bool(item.get("enabled", True)),
                    src=str(match.get("src_zone") or item.get("src") or ""),
                    dest=str(match.get("dest_zone") or item.get("dest") or ""),
                    target=str(item.get("target") or ""),
                )
            )
        return rules

    async def set_firewall_rule_enabled(self, section_id: str, enabled: bool) -> bool:
        """Enable or disable a firewall rule via PATCH /firewall/rules/{id}."""
        res = await self._request_optional(
            "PATCH",
            f"/firewall/rules/{section_id}",
            json_data={"enabled": enabled},
        )
        return res is not None

    async def get_firewall_redirects(self) -> list[FirewallRedirect]:
        """Get firewall redirects from /firewall/redirects."""
        data = await self._request_optional("GET", "/firewall/redirects")
        if not isinstance(data, list):
            return []
        redirects: list[FirewallRedirect] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            red_id = str(item.get("id") or "")
            if not red_id:
                continue
            match = item.get("match") or {}
            proto_raw = match.get("proto") or item.get("proto") or ""
            if isinstance(proto_raw, list):
                protocol = ", ".join(str(p) for p in proto_raw if p)
            else:
                protocol = str(proto_raw)
            redirects.append(
                FirewallRedirect(
                    section_id=red_id,
                    name=str(item.get("name") or red_id),
                    enabled=bool(item.get("enabled", True)),
                    external_port=str(
                        match.get("src_dport") or item.get("src_dport") or ""
                    ),
                    target_ip=str(match.get("dest_ip") or item.get("dest_ip") or ""),
                    target_port=str(
                        match.get("dest_port") or item.get("dest_port") or ""
                    ),
                    protocol=protocol,
                )
            )
        return redirects

    async def set_firewall_redirect_enabled(
        self, section_id: str, enabled: bool
    ) -> bool:
        """Enable or disable a firewall redirect via PATCH /firewall/redirects/{id}."""
        res = await self._request_optional(
            "PATCH",
            f"/firewall/redirects/{section_id}",
            json_data={"enabled": enabled},
        )
        return res is not None

    async def get_sqm_status(self) -> list[SqmStatus]:
        """Get SQM queue configurations from /sqm/queues."""
        data = await self._request_optional("GET", "/sqm/queues")
        if not isinstance(data, list):
            return []
        queues: list[SqmStatus] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            q_id = str(item.get("id") or "")
            if not q_id:
                continue
            queues.append(
                SqmStatus(
                    section_id=q_id,
                    name=str(item.get("interface") or q_id),
                    interface=str(item.get("interface") or ""),
                    enabled=bool(item.get("enabled", False)),
                    download=int(item.get("download") or 0),
                    upload=int(item.get("upload") or 0),
                    qdisc=str(item.get("qdisc") or ""),
                    script=str(item.get("script") or ""),
                )
            )
        return queues

    async def set_sqm_config(self, section_id: str, **kwargs: Any) -> bool:
        """Update SQM queue settings via PATCH /sqm/queues/{id}."""
        payload: dict[str, Any] = {}
        for key in ("enabled", "download", "upload", "qdisc", "script"):
            if key in kwargs and kwargs[key] is not None:
                payload[key] = kwargs[key]
        if not payload:
            return False
        res = await self._request_optional(
            "PATCH",
            f"/sqm/queues/{section_id}",
            json_data=payload,
        )
        return res is not None

    async def get_mwan_status(self) -> tuple[list[MwanStatus], list[MwanPolicy]]:
        """Get MWAN3 interface status from /mwan3/interfaces."""
        data = await self._request_optional("GET", "/mwan3/interfaces")
        if not isinstance(data, list):
            return [], []
        statuses: list[MwanStatus] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name = str(item.get("id") or "")
            if not name:
                continue
            runtime = item.get("runtime") or {}
            statuses.append(
                MwanStatus(
                    interface_name=name,
                    status=str(
                        runtime.get("status")
                        or ("online" if item.get("enabled") else "disabled")
                    ),
                    enabled=bool(item.get("enabled", False)),
                    uptime=int(runtime.get("uptime") or 0),
                )
            )
        return statuses, []

    async def get_nlbwmon_data(self) -> dict[str, NlbwmonTraffic]:
        """uapi does not expose nlbwmon traffic data."""
        return {}
