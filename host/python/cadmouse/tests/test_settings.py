import math

import pytest

from cadmouse.maintenance import maintenance_request
from cadmouse.settings import (
    load_config,
    normalize_config_value,
    normalize_device_value,
    parse_cli_value,
    prepare_patch,
    verify_set_response,
    write_snapshot,
)
from cadmouse.transport import ProtocolError, parse_response


@pytest.fixture
def current():
    return {
        "LED_INPUT_GLOW_MIN_BRIGHTNESS": 10,
        "LED_BRIGHTNESS": 40,
        "LED_INPUT_GLOW_MAX_BRIGHTNESS": 255,
    }


def test_normalizes_types_and_ignores_unknown_keys(current):
    assignments, unknown = prepare_patch(
        {"LED_MASTER_ENABLED": True, "AXIS_LIMIT": 200, "FUTURE_SETTING": 1}, current
    )
    assert assignments[0] == ("LED_MASTER_ENABLED", True, "1")
    assert assignments[1] == ("AXIS_LIMIT", 200, "200")
    assert unknown == ["FUTURE_SETTING"]


def test_unknown_only_patch_is_reportable_and_has_no_assignments(current):
    assert prepare_patch({"FUTURE_SETTING": 1}, current) == ([], ["FUTURE_SETTING"])


def test_rejects_invalid_values_before_any_assignments_are_returned(current):
    with pytest.raises(ValueError, match="AXIS_LIMIT"):
        prepare_patch({"LED_BRIGHTNESS": 55, "AXIS_LIMIT": 351}, current)


def test_validates_cross_parameter_constraints_against_current_snapshot(current):
    with pytest.raises(ValueError, match="LED_INPUT_GLOW_MIN_BRIGHTNESS"):
        prepare_patch({"LED_BRIGHTNESS": 5}, current)


def test_accepts_partial_settings_without_changing_omitted_values(current):
    assert prepare_patch({"AXIS_LIMIT": 120}, current) == ([("AXIS_LIMIT", 120, "120")], [])


def test_orders_glow_assignments_to_keep_intermediate_values_valid(current):
    assignments, _ = prepare_patch(
        {"LED_INPUT_GLOW_MIN_BRIGHTNESS": 50, "LED_BRIGHTNESS": 60, "LED_INPUT_GLOW_MAX_BRIGHTNESS": 80},
        current,
    )
    assert [name for name, *_ in assignments] == [
        "LED_INPUT_GLOW_MAX_BRIGHTNESS",
        "LED_BRIGHTNESS",
        "LED_INPUT_GLOW_MIN_BRIGHTNESS",
    ]


def test_float_reply_rounding_has_tolerance():
    expected, _ = normalize_config_value("NORMALIZATION_X_MAX", 2.75)
    actual = normalize_device_value("NORMALIZATION_X_MAX", "2.750000")
    assert math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-6)


def test_float_set_reply_accepts_device_precision_and_requires_the_key():
    expected, _ = normalize_config_value("NORMALIZATION_X_MAX", 2.75)
    assert verify_set_response("NORMALIZATION_X_MAX", expected, {"NORMALIZATION_X_MAX": "2.750000"}) == "2.750000"
    with pytest.raises(ProtocolError, match="omitted NORMALIZATION_X_MAX"):
        verify_set_response("NORMALIZATION_X_MAX", expected, {})


def test_cli_value_parsing_preserves_named_types():
    assert parse_cli_value("LED_MASTER_ENABLED", "true") is True
    assert parse_cli_value("LED_INPUT_GLOW_USE_AXIS_COLORS", "0") is False
    assert parse_cli_value("AXIS_LIMIT", "200") == 200
    assert parse_cli_value("LED_RUNNING_COLOR", "aabbcc") == "aabbcc"
    assert parse_cli_value("LED_INPUT_GLOW_RZ_NEG_COLOR", "aabbcc") == "aabbcc"
    assert parse_cli_value("NORMALIZATION_X_MAX", "2.75") == 2.75


@pytest.mark.parametrize(
    "name",
    [
        f"LED_INPUT_GLOW_{axis}_{direction}_COLOR"
        for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
        for direction in ("POS", "NEG")
    ],
)
def test_signed_axis_glow_colors_roundtrip_as_rgb24(name):
    normalized, wire_value = normalize_config_value(name, "a1b2c3")
    assert normalized == "A1B2C3"
    assert wire_value == "A1B2C3"
    assert normalize_device_value(name, wire_value) == "A1B2C3"


def test_destructive_maintenance_commands_require_confirmation():
    assert maintenance_request("reset-runtime-defaults", False) == "RESET_RUNTIME_DEFAULTS"
    with pytest.raises(ValueError, match="requires --confirm"):
        maintenance_request("factory-reset", False)
    assert maintenance_request("factory-reset", True) == "FACTORY_RESET CONFIRM"


def test_parses_maintenance_action_token_and_state_fields():
    assert parse_response(
        "OK RESET_RUNTIME_DEFAULTS filesystem=ready calibration=unchanged settings=persisted"
    ) == {
        "action": "RESET_RUNTIME_DEFAULTS",
        "filesystem": "ready",
        "calibration": "unchanged",
        "settings": "persisted",
    }


def test_snapshot_json_roundtrip(tmp_path):
    snapshot = {"LED_MASTER_ENABLED": True, "AXIS_LIMIT": 200, "LED_RUNNING_COLOR": "AABBCC"}
    path = tmp_path / "settings.json"
    write_snapshot(path, snapshot)
    assert load_config(path) == snapshot
