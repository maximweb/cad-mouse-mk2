"""Guided search for the twelve NORMALIZATION_* limits.

A session is a capture recording whose JSON description also lists which rows belong to which move.
Everything here follows fixed rules, so the same recording always gives the same suggestion, and
nothing prints: progress is reported as events for a command line or graphical front end.
"""

from collections import namedtuple
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import random
from statistics import median
import threading

from .capture import POSE_NAMES
from .recorder import manifest_path_for, record_to_csv
from .settings import FLOAT_BOUNDS

#: Move name to (instruction, pose axis, sign of that axis).
MOVES = {
    "slide_left": ("Slide the knob LEFT", 0, -1),
    "slide_right": ("Slide the knob RIGHT", 0, 1),
    "slide_away": ("Slide the knob AWAY from you", 1, 1),
    "slide_toward": ("Slide the knob TOWARD you", 1, -1),
    "press": ("Press the knob DOWN", 2, -1),
    "lift": ("Lift the knob UP, gently", 2, 1),
    "tilt_left": ("Tilt the knob LEFT", 4, -1),
    "tilt_right": ("Tilt the knob RIGHT", 4, 1),
    "tilt_away": ("Tilt the knob AWAY from you", 3, -1),
    "tilt_toward": ("Tilt the knob TOWARD you", 3, 1),
    "twist_cw": ("Twist CLOCKWISE, gently", 5, -1),
    "twist_ccw": ("Twist COUNTER-CLOCKWISE, gently", 5, 1),
}
ROUNDS = 3       # default, and the fewest that lets one bad repetition be outvoted
TRIM_FROM = 5    # from this many repetitions, the two extremes do not count as variation

DEFAULT_LIMITS = {  # firmware defaults from config.h
    f"NORMALIZATION_{axis}_{bound}": value
    for axis, pair in {"X": (1.7, 1.7), "Y": (1.7, 1.7), "Z": (1.0, 1.5),
                       "RX": (6.5, 6.5), "RY": (6.5, 6.5), "RZ": (5.5, 5.5)}.items()
    for bound, value in zip(("MAX", "MIN"), pair)
}
SHARE_OF_HELD = 0.9   # full output arrives a little before the usual deflection
MAX_SPREAD = 0.30     # (largest - smallest) / median of the repetitions before a move is repeated
HELD_SHARE = 0.6      # frames above this share of a move's peak count as deliberately held
PAIR_DIFFERENCE = 0.15  # rotation directions this close share one limit

# Fixed thresholds in mm and degrees, so the device's current settings do not affect a session.
NEUTRAL_MM, NEUTRAL_DEG = 0.2, 0.8
START_MM, START_DEG = 0.5, 2.5
REFERENCE_MM, REFERENCE_DEG = 1.5, 6.0  # makes millimetres and degrees comparable
MIN_EFFORT = 0.35     # share of the reference the asked direction must reach
MIN_DOMINANCE = 0.7   # and its share of the strongest movement; leakage may be almost as large
NEUTRAL_S = 0.6
MIN_HOLD_S = 0.3

Event = namedtuple("Event", "kind move index total round seen", defaults=(None,))
Event.__doc__ = """Progress of a session.

kind is "prompt", "accepted", "wrong_move" (seen names the movement that was made), "too_weak",
"too_short", "redo", "skipped", "repeat" (move holds the names that varied too much and will be
asked again), "review" (waiting for finish() or redo()) or "finished".
"""


def pose_in_units(pose):
    """Convert a capture pose (mm and radians) to mm and degrees."""
    return list(pose[:3]) + [math.degrees(value) for value in pose[3:]]


def _efforts(values):
    return [value / (REFERENCE_MM if axis < 3 else REFERENCE_DEG) for axis, value in enumerate(values)]


