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
    monkeypatch.setattr(recorder, "enter_capture_mode", lambda *args: (1, 2, "serial"))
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
