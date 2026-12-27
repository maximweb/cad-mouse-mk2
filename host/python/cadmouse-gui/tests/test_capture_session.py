import os
import queue
import threading
import time
from types import SimpleNamespace

import pytest

from cadmouse_gui import capture_worker
from cadmouse_gui.app import create_app
from cadmouse_gui.capture_session import CaptureSession
from cadmouse_gui.capture_view import capture_figure, capture_status, decimate
from cadmouse_gui.controller import DeviceController


def frame(counter):
    return {"counter": counter, "timestamp_us": counter * 1000,
            "raw_mT": [0.0] * 9, "pose": [0.0] * 6, "output": [0.0] * 6}


THREADS = SimpleNamespace(Process=threading.Thread, Queue=queue.Queue, Event=threading.Event)


def process_recorder(path, duration, stop, on_frame):
    """A recorder that a spawned process can import."""
    on_frame(frame(1))
    on_frame(frame(3))
    return {"end": "duration", "pid": os.getpid()}


class FakeController:
    def __init__(self):
        self.calls = []

    def call(self, operation, *args):
        self.calls.append((operation, *args))
        return "port" if operation == "suspend" else None


def test_session_records_until_stopped_and_hands_the_port_back(tmp_path):
    controller = FakeController()

    def recorder(path, duration, stop, on_frame):
        on_frame(frame(1))
        on_frame(frame(3))
        assert stop.wait(5)
        return {"end": "stopped"}

    session = CaptureSession(controller, recorder, THREADS)
    session.start(str(tmp_path / "run.csv"))
    with pytest.raises(RuntimeError, match="already running"):
        session.start(str(tmp_path / "other.csv"))
    session.close()

    state = session.snapshot()
    assert state["state"] == "finished"
    assert (state["frames"], state["lost"]) == (2, 1)
    assert controller.calls == [("suspend",), ("resume", "port")]


def test_session_reports_a_failed_recording(tmp_path):
    controller = FakeController()

    def recorder(*args, **kwargs):
        raise RuntimeError("driver holds the device")

    session = CaptureSession(controller, recorder, THREADS)
    session.start(str(tmp_path / "run.csv"))
    session.close()

    assert session.snapshot()["state"] == "failed"
    assert "driver holds the device" in session.snapshot()["error"]
    assert controller.calls[-1] == ("resume", "port")


def test_session_refuses_to_overwrite_or_use_another_file_type(tmp_path):
    existing = tmp_path / "run.csv"
    existing.write_text("keep")
    session = CaptureSession(FakeController())

    with pytest.raises(ValueError, match="already exists"):
        session.start(str(existing))
    with pytest.raises(ValueError, match=".csv"):
        session.start(str(tmp_path / "notes.txt"))
    assert existing.read_text() == "keep"


def test_controller_keeps_the_settings_port_quiet_while_suspended():
    controller = DeviceController()
    try:
        controller.call("suspend")
        with pytest.raises(RuntimeError, match="recording is running"):
            controller.call("probe")
        controller.call("resume", None)
        with pytest.raises(RuntimeError, match="Not connected"):
            controller.call("settings")
    finally:
        controller.close()


def test_decimation_keeps_spikes():
    values = [0.0] * 5000
    values[1234] = 9.0
    times, thinned = decimate(list(range(5000)), values, buckets=100)
    assert len(thinned) <= 200
    assert max(thinned) == 9.0
    assert times == sorted(times)


def test_capture_view_handles_empty_and_live_data():
    assert len(capture_figure([])["data"]) == 21
    assert len(capture_figure([frame(1), frame(2)])["data"][0]["x"]) == 2
    assert capture_status(CaptureSession(FakeController()).snapshot()) == "Not recording."


def test_dashboard_contains_the_capture_controls():
    controller = DeviceController()
    try:
        layout = str(create_app(controller).layout)
        for component in ("capture-start", "capture-stop", "capture-limit", "capture-graph"):
            assert component in layout
    finally:
        controller.close()


def test_recording_runs_in_a_separate_process_and_reports_back(tmp_path):
    session = CaptureSession(FakeController(), process_recorder)
    session.start(str(tmp_path / "run.csv"))
    session.close()

    state = session.snapshot()
    assert state["error"] is None
    assert state["summary"]["pid"] != os.getpid()
    assert (state["frames"], state["lost"], len(state["recent"])) == (2, 1, 2)


def test_slow_dashboard_does_not_block_or_miscount_the_recording():
    messages = queue.Queue(maxsize=1)
    messages.put("unread")

    def recorder(path, duration, stop, on_frame):
        for counter in (1, 2, 4):
            on_frame(frame(counter))
            time.sleep(capture_worker.BATCH_SECONDS * 2)
        # Make room for the final two messages, which must not be dropped.
        messages.maxsize = 0
        return {"end": "duration"}

    capture_worker.run_recording(recorder, "run.csv", None, threading.Event(), messages)

    received = [messages.get_nowait() for _ in range(messages.qsize())]
    assert received[1][2:] == (3, 1)
    assert received[2] == ("done", {"end": "duration"}, None)


def test_pose_rotation_is_plotted_in_degrees_on_its_own_axis():
    moved = frame(1)
    moved["pose"] = [0.5, 0.0, 0.0, 0.0, 0.0, 3.14159265 / 18]
    figure = capture_figure([moved])
    traces = {trace["name"]: trace for trace in figure["data"]}
    assert traces["rz (°)"]["y"][0] == pytest.approx(10.0)
    assert traces["rz (°)"]["yaxis"] == "y4"
    assert traces["x (mm)"]["yaxis"] == "y2"
    for axis in ("yaxis2", "yaxis4"):
        low, high = figure["layout"][axis]["range"]
        assert low == -high


def test_pose_axes_span_the_limits_and_grow_together():
    settings = {f"NORMALIZATION_{axis}_{bound}": value
                for axis, value in (("X", 2.0), ("Y", 1.0), ("Z", 1.0), ("RX", 5.0), ("RY", 5.0), ("RZ", 4.0))
                for bound in ("MIN", "MAX")}
    layout = capture_figure([frame(1)], settings=settings)["layout"]
    assert layout["yaxis2"]["range"][1] == pytest.approx(2.0 * 1.05)
    assert layout["yaxis4"]["range"][1] == pytest.approx(5.0 * 1.05)
    assert layout["yaxis3"]["range"] == [-1.05, 1.05]

    moved = frame(1)
    moved["pose"] = [-3.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    layout = capture_figure([moved], settings=settings)["layout"]
    assert layout["yaxis2"]["range"][1] == pytest.approx(3.0 * 1.05)
    assert layout["yaxis4"]["range"][1] == pytest.approx(7.5 * 1.05)
