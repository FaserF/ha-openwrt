"""Test the OpenWrt SSH API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.provisioning import build_provision_script
from custom_components.openwrt.api.ssh import (
    SshAuthError,
    SshClient,
    SshConnectionError,
    SshError,
)


@pytest.fixture
def ssh_client() -> SshClient:
    """Fixture for SSH client."""
    return SshClient(
        MagicMock(),
        MagicMock(),
        host="192.168.1.1",
        username="root",
        password="password",
    )


@pytest.mark.asyncio
async def test_ssh_connect_success(ssh_client: SshClient):
    """Test successful SSH connection."""
    with patch("paramiko.SSHClient") as mock_ssh:
        await ssh_client.connect()

        assert ssh_client.connected is True
        mock_ssh.return_value.connect.assert_called_once()


@pytest.mark.asyncio
async def test_ssh_connect_auth_error(ssh_client: SshClient):
    """Test SSH auth error."""
    import paramiko

    with patch("paramiko.SSHClient") as mock_ssh:
        mock_ssh.return_value.connect.side_effect = paramiko.AuthenticationException(
            "Auth Failed",
        )

        with pytest.raises(SshAuthError):
            await ssh_client.connect()


@pytest.mark.asyncio
async def test_ssh_connect_dropbear_down_is_not_auth_error(ssh_client: SshClient):
    """What paramiko raises while dropbear is stopped must not ask for a password."""
    with patch("paramiko.SSHClient") as mock_ssh:
        # paramiko's NoValidConnectionsError, an OSError, as the router answered
        mock_ssh.return_value.connect.side_effect = OSError(
            None, "Unable to connect to port 22 on 192.0.2.1"
        )

        with pytest.raises(SshError) as err:
            await ssh_client.connect()
        assert not isinstance(err.value, SshAuthError)


@pytest.mark.asyncio
async def test_ssh_get_device_info(ssh_client: SshClient):
    """Test fetching device info via SSH."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:
        # Mock responses for the multiple cat commands in get_device_info
        def exec_side_effect(command: str) -> str:
            if "board.json" in command:
                return '{"model": "SSH Router", "release": {"target": "x86"}}'
            if "hostname" in command:
                return "OpenWrt"
            if "openwrt_release" in command:
                return "DISTRIB_RELEASE='25.12'\nDISTRIB_REVISION='r2'"
            return ""

        mock_exec.side_effect = exec_side_effect

        info = await ssh_client.get_device_info()
        assert info.model == "SSH Router"
        assert info.release_version == "25.12"
        assert info.release_revision == "r2"
        assert info.hostname == "OpenWrt"


@pytest.mark.asyncio
async def test_ssh_network_interfaces_fallback_to_ipv6_prefix_assignment(
    ssh_client: SshClient,
) -> None:
    """Use the first assigned local address when ubus has no IPv6 addresses."""
    dump = (
        '{"interface":[{"interface":"lan","up":true,"ipv6-address":[] ,'
        '"ipv6-prefix":[{"address":"2001:db8:abcd::","mask":56}],'
        '"ipv6-prefix-assignment":['
        '{"address":"2001:db8::","mask":64,'
        '"preferred":50705,"valid":50705,'
        '"local-address":{"address":"2001:db8::1","mask":64}},'
        '{"address":"fd12:3456:789a::","mask":64,'
        '"local-address":{"address":"fd12:3456:789a::1","mask":64}}]}]}'
    )
    with patch.object(
        ssh_client,
        "_exec",
        new_callable=AsyncMock,
        side_effect=[dump, ""],
    ):
        interfaces = await ssh_client.get_network_interfaces()

    assert interfaces[0].ipv6_address == "2001:db8::1"
    assert interfaces[0].ipv6_prefix == ["2001:db8:abcd::/56"]
    assert len(interfaces[0].ipv6_prefix_assignment) == 2


