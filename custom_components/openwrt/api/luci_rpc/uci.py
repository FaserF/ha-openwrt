# mypy: disable-error-code="attr-defined"
from __future__ import annotations

from typing import Any

from .exceptions import LuciRpcError


class LuciRpcUciMixin:
    """UCI primitives through the LuCI RPC `uci` endpoint."""

    async def _uci_call(self, method: str, params: list[Any]) -> Any:
        """Call a uci method; the endpoint answers false or nothing when it fails."""
        result = await self._rpc_call("uci", method, params)
        if not result:
            msg = f"uci {method} failed on {self.host}"
            raise LuciRpcError(msg)
        return result

    async def uci_get_all(self, config: str) -> dict[str, dict[str, Any]]:
        """Return every section of a UCI config by id; each holds its ".type"."""
        result = await self._uci_call("get_all", [config])
        if not isinstance(result, dict):
            msg = f"Unexpected uci get_all answer for {config} on {self.host}"
            raise LuciRpcError(msg)
        return result

    async def uci_add(
        self, config: str, section_type: str, values: dict[str, Any]
    ) -> str:
        """Add an anonymous section and return its id."""
        # Never replay anonymous adds after transport/session errors (would duplicate sections).
        result = await self._rpc_call("uci", "add", [config, section_type], retry=False)
        if not result:
            msg = f"uci add failed on {self.host}"
            raise LuciRpcError(msg)
        section = str(result)
        await self.uci_set(config, section, values)
        return section

    async def uci_set(
        self, config: str, section_id: str, values: dict[str, Any]
    ) -> None:
        """Set options of a section, one call each."""
        for option, value in values.items():
            await self._uci_call("set", [config, section_id, option, value])

    async def uci_delete(self, config: str, section_id: str) -> None:
        """Delete a section."""
        await self._uci_call("delete", [config, section_id])

    async def uci_changes(self, config: str) -> list[Any]:
        """Return the staged, not yet committed changes of a config."""
        # An empty answer is a valid "no changes", unlike the false of _uci_call.
        result = await self._rpc_call("uci", "changes", [config])
        if result is None:
            msg = f"uci changes failed on {self.host}"
            raise LuciRpcError(msg)
        # LuCI answers a list, or a dict of lists keyed by config
        changes = result.get(config, []) if isinstance(result, dict) else result
        return list(changes)

    async def uci_commit(self, config: str) -> None:
        """Commit the staged changes of a config."""
        await self._uci_call("commit", [config])

    async def uci_revert(self, config: str) -> None:
        """Discard the staged changes of a config."""
        await self._uci_call("revert", [config])
