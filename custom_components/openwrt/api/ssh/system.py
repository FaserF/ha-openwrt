# mypy: disable-error-code="attr-defined"
from __future__ import annotations

import asyncio
import json
import logging
import shlex

from ..base import (
    DeviceInfo,
    ProcessInfo,
    SystemResources,
    UsbDevice,
)
from .system_diagnostics import SshSystemDiagnosticsMixin

_LOGGER = logging.getLogger(__name__)


class SshSystemMixin(SshSystemDiagnosticsMixin):
    """System methods for SshClient."""

    async def get_device_info(self) -> DeviceInfo:
        """Get device information."""
        info = DeviceInfo()

        board_json = await self._exec(
            "ubus call system board 2>/dev/null || cat /etc/board.json 2>/dev/null",
        )
        if board_json and board_json.strip() and board_json.strip().startswith("{"):
            try:
                data = json.loads(board_json)
                info.hostname = data.get("hostname", "")
                model = data.get("model")
                if isinstance(model, dict):
                    info.model = str(model.get("name", model.get("id", info.model)))
                else:
                    info.model = str(model or data.get("board_name", ""))
                info.board_name = data.get("board_name", "")
                if not info.board_name and isinstance(model, dict):
                    info.board_name = model.get("id", "")
                info.kernel_version = data.get("kernel", "")
                info.architecture = data.get("system", "")
                release = data.get("release", {})
                info.release_distribution = release.get("distribution", "OpenWrt")
                info.release_version = release.get("version", "")
                info.release_revision = release.get("revision", "")
                info.target = release.get("target", "")
                info.firmware_version = (
                    f"{info.release_version} ({info.release_revision})"
                )
            except json.JSONDecodeError:
                _LOGGER.debug("Failed to parse board info JSON via SSH")

        if not info.model:
            try:
                # Fallback 1: /tmp/sysinfo/model (Standard OpenWrt)
                model_str = await self._exec("cat /tmp/sysinfo/model 2>/dev/null")
                if model_str:
                    info.model = model_str.strip()

                # Fallback 2: /etc/model (Xiaomi/Custom)
                if not info.model:
                    model_str = await self._exec("cat /etc/model 2>/dev/null")
                    if model_str:
                        info.model = model_str.strip()

                # Fallback for board_name
                if not info.board_name:
                    board_str = await self._exec(
                        "cat /tmp/sysinfo/board_name 2>/dev/null"
                    )
                    if board_str:
                        info.board_name = board_str.strip()
            except Exception as err:
                _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        if not info.hostname:
            try:
                # Fallback 1: Direct kernel hostname access
                host_str = await self._exec("cat /proc/sys/kernel/hostname 2>/dev/null")
                if host_str and host_str.strip() not in ["", "localhost"]:
                    info.hostname = host_str.strip()

                # Fallback 2: UCI system hostname
                if not info.hostname:
                    host_str = await self._exec(
                        "uci get system.@system[0].hostname 2>/dev/null"
                    )
                    if host_str:
                        info.hostname = host_str.strip()

                # Fallback 3: Standard hostname command
                if not info.hostname:
                    host_str = await self._exec("hostname 2>/dev/null")
                    if host_str and host_str.strip() not in ["", "localhost"]:
                        info.hostname = host_str.strip()
            except Exception as err:
                _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        if not info.hostname:
            try:
                # Fallback 2: UCI
                info.hostname = (
                    await self._exec("uci get system.@system[0].hostname 2>/dev/null")
                ).strip()
            except Exception as err:
                _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        if not info.release_version:
            try:
                release_str = await self._exec("cat /etc/openwrt_release")
                for line in release_str.strip().split("\n"):
                    if "DISTRIB_RELEASE" in line:
                        info.release_version = line.split("=")[1].strip().strip("'\"")
                    elif "DISTRIB_REVISION" in line:
                        info.release_revision = line.split("=")[1].strip().strip("'\"")
                    elif "DISTRIB_TARGET" in line:
                        info.target = line.split("=")[1].strip().strip("'\"")
                    elif "DISTRIB_ARCH" in line:
                        info.architecture = line.split("=")[1].strip().strip("'\"")
                info.firmware_version = (
                    f"{info.release_version} ({info.release_revision})"
                )
            except Exception as err:
                _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        # Get MAC address from primary interface more robustly
        try:
            # Try to get the MAC for br-lan FIRST as it's the primary LAN identity
            mac_out = await self._exec(
                "if [ -f /sys/class/net/br-lan/address ]; then cat /sys/class/net/br-lan/address; "
                "elif [ -f /sys/class/net/lan/address ]; then cat /sys/class/net/lan/address; "
                "elif [ -f /sys/class/net/eth0/address ]; then cat /sys/class/net/eth0/address; "
                "else cat /sys/class/net/*/address | grep -v '00:00:00:00:00:00' | head -n 1; fi",
            )
            if mac_out and isinstance(mac_out, str) and ":" in mac_out:
                info.mac_address = mac_out.strip().lower()
        except Exception as err:
            _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        # If MAC is still missing, try a different approach (ifconfig/ip)
        if not info.mac_address:
            try:
                ip_addr_out = await self._exec(
                    "ip addr show br-lan || ip addr show lan || ip addr show eth0",
                )
                if isinstance(ip_addr_out, str) and "link/ether" in ip_addr_out:
                    mac = ip_addr_out.split("link/ether")[1].strip().split()[0]
                    info.mac_address = mac.lower()
            except Exception as err:
                _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        try:
            uptime_str = await self._exec("cat /proc/uptime")
            info.uptime = int(float(uptime_str.strip().split()[0]))
        except Exception as err:
            _LOGGER.debug("get_device_info failed: %s", err or type(err).__name__)

        return info

    async def get_system_resources(self) -> SystemResources:
        """Get system resource usage."""
        resources = SystemResources()

        # Fetch basic system stats in parallel
        cmds = [
            "cat /proc/meminfo",
            "cat /proc/loadavg",
            "cat /proc/uptime",
            "cat /proc/stat",
            "df -Pk 2>/dev/null",
        ]

        results = await asyncio.gather(
            *[self._exec(cmd) for cmd in cmds],
            return_exceptions=True,
        )

        # 1. Memory
        meminfo = results[0]
        if isinstance(meminfo, str) and meminfo:
            for line in meminfo.strip().split("\n"):
                parts = line.split()
                if len(parts) >= 2:
                    key = parts[0].rstrip(":")
                    val = int(parts[1]) * 1024
                    if key == "MemTotal":
                        resources.memory_total = val
                    elif key == "MemFree":
                        resources.memory_free = val
                    elif key == "Buffers":
                        resources.memory_buffered = val
                    elif key == "Cached":
                        resources.memory_cached = val
                    elif key == "MemAvailable":
                        resources.memory_available = val

            # Calculate available if not present
            if resources.memory_available == 0:
                resources.memory_available = (
                    resources.memory_free
                    + resources.memory_buffered
                    + resources.memory_cached
                )

            if resources.memory_total > 0:
                resources.memory_available_percent = round(
                    (resources.memory_available / resources.memory_total) * 100.0, 1
                )
                resources.memory_used = (
                    resources.memory_total - resources.memory_available
                )
                resources.memory_used_percent = round(
                    (resources.memory_used / resources.memory_total) * 100.0, 1
                )
            resources.swap_used = resources.swap_total - resources.swap_free

        # 2. Load
        loadavg = results[1]
        if isinstance(loadavg, str) and loadavg:
            parts = loadavg.strip().split()
            if len(parts) >= 3:
                resources.load_1min = float(parts[0])
                resources.load_5min = float(parts[1])
                resources.load_15min = float(parts[2])
            if len(parts) >= 4:
                resources.processes = (
                    int(parts[3].split("/")[1]) if "/" in parts[3] else 0
                )

        # 3. Uptime
        uptime_str = results[2]
        if isinstance(uptime_str, str) and uptime_str:
            resources.uptime = int(float(uptime_str.strip().split()[0]))

        # 4. CPU usage from /proc/stat
        proc_stat = results[3]
        if isinstance(proc_stat, str) and proc_stat:
            resources.cpu_usage = self._calculate_cpu_usage(proc_stat)

        # 5. Storage
        df_output = results[4]
        if isinstance(df_output, str) and df_output:
            from ..base import StorageUsage

            try:
                lines = df_output.strip().split("\n")
                if len(lines) > 1:
                    for line in lines[1:]:
                        parts = line.split()
                        if len(parts) >= 6:
                            try:
                                usage = StorageUsage(
                                    device=parts[0],
                                    total=int(parts[1]) * 1024,
                                    used=int(parts[2]) * 1024,
                                    free=int(parts[3]) * 1024,
                                    percent=float(parts[4].rstrip("%")),
                                    mount_point=parts[5],
                                )
                                resources.storage.append(usage)

                                # Update legacy fields for compatibility
                                if usage.mount_point in ("/", "/overlay"):
                                    if (
                                        usage.mount_point == "/overlay"
                                        or resources.filesystem_total == 0
                                    ):
                                        resources.filesystem_total = usage.total
                                        resources.filesystem_used = usage.used
                                        resources.filesystem_free = usage.free
                            except (
                                ValueError,
                                IndexError,
                            ):
                                continue
            except Exception as err:
                _LOGGER.debug("get_system_resources failed: %s", err or type(err).__name__)

        # Memory fallback if needed (e.g. if /proc/meminfo was missing or empty)
        if resources.memory_total == 0:
            try:
                stdout = await self._exec("ubus call system info 2>/dev/null")
                if stdout and stdout.startswith("{"):
                    data = json.loads(stdout)
                    mem = data.get("memory", {})
                    resources.memory_total = mem.get("total", 0)
                    resources.memory_free = mem.get("free", 0)
                    resources.memory_cached = mem.get("cached", 0)
                    resources.memory_buffered = mem.get("buffered", 0)
                    resources.memory_used = (
                        resources.memory_total
                        - resources.memory_free
                        - resources.memory_cached
                        - resources.memory_buffered
                    )
            except Exception as err:
                _LOGGER.debug("get_system_resources failed: %s", err or type(err).__name__)

        # 5. CPU Frequency
        try:
            freq = await self._exec(
                "cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>/dev/null"
            )
            if freq and freq.strip().isdigit():
                resources.cpu_frequency = int(freq.strip()) / 1000.0
        except Exception as err:
            _LOGGER.debug("get_system_resources failed: %s", err or type(err).__name__)

        # 6. Dynamic Thermal Zones
        await self._fetch_dynamic_thermals_ssh(resources)

        # 7. USB Device Discovery
        await self._fetch_usb_devices_ssh(resources)

        # 8. Top Processes Discovery
        await self._fetch_top_processes_ssh(resources)

        return resources

    async def _fetch_dynamic_thermals_ssh(self, resources: SystemResources) -> None:
        """Fetch thermal zones dynamically via SSH."""
        try:
            # Find all thermal zones
            zones_output = await self._exec(
                "ls -d /sys/class/thermal/thermal_zone* 2>/dev/null"
            )
            if zones_output:
                for zone_path in zones_output.strip().split():
                    zone_name = zone_path.split("/")[-1]
                    try:
                        temp_str = await self._exec(
                            f"cat {shlex.quote(f'{zone_path}/temp')} 2>/dev/null"
                        )
                        if temp_str and temp_str.strip().isdigit():
                            temp_val = int(temp_str.strip())
                            # Handle mC vs C
                            val = (
                                temp_val / 1000.0
                                if temp_val > 1000
                                else float(temp_val)
                            )
                            resources.temperatures[zone_name] = val
                            if (
                                resources.temperature is None
                                or zone_name == "thermal_zone0"
                            ):
                                resources.temperature = val
                    except Exception:
                        continue

            # Fallback for hwmon
            if not resources.temperatures:
                hwmon_temp = await self._exec(
                    "cat /sys/class/hwmon/hwmon0/temp1_input 2>/dev/null"
                )
                if hwmon_temp and hwmon_temp.strip().isdigit():
                    val = int(hwmon_temp.strip()) / 1000.0
                    # Some Wi-Fi chips without a sensor always read 0
                    if not 0 < val < 150:
                        return
                    resources.temperature = val
                    resources.temperatures["hwmon0"] = val
        except Exception as err:
            _LOGGER.debug("_fetch_dynamic_thermals_ssh failed: %s", err or type(err).__name__)

    async def _fetch_usb_devices_ssh(self, resources: SystemResources) -> None:
        """Fetch connected USB devices via SSH."""
        try:
            # Try verbose lsusb
            stdout = await self._exec("lsusb -v 2>/dev/null")
            if stdout:
                self._parse_lsusb_output(resources, stdout)
                return

            # Simple lsusb fallback
            stdout = await self._exec("lsusb 2>/dev/null")
            if stdout:
                for line in stdout.splitlines():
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
            _LOGGER.debug("_fetch_usb_devices_ssh failed: %s", err or type(err).__name__)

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

    async def _fetch_top_processes_ssh(self, resources: SystemResources) -> None:
        """Fetch top CPU-consuming processes via SSH."""
        try:
            stdout = await self._exec("top -n 1 -b 2>/dev/null")
            if not stdout:
                return
            self._parse_top_output_ssh(resources, stdout)
        except Exception as err:
            _LOGGER.debug("_fetch_top_processes_ssh failed: %s", err or type(err).__name__)

    def _parse_top_output_ssh(self, resources: SystemResources, stdout: str) -> None:
        """Parse busybox top output from SSH."""
        lines = stdout.splitlines()
        header_idx = -1
        for i, line in enumerate(lines):
            if "PID" in line and "COMMAND" in line:
                header_idx = i
                break

        if header_idx == -1 or header_idx + 1 >= len(lines):
            return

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

            if len(resources.top_processes) >= 10:
                break