def judge_move(frames, move):
    """Check one recorded movement against the move that was asked for.

    Args:
        frames: Poses of the movement in mm and degrees.
        move: Name of the asked move.

    Returns:
        (held, seen): held is the median deflection in the asked direction over the frames above
        60 % of its peak, or None when that direction was not clearly the movement made. seen names
        the move matching the strongest deflection.
    """
    _, axis, sign = MOVES[move]
    efforts = [_efforts(frame) for frame in frames]
    value, strongest_axis = max(((value, index) for frame in efforts for index, value in enumerate(frame)),
                                key=lambda item: abs(item[0]))
    seen = next(name for name, (_, a, s) in MOVES.items() if a == strongest_axis and s == (1 if value >= 0 else -1))
    intended = max(frame[axis] * sign for frame in efforts)
    if intended < MIN_EFFORT or intended < MIN_DOMINANCE * abs(value):
        return None, seen
    peak = max(frame[axis] * sign for frame in frames)
    return median(frame[axis] * sign for frame in frames if frame[axis] * sign >= HELD_SHARE * peak), seen


class Session:
    """Walks a user through the moves, deciding from the frames when each starts and ends."""

    def __init__(self, seed, on_event, rounds=ROUNDS, confirm=False):
        """Prepare a session.

        Args:
            seed: Seed for the order of the moves.
            on_event: Called with each Event.
            rounds: Repetitions of every move.
            confirm: Wait for finish() after the last move, so that it can still be redone.
        """
        self.seed = seed
        self._random = random.Random(seed)
        self.rounds = rounds
        self._on_event = on_event
        self._confirm = confirm
        self._order = self._rounds(MOVES, first=1)
        self._records = [None] * len(self._order)
        self._index = 0
        self._rows = 0
        self._repeated = False
        self._finished = False
        self._rest()

    @property
    def done(self):
        """True once the session is over."""
        return self._finished

    @property
    def reviewing(self):
        """True while every move is recorded and the session waits for finish()."""
        return self._state == "review" and not self._finished

    @property
    def records(self):
        """The accepted moves as written to the session description."""
        return [record for record in self._records if record]

    def _rounds(self, names, first):
        order = []
        for number in range(first, first + self.rounds):
            shuffled = list(names)
            self._random.shuffle(shuffled)
            order += [(name, number) for name in shuffled]
        return order

    def _rest(self):
        self._state, self._rest_since = "rest", None

    def _emit(self, kind, move=None, seen=None):
        number = None
        if self._index < len(self._order):
            name, number = self._order[self._index]
            move = move or name
        self._on_event(Event(kind, move, self._index, len(self._order), number, seen))

    def add_frame(self, frame):
        """Advance the session by the next frame of its recording."""
        self.feed(self._rows, frame["timestamp_us"] / 1e6, frame["pose"])
        self._rows += 1

    def command(self, name):
        """Carry out "redo", "skip" or "finish"; other names are ignored."""
        action = {"redo": self.redo, "skip": self.skip, "finish": self.finish}.get(name)
        if action:
            action()

    def redo(self):
        """Discard the previous move and ask for it again."""
        if self._index and not self._finished:
            self._index -= 1
            self._records[self._index] = None
            self._rest()
            self._emit("redo")

    def skip(self):
        """Leave out the current move."""
        if not self._finished:
            self._emit("skipped")
            self._advance()

    def _advance(self):
        self._index += 1
        self._rest()
        if self._index < len(self._order):
            return
        varying = [] if self._repeated else varying_moves(self.records, self.rounds)
        if varying:
            self._repeated = True
            more = self._rounds(varying, first=self.rounds + 1)
            self._order += more
            self._records += [None] * len(more)
            self._emit("repeat", tuple(varying))
        elif self._confirm:
            self._state = "review"
            self._emit("review")
        else:
            self.finish()

    def finish(self):
        """End the session once every move is recorded."""
        if not self._finished and self._index >= len(self._order):
            self._finished = True
            self._emit("finished")

    def feed(self, row, seconds, pose):
        """Advance the session by one frame.

        Args:
            row: Index of the frame's row in the recording.
            seconds: Device time of the frame.
            pose: Filter pose of the frame (mm and radians).
        """
        if self._finished or self._state == "review":
            return
        values = pose_in_units(pose)
        translation, rotation = math.hypot(*values[:3]), math.hypot(*values[3:])
        neutral = translation < NEUTRAL_MM and rotation < NEUTRAL_DEG
        deflected = translation >= START_MM or rotation >= START_DEG
        if self._state == "moving":
            if deflected:
                self._held += seconds - self._last
            self._last = seconds
            if not neutral:
                self._frames.append(values)
                return
            self._finish_move(row)
        if self._state == "rest":
            if not neutral:
                self._rest_since = None
            elif self._rest_since is None:
                self._rest_since = seconds
            elif seconds - self._rest_since >= NEUTRAL_S:
                self._emit("prompt")
                self._state = "ready"
        elif self._state == "ready" and deflected:
            self._state, self._first, self._held, self._last = "moving", row, 0.0, seconds
            self._frames = [values]

    def _finish_move(self, row):
        name, number = self._order[self._index]
        held, seen = judge_move(self._frames, name)
        if self._held < MIN_HOLD_S:
            self._emit("too_short")
        elif held is None:
            self._emit("too_weak" if seen == name else "wrong_move", seen=seen)
        else:
            self._records[self._index] = {
                "move": name, "round": number, "first_row": self._first, "last_row": row, "held": held,
            }
            self._emit("accepted")
            self._advance()
            return
        self._rest()