@pytest.mark.asyncio
async def test_ssh_keeps_disabled_radio_when_another_radio_is_active(
    ssh_client: SshClient,
) -> None:
    """Supplement runtime data with configured interfaces from every radio."""
    ssh_client.packages.wireless = True

    def exec_side_effect(command: str) -> str:
        if "network.wireless status" in command:
            return (
                '{"radio0":{"up":true,"disabled":false,'
                '"config":{"band":"2g"},"interfaces":['
                '{"section":"main","ifname":"wlan0",'
                '"config":{"ssid":"Main"}}]},'
                '"radio1":{"up":false,"disabled":true,'
                '"config":{"band":"5g"},"interfaces":[]}}'
            )
        if "iwinfo devices" in command:
            return '{"devices":["wlan0"]}'
        if "uci export wireless" in command:
            return """package wireless

config wifi-device 'radio0'
\toption band '2g'

config wifi-device 'radio1'
\toption band '5g'
\toption htmode 'HE80'
\toption disabled 'true'

config wifi-iface 'main'
\toption device 'radio0'
\toption mode 'ap'
\toption ssid 'Main'
\toption ifname 'wlan0'

config wifi-iface 'guest'
\toption device 'radio1'
\toption mode 'ap'
\toption ssid 'Guest'
"""
        return ""

    with patch.object(
        ssh_client,
        "_exec",
        new_callable=AsyncMock,
        side_effect=exec_side_effect,
    ):
        interfaces = await ssh_client.get_wireless_interfaces()

    assert len(interfaces) == 2
    active = next(wifi for wifi in interfaces if wifi.section == "main")
    disabled = next(wifi for wifi in interfaces if wifi.section == "guest")
    assert active.radio_enabled is True
    assert active.interface_enabled is True
    assert disabled.radio == "radio1"
    assert disabled.band == "5 GHz"
    assert disabled.htmode == "HE80"
    assert disabled.radio_enabled is False
    assert disabled.interface_enabled is True
    assert disabled.enabled is False


@pytest.mark.asyncio
async def test_ssh_wireless_htmode_and_hwmode_from_iwinfo(
    ssh_client: SshClient,
) -> None:
    """Prefer the runtime iwinfo modes over the UCI radio options."""
    ssh_client.packages.wireless = True

    def exec_side_effect(command: str) -> str:
        if "network.wireless status" in command:
            return (
                '{"radio0":{"up":true,"config":{"band":"2g","htmode":"HE40"},'
                '"interfaces":[{"section":"main","ifname":"wlan0",'
                '"config":{"ssid":"Main"}}]}}'
            )
        if "iwinfo info" in command:
            return '{"ssid":"Main","hwmode":"ax","htmode":"HE20"}'
        return ""

    with patch.object(
        ssh_client,
        "_exec",
        new_callable=AsyncMock,
        side_effect=exec_side_effect,
    ):
        interfaces = await ssh_client.get_wireless_interfaces()

    assert interfaces[0].htmode == "HE20"
    assert interfaces[0].hwmode == "ax"


@pytest.mark.asyncio
async def test_ssh_runtime_disabled_interface_is_not_enabled(
    ssh_client: SshClient,
) -> None:
    """Keep the combined state off when only the SSID is disabled."""
    ssh_client.packages.wireless = True

    def exec_side_effect(command: str) -> str:
        if "network.wireless status" in command:
            return (
                '{"radio0":{"up":true,"disabled":false,'
                '"config":{"band":"2g"},"interfaces":['
                '{"section":"main","ifname":"wlan0",'
                '"config":{"ssid":"Main","disabled":true}}]}}'
            )
        return ""

    with patch.object(
        ssh_client,
        "_exec",
        new_callable=AsyncMock,
        side_effect=exec_side_effect,
    ):
        interfaces = await ssh_client.get_wireless_interfaces()

    assert len(interfaces) == 1
    assert interfaces[0].radio_enabled is True
    assert interfaces[0].interface_enabled is False
    assert interfaces[0].enabled is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method_name", "args", "kwargs"),
    [
        ("set_wireless_enabled", ("radio0", False), {}),
        (
            "set_wireless_network_enabled",
            ("main", "radio0", False),
            {"disable_radio": True},
        ),
    ],
)
async def test_ssh_wireless_mutation_rejects_nonzero_remote_exit(
    ssh_client: SshClient,
    method_name: str,
    args: tuple[object, ...],
    kwargs: dict[str, object],
) -> None:
    """Do not report a rejected remote wireless mutation as successful."""
    ssh_client._last_slow_poll_time = 123.0
    with patch.object(
        ssh_client,
        "_exec",
        new_callable=AsyncMock,
        return_value="command failed\n__HA_RC__:1",
    ):
        result = await getattr(ssh_client, method_name)(*args, **kwargs)

    assert result is False
    assert ssh_client._last_slow_poll_time == 123.0


