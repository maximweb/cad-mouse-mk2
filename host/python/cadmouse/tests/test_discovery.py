from unittest.mock import MagicMock

import pytest

from cadmouse import discovery, transport
from cadmouse.transport import serial


def test_identify_match_and_always_close(monkeypatch):
    connection = MagicMock()
    exchange = MagicMock(
        return_value={"DEVICE": transport.DEVICE_ID, "PROTOCOL_VERSION": transport.PROTOCOL_VERSION}
    )
    monkeypatch.setattr(discovery, "open_port", lambda name: connection)
    monkeypatch.setattr(discovery, "exchange", exchange)
    assert discovery.identify_port("port-1") == {"port": "port-1", "status": "match"}
    exchange.assert_called_once_with(connection, "IDENTIFY", timeout=0.6)
    connection.close.assert_called_once_with()


def test_identify_busy_mismatch_and_timeout(monkeypatch):
    def refuse(name):
        raise serial.SerialException

    monkeypatch.setattr(discovery, "open_port", refuse)
    assert discovery.identify_port("busy")["status"] == "busy"

    monkeypatch.setattr(discovery, "open_port", lambda name: MagicMock())
    monkeypatch.setattr(discovery, "exchange", lambda *a, **k: {"DEVICE": "OTHER", "PROTOCOL_VERSION": "1"})
    assert discovery.identify_port("other")["status"] == "mismatch"

    def silent(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(discovery, "exchange", silent)
    assert discovery.identify_port("silent")["status"] == "timeout"


def test_platform_io_errors_become_port_status(monkeypatch):
    class FakeTermiosError(Exception):
        pass

    connection = MagicMock()
    connection.flush.side_effect = FakeTermiosError("Device not configured")
    monkeypatch.setattr(discovery, "open_port", lambda name: connection)
    result = discovery.identify_port("p")
    assert result["status"] == "error"
    assert "Device not configured" in result["detail"]

    def vanished(name):
        raise FakeTermiosError("gone")

    monkeypatch.setattr(discovery, "open_port", vanished)
    assert discovery.identify_port("p")["status"] == "busy"


def test_probe_stops_when_overall_budget_is_exhausted(monkeypatch):
    times = iter([0, 0, 2])
    monkeypatch.setattr(discovery.time, "monotonic", lambda: next(times))
    identify = MagicMock(return_value={"port": "one", "status": "match"})
    monkeypatch.setattr(discovery, "identify_port", identify)
    assert len(discovery.probe_ports(["one", "two"], overall_timeout=1)) == 1
    identify.assert_called_once()


def test_probe_targets_usb_ports_only_by_default(monkeypatch):
    ports = [{"device": "bt", "vid": None}, {"device": "usb", "vid": 1}]
    monkeypatch.setattr(discovery, "list_candidate_ports", lambda: ports)
    identify = MagicMock(return_value={"port": "x", "status": "match"})
    monkeypatch.setattr(discovery, "identify_port", identify)
    discovery.probe_ports()
    assert [call.args[0] for call in identify.call_args_list] == ["usb"]


def test_device_session_invalidates_after_timeout(monkeypatch):
    connection = MagicMock()
    session = discovery.DeviceSession("port")
    session.connection = connection

    def time_out(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(discovery, "exchange", time_out)
    with pytest.raises(TimeoutError):
        session.request("GET_SETTINGS")
    assert session.connection is None
    connection.close.assert_called_once_with()
