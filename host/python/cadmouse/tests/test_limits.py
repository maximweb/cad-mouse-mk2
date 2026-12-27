from contextlib import contextmanager
import csv
import io
import json
import math
from pathlib import Path
import re
from unittest.mock import MagicMock

import pytest

from cadmouse import cli, limits, tuning
from cadmouse.settings import PARAMETER_TYPES

# Pose axis and sign each move drives, as a device would report it.
DRIVES = {
    "slide_left": (0, -1), "slide_right": (0, 1), "slide_away": (1, 1), "slide_toward": (1, -1),
    "press": (2, -1), "lift": (2, 1), "tilt_left": (4, -1), "tilt_right": (4, 1),
    "tilt_away": (3, -1), "tilt_toward": (3, 1), "twist_cw": (5, -1), "twist_ccw": (5, 1),
}


def pose(move, size):
    """A capture pose with `size` mm or degrees on the move's axis."""
    axis, sign = DRIVES[move]
    result = [0.0] * 6
    result[axis] = sign * (math.radians(size) if axis >= 3 else size)
    return result


class Hand:
    """Feeds a session the frames of a user doing what is asked."""

    def __init__(self, session):
        self.session, self.row, self.seconds, self.poses = session, 0, 0.0, []

    def hold(self, frame, seconds):
        for _ in range(round(seconds / 0.02)):
            self.session.feed(self.row, self.seconds, frame)
            self.poses.append(frame)
            self.row += 1
            self.seconds += 0.02

    def move(self, frame, seconds=1.0):
        self.hold([0.0] * 6, 1.0)
        self.hold(frame, seconds)
        self.hold([0.0] * 6, 1.0)


def answer(hand, prompt, size):
    """Make the asked move; rotations are four times as large as translations."""
    hand.move(pose(prompt.move, size * (4 if DRIVES[prompt.move][0] >= 3 else 1)))


def run_session(size_of, **options):
    events = []
    session = limits.Session(3, events.append, **options)
    hand = Hand(session)
    while not (session.done or session.reviewing):
        hand.hold([0.0] * 6, 1.0)
        prompt = [event for event in events if event.kind == "prompt"][-1]
        answer(hand, prompt, size_of(prompt.move, prompt.round))
    return session, hand, events


def by_setting(rows):
    return {row["setting"]: row for row in rows}


def test_session_asks_every_move_three_times_and_suggests_limits():
    session, _, events = run_session(lambda move, number: 1.2)
    assert len(session.records) == 36
    assert not [event for event in events if event.kind == "repeat"]
    rows = by_setting(limits.suggest_limits(session.records, limits.DEFAULT_LIMITS))
    assert rows["NORMALIZATION_X_MAX"]["move"] == "slide_right"
    assert rows["NORMALIZATION_X_MAX"]["suggested"] == 1.1  # 90 % of 1.2 mm, to 0.05
    assert rows["NORMALIZATION_X_MIN"]["move"] == "slide_left"
    assert rows["NORMALIZATION_RX_MAX"]["suggested"] == 4.3  # 90 % of 4.8 degrees, to 0.1
    assert rows["NORMALIZATION_Z_MIN"]["suggested"] == 1.1


def test_values_above_the_default_are_suggested_and_noted():
    session, _, _ = run_session(lambda move, number: 2.5)
    rows = by_setting(limits.suggest_limits(session.records, {}))
    assert rows["NORMALIZATION_Z_MAX"]["suggested"] == 2.25
    assert rows["NORMALIZATION_Z_MAX"]["notes"] == ["above the default of 1"]


def test_rotation_directions_share_a_value_only_when_they_are_close():
    def size(move, number):
        return {"tilt_left": 1.1, "twist_cw": 1.6, "slide_left": 1.1}.get(move, 1.2)

    session, _, _ = run_session(size)
    rows = by_setting(limits.suggest_limits(session.records, {}))
    tilts = rows["NORMALIZATION_RY_MAX"], rows["NORMALIZATION_RY_MIN"]
    assert tilts[0]["suggested"] == tilts[1]["suggested"] == 4.1  # 90 % of the pooled 4.6 degrees
    assert "same value for both directions" in tilts[0]["notes"]
    assert rows["NORMALIZATION_RZ_MAX"]["suggested"] == 4.3
    assert rows["NORMALIZATION_RZ_MIN"]["suggested"] == 5.8
    assert rows["NORMALIZATION_X_MIN"]["suggested"] == 1.0  # translation is never paired


def test_a_varying_move_is_asked_again_once_and_the_new_repetitions_count():
    def size(move, number):
        return {1: 0.7, 2: 1.6}.get(number, 1.2) if move == "slide_left" else 1.2

    session, _, events = run_session(size)
    assert [event.move for event in events if event.kind == "repeat"] == [("slide_left",)]
    row = by_setting(limits.suggest_limits(session.records, {}))["NORMALIZATION_X_MIN"]
    assert row["held"] == [1.2, 1.2, 1.2]
    assert row["notes"] == []