def _latest_values(records, name, rounds):
    """Held values of a move's latest repetitions; None where the movement did not match."""
    mine = sorted((record for record in records if record["move"] == name), key=lambda record: record["round"])
    return [record["held"] for record in mine[-rounds:]]


def _spread(values):
    ordered = sorted(values)
    if len(ordered) >= TRIM_FROM:
        ordered = ordered[1:-1]
    return (ordered[-1] - ordered[0]) / median(ordered)


def varying_moves(records, rounds=ROUNDS):
    """Return the names of the moves whose repetitions differ too much."""
    names = []
    for name in MOVES:
        values = [value for value in _latest_values(records, name, rounds) if value is not None]
        if len(values) > 1 and _spread(values) > MAX_SPREAD:
            names.append(name)
    return names


def suggest_limits(records, current, rounds=ROUNDS):
    """Turn recorded moves into limit suggestions.

    Args:
        records: Moves carrying "move", "round" and "held" (mm or degrees, None if unusable).
        current: Settings mapping holding the NORMALIZATION_* values to compare against.
        rounds: Repetitions per move; later repetitions replace earlier ones.

    Returns:
        One dict per NORMALIZATION_* setting with "setting", "move", "current", "suggested" (None
        when the recording does not support one), "held" (per repetition), "spread" and "notes".
    """
    rows, raw = {}, {}
    for move, (_, axis, sign) in MOVES.items():
        setting = f"NORMALIZATION_{POSE_NAMES[axis].upper()}_{'MAX' if sign > 0 else 'MIN'}"
        found = _latest_values(records, move, rounds)
        values = [value for value in found if value is not None]
        row = {"setting": setting, "move": move, "current": current.get(setting), "suggested": None,
               "held": [round(value, 3) for value in values], "spread": None, "notes": []}
        rows[setting] = row
        if len(found) > len(values):
            row["notes"].append(f"{len(found) - len(values)} repetition(s) went another way and were ignored")
        if len(values) < 2:
            if found:
                row["notes"].append("needs at least two matching repetitions")
            continue
        row["spread"] = round(_spread(values), 3)
        if row["spread"] > MAX_SPREAD:
            row["notes"].append("repetitions vary a lot")
        raw[setting] = SHARE_OF_HELD * median(values)

    for axis in ("RX", "RY", "RZ"):
        pair = [f"NORMALIZATION_{axis}_{bound}" for bound in ("MAX", "MIN")]
        if not all(setting in raw for setting in pair):
            continue
        high, low = raw[pair[0]], raw[pair[1]]
        if abs(high - low) <= PAIR_DIFFERENCE * (high + low) / 2:
            pooled = SHARE_OF_HELD * median(rows[pair[0]]["held"] + rows[pair[1]]["held"])
            for setting in pair:
                raw[setting] = pooled
                rows[setting]["notes"].append("same value for both directions")

    for setting, value in raw.items():
        step = 0.1 if "_R" in setting else 0.05
        value = round(value / step) * step
        low, high = FLOAT_BOUNDS[setting]
        if not low <= value <= high:
            value = min(max(value, low), high)
            rows[setting]["notes"].append("limited to the allowed range")
        rows[setting]["suggested"] = round(value, 2)
        if rows[setting]["suggested"] > DEFAULT_LIMITS[setting]:
            rows[setting]["notes"].append(f"above the default of {DEFAULT_LIMITS[setting]:g}")
    return [rows[setting] for setting in DEFAULT_LIMITS]


