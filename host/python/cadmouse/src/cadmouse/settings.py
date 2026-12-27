"""Runtime setting definitions, validation, snapshots and the settings operations."""

import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

from .transport import ProtocolError, exchange


PARAMETER_TYPES = {
    "LED_BRIGHTNESS": "u8",
    "LED_USE_INPUT_GLOW_EFFECT": "bool",
    "LED_INPUT_GLOW_USE_AXIS_COLORS": "bool",
    "LED_MASTER_ENABLED": "bool",
    "LED_STATUS_DIM_BRIGHTNESS": "u8",
    "LED_RUNNING_COLOR": "rgb24",
    "LED_RUNNING_WITHOUT_CALIBRATION_COLOR": "rgb24",
    "LED_INPUT_GLOW_COLOR": "rgb24",
    **{
        f"LED_INPUT_GLOW_{axis}_{direction}_COLOR": "rgb24"
        for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
        for direction in ("POS", "NEG")
    },
    "LED_INPUT_GLOW_MIN_BRIGHTNESS": "u8",
    "LED_INPUT_GLOW_MAX_BRIGHTNESS": "u8",
    "NORMALIZATION_X_MAX": "float",
    "NORMALIZATION_X_MIN": "float",
    "NORMALIZATION_Y_MAX": "float",
    "NORMALIZATION_Y_MIN": "float",
    "NORMALIZATION_Z_MAX": "float",
    "NORMALIZATION_Z_MIN": "float",
    "NORMALIZATION_RX_MAX": "float",
    "NORMALIZATION_RX_MIN": "float",
    "NORMALIZATION_RY_MAX": "float",
    "NORMALIZATION_RY_MIN": "float",
    "NORMALIZATION_RZ_MAX": "float",
    "NORMALIZATION_RZ_MIN": "float",
    "DEADZONE_TRANSLATION_THRESHOLD": "float",
    "DEADZONE_ROTATION_THRESHOLD": "float",
    "ISOLATION_POWER": "float",
    "RESPONSE_CURVE_POWER": "float",
    "EKF_PROCESS_NOISE_STD": "float",
    "EKF_SENSOR_NOISE_STD": "float",
    "RUNNING_STATE_INACTIVITY_TIMEOUT_MS": "u32",
    "AXIS_LIMIT": "u16",
}
FLOAT_BOUNDS = {
    **{f"NORMALIZATION_{axis}_{bound}": (0.1, 100.0) for axis in "XYZ" for bound in ("MAX", "MIN")},
    **{f"NORMALIZATION_R{axis}_{bound}": (0.1, 180.0) for axis in "XYZ" for bound in ("MAX", "MIN")},
    "DEADZONE_TRANSLATION_THRESHOLD": (0.0, 0.95),
    "DEADZONE_ROTATION_THRESHOLD": (0.0, 0.95),
    "EKF_PROCESS_NOISE_STD": (0.0, 100.0),
    "EKF_SENSOR_NOISE_STD": (0.0, 100.0),
}
REQUIRED_SNAPSHOT_KEYS = frozenset(PARAMETER_TYPES)


def user_config_path():
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return root / "CAD Mouse MK2" / "settings.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CAD Mouse MK2" / "settings.json"
    root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "cad-mouse-mk2" / "settings.json"


def fetch_settings(connection):
    return parse_settings(exchange(connection, "GET_SETTINGS"))


def parse_settings(response):
    """Convert and validate a settings response into Python values."""
    if not REQUIRED_SNAPSHOT_KEYS.issubset(response):
        missing = sorted(REQUIRED_SNAPSHOT_KEYS.difference(response))
        raise ProtocolError(f"incomplete settings snapshot; missing: {', '.join(missing)}")
    snapshot = {}
    for name, text in response.items():
        if name in PARAMETER_TYPES:
            snapshot[name] = normalize_device_value(name, text)
        else:
            snapshot[name] = text
    return snapshot


def normalize_device_value(name, text):
    kind = PARAMETER_TYPES[name]
    if kind == "bool":
        if text not in ("0", "1"):
            raise ProtocolError(f"invalid boolean value for {name}: {text}")
        return text == "1"
    if kind in ("u8", "u16", "u32"):
        if not text.isdecimal():
            raise ProtocolError(f"invalid integer value for {name}: {text}")
        return int(text)
    if kind == "rgb24":
        if not re.fullmatch(r"[0-9A-Fa-f]{6}", text):
            raise ProtocolError(f"invalid RGB24 value for {name}: {text}")
        return text.upper()
    try:
        value = float(text)
    except ValueError as error:
        raise ProtocolError(f"invalid float value for {name}: {text}") from error
    if not math.isfinite(value):
        raise ProtocolError(f"non-finite float value for {name}")
    return value


