# mypy: disable-error-code="attr-defined"
from __future__ import annotations

from typing import Any


class UbusUciMixin:
    """UCI primitives through the rpcd `uci` object."""

    async def uci_get_all(self, config: str) -> dict[str, dict[str, Any]]:
        """Return every section of a UCI config by id; each holds its ".type"."""
        result = await self._call("uci", "get", {"config": config})
        return result.get("values", {})

    async def uci_add(
        self, config: str, section_type: str, values: dict[str, Any]
    ) -> str:
        """Add an anonymous section and return its id."""
        # Never replay anonymous adds after session/transport errors (would duplicate sections).
        result = await self._call(
            "uci",
            "add",
            {"config": config, "type": section_type, "values": values},
            retry=False,
        )
        return str(result["section"])

    async def uci_set(
        self, config: str, section_id: str, values: dict[str, Any]
    ) -> None:
        """Set options of a section."""
        await self._call(
            "uci", "set", {"config": config, "section": section_id, "values": values}
        )

    async def uci_delete(self, config: str, section_id: str) -> None:
        """Delete a section."""
        await self._call("uci", "delete", {"config": config, "section": section_id})

    async def uci_changes(self, config: str) -> list[Any]:
        """Return the staged, not yet committed changes of a config."""
        result = await self._call("uci", "changes", {"config": config})
        return result.get("changes", [])

    async def uci_commit(self, config: str) -> None:
        """Commit the staged changes of a config without switching rpcd sessions."""
        await self._call("uci", "commit", {"config": config}, retry=False)

    async def uci_revert(self, config: str) -> None:
        """Discard the staged changes of a config."""
        await self._call("uci", "revert", {"config": config})

    async def service_reload(self, name: str) -> None:
        """Reload an init.d service via file.exec so nonzero exit status is reported."""
        await self._run_checked(f"/etc/init.d/{name}", ["reload"])
        self._invalidate_slow_poll()