@pytest.mark.asyncio
async def test_ssh_get_connected_devices_iwinfo_fallback(ssh_client: SshClient):
    """Test SSH client fallback to ubus hostapd for wifi clients when iwinfo fails."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:

        def exec_side_effect(command: str, **kwargs: object) -> str:
            if "cat /proc/net/arp" in command:
                return "IP address       HW type     Flags       HW address            Mask     Device\n192.168.1.5      0x1         0x2         00:11:22:33:44:55     *        br-lan"
            if "iwinfo" in command:
                if "assoclist" in command:
                    return "No information"
                return "wlan0"
            if "ubus list 'hostapd.*'" in command:
                return 'hostapd.wlan0 {"clients": {"aa:bb:cc:dd:ee:ff": {"signal": -50, "bytes": {"rx": 123, "tx": 456}, "rx_rate": 24020, "tx_rate": 18010}}}'
            return ""

        mock_exec.side_effect = exec_side_effect

        devices = await ssh_client.get_connected_devices()
        assert len(devices) == 2

        # ARP device
        dev1 = next(d for d in devices if d.mac == "00:11:22:33:44:55")
        assert dev1.ip == "192.168.1.5"

        # Ubus fallback device
        dev2 = next(d for d in devices if d.mac == "aa:bb:cc:dd:ee:ff")
        assert dev2.is_wireless is True
        assert dev2.signal == -50
        assert dev2.rx_bytes == 123
        assert dev2.tx_bytes == 456
        assert dev2.rx_rate == 2402000
        assert dev2.tx_rate == 1801000


@pytest.mark.asyncio
async def test_ssh_get_temperature_fallback(ssh_client: SshClient):
    """Test SSH client fallback for temperature within system resources."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "ls -d /sys/class/thermal/thermal_zone*" in command:
                return "/sys/class/thermal/thermal_zone0"
            if "thermal_zone0/temp" in command:
                return "45000"
            if "loadavg" in command:
                return "0.0 0.0 0.0 1/100 1234"
            if "uptime" in command:
                return "100.0"
            return ""

        mock_exec.side_effect = exec_side_effect

        resources = await ssh_client.get_system_resources()
        assert resources.temperature == 45.0


@pytest.mark.asyncio
async def test_ssh_get_sqm_status(ssh_client: SshClient):
    """Test fetching SQM status via SSH."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = (
            "sqm.eth0=queue\n"
            "sqm.eth0.enabled='1'\n"
            "sqm.eth0.interface='wan'\n"
            "sqm.eth0.download='100000'\n"
            "sqm.eth0.upload='50000'\n"
            "sqm.eth0.qdisc='fq_codel'\n"
            "sqm.eth0.script='simple.qos'\n"
        )

        status = await ssh_client.get_sqm_status()
        assert len(status) == 1
        assert status[0].section_id == "eth0"
        assert status[0].enabled is True
        assert status[0].download == 100000


@pytest.mark.asyncio
async def test_ssh_set_sqm_config(ssh_client: SshClient):
    """Test setting SQM config via SSH."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:
        await ssh_client.set_sqm_config("eth0", enabled=False, download=200000)

        # Check if commands were executed
        calls = [c.args[0] for c in mock_exec.call_args_list]
        assert "uci set sqm.eth0.enabled=0" in calls
        assert "uci set sqm.eth0.download=200000" in calls
        assert "uci commit sqm" in calls
        assert "/etc/init.d/sqm reload" in calls


