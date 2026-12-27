from contextlib import contextmanager
import io
import json
import re
from unittest.mock import MagicMock

import pytest

from cadmouse import cli, limits, tuning, view


def test_bars_grow_towards_the_sign():
    assert view.bar(0.0, half=3, full="=", empty=".", middle="|") == "...|..."
    assert view.bar(-1.5, half=3, full="=", empty=".", middle="|") == "===|..."
    assert view.bar(0.34, half=3, full="=", empty=".", middle="|") == "...|=.."


def ink_center(lines):
    dots = [(x, y) for y, line in enumerate(lines) for x, char in enumerate(line) if char != " "]
    return sum(x for x, _ in dots) / len(dots), sum(y for _, y in dots) / len(dots)


def test_the_cube_follows_translation_and_fits_the_window():
    neutral = ink_center(view.cube([0.0] * 6))
    assert ink_center(view.cube([1, 0, 0, 0, 0, 0]))[0] > neutral[0] + 3
    assert ink_center(view.cube([0, 0, 1, 0, 0, 0]))[1] < neutral[1] - 1
    assert view.cube([0, 0, 0, 1, 0, 0]) != view.cube([0.0] * 6)
    assert max(len(line) for line in view.scene([1.0] * 6)) <= 80
    assert all(line.isascii() for line in view.scene([0.5] * 6, braille=False))


def test_speed_mode_accumulates_stops_at_the_edge_and_recentres():
    motion = view.Motion()
    motion.advance([0.5, 0, 0, 0, 0, 0], 0.5)
    first = motion.position[0]
    motion.advance([0.0] * 6, 1.0)
    assert motion.position[0] == first > 0  # stays where it was left
    motion.advance([1, -1, 1, 0, 0, 0], 60)
    assert motion.position == [1.3, -1.5, 0.8]
    motion.recentre()
    assert motion.position == [0.0, 0.0, 0.0]


def test_tilting_stays_relative_to_the_screen_after_a_twist():
    motion = view.Motion()
    motion.advance([0, 0, 0, 0, 0, 1], 0.5)  # a quarter turn counter-clockwise
    motion.advance([0, 0, 0, 0, 1, 0], 0.5)  # then tilt right
    assert motion.axes[2] == pytest.approx([1, 0, 0], abs=1e-9)  # the top now points right
    for _ in range(5000):
        motion.advance([0, 0, 0, 0.3, -0.2, 0.1], 0.002)
    for axis in motion.axes:
        assert sum(value * value for value in axis) == pytest.approx(1)
    assert all(len(line) <= 80 for line in view.scene([0.0] * 6, motion=motion))


def test_try_changes_powers_live_and_writes_them_on_request(monkeypatch, capsys, tmp_path):
    settings = {name: value for name, value in limits.DEFAULT_LIMITS.items()}
    settings.update(DEADZONE_TRANSLATION_THRESHOLD=0.05, DEADZONE_ROTATION_THRESHOLD=0.05,
                    ISOLATION_POWER=3.0, RESPONSE_CURVE_POWER=3.0, LED_BRIGHTNESS=30,
                    LED_INPUT_GLOW_MIN_BRIGHTNESS=10, LED_INPUT_GLOW_MAX_BRIGHTNESS=60)
    typed = [["2", "2", "3"], ["q"]]

    @contextmanager
    def single_keys(stream):
        yield lambda: typed.pop(0) if typed else []

    ended = []
    clock = [0]

    def record(duration, on_frame, port, serial_number, stop, on_start, on_end):
        on_start({"settings": settings})
        while not stop.is_set():
            clock[0] += 10000
            on_frame({"output": [0.8, 0, 0, 0, 0, 0], "timestamp_us": clock[0]})
        on_end()
        ended.append(True)
        return {"returned_to_normal": True}

    sent = []

    def exchange(connection, command):
        sent.append(command)
        name, _, value = command.removeprefix("TRY_PARAMETER ").partition("=")
        return {name: value}

    written = {}
    monkeypatch.setattr(tuning, "exchange", exchange)
    monkeypatch.setattr(tuning, "connect_settings_port", lambda *args: (MagicMock(), "port"))
    monkeypatch.setattr(cli, "record", record)
    monkeypatch.setattr(cli, "single_keys", single_keys)
    monkeypatch.setattr(cli, "interactive", lambda args: True)
    monkeypatch.setattr(cli, "connect_settings_port", lambda *args: (MagicMock(), "port"))
    monkeypatch.setattr(cli, "fetch_settings", lambda connection: settings)
    monkeypatch.setattr(cli, "save_changes",
                        lambda connection, changes, current, backup: written.update(changes) or ({}, "written"))
    monkeypatch.setattr("sys.stdin", io.StringIO("y\n"))
    assert cli.main(["try"]) == 0
    output = capsys.readouterr()
    assert written == {"ISOLATION_POWER": 4.0, "RESPONSE_CURVE_POWER": 2.5}
    assert "isolation      4" in output.err and "written" in output.out
    assert all(command.startswith("TRY_PARAMETER ") for command in sent)  # nothing saved while trying
    assert sent[-2:] == ["TRY_PARAMETER ISOLATION_POWER=4", "TRY_PARAMETER RESPONSE_CURVE_POWER=2.5"]
    assert ended