def normalize_config_value(name, value):
    kind = PARAMETER_TYPES[name]
    if kind == "bool":
        if type(value) is bool:
            normalized = value
        elif type(value) is int and value in (0, 1):
            normalized = bool(value)
        else:
            raise ValueError(f"{name} must be a JSON boolean or 0/1")
        return normalized, "1" if normalized else "0"
    if kind in ("u8", "u16", "u32"):
        if type(value) is not int:
            raise ValueError(f"{name} must be a JSON integer")
        maximum = {"u8": 255, "u16": 350, "u32": 3600000}[kind]
        minimum = 1 if kind == "u16" else 0
        if not minimum <= value <= maximum:
            raise ValueError(f"{name} must be in {minimum}..{maximum}")
        return value, str(value)
    if kind == "rgb24":
        if not isinstance(value, str) or re.fullmatch(r"[0-9A-Fa-f]{6}", value) is None:
            raise ValueError(f"{name} must be six hexadecimal characters (RRGGBB)")
        normalized = value.upper()
        return normalized, normalized

    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite JSON number")
    try:
        source_value = float(value)
        if not math.isfinite(source_value):
            raise ValueError(f"{name} must be a finite JSON number")
        normalized = struct.unpack("!f", struct.pack("!f", source_value))[0]
    except (OverflowError, struct.error) as error:
        raise ValueError(f"{name} is outside the FLOAT32 range") from error
    if name in ("ISOLATION_POWER", "RESPONSE_CURVE_POWER"):
        if not (0.5 <= normalized <= 5.0 and (normalized * 2).is_integer()):
            raise ValueError(f"{name} must be 0.5..5 in steps of 0.5")
    else:
        minimum, maximum = FLOAT_BOUNDS[name]
        if name in ("EKF_PROCESS_NOISE_STD", "EKF_SENSOR_NOISE_STD"):
            valid = 0.0 < normalized <= maximum
        else:
            valid = minimum <= normalized <= maximum
        if not valid:
            raise ValueError(f"{name} must be in {minimum}..{maximum}")
    wire_value = format(normalized, ".45f").rstrip("0").rstrip(".")
    return normalized, wire_value


def prepare_patch(patch, current_settings):
    if not isinstance(patch, dict):
        raise ValueError("settings config must be a JSON object")
    unknown = sorted(name for name in patch if name not in PARAMETER_TYPES)
    assignments = []
    normalized_patch = {}
    for name, value in patch.items():
        if name not in PARAMETER_TYPES:
            continue
        normalized, wire_value = normalize_config_value(name, value)
        assignments.append((name, normalized, wire_value))
        normalized_patch[name] = normalized
    if not assignments and not unknown:
        raise ValueError("settings config contains no known parameters")

    if not assignments:
        return [], unknown

    effective = dict(current_settings)
    effective.update(normalized_patch)
    minimum = effective["LED_INPUT_GLOW_MIN_BRIGHTNESS"]
    brightness = effective["LED_BRIGHTNESS"]
    maximum = effective["LED_INPUT_GLOW_MAX_BRIGHTNESS"]
    if not minimum <= brightness <= maximum:
        raise ValueError("LED_INPUT_GLOW_MIN_BRIGHTNESS <= LED_BRIGHTNESS <= LED_INPUT_GLOW_MAX_BRIGHTNESS must hold")
    assignment_by_name = {name: (name, value, wire_value) for name, value, wire_value in assignments}
    ordered = []
    old_brightness = current_settings["LED_BRIGHTNESS"]
    if (
        "LED_INPUT_GLOW_MIN_BRIGHTNESS" in assignment_by_name
        and effective["LED_INPUT_GLOW_MIN_BRIGHTNESS"] <= old_brightness
    ):
        ordered.append("LED_INPUT_GLOW_MIN_BRIGHTNESS")
    if (
        "LED_INPUT_GLOW_MAX_BRIGHTNESS" in assignment_by_name
        and effective["LED_INPUT_GLOW_MAX_BRIGHTNESS"] >= old_brightness
    ):
        ordered.append("LED_INPUT_GLOW_MAX_BRIGHTNESS")
    ordered.extend(
        name
        for name, _, _ in assignments
        if name not in ordered
        and name
        not in {
            "LED_INPUT_GLOW_MIN_BRIGHTNESS",
            "LED_INPUT_GLOW_MAX_BRIGHTNESS",
            "LED_BRIGHTNESS",
        }
    )
    if "LED_BRIGHTNESS" in assignment_by_name:
        ordered.append("LED_BRIGHTNESS")
    ordered.extend(
        name
        for name in ("LED_INPUT_GLOW_MIN_BRIGHTNESS", "LED_INPUT_GLOW_MAX_BRIGHTNESS")
        if name in assignment_by_name and name not in ordered
    )
    return [assignment_by_name[name] for name in ordered], unknown


def verify_set_response(name, expected, response):
    if name not in response:
        raise ProtocolError(f"SET response omitted {name}")
    actual = normalize_device_value(name, response[name])
    matches = (
        math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-6)
        if isinstance(expected, float)
        else actual == expected
    )
    if not matches:
        raise ProtocolError(f"unexpected SET response for {name}: {response}")
    return response[name]


def parse_cli_value(name, text):
    kind = PARAMETER_TYPES[name]
    if kind == "bool":
        values = {"0": False, "1": True, "false": False, "true": True}
        if text.lower() not in values:
            raise ValueError(f"{name} must be 0, 1, false, or true")
        return values[text.lower()]
    if kind in ("u8", "u16", "u32"):
        return int(text, 10)
    if kind == "rgb24":
        return text
    return float(text)


def write_snapshot(path, snapshot):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary_path = Path(file.name)
            file.write(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def load_config(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"cannot read config {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON in {path}: {error}") from error
