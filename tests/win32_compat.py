"""Windows compatibility shims for OpenWrt pytest runs."""

import sys
import types
from unittest.mock import MagicMock


def install_win32_shims() -> None:
    """Shim Unix-only modules (fcntl, resource) on Windows."""
    if sys.platform == "win32":
        if "fcntl" not in sys.modules:
            fcntl_mock = types.ModuleType("fcntl")
            fcntl_mock.LOCK_EX = 2
            fcntl_mock.LOCK_NB = 4
            fcntl_mock.LOCK_SH = 1
            fcntl_mock.LOCK_UN = 8
            fcntl_mock.flock = MagicMock()
            sys.modules["fcntl"] = fcntl_mock

        if "resource" not in sys.modules:
            resource_mock = types.ModuleType("resource")
            resource_mock.RLIMIT_NOFILE = 7
            resource_mock.getrlimit = MagicMock(return_value=(1024, 2048))
            resource_mock.setrlimit = MagicMock()
            sys.modules["resource"] = resource_mock


def install_win32_socket_guard() -> None:
    """Wrap pytest_socket.disable_socket to allow loopback sockets on Windows."""
    if sys.platform == "win32":
        try:
            import socket as _socket

            import pytest_socket as _pytest_socket

            _orig_disable_socket = _pytest_socket.disable_socket

            def _windows_disable_socket(allow_unix_socket: bool = False) -> None:
                """Wrap disable_socket to allow loopback sockets needed by asyncio ProactorEventLoop on Windows."""
                _true = _pytest_socket._true_socket

                class WindowsGuardedSocket(_true):  # type: ignore[valid-type]
                    """Allow loopback TCP socketpairs (needed by asyncio on Windows)."""

                    def __new__(cls, family=-1, type=-1, proto=-1, fileno=None):  # noqa: A002
                        # Allow AF_INET loopback sockets (needed for ProactorEventLoop.socketpair)
                        if family == _socket.AF_INET or family == _socket.AF_INET6:
                            return _true.__new__(cls, family, type, proto, fileno)
                        raise _pytest_socket.SocketBlockedError()

                _socket.socket = WindowsGuardedSocket

            _pytest_socket.disable_socket = _windows_disable_socket
        except (ImportError, AttributeError):
            pass
