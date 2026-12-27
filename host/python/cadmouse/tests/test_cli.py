import json
from unittest.mock import MagicMock

import pytest

from cadmouse import cli, discovery
from cadmouse.transport import ProtocolError


@pytest.fixture
def connection(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    monkeypatch.setattr(cli, "connect_settings_port", lambda *args: (connection, "port"))
    return connection


def set_exchange(monkeypatch, result=None, error=None):
    mock = MagicMock(return_value=result, side_effect=error)
    monkeypatch.setattr(cli, "exchange", mock)
    return mock


def test_telemetry_commands_request_the_selected_snapshot(connection, monkeypatch, capsys):
    exchange = set_exchange(monkeypatch, {"state": "RUNNING", "s1_x": "1.25"})
    assert cli.main(["telemetry", "sensor"]) == 0
    exchange.assert_called_with(connection, "GET_SENSOR_DATA")
    assert "state=RUNNING s1_x=1.25" in capsys.readouterr().out
    assert cli.main(["telemetry", "hid"]) == 0
    exchange.assert_called_with(connection, "GET_HID_DATA")


def test_capture_commands_send_the_matching_request(connection, monkeypatch, capsys):
    exchange = set_exchange(monkeypatch, {"mode": "CAPTURE"})
    assert cli.main(["capture", "status"]) == 0
    exchange.assert_called_with(connection, "GET_CAPTURE_STATUS")
    assert cli.main(["capture", "enter"]) == 0
    exchange.assert_called_with(connection, "ENTER_CAPTURE_MODE")
    assert cli.main(["capture", "exit"]) == 0
    exchange.assert_called_with(connection, "EXIT_CAPTURE_MODE")


def test_telemetry_reports_device_errors(connection, monkeypatch, capsys):
    set_exchange(monkeypatch, error=ProtocolError("NO_DATA state=BOOT"))
    assert cli.main(["telemetry", "hid"]) == 1
    assert "NO_DATA state=BOOT" in capsys.readouterr().err


def test_json_flag_works_before_or_after_subcommand_and_reports_errors(connection, monkeypatch, capsys):
    set_exchange(monkeypatch, {"state": "RUNNING"})
    for argv in (["--json", "telemetry", "hid"], ["telemetry", "hid", "--json"]):
        assert cli.main(argv) == 0
        assert json.loads(capsys.readouterr().out) == {"ok": True, "data": {"state": "RUNNING"}}
    set_exchange(monkeypatch, error=ProtocolError("NO_DATA"))
    assert cli.main(["telemetry", "hid", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "ok": False,
        "error": {"code": "device_error", "message": "NO_DATA"},
    }


def test_ports_list_without_opening_ports(monkeypatch, capsys):
    ports = [{"device": "COM7", "vid": None, "pid": None}]
    open_port = MagicMock()
    monkeypatch.setattr(cli, "list_candidate_ports", lambda: ports)
    monkeypatch.setattr(discovery, "open_port", open_port)
    assert cli.main(["ports", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "data": ports}
    open_port.assert_not_called()


def test_ports_default_output_is_a_readable_table(monkeypatch, capsys):
    ports = [{"device": "COM7", "vid": 0x2E8A, "pid": 0x000A, "serial_number": None, "description": "Dev"}]
    monkeypatch.setattr(cli, "list_candidate_ports", lambda: ports)
    assert cli.main(["ports"]) == 0
    out = capsys.readouterr().out
    assert "2E8A:000A" in out
    assert "{" not in out


def test_probe_prompt_declines_and_requires_a_terminal(monkeypatch, capsys):
    targets = [{"device": "usb", "vid": 1}]
    probe = MagicMock(return_value=[])
    monkeypatch.setattr(cli, "list_candidate_ports", lambda: targets)
    monkeypatch.setattr(cli, "probe_ports", probe)
    stdin = MagicMock()
    monkeypatch.setattr("sys.stdin", stdin)

    stdin.isatty.return_value = False
    assert cli.main(["ports", "--probe"]) == 2
    stdin.isatty.return_value = True
    stdin.readline.return_value = "n\n"
    assert cli.main(["ports", "--probe"]) == 2
    probe.assert_not_called()
    stdin.readline.return_value = "y\n"
    assert cli.main(["ports", "--probe"]) == 0
    probe.assert_called_once()


def test_probe_all_includes_non_usb_ports(monkeypatch, capsys):
    ports = [{"device": "bt", "vid": None}, {"device": "usb", "vid": 1}]
    probe = MagicMock(return_value=[])
    monkeypatch.setattr(cli, "list_candidate_ports", lambda: ports)
    monkeypatch.setattr(cli, "probe_ports", probe)
    assert cli.main(["ports", "--probe", "--yes", "--all"]) == 0
    assert probe.call_args.args[0] == ports
    assert cli.main(["ports", "--probe", "--yes"]) == 0
    assert probe.call_args.args[0] == [ports[1]]


@pytest.mark.parametrize("argv", [["-v", "get"], ["get", "--verbose"]])
def test_verbose_logs_to_stderr_and_keeps_json_clean(monkeypatch, capsys, argv):
    def connect(*args):
        discovery.logger.debug("looking for the device")
        raise RuntimeError("nothing found")

    monkeypatch.setattr(cli, "connect_settings_port", connect)

    assert cli.main([*argv, "--json"]) == 1
    captured = capsys.readouterr()
    assert "DEBUG" in captured.err and "looking for the device" in captured.err
    assert json.loads(captured.out)["ok"] is False

    assert cli.main(["get", "--json"]) == 1
    assert capsys.readouterr().err == ""


def test_warnings_are_logged_by_default_without_color_when_captured(monkeypatch, capsys):
    def connect(*args):
        discovery.logger.warning("port is busy")
        discovery.logger.info("not shown")
        raise RuntimeError("nothing found")

    monkeypatch.setattr(cli, "connect_settings_port", connect)
    monkeypatch.delenv("FORCE_COLOR", raising=False)

    assert cli.main(["get"]) == 1
    error_output = capsys.readouterr().err
    assert "WARNING  test_cli" in error_output and "port is busy" in error_output
    assert "not shown" not in error_output
    assert "\x1b[" not in error_output


def test_capture_record_writes_frames_and_prints_the_summary(monkeypatch, capsys, tmp_path):
    def fake_record(duration, on_frame, port, serial_number):
        on_frame({
            "counter": 1, "seq": 2, "timestamp_us": 3, "flags": 0,
            "raw_mT": [0.5] * 9, "pose": [1.0] * 6, "output": [0.0] * 6,
        })
        return {"frames": 1, "end": "duration", "device": {"settings": {"LED_BRIGHTNESS": 40}}}

    monkeypatch.setattr(cli, "record", fake_record)
    target = tmp_path / "missing" / "nested" / "run.csv"

    assert cli.main(["capture", "record", "--seconds", "1", "--out", str(target), "--json"]) == 0

    manifest_path = target.with_name("run.json")
    assert json.loads(capsys.readouterr().out) == {
        "ok": True,
        "data": {"frames": 1, "end": "duration", "manifest": str(manifest_path)},
    }
    manifest = json.loads(manifest_path.read_text())
    assert manifest["device"] == {"settings": {"LED_BRIGHTNESS": 40}}
    assert manifest["summary"] == {"frames": 1, "end": "duration"}
    assert manifest["csv"] == "run.csv"
    assert cli.main(["capture", "record", "--out", str(manifest_path)]) == 2
    header, row = target.read_text().splitlines()
    assert len(header.split(",")) == len(row.split(",")) == 25
    assert cli.main(["capture", "record"]) == 2
