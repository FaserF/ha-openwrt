
# mypy: disable-error-code="attr-defined"
"""Ubus USB device and top process parsing helpers."""

from __future__ import annotations

import logging

from ..base import ProcessInfo, SystemResources, UsbDevice

_LOGGER = logging.getLogger(__name__)


class UbusSystemExtraMixin:
    """Extra system resource helpers (USB devices, top processes) for UbusClient."""

    async def _fetch_usb_devices(self, resources: SystemResources) -> None:
        """Fetch connected USB devices using lsusb or sysfs."""
        try:
            # Try lsusb via file.exec if available (hardened provisioning usually allows it)
            res = await self._call(
                "file", "exec", {"command": "/usr/bin/lsusb", "params": ["-v"]}
            )
            if res and res.get("code") == 0:
                self._parse_lsusb_output(resources, res.get("stdout", ""))
                return

            # Fallback: simple lsusb
            res = await self._call("file", "exec", {"command": "/usr/bin/lsusb"})
            if res and res.get("code") == 0:
                for line in res.get("stdout", "").splitlines():
                    if not line.strip():
                        continue
                    parts = line.split(None, 6)
                    if len(parts) >= 6:
                        resources.usb_devices.append(
                            UsbDevice(
                                id=f"{parts[1]}:{parts[3].strip(':')}",
                                vendor_id=parts[5].split(":")[0],
                                product_id=parts[5].split(":")[1],
                                product=parts[6] if len(parts) > 6 else "",
                            )
                        )
        except Exception as err:
            _LOGGER.debug("_fetch_usb_devices failed: %s", err or type(err).__name__)

    def _parse_lsusb_output(self, resources: SystemResources, stdout: str) -> None:
        """Parse verbose lsusb output."""
        current_dev = None
        for line in stdout.splitlines():
            line = line.strip()
            if line.startswith("Bus "):
                parts = line.split()
                if len(parts) >= 4:
                    current_dev = UsbDevice(id=f"{parts[1]}:{parts[3].strip(':')}")
                    resources.usb_devices.append(current_dev)
                    if len(parts) >= 6:
                        ids = parts[5].split(":")
                        if len(ids) == 2:
                            current_dev.vendor_id = ids[0]
                            current_dev.product_id = ids[1]
            elif current_dev:
                if "iManufacturer" in line:
                    current_dev.manufacturer = line.split(None, 2)[-1]
                elif "iProduct" in line:
                    current_dev.product = line.split(None, 2)[-1]
                elif "iSerial" in line:
                    current_dev.serial = line.split(None, 2)[-1]
                elif "bDeviceClass" in line:
                    current_dev.class_name = line.split(None, 2)[-1]

    async def _fetch_top_processes(self, resources: SystemResources) -> None:
        """Fetch top CPU-consuming processes."""
        try:
            # We use top -n 1 -b to get a single batch output
            stdout = await self.execute_command("top -n 1 -b 2>/dev/null")
            if not stdout:
                return

            self._parse_top_output(resources, stdout)
        except Exception as err:
            _LOGGER.debug("_fetch_top_processes failed: %s", err or type(err).__name__)

    def _parse_top_output(self, resources: SystemResources, stdout: str) -> None:
        """Parse busybox top output."""
        lines = stdout.splitlines()
        # Find the header line
        header_idx = -1
        for i, line in enumerate(lines):
            if "PID" in line and "COMMAND" in line:
                header_idx = i
                break

        if header_idx == -1 or header_idx + 1 >= len(lines):
            return

        # Busybox top columns: PID  PPID USER     STAT   VSZ %VSZ %CPU COMMAND
        # Some versions might differ. We try to be flexible.
        header = lines[header_idx].split()
        try:
            pid_idx = header.index("PID")
            user_idx = header.index("USER")
            vsz_idx = next(
                (
                    i
                    for col in ("VSZ", "RSS", "VSS")
                    if col in header and (i := header.index(col)) >= 0
                ),
                None,
            )
            if vsz_idx is None:
                return
            cpu_idx = header.index("%CPU")
            cmd_idx = header.index("COMMAND")
        except ValueError:
            return

        for line in lines[header_idx + 1 :]:
            parts = line.split()
            if len(parts) <= max(pid_idx, user_idx, vsz_idx, cpu_idx, cmd_idx):
                continue

            try:
                resources.top_processes.append(
                    ProcessInfo(
                        pid=int(parts[pid_idx]),
                        user=parts[user_idx],
                        vsz=(
                            int(parts[vsz_idx].rstrip("mGk"))
                            if parts[vsz_idx].rstrip("mGk").isdigit()
                            else 0
                        ),
                        cpu_usage=float(parts[cpu_idx].rstrip("%")),
                        command=" ".join(parts[cmd_idx:]),
                    )
                )
            except (ValueError, IndexError):
                continue

            # Only keep top 10
            if len(resources.top_processes) >= 10:
                break
