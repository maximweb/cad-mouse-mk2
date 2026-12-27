import json
import plistlib
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cadmouse import discovery, transport
from cadmouse.transport import serial


def usb_port(device, location, serial_number, interface=None, vid=1, pid=2):
    return SimpleNamespace(
        device=device,
        location=location,
        serial_number=serial_number,
        interface=interface,
        vid=vid,
        pid=pid,
        product="unrelated product text",
        description="USB serial port",
    )


@pytest.fixture(autouse=True)
def no_os_lookup(monkeypatch):
    # Keep tests independent of the host OS and of whatever is plugged into it.
    monkeypatch.setattr(discovery.sys, "platform", "linux")


def test_matching_ports_uses_usb_presence_not_device_identity(monkeypatch):
    target = usb_port("target", "1-1", "serial-1", vid=10, pid=20)
    unrelated_usb = usb_port("other-usb", "1-2", "serial-2", vid=30, pid=40)
    non_usb = usb_port("bluetooth", None, None, vid=None, pid=None)
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: [target, unrelated_usb, non_usb])

    assert discovery.matching_ports() == [target, unrelated_usb]


def test_interface_string_identifies_settings_port_without_probe(monkeypatch):
    primary = usb_port("primary", "1-1", "serial-1", interface="TinyUSB Serial")
    settings = usb_port("settings", "1-1", "serial-1", interface="Settings CLI")
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: [primary, settings])
    probe = MagicMock()
    monkeypatch.setattr(discovery, "is_settings_port", probe)

    assert discovery.identify_device_ports() == ("primary", "settings")
    probe.assert_not_called()


def test_unique_pair_uses_hello_fallback_only_on_pair(monkeypatch):
    primary = usb_port("primary", "1-1:1.0", "serial-1")
    settings = usb_port("settings", "1-1:1.1", "serial-1")
    unrelated = usb_port("unrelated", "1-2:1.0", "serial-2")
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: [primary, settings, unrelated])
    probed = []

    def is_settings(port_name):
        probed.append(port_name)
        return port_name == "settings"

    monkeypatch.setattr(discovery, "is_settings_port", is_settings)

    assert discovery.identify_device_ports() == ("primary", "settings")
    assert probed == ["settings"]


def test_multiple_unlabeled_pairs_fail_without_probing(monkeypatch):
    ports = [
        usb_port("a-primary", "1-1:1.0", "serial-a"),
        usb_port("a-settings", "1-1:1.1", "serial-a"),
        usb_port("b-primary", "1-2:1.0", "serial-b"),
        usb_port("b-settings", "1-2:1.1", "serial-b"),
    ]
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: ports)
    probe = MagicMock()
    monkeypatch.setattr(discovery, "is_settings_port", probe)

    with pytest.raises(RuntimeError, match="found 2 candidate pairs"):
        discovery.identify_device_ports()
    probe.assert_not_called()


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


def test_unnumbered_pair_is_probed_on_both_ports(monkeypatch):
    ports = [usb_port("first", "1-1", "serial-1"), usb_port("second", "1-1", "serial-1")]
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: ports)
    probe = MagicMock(side_effect=lambda name: name == "second")
    monkeypatch.setattr(discovery, "is_settings_port", probe)

    assert discovery.identify_device_ports() == ("first", "second")
    assert probe.call_count == 2


def test_macos_lookup_names_ports_from_the_cdc_control_interface(monkeypatch):
    def interface(number, usb_class, name=None, device=None):
        node = {"locationID": 1, "bInterfaceNumber": number, "bInterfaceClass": usb_class}
        if name:
            node["kUSBString"] = name
        if device:
            node["IORegistryEntryChildren"] = [{"IORegistryEntryChildren": [{"IOCalloutDevice": device}]}]
        return node

    registry = [
        interface(0, 2, "Primary"),
        interface(1, 10, device="first"),
        interface(3, 2, "Settings CLI"),
        interface(4, 10, device="second"),
    ]
    completed = MagicMock(stdout=plistlib.dumps(registry))
    monkeypatch.setattr(discovery.subprocess, "run", lambda *args, **kwargs: completed)
    monkeypatch.setattr(discovery.sys, "platform", "darwin")
    ports = [usb_port("first", "1-1", "serial-1"), usb_port("second", "1-1", "serial-1")]
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: ports)

    assert discovery.identify_device_ports() == ("first", "second")


@pytest.mark.parametrize("single", [True, False])
def test_windows_lookup_reads_names_by_com_port(monkeypatch, single):
    entry = {"Port": "USB Serial Device (COM4)", "Name": "Settings CLI"}
    output = json.dumps(entry if single else [entry]).encode()
    monkeypatch.setattr(discovery.subprocess, "run", lambda *args, **kwargs: MagicMock(stdout=output))

    assert discovery._windows_interface_names() == {"COM4": "Settings CLI"}


def test_listing_assigns_roles_by_name_without_opening_ports(monkeypatch):
    ports = [
        usb_port("a-primary", "1-1:1.0", "serial-a", interface="TinyUSB Serial"),
        usb_port("a-settings", "1-1:1.3", "serial-a", interface="Settings CLI"),
        usb_port("b-primary", "1-2:1.0", "serial-b", interface="TinyUSB Serial"),
        usb_port("b-settings", "1-2:1.3", "serial-b", interface="Settings CLI"),
        usb_port("other", "1-3:1.0", "serial-c", interface="Other"),
    ]
    monkeypatch.setattr(discovery.list_ports, "comports", lambda: ports)
    opened = MagicMock()
    monkeypatch.setattr(discovery, "open_port", opened)

    roles = {entry["device"]: entry["role"] for entry in discovery.list_candidate_ports()}

    assert roles == {
        "a-primary": "upload",
        "a-settings": "settings",
        "b-primary": "upload",
        "b-settings": "settings",
        "other": None,
    }
    opened.assert_not_called()
