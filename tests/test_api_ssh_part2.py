"""Test the OpenWrt SSH API client."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.openwrt.api.ssh import (
    SshAuthError,
    SshClient,
    SshConnectionError,
)


@pytest.fixture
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
