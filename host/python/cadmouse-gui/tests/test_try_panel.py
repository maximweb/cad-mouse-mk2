import json
import queue
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cadmouse import limits, view
from cadmouse_gui.app import create_app
from cadmouse_gui.capture_session import CaptureSession
from cadmouse_gui.capture_worker import describe_scene
from cadmouse_gui.try_view import changed_powers, try_status

THREADS = SimpleNamespace(Process=threading.Thread, Queue=queue.Queue, Event=threading.Event)
SETTINGS = {**limits.DEFAULT_LIMITS, "ISOLATION_POWER": 3.0, "RESPONSE_CURVE_POWER": 3.0}


class FakeController:
    def __init__(self):
        self.calls = []

    def call(self, operation, *args):
        self.calls.append((operation, *args))
        return "port" if operation == "suspend" else None


def live_recorder(duration, on_frame, port, serial_number, stop, on_start, on_end):
    """Pushes the knob to the right until stopped."""
    on_start({"settings": SETTINGS})
    index = 0
    while not stop.wait(0.005):
        on_frame({"timestamp_us": index * 5000, "output": [1.0, 0, 0, 0, 0, 0]})
        index += 1
    on_end()
    return {"returned_to_normal": True}


def wait_for(condition):
    for _ in range(500):
        if condition():
            return
        threading.Event().wait(0.01)
    raise AssertionError("timed out")


def test_trial_streams_the_cube_and_takes_commands(monkeypatch):
    sent = []
    monkeypatch.setattr("cadmouse.trial.open_during_capture", lambda *args: MagicMock())
    monkeypatch.setattr("cadmouse.trial.try_parameters", lambda connection, values, current: sent.append(values))
    controller = FakeController()
    session = CaptureSession(controller, context=THREADS, live_recorder=live_recorder)
    session.start_try()
    try:
        wait_for(lambda: session.live()["scene"] and session.live()["scene"]["stopped"])
        scene = session.live()["scene"]
        assert scene["framed"] and scene["sides"] == ["right"] and scene["faces"][0]["corners"]
        json.dumps(session.live())  # the page gets it as JSON
        session.command(("set", "ISOLATION_POWER", 4))
        wait_for(lambda: session.snapshot()["trial"]["values"]["ISOLATION_POWER"] == 4)
        assert "away" not in scene["sides"] and "toward" not in scene["sides"]
        session.command(("mode", False))
        wait_for(lambda: not session.live()["scene"]["framed"])
    finally:
        session.close()

    state = session.snapshot()
    assert state["state"] == "finished", state["error"]
    assert changed_powers(state) == {"ISOLATION_POWER": 4}
    assert "Last tried: isolation 4" in try_status(state)
    assert sent[-1]["ISOLATION_POWER"] == 4
    assert controller.calls == [("suspend",), ("resume", "port")]


def test_scene_route_and_controls_exist():
    controller = SimpleNamespace(call=lambda *args: None, snapshot=lambda: {})
    app = create_app(controller)
    client = app.server.test_client()
    assert client.get("/try/scene").json == {"running": False, "scene": None}
    layout = client.get("/_dash-layout").get_data(as_text=True)
    for name in ("try-start", "try-isolation", "try-curve", "try-save", "try-canvas"):
        assert name in layout


@pytest.mark.parametrize("push, side", [(1.0, "away"), (-1.0, "toward")])
def test_depth_limits_are_reported_for_the_flash(push, side):
    motion = view.Motion()
    output = [0, push, 0, 0, 0, 0]
    motion.advance(output, 60)
    assert describe_scene(SimpleNamespace(speed_mode=True, motion=motion, output=output))["sides"] == [side]