def test_more_rounds_all_count_and_one_outlier_does_not_repeat_the_move():
    def size(move, number):
        return 2.0 if (move, number) == ("slide_left", 2) else 1.2

    session, _, events = run_session(size, rounds=5)
    assert len(session.records) == 60
    assert not [event for event in events if event.kind == "repeat"]
    row = by_setting(limits.suggest_limits(session.records, {}, rounds=5))["NORMALIZATION_X_MIN"]
    assert len(row["held"]) == 5


@pytest.mark.parametrize("asked, made", [("slide_left", "slide_away"), ("slide_left", "slide_right"),
                                         ("press", "lift"), ("twist_cw", "tilt_left")])
def test_another_movement_is_not_accepted(asked, made):
    frames = [pose(made, 8 if DRIVES[made][0] >= 3 else 1.2)]
    held, seen = limits.judge_move([limits.pose_in_units(frame) for frame in frames], asked)
    assert held is None and seen == made


def test_wrong_weak_and_short_moves_are_repeated_and_redo_and_skip_work():
    events = []
    session = limits.Session(3, events.append)
    hand = Hand(session)
    hand.hold([0.0] * 6, 1.0)
    asked = events[-1].move
    full = 8 if DRIVES[asked][0] >= 3 else 1.2
    wrong = "twist_cw" if DRIVES[asked][0] != 5 else "slide_left"
    hand.move(pose(wrong, 8 if wrong == "twist_cw" else 1.2))
    assert [event.seen for event in events if event.kind == "wrong_move"] == [wrong]
    hand.move(pose(asked, full), seconds=0.1)
    assert "too_short" in [event.kind for event in events] and not session.records
    hand.move(pose(asked, full * 0.42))  # past the start threshold, short of a deliberate move
    assert "too_weak" in [event.kind for event in events] and not session.records
    hand.move(pose(asked, full))
    assert len(session.records) == 1
    session.redo()
    assert not session.records
    session.skip()
    assert not session.records and events[-1].kind == "skipped"


def test_the_last_move_can_be_redone_before_finishing():
    session, hand, events = run_session(lambda move, number: 1.2, confirm=True)
    assert session.reviewing and not session.done and events[-1].kind == "review"
    session.redo()
    assert len(session.records) == 35 and not session.reviewing
    hand.hold([0.0] * 6, 1.0)
    answer(hand, events[-1], 1.2)
    assert session.reviewing
    session.finish()
    assert session.done and len(session.records) == 36


def test_defaults_match_the_firmware():
    config = Path(__file__).parents[4] / "firmware" / "include" / "config.h"
    if not config.is_file():
        pytest.skip("firmware sources are not available")
    defines = dict(re.findall(r"#define (NORMALIZATION_\w+) ([\d.]+)f", config.read_text()))
    assert {name: float(value) for name, value in defines.items()} == limits.DEFAULT_LIMITS


def write_session(path):
    session, hand, _ = run_session(lambda move, number: 1.2)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("x", "y", "z", "rx", "ry", "rz"))
        writer.writerows(hand.poses)
    description = {"device": {"settings": limits.DEFAULT_LIMITS}, "moves": session.records}
    path.with_suffix(".json").write_text(json.dumps(description))
    return path


def test_suggest_and_apply_from_a_session_file(tmp_path, monkeypatch, capsys):
    path = write_session(tmp_path / "session.csv")
    assert cli.main(["limits", "suggest", str(path), "--json"]) == 0
    rows = by_setting(json.loads(capsys.readouterr().out)["data"])
    assert rows["NORMALIZATION_X_MAX"]["suggested"] == 1.1

    device = {name: "1" for name in PARAMETER_TYPES}
    device.update({name: str(value) for name, value in limits.DEFAULT_LIMITS.items()})
    device.update(LED_RUNNING_COLOR="FFFFFF", LED_RUNNING_WITHOUT_CALIBRATION_COLOR="FF6600",
                  LED_INPUT_GLOW_COLOR="00FFFF")
    device.update({name: "FFFFFF" for name, kind in PARAMETER_TYPES.items() if kind == "rgb24"})
    sent = []

    def exchange(connection, command):
        sent.append(command)
        name, _, value = command.removeprefix("SET_PARAMETER ").partition("=")
        return {name: value}

    connection = MagicMock()
    monkeypatch.setattr(cli, "connect_settings_port", lambda *args: (connection, "port"))
    monkeypatch.setattr(cli, "fetch_settings", lambda connection: __import__("cadmouse").settings.parse_settings(device))
    monkeypatch.setattr(tuning, "exchange", exchange)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert cli.main(["limits", "apply", str(path)]) == 2  # no terminal to confirm in
    assert not sent
    assert cli.main(["limits", "apply", str(path), "--yes"]) == 0
    assert "SET_PARAMETER NORMALIZATION_X_MAX=1.10000002384185791015625" in sent
    backup = next(tmp_path.glob("session-backup-*.json"))
    assert json.loads(backup.read_text())["NORMALIZATION_X_MAX"] == 1.7