@pytest.mark.asyncio
async def test_ssh_provision_user(ssh_client: SshClient):
    """Test user provisioning via SSH."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = "LOG: Provisioning SUCCESS"

        result = await ssh_client.provision_user("homeassistant", "new-password")

        # provision_user returns (success: bool, error: str | None)
        success, error = result
        assert success is True
        assert error is None
        script = mock_exec.call_args[0][0]
        assert script == build_provision_script("homeassistant", "new-password")
        assert '$UCI set rpcd."$SECTION"=login' in script
        assert '$UCI set rpcd."$SECTION".password="\\$p\\$$USER"' in script
        assert '$UCI add_list rpcd."$SECTION".read="homeassistant"' in script
        assert "chpasswd" in script
        assert "passwd" in script
        assert "/etc/init.d/rpcd restart" in script


@pytest.mark.asyncio
async def test_ssh_get_connected_devices_iwinfo_rates(ssh_client: SshClient):
    """Test SSH client parses rates and noise correctly from iwinfo assoclist JSON."""
    ssh_client._connected = True
    ssh_client.packages.wireless = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "cat /proc/net/arp" in command:
                return ""
            if "network.wireless status" in command:
                return '{"radio0": {"interfaces": [{"ifname": "wlan0"}]}}'
            if "iwinfo" in command:
                if "assoclist" in command:
                    return '{"results": [{"mac": "aa:bb:cc:dd:ee:ff", "signal": -50, "noise": -95, "rx": {"rate": 120100}, "tx": {"rate": 86600}}]}'
                return "wlan0"
            if "ubus list 'hostapd.*'" in command:
                return ""
            return ""

        mock_exec.side_effect = exec_side_effect

        devices = await ssh_client.get_connected_devices()
        assert len(devices) == 1
        dev = devices[0]
        assert dev.mac == "aa:bb:cc:dd:ee:ff"
        assert dev.is_wireless is True
        assert dev.signal == -50
        assert dev.noise == -95
        assert dev.rx_rate == 120100
        assert dev.tx_rate == 86600


@pytest.mark.asyncio
async def test_ssh_get_ip_neighbors_filters_ipv6_link_local(ssh_client: SshClient):
    """Test that get_ip_neighbors parses IPv4 and IPv6 global addresses but filters IPv6 link-local."""
    ssh_client._connected = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = (
            "192.168.1.5 dev br-lan lladdr 00:11:22:33:44:55 REACHABLE\n"
            "2001:db8::1 dev br-lan lladdr 00:11:22:33:44:56 REACHABLE\n"
            "fe80::1 dev br-lan lladdr aa:bb:cc:dd:ee:ff STALE\n"
        )
        neighbors = await ssh_client.get_ip_neighbors()

        # Should only contain the IPv4 and IPv6 global address, not the link-local fe80::1
        assert len(neighbors) == 2

        ips = [n.ip for n in neighbors]
        assert "192.168.1.5" in ips
        assert "2001:db8::1" in ips
        assert "fe80::1" not in ips


@pytest.mark.asyncio
async def test_ssh_get_connected_devices_iwinfo_fallback_rates(ssh_client: SshClient):
    """Test that fallback interface names from hostapd are queried via iwinfo assoclist if ubus call iwinfo devices is empty."""
    ssh_client._connected = True
    ssh_client.packages.wireless = True
    with patch.object(ssh_client, "_exec", new_callable=AsyncMock) as mock_exec:

        def exec_side_effect(command: str) -> str:
            if "cat /proc/net/arp" in command:
                return ""
            if "ubus call iwinfo devices" in command:
                return '{"devices": []}'  # empty devices list
            if "ubus list 'hostapd.*'" in command:
                return "hostapd.phy0-ap0"
            if "ubus call iwinfo assoclist" in command and "phy0-ap0" in command:
                return '{"results": [{"mac": "11:22:33:44:55:66", "signal": -45, "noise": -90, "rx": {"rate": 240200}, "tx": {"rate": 180100}}]}'
            if "hostapd.phy0-ap0" in command and "get_clients" in command:
                return '{"clients": {"11:22:33:44:55:66": {"signal": -45, "bytes": {"rx": 1000, "tx": 2000}}}}'
            return ""

        mock_exec.side_effect = exec_side_effect

        devices = await ssh_client.get_connected_devices()
        assert len(devices) == 1
        dev = devices[0]
        assert dev.mac == "11:22:33:44:55:66"
        assert dev.is_wireless is True
        assert dev.interface == "phy0-ap0"
        assert dev.rx_rate == 240200
        assert dev.tx_rate == 180100


@pytest.mark.asyncio
async def test_ssh_set_access_control_blocked_conntrack_failure(ssh_client: SshClient):
    """Test SSH set_access_control_blocked returns True even if conntrack flush fails (best-effort)."""
    ssh_client._connected = True
    with (
        patch.object(
            ssh_client, "get_access_control", new_callable=AsyncMock, return_value=[]
        ),
        patch.object(ssh_client, "_exec", new_callable=AsyncMock, return_value="RC=0"),
        patch.object(
            ssh_client,
            "_flush_conntrack_for_mac",
            new_callable=AsyncMock,
            return_value=False,
        ) as mock_flush,
    ):
        result = await ssh_client.set_access_control_blocked("AA:BB:CC:DD:EE:FF", True)

    assert result is True
    mock_flush.assert_called_once_with("AA:BB:CC:DD:EE:FF")


@pytest.mark.asyncio
async def test_ssh_set_access_control_blocked_conntrack_success(ssh_client: SshClient):
    """Test SSH set_access_control_blocked returns True when conntrack flush succeeds."""
    ssh_client._connected = True
    with (
        patch.object(
            ssh_client, "get_access_control", new_callable=AsyncMock, return_value=[]
        ),
        patch.object(ssh_client, "_exec", new_callable=AsyncMock, return_value="RC=0"),
        patch.object(
            ssh_client,
            "_flush_conntrack_for_mac",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_flush,
    ):
        result = await ssh_client.set_access_control_blocked("AA:BB:CC:DD:EE:FF", True)

    assert result is True
    mock_flush.assert_called_once_with("AA:BB:CC:DD:EE:FF")


@pytest.mark.asyncio
async def test_concurrent_connect_reuses_one_transport(ssh_client: SshClient) -> None:
    """Concurrent retries must not orphan live SSH transports."""
    import asyncio

    ssh_client.hass = None
    with patch("paramiko.SSHClient") as factory:
        await asyncio.gather(*(ssh_client.connect() for _ in range(20)))
        assert factory.call_count == 1
        factory.return_value.connect.assert_called_once()
        ssh_client._connected = False
        await ssh_client.connect()
        assert factory.call_count == 1
        await ssh_client.disconnect()
        factory.return_value.close.assert_called_once()


@pytest.mark.asyncio
async def test_reconnect_closes_inactive_transport(ssh_client: SshClient) -> None:
    """Replace an inactive transport only after closing its client."""
    ssh_client.hass = None
    previous = MagicMock()
    previous.get_transport.return_value.is_active.return_value = False
    ssh_client._client = previous
    with patch("paramiko.SSHClient") as factory:
        await ssh_client.connect()
        previous.close.assert_called_once()
        assert ssh_client._client is factory.return_value


@pytest.mark.asyncio
async def test_failed_connect_closes_partial_client(ssh_client: SshClient) -> None:
    """Authentication failures must not leave a Paramiko transport alive."""
    import paramiko

    ssh_client.hass = None
    with patch("paramiko.SSHClient") as factory:
        factory.return_value.connect.side_effect = paramiko.AuthenticationException()
        with pytest.raises(SshAuthError):
            await ssh_client.connect()
        factory.return_value.close.assert_called_once()
        assert ssh_client._client is None
        assert not ssh_client.connected


@pytest.mark.asyncio
async def test_parallel_commands_recover_once(ssh_client: SshClient) -> None:
    """A command failure must not race other commands into duplicate reconnects."""
    import asyncio

    ssh_client.hass = None
    old = MagicMock()
    old.exec_command.side_effect = OSError("connection lost")
    ssh_client._client = old
    stream = MagicMock()
    stream.read.return_value = b"ok"
    stream.channel.recv_exit_status.return_value = 0
    with patch("paramiko.SSHClient") as factory:
        factory.return_value.exec_command.return_value = (None, stream, stream)
        results = await asyncio.gather(*(ssh_client._exec("status") for _ in range(20)))
        assert results == ["ok"] * 20
        old.close.assert_called_once()
        factory.return_value.connect.assert_called_once()


@pytest.mark.asyncio
async def test_command_timeout_is_not_rerun(ssh_client: SshClient) -> None:
    """A timed-out command may still be running, so it must not be run again."""
    ssh_client.hass = None
    old = MagicMock()
    stream = MagicMock()
    stream.read.side_effect = TimeoutError()
    old.exec_command.return_value = (None, stream, stream)
    ssh_client._client = old
    with (
        patch("paramiko.SSHClient") as factory,
        pytest.raises(SshConnectionError, match="SSH command failed: TimeoutError"),
    ):
        await ssh_client.execute_command("apk add luci-mod-rpc", timeout=300)
    old.exec_command.assert_called_once_with("apk add luci-mod-rpc", timeout=300)
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_dead_connection_still_recovers(ssh_client: SshClient) -> None:
    """On a dead connection paramiko times out opening the channel, before the
    command starts, and raises SSHException rather than TimeoutError, so the
    command is still retried on a fresh connection."""
    import paramiko

    ssh_client.hass = None
    old = MagicMock()
    old.exec_command.side_effect = paramiko.SSHException("Timeout opening channel.")
    ssh_client._client = old
    stream = MagicMock()
    stream.read.return_value = b"ok"
    stream.channel.recv_exit_status.return_value = 0
    with patch("paramiko.SSHClient") as factory:
        factory.return_value.exec_command.return_value = (None, stream, stream)
        assert await ssh_client.execute_command("uptime") == "ok"
    factory.return_value.connect.assert_called_once()


@pytest.mark.asyncio
async def test_cancelled_connect_waits_and_closes_client(ssh_client: SshClient) -> None:
    """Cancellation cannot release ownership while the blocking worker is running."""
    import asyncio
    import threading

    ssh_client.hass = None
    started = threading.Event()
    release = threading.Event()

    def blocking_connect(**kwargs: object) -> None:
        started.set()
        assert release.wait(5)

    with patch("paramiko.SSHClient") as factory:
        factory.return_value.connect.side_effect = blocking_connect
        task = asyncio.create_task(ssh_client.connect())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
            assert ssh_client._connection_lock.locked()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        factory.return_value.close.assert_called_once()
        assert ssh_client._client is None
        assert not ssh_client._connection_lock.locked()
