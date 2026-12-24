"""Validate the small, allowlisted PC-to-phone command protocol."""

import json
import math
from uuid import uuid4

from .config import WEB

SPEC = json.loads((WEB / "camera-controls.json").read_text(encoding="utf-8"))
HARDWARE_FIELDS = set(SPEC["hardware"])
DISPLAY_FIELDS = {"mirror", "rotation", "fit", *SPEC["display"]}
SIMPLE_ACTIONS = {"start", "stop", "pause", "resume"}
MAX_REQUEST_ID = 80


def request_id():
    """Create a unique routing identifier.

    Returns:
        str: A random hexadecimal request or peer identifier.
    """
    return uuid4().hex


def finite_number(value):
    """Test JSON numeric values without accepting booleans, NaN or infinity.

    Args:
        value (object): Example: 1.5; untrusted numeric input.
    Returns:
        bool: Whether the input is a finite real number.
    """
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def validate_command(message):
    """Allow only implemented control actions with bounded structured values.

    Args:
        message (dict): Example: {'action': 'configure', 'settings': {'quality': '1080p30'}}.
    Returns:
        tuple[str, dict]: Validated action and settings.
    Exception:
        ValueError: An action, setting or value is unsupported or malformed.
    """
    action = message.get("action")
    settings = message.get("settings", {})
    if not isinstance(action, str):
        raise ValueError("Action must be a string.")
    if not isinstance(settings, dict):
        raise ValueError("Settings must be an object.")
    if action in SIMPLE_ACTIONS and not settings:
        return action, {}
    if action == "mute" and set(settings) == {"muted"} and type(settings["muted"]) is bool:
        return action, settings
    if action == "configure" and settings and set(settings) <= {"camera", "quality"}:
        if "camera" in settings and (
            not isinstance(settings["camera"], str) or settings["camera"] not in ("environment", "user")
        ):
            raise ValueError("Unknown camera selection.")
        if "quality" in settings and (
            not isinstance(settings["quality"], str) or settings["quality"] not in SPEC["presets"]
        ):
            raise ValueError("Unknown video preset.")
        return action, settings
    if action == "hardware" and settings and set(settings) <= HARDWARE_FIELDS:
        for key, value in settings.items():
            kind = SPEC["hardware"][key]["kind"]
            if kind == "number" and not finite_number(value):
                raise ValueError("Camera slider values must be finite numbers.")
            if kind == "boolean" and type(value) is not bool:
                raise ValueError("Camera toggle values must be booleans.")
            if kind == "mode" and (not isinstance(value, str) or value not in SPEC["modes"]):
                raise ValueError("Unknown camera mode.")
        return action, settings
    if action == "display" and settings and set(settings) <= DISPLAY_FIELDS:
        for key, definition in SPEC["display"].items():
            if key in settings and (
                not finite_number(settings[key])
                or not definition["min"] <= settings[key] <= definition["max"]
            ):
                raise ValueError("Output adjustment is outside its supported range.")
        if "mirror" in settings and type(settings["mirror"]) is not bool:
            raise ValueError("Mirror must be a boolean.")
        if "rotation" in settings and (
            type(settings["rotation"]) is not int or settings["rotation"] not in SPEC["rotations"]
        ):
            raise ValueError("Rotation must be 0, 90, 180 or 270 degrees.")
        if "fit" in settings and settings["fit"] not in ("contain", "cover"):
            raise ValueError("Unknown frame fit.")
        return action, settings
    raise ValueError("Unsupported camera command.")
