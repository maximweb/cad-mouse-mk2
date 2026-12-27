import json
import threading
from unittest.mock import MagicMock

import pytest

from cadmouse import capture, recorder


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Device:
    """Delivers the given reports 100 ms apart, then nothing."""

    def __init__(self, clock, reports):
        self.clock = clock
        self.reports = list(reports)

    def read(self, size, timeout_ms):
        self.clock.now += 0.1
        return self.reports.pop(0) if self.reports else []


def report(counter, timestamp_us, seq=0):
    payload = bytearray(capture.FRAME_SIZE)
    payload[0:4] = seq.to_bytes(4, "little")
    payload[4:8] = (timestamp_us % 2**32).to_bytes(4, "little")
    payload[8] = (counter % 32) << capture.COUNTER_SHIFT
    return [capture.CAPTURE_REPORT_ID, *payload]


def test_read_frames_skips_warmup_and_counts_losses_across_a_timestamp_wrap():
    clock = Clock()
    base = 2**32 - 150_000
    # Four warm-up frames, then counters 4, 5 and 7: one frame is missing.
    reports = [report(index, base - 500_000 + index * 100_000, index) for index in range(4)]
    reports += [report(4, base, 10), report(5, base + 100_000, 11), report(7, base + 300_000, 15)]
    frames = []

    summary = recorder.read_frames(Device(clock, reports), 0.3, frames.append, clock)

    assert summary["end"] == "duration"
    assert summary["frames"] == len(frames) == 3
    assert summary["lost_frames"] == 1
    assert summary["skipped_samples"] == 3
    assert summary["longest_silence_s"] == pytest.approx(0.1)
    assert summary["rate_hz"] == pytest.approx(6.7)
    assert frames[-1]["timestamp_us"] == base + 300_000


def test_read_frames_reports_a_silent_device():
    clock = Clock()

    summary = recorder.read_frames(Device(clock, []), 60, MagicMock(), clock)

    assert summary["end"] == "silence"
    assert summary["longest_silence_s"] >= recorder.SILENCE_LIMIT_S


def test_record_leaves_capture_mode_when_the_device_cannot_be_opened(monkeypatch):
    monkeypatch.setattr(recorder, "enter_capture_mode", lambda *args: ((1, 2, "serial"), {}))
    monkeypatch.setattr(recorder, "open_capture_device", MagicMock(side_effect=recorder.CaptureError("held")))
    leave = MagicMock(return_value=True)
    monkeypatch.setattr(recorder, "exit_capture_mode", leave)

    with pytest.raises(recorder.CaptureError):
        recorder.record(1, MagicMock(), hid_module=MagicMock())
    leave.assert_called_once_with(None, "serial")


def test_open_capture_device_picks_the_vendor_collection():
    hid_module = MagicMock()
    hid_module.enumerate.return_value = [
        {"usage_page": 1, "serial_number": "abc", "path": b"mouse"},
        {"usage_page": recorder.VENDOR_USAGE_PAGE, "serial_number": "other", "path": b"other"},
        {"usage_page": recorder.VENDOR_USAGE_PAGE, "serial_number": "ABC", "path": b"capture"},
    ]

    device = recorder.open_capture_device((1, 2, "abc"), hid_module)

    device.open_path.assert_called_once_with(b"capture")


def test_start_delay_is_not_reported_as_silence():
    clock = Clock()
    # Nothing arrives for a second, then two frames 100 ms apart.
    reports = [[]] * 10 + [report(0, 0), report(1, 100_000)]

    summary = recorder.read_frames(Device(clock, reports), 1.0, MagicMock(), clock)

    assert summary["longest_silence_s"] == pytest.approx(0.1)


def test_exit_capture_mode_waits_for_the_rebooted_device(monkeypatch):
    modes = iter(["CAPTURE", "NORMAL"])
    sent = []

    def fake_exchange(connection, command):
        sent.append(command)
        return {"mode": next(modes)} if command == "GET_CAPTURE_STATUS" else {}

    monkeypatch.setattr(recorder, "connect_settings_port", lambda *args: (MagicMock(), "port"))
    monkeypatch.setattr(recorder, "exchange", fake_exchange)
    monkeypatch.setattr(recorder.time, "sleep", lambda seconds: None)

    assert recorder.exit_capture_mode() is True
    assert sent == ["GET_CAPTURE_STATUS", "EXIT_CAPTURE_MODE", "GET_CAPTURE_STATUS"]


def test_context_is_read_before_the_device_enters_capture_mode(monkeypatch):
    sent = []

    def fake_exchange(connection, command):
        sent.append(command)
        return {"mode": "NORMAL", "PROTOCOL_VERSION": "1"}

    monkeypatch.setattr(recorder, "connect_settings_port", lambda *args: (MagicMock(), "port"))
    monkeypatch.setattr(recorder, "_usb_identity", lambda name: (1, 2, "serial"))
    monkeypatch.setattr(recorder, "exchange", fake_exchange)
    monkeypatch.setattr(recorder, "fetch_settings", lambda connection: {"LED_BRIGHTNESS": 40})

    identity, context = recorder.enter_capture_mode()

    assert identity == (1, 2, "serial")
    assert context["settings"] == {"LED_BRIGHTNESS": 40}
    assert sent == ["GET_CAPTURE_STATUS", "HELLO", "GET_CALIBRATION_DATA", "ENTER_CAPTURE_MODE"]


def test_open_ended_recording_ends_when_stopped():
    clock = Clock()
    stop = threading.Event()
    reports = [report(index, index * 100_000) for index in range(20)]

    def stop_after_three(frame):
        if frame["counter"] == 7:
            stop.set()

    summary = recorder.read_frames(Device(clock, reports), None, stop_after_three, clock, stop)

    assert summary["end"] == "stopped"
    assert summary["frames"] == 4
    assert summary["interval_ms_median"] == summary["interval_ms_max"] == 100.0


def test_record_to_csv_writes_rows_and_a_description(monkeypatch, tmp_path):
    def fake_record(duration, on_frame, **kwargs):
        on_frame({
            "counter": 1, "seq": 2, "timestamp_us": 3, "flags": 0,
            "raw_mT": [0.5] * 9, "pose": [1.0] * 6, "output": [0.0] * 6,
        })
        return {"frames": 1, "device": {"settings": {"LED_BRIGHTNESS": 40}}}

    monkeypatch.setattr(recorder, "record", fake_record)
    target = tmp_path / "missing" / "nested" / "run.csv"
    seen = []

    summary = recorder.record_to_csv(target, on_frame=seen.append)

    manifest = json.loads(target.with_name("run.json").read_text())
    header, row = target.read_text().splitlines()
    assert len(header.split(",")) == len(row.split(",")) == len(recorder.CSV_COLUMNS) == 25
    assert summary == {"frames": 1, "manifest": str(target.with_name("run.json"))}
    assert manifest["device"] == {"settings": {"LED_BRIGHTNESS": 40}}
    assert manifest["summary"] == {"frames": 1}
    assert len(seen) == 1
