"""Shared limits and validated listener configuration."""

import ipaddress
from dataclasses import dataclass
from pathlib import Path

HTTP_PORT = 8080
TLS_PORT = 8443
MAX_MESSAGE = 128 * 1024
MAX_STATE = 24 * 1024
AUTH_TIMEOUT = 5
COMMAND_TIMEOUT = 20
MAX_RECEIVERS = 4
MAX_CONTROLLERS = 4
MAX_PENDING = 8
MAX_COMMANDS_PER_CONTROLLER = 2
MAX_AUTHENTICATING = 16
MAX_MESSAGES_PER_SECOND = 40
HEARTBEAT = 20
CERT_DAYS = 30
ROLES = ("send", "view", "control")
LOOPBACKS = {"127.0.0.1", "::1"}
WEB = Path(__file__).parent / "web"


@dataclass(frozen=True)
class Config:
    """Configure explicit network addresses and private state storage.

    Args:
        addresses (tuple[str, ...]): Example: ('192.168.1.5',); local IPv4 listeners.
        state_dir (Path): Example: Path('/tmp/mobocam'); private runtime storage.
        http_port (int): Example: 8080; bootstrap and loopback dashboard port.
        tls_port (int): Example: 8443; trusted HTTPS phone camera port.
    """

    addresses: tuple[str, ...]
    state_dir: Path
    http_port: int = HTTP_PORT
    tls_port: int = TLS_PORT

    def __post_init__(self):
        """Reject invalid addresses and conflicting or out-of-range listener ports."""
        if not self.addresses or len(set(self.addresses)) != len(self.addresses):
            raise ValueError("Supply at least one distinct local IPv4 address.")
        for address in self.addresses:
            ip = ipaddress.IPv4Address(address)
            if ip.is_unspecified or ip.is_multicast:
                raise ValueError("Use a local interface address, not an unspecified or multicast address.")
        if any(not 0 <= port <= 65535 for port in (self.http_port, self.tls_port)):
            raise ValueError("Listener ports must be between 0 and 65535.")
        if self.http_port == self.tls_port and self.http_port != 0:
            raise ValueError("HTTP and HTTPS need different ports.")
