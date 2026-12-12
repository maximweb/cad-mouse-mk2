from unittest.mock import MagicMock

import pytest

from cadmouse import DeviceSession, PartialApplyError
from cadmouse.settings import PARAMETER_TYPES
from cadmouse.transport import ProtocolError


def settings_response():
    values = {}
    for name, kind in PARAMETER_TYPES.items():
        values[name] = "000000" if kind == "rgb24" else "0"
    values.update(LED_INPUT_GLOW_MIN_BRIGHTNESS="10", LED_BRIGHTNESS="40",
                  LED_INPUT_GLOW_MAX_BRIGHTNESS="255")
    return values


def test_session_applies_validated_patch_and_reports_partial_failure(monkeypatch):
    session = DeviceSession("fake")
    session.connection = MagicMock()
    calls = []

    def exchange(_connection, command):
        calls.append(command)
        if command == "GET_SETTINGS":
            return settings_response()
        if command == "SET_PARAMETER LED_BRIGHTNESS=60":
            return {"LED_BRIGHTNESS": "60"}
        raise ProtocolError("APPLIED_NOT_SAVED")

    monkeypatch.setattr("cadmouse.discovery.exchange", exchange)
    with pytest.raises(PartialApplyError, match="APPLIED_NOT_SAVED") as error:
        session.apply_settings({"LED_BRIGHTNESS": 60, "LED_INPUT_GLOW_MIN_BRIGHTNESS": 50})
    assert error.value.applied == {"LED_BRIGHTNESS": "60"}
    assert error.value.name == "LED_INPUT_GLOW_MIN_BRIGHTNESS"
    assert calls == ["GET_SETTINGS", "SET_PARAMETER LED_BRIGHTNESS=60",
                     "SET_PARAMETER LED_INPUT_GLOW_MIN_BRIGHTNESS=50"]


def test_invalid_patch_does_not_write(monkeypatch):
    session = DeviceSession("fake")
    session.connection = MagicMock()
    exchange = MagicMock(return_value=settings_response())
    monkeypatch.setattr("cadmouse.discovery.exchange", exchange)
    with pytest.raises(ValueError, match="AXIS_LIMIT"):
        session.apply_settings({"AXIS_LIMIT": 999})
    exchange.assert_called_once_with(session.connection, "GET_SETTINGS")


def test_session_telemetry_and_maintenance_use_same_request_path(monkeypatch):
    session = DeviceSession("fake")
    session.connection = MagicMock()
    exchange = MagicMock(return_value={"state": "RUNNING"})
    monkeypatch.setattr("cadmouse.discovery.exchange", exchange)
    assert session.telemetry("sensor") == {"state": "RUNNING"}
    assert exchange.call_args.args[1] == "GET_SENSOR_DATA"
    with pytest.raises(ValueError, match="requires --confirm"):
        session.maintenance("factory-reset")
    session.maintenance("factory-reset", confirmed=True)
    assert exchange.call_args.args[1] == "FACTORY_RESET CONFIRM"