def test_try_needs_a_terminal(capsys):
    assert cli.main(["try", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_only_faces_towards_the_camera_are_drawn_and_two_are_colored():
    motion = view.Motion()
    visible = view._visible_faces({c: motion.place(c) for c in view._CORNERS})
    assert set(visible) == {(1, -1)}  # seen level, a centred cube shows its front only
    motion.advance([0, 0, 0, 0, 0, 1], 0.25)  # turned by 45 degrees, one side comes into view
    assert len(view._visible_faces({c: motion.place(c) for c in view._CORNERS})) == 2

    tilted = [0, 0, 0, 1, 0, 0]  # toward the user, which brings the top into view
    colored = view.cube(tilted, color=True)
    assert any("\x1b[93m" in line for line in colored) and any("\x1b[96m" in line for line in colored)
    plain = view.cube(tilted)
    assert [re.sub("\x1b\\[[0-9;]*m", "", line) for line in colored] == plain


def test_the_circle_appears_with_the_bottom_face():
    motion = view.Motion()
    motion.advance([0, 0, 0, -1, 0, 0], 0.5)  # a quarter turn away: the bottom faces the user
    visible = view._visible_faces({c: motion.place(c) for c in view._CORNERS})
    assert (2, -1) in visible and (2, 1) not in visible
    with_circle = view.cube([0.0] * 6, motion=motion)
    ring, view._CIRCLE = view._CIRCLE, []
    try:
        assert view.cube([0.0] * 6, motion=motion) != with_circle
    finally:
        view._CIRCLE = ring


def shown(lines):
    return [re.sub("\x1b\\[[0-9;]*m", "", line) for line in lines]


def test_pushing_against_a_limit_marks_the_frame_and_the_bar():
    motion = view.Motion()
    push = [1.0, 1.0, 0, 0, 0, 0]  # right and away
    assert not any("STOP" in line for line in view.scene(push, motion=motion))
    motion.advance(push, 60)
    lines = view.scene(push, motion=motion, color=True)
    assert sum(line.endswith(" STOP") for line in shown(lines)) == 2
    assert "\u2503" in lines[3] and lines[3].count("\u2503") == 1  # only the right side
    assert "\u2501" not in "".join(lines)  # depth has no side
    assert max(len(line) for line in shown(lines)) <= 80
    # Letting go or moving back removes the marks.
    for output in ([0.0] * 6, [-1.0, -1.0, 0, 0, 0, 0]):
        assert not any("STOP" in line or "\u2503" in line for line in view.scene(output, motion=motion))


def test_position_view_has_no_frame():
    assert not any("\u2502" == line[0] for line in view.scene([0.0] * 6))
    assert len(view.scene([0.0] * 6)) == len(view.scene([0.0] * 6, motion=view.Motion()))


def test_moving_away_does_not_shift_the_cube_up_as_lifting_does():
    def height(position):
        return view._project(position, 64, 60)[1]

    rest = height((0, 0, 0))
    assert height((0, 1.5, 0)) == rest > height((0, 0, 0.8))
