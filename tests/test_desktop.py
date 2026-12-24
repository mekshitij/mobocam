"""Check desktop reopening trust boundaries and Windows interface selection."""

import json
from unittest.mock import Mock

import pytest

from mobocam.cli import BOOTSTRAP_LIMIT, open_existing
from mobocam.network import select_windows_addresses


def test_adapter_selection():
    """Keep physical Wi-Fi, USB tethering and Ethernet; ignore unsuitable interfaces."""

    def adapter(name, addresses, kind=6, status=1):
        """Create a Windows adapter record for this selection test."""
        return dict(name=name, description=name, addresses=addresses, kind=kind, status=status)

    records = [
        adapter("Ethernet", ["10.0.0.2", "169.254.1.2", "127.0.0.1", "invalid"]),
        adapter("Apple Mobile Device Ethernet", ["172.20.10.2"]),
        adapter("Remote NDIS Compatible Device", ["192.168.42.2"]),
        adapter("UsbNcm Host Device", ["192.168.43.2"]),
        adapter("Wi-Fi", ["192.168.10.20", "192.168.10.20"], kind=71),
        adapter("Hyper-V Virtual Ethernet", ["172.17.0.1"]),
        adapter("WireGuard VPN", ["10.1.0.2"]),
        adapter("Disconnected Ethernet", ["10.2.0.2"], status=2),
        adapter("Loopback", ["127.0.0.1"], kind=24),
    ]
    assert select_windows_addresses(records) == (
        "192.168.10.20",
        "172.20.10.2",
        "192.168.42.2",
        "192.168.43.2",
        "10.0.0.2",
    )


@pytest.mark.parametrize(
    "case", ["matching", "wrong-token", "remote", "redirect", "oversize", "invalid-state"]
)
def test_reopen_requires_saved_local_identity(tmp_path, monkeypatch, case):
    """A second launch opens only a bounded local response matching the private identity."""
    token = "A" * 43
    (tmp_path / "access.json").write_text(json.dumps({"control": "" if case == "invalid-state" else token}))
    response = Mock(status=302 if case == "redirect" else 200)
    host = "example.invalid" if case == "remote" else "localhost"
    identity = "B" * 43 if case == "wrong-token" else token
    body = json.dumps({"control": f"http://{host}:8080/control#{identity}"}).encode()
    response.read.return_value = b"x" * (BOOTSTRAP_LIMIT + 1) if case == "oversize" else body
    connection = Mock()
    connection.getresponse.return_value = response
    factory = Mock(return_value=connection)
    browser = Mock()
    monkeypatch.setattr("mobocam.cli.http.client.HTTPConnection", factory)
    monkeypatch.setattr("mobocam.cli.webbrowser.open", browser)
    assert open_existing(tmp_path, 8080) is (case == "matching")
    if case == "matching":
        factory.assert_called_once_with("127.0.0.1", 8080, timeout=2)
        browser.assert_called_once_with("http://localhost:8080/control")
    else:
        browser.assert_not_called()
    if case != "invalid-state":
        connection.close.assert_called_once()