def add_held(records, poses):
    """Judge each record's rows of the recording's poses (mm and radians) and fill "held"."""
    for record in records:
        frames = [pose_in_units(pose) for pose in poses[record["first_row"]:record["last_row"] + 1]]
        record["held"], _ = judge_move(frames, record["move"])


def load_session(path):
    """Read a session and analyze it from its recorded frames.

    Args:
        path: The session's .csv or .json file.

    Returns:
        (description, rows) where rows is the result of suggest_limits() against the settings the
        device had during the session.

    Raises:
        ValueError: The files are missing, unreadable or not a guided session.
    """
    path = Path(path)
    try:
        description = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        records = [record for record in description["moves"] if record["move"] in MOVES]
        with open(path.with_suffix(".csv"), newline="", encoding="utf-8") as handle:
            poses = [[float(row[name]) for name in POSE_NAMES] for row in csv.DictReader(handle)]
        current = description["device"]["settings"]
        add_held(records, poses)
        rounds = int(description.get("rounds", ROUNDS))
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path} is not a readable guided session: {error}") from error
    if not records:
        raise ValueError(f"{path} contains no recorded moves")
    return description, suggest_limits(records, current, rounds)


def record_session(path, session, commands=lambda: (), port=None, serial_number=None, stop=None, on_frame=None,
                   recorder=record_to_csv):
    """Record a guided session and add its moves to the recording's description.

    Args:
        path: CSV file to write.
        session: Session that receives the frames.
        commands: Called with every frame; returns the pending Session.command() names.
        port: Settings CLI port; found automatically when omitted.
        serial_number: USB serial number to select one of several devices.
        stop: Optional threading.Event that ends the recording; it is also set when the session ends.
        on_frame: Optional callback that also receives each frame.
        recorder: Replacement for cadmouse.recorder.record_to_csv().

    Returns:
        The recorder's summary.
    """
    path = Path(path)
    stop = stop or threading.Event()
    existed = path.exists()
    frames = 0

    def handle(frame):
        nonlocal frames
        frames += 1
        for name in commands():
            session.command(name)
        session.add_frame(frame)
        if session.done:
            stop.set()
        if on_frame is not None:
            on_frame(frame)

    try:
        summary = recorder(path, None, port=port, serial_number=serial_number, stop=stop, on_frame=handle)
    except BaseException:
        if not frames and not existed:  # leave no empty file behind when the capture never started
            path.unlink(missing_ok=True)
        raise
    manifest = manifest_path_for(path)
    description = json.loads(manifest.read_text(encoding="utf-8"))
    description.update(seed=session.seed, rounds=session.rounds, moves=session.records)
    manifest.write_text(json.dumps(description, indent=2) + "\n", encoding="utf-8")
    return summary


def limit_changes(suggestion, current):
    """Return the suggested limits that differ from the device's.

    Args:
        suggestion: Rows of suggest_limits(); their "current" values are updated from current.
        current: Settings mapping as read from the device.
    """
    changes = {}
    for row in suggestion:
        row["current"] = current[row["setting"]]
        if row["suggested"] is not None and abs(row["suggested"] - row["current"]) > 1e-4:
            changes[row["setting"]] = row["suggested"]
    return changes


def backup_path(session_path):
    """Return a new file next to a session for the settings it is about to replace."""
    session_path = Path(session_path)
    return session_path.with_name(f"{session_path.stem}-backup-{datetime.now():%Y%m%d-%H%M%S}.json")
