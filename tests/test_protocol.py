"""Reject malformed or overpowered PC commands before they reach camera APIs."""

import pytest

from mobocam.protocol import validate_command
from mobocam.server import decode_message


@pytest.mark.parametrize(
    "message",
    [
        {"action": []},
        {"action": "configure", "settings": {"quality": []}},
        {"action": "configure", "settings": {"camera": "other-device"}},
        {"action": "configure", "settings": {"audio": True}},
        {"action": "hardware", "settings": {"zoom": True}},
        {"action": "hardware", "settings": {"zoom": float("nan")}},
        {"action": "hardware", "settings": {"zoom": float("inf")}},
        {"action": "hardware", "settings": {"zoom": 10**1000}},
        {"action": "hardware", "settings": {"deviceId": "other"}},
        {"action": "hardware", "settings": {"torch": "yes"}},
        {"action": "display", "settings": {"rotation": True}},
        {"action": "display", "settings": {"rotation": 45}},
        {"action": "display", "settings": {"mirror": "false"}},
        {"action": "display", "settings": {"digitalZoom": 100}},
        {"action": "display", "settings": {"brightness": "high"}},
        {"action": "mute", "settings": {"muted": 1}},
        {"action": "start", "settings": {"anything": True}},
        {"action": "execute", "settings": {}},
    ],
)
def test_invalid_camera_commands(message):
    """Untrusted types and settings cannot become browser camera operations."""
    with pytest.raises(ValueError):
        validate_command(message)


@pytest.mark.parametrize(
    "text", ["[]", "null", '{"zoom":NaN}', '{"zoom":Infinity}', '{"zoom":1e9999}', "{broken"]
)
def test_nonstandard_json(text):
    """NaN, infinity, malformed JSON and non-object messages fail closed."""
    with pytest.raises(ValueError):
        decode_message(text)
