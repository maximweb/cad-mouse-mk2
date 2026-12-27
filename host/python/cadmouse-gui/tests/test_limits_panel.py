import json
import math
import queue
import threading
import time
from types import SimpleNamespace

from plotly.utils import PlotlyJSONEncoder

from cadmouse import limits
from cadmouse_gui.app import create_app
from cadmouse_gui.capture_session import CaptureSession
from cadmouse_gui.limits_view import guide_text, suggestion_table

THREADS = SimpleNamespace(Process=threading.Thread, Queue=queue.Queue, Event=threading.Event)


class FakeController:
    def __init__(self):
        self.calls = []

    def call(self, operation, *args):
        self.calls.append((operation, *args))
        return "port" if operation == "suspend" else None


def guided_recorder(session_holder, pressed):
    """A recorder for a user who does every asked move, with `pressed` sent as commands on the way."""

    def recorder(path, duration, port, serial_number, stop, on_frame):
        poses, counter = [], 0

        def feed(pose, seconds=1.0):
            nonlocal counter
            for _ in range(round(seconds / 0.02)):
                poses.append(pose)
                on_frame({"counter": counter % 32, "timestamp_us": counter * 20000, "pose": pose,
                          "raw_mT": [0.0] * 9, "output": [0.0] * 6})
                counter += 1

        session = session_holder[0]
        for _ in range(200):
            if stop.is_set():
                break
            feed([0.0] * 6)
            time.sleep(0.05)  # like a person, wait until the latest event is shown
            guide = session.snapshot()["guide"]
            if guide["reviewing"]:
                for name in pressed.pop("review", ["finish"]):
                    session.command(name)
                feed([0.0] * 6)
                continue
            if guide["move"] is None:
                continue
            _, axis, sign = limits.MOVES[guide["move"]]
            pose = [0.0] * 6
            pose[axis] = sign * (math.radians(5) if axis >= 3 else 1.2)
            feed(pose)
            feed([0.0] * 6)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("x,y,z,rx,ry,rz\n" + "".join(",".join(map(str, p)) + "\n" for p in poses))
        path.with_suffix(".json").write_text(json.dumps({"device": {"settings": limits.DEFAULT_LIMITS}}))
        return {"end": "stopped"}

    return recorder


def test_guided_session_runs_in_the_capture_session_and_suggests_limits(tmp_path):
    holder, pressed = [], {"review": ["redo"]}
    controller = FakeController()
    session = CaptureSession(controller, guided_recorder(holder, pressed), THREADS)
    holder.append(session)
    session.start_limits(3, str(tmp_path / "limits.csv"))
    session._thread.join(30)

    state = session.snapshot()
    assert state["state"] == "finished", state["error"]
    assert state["kind"] == "limits" and state["guide"]["complete"]
    assert len(json.loads((tmp_path / "limits.json").read_text())["moves"]) == 36
    rows = {row["setting"]: row for row in state["suggestion"]}
    assert rows["NORMALIZATION_X_MAX"]["suggested"] == 1.1
    assert controller.calls == [("suspend",), ("resume", "port")]
    assert guide_text(state)[0] == "Session finished."
    assert "slide right" in json.dumps(suggestion_table(state["suggestion"]), cls=PlotlyJSONEncoder)


def test_rounds_below_the_minimum_are_refused():
    session = CaptureSession(FakeController(), context=THREADS)
    try:
        session.start_limits(2)
    except ValueError as error:
        assert "at least 3" in str(error)
    else:
        raise AssertionError("two rounds were accepted")


def test_feedback_stays_while_the_same_move_is_asked_again():
    session = CaptureSession(FakeController(), context=THREADS)

    def event(kind, index, **values):
        session._on_event({"kind": kind, "move": "press", "index": index, "total": 36, "round": 1,
                           "seen": None, **values})
        return session.snapshot()["guide"]["message"]

    assert event("prompt", 0) == ""
    assert "slide left" in event("wrong_move", 0, seen="slide_left")
    assert "slide left" in event("prompt", 0)
    assert event("accepted", 0) == "OK, let go."
    assert event("prompt", 1) == ""


def test_dashboard_contains_the_limit_controls():
    controller = SimpleNamespace(call=lambda *args: None, snapshot=lambda: {})
    layout = json.dumps(create_app(controller).layout, cls=PlotlyJSONEncoder)
    for name in ("limits-start", "limits-redo", "limits-skip", "limits-finish", "limits-apply"):
        assert name in layout


def prompting_recorder(path, duration, port, serial_number, stop, on_frame):
    """Rests until the first move is asked, then ends; a spawned process can import it."""
    for index in range(50):
        on_frame({"counter": index % 32, "timestamp_us": index * 20000, "pose": [0.0] * 6,
                  "raw_mT": [0.0] * 9, "output": [0.0] * 6})
    path.with_suffix(".json").write_text(json.dumps({"device": {"settings": limits.DEFAULT_LIMITS}}))
    path.write_text("x,y,z,rx,ry,rz\n")
    return {"end": "stopped"}


def test_events_and_commands_cross_the_process_boundary(tmp_path):
    session = CaptureSession(FakeController(), prompting_recorder)
    session.start_limits(3, str(tmp_path / "limits.csv"))
    session.command("skip")
    session._thread.join(60)
    state = session.snapshot()
    assert state["guide"]["total"] == 36 and state["guide"]["move"] in limits.MOVES
    assert "no recorded moves" in state["error"]