def test_suggest_in_a_terminal_offers_to_apply(tmp_path, monkeypatch, capsys):
    path = write_session(tmp_path / "session.csv")
    connect = MagicMock()
    monkeypatch.setattr(cli, "connect_settings_port", connect)
    monkeypatch.setattr(cli, "interactive", lambda args: True)
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))
    assert cli.main(["limits", "suggest", str(path)]) == 0
    output = capsys.readouterr()
    assert "slide left" in output.out and "Nothing applied." in output.out
    assert "Apply these limits to the device now?" in output.err
    connect.assert_not_called()


def test_a_capture_that_never_starts_leaves_no_file(tmp_path, monkeypatch, capsys):
    def record_to_csv(path, *args, **kwargs):
        path.write_text("header\n")
        raise RuntimeError("the HID device is in use")

    monkeypatch.setattr(cli, "record_to_csv", record_to_csv)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert cli.main(["limits", "record", "--out", str(tmp_path / "s.csv")]) == 1
    error = capsys.readouterr().err
    assert "ERROR" in error and "the HID device is in use" in error
    assert not (tmp_path / "s.csv").exists()
    assert cli.main(["limits", "record", "--rounds", "2"]) == 2


def test_record_writes_a_session_that_suggest_can_read(tmp_path, monkeypatch, capsys):
    def record_to_csv(path, duration, port, serial_number, stop, on_frame):
        poses = []
        seconds = 0.0

        def feed(frame_pose, length):
            nonlocal seconds
            for _ in range(round(length / 0.02)):
                poses.append(frame_pose)
                on_frame({"timestamp_us": int(seconds * 1e6), "pose": frame_pose})
                seconds += 0.02

        while not stop.is_set():
            feed([0.0] * 6, 1.0)
            if stop.is_set():
                break
            asked = re.findall(r"> (.+)|\u25b6 (.+)", capsys.readouterr().err)[-1]
            asked = "".join(asked)
            move = next(name for name, (text, *_) in limits.MOVES.items() if text == asked)
            feed(pose(move, 8 if DRIVES[move][0] >= 3 else 1.2), 1.0)
            feed([0.0] * 6, 1.0)
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("x", "y", "z", "rx", "ry", "rz"))
            writer.writerows(poses)
        path.with_suffix(".json").write_text(json.dumps({"device": {"settings": limits.DEFAULT_LIMITS}}))
        return {"end": "stopped", "lost_frames": 0}

    monkeypatch.setattr(cli, "record_to_csv", record_to_csv)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert cli.main(["limits", "record", "--out", str(tmp_path / "s.csv"), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["complete"] and by_setting(data["limits"])["NORMALIZATION_X_MAX"]["suggested"] == 1.1
    assert len(json.loads((tmp_path / "s.json").read_text())["moves"]) == 36


def test_record_in_a_terminal_waits_to_start_and_to_finish_then_offers_to_apply(tmp_path, monkeypatch, capsys):
    keys = []

    @contextmanager
    def single_keys(stream):
        def pressed():
            taken, keys[:] = list(keys), []
            return taken

        yield pressed

    def record_to_csv(path, duration, port, serial_number, stop, on_frame):
        poses, seconds = [], 0.0

        def feed(frame_pose, length=1.0):
            nonlocal seconds
            for _ in range(round(length / 0.02)):
                poses.append(frame_pose)
                on_frame({"timestamp_us": int(seconds * 1e6), "pose": frame_pose})
                seconds += 0.02

        output = ""
        while "Press Enter to finish" not in output:
            feed([0.0] * 6)
            output += capsys.readouterr().err
            if "Press Enter to finish" in output:
                break
            asked = "".join(re.findall(r"(?:>|\u25b6) (.+)", output)[-1:])
            move = next(name for name, (text, *_) in limits.MOVES.items() if asked.startswith(text))
            feed(pose(move, 8 if DRIVES[move][0] >= 3 else 1.2))
            feed([0.0] * 6)
            output += capsys.readouterr().err
        assert not stop.is_set()
        keys.append("")  # finish
        feed([0.0] * 6)
        assert stop.is_set()
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("x", "y", "z", "rx", "ry", "rz"))
            writer.writerows(poses)
        path.with_suffix(".json").write_text(json.dumps({"device": {"settings": limits.DEFAULT_LIMITS}}))
        return {"end": "stopped", "lost_frames": 0, "returned_to_normal": True}

    connect = MagicMock()
    monkeypatch.setattr(cli, "connect_settings_port", connect)
    monkeypatch.setattr(cli, "record_to_csv", record_to_csv)
    monkeypatch.setattr(cli, "single_keys", single_keys)
    monkeypatch.setattr("sys.stdin", io.StringIO("\nn\n"))  # Enter to start, then no to applying
    monkeypatch.setattr(cli, "interactive", lambda args: True)
    assert cli.main(["limits", "record", "--out", str(tmp_path / "s.csv")]) == 0
    output = capsys.readouterr()
    assert "slide left" in output.out and "Nothing applied." in output.out
    connect.assert_not_called()
