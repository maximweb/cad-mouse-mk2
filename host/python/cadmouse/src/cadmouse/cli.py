"""Command-line interface; the only module that prints."""

import argparse
from datetime import datetime
import json
import logging
import math
import os
from pathlib import Path
import random
import sys
import threading
import time

try:
    import colorlog
    import serial
except ImportError as error:
    raise SystemExit(f"Missing dependency ({error.name}); run: python -m pip install -e host/python/cadmouse") from error

from .discovery import connect_settings_port, list_candidate_ports, probe_ports, usb_ports
from .keys import single_keys
from . import limits
from .maintenance import maintenance_request
from . import view
from .settings import (
    PARAMETER_TYPES,
    fetch_settings,
    load_config,
    parse_cli_value,
    prepare_patch,
    user_config_path,
    verify_set_response,
    write_snapshot,
)
from .recorder import manifest_path_for, record, record_to_csv
from .transport import ProtocolError, exchange

logger = logging.getLogger(__name__)

LOG_FORMAT = "%(log_color)s%(asctime)s.%(msecs)03d %(levelname)-8s%(reset)s %(module)-9s %(message)s"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Manage CAD Mouse MK2 settings over USB CDC.")
    parser.add_argument("--port", help="Explicit Settings CLI CDC port")
    parser.add_argument("--serial-number", help="Select a device by USB serial number when multiple are connected")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable JSON document on stdout")
    json_option = argparse.ArgumentParser(add_help=False)
    json_option.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    verbose_help = "Log at debug level: device discovery and protocol traffic (default: warnings only)"
    parser.add_argument("-v", "--verbose", action="store_true", help=verbose_help)
    json_option.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    ports_command = commands.add_parser("ports", parents=[json_option], help="List serial ports; probing is opt-in")
    ports_command.add_argument(
        "--probe",
        action="store_true",
        help="Send IDENTIFY to every USB serial port (asks for confirmation); may affect unrelated devices",
    )
    ports_command.add_argument("--yes", action="store_true", help="Skip the --probe confirmation prompt")
    ports_command.add_argument("--all", action="store_true", help="Probe/list all ports, not only USB ones")
    commands.add_parser("get", parents=[json_option], help="Read all runtime settings")
    export_command = commands.add_parser("export", parents=[json_option], help="Save a full snapshot to the user config file")
    export_command.add_argument(
        "path", nargs="?", type=Path, help="Output path; defaults to the per-user settings file"
    )
    apply_command = commands.add_parser("apply", parents=[json_option], help="Validate and apply a partial JSON settings file")
    apply_command.add_argument("path", nargs="?", type=Path, help="Input path; defaults to the per-user settings file")
    set_command = commands.add_parser("set", parents=[json_option], help="Set one named runtime parameter")
    set_command.add_argument("name", choices=tuple(PARAMETER_TYPES))
    set_command.add_argument("value", help="Value in the JSON/CDC parameter format")
    calibration = commands.add_parser("calibration", parents=[json_option], help="Read or start calibration")
    calibration.add_argument("action", choices=("start", "status", "data"))
    telemetry = commands.add_parser("telemetry", parents=[json_option], help="Read motion diagnostics")
    telemetry.add_argument("source", choices=("sensor", "hid"))
    maintenance = commands.add_parser("maintenance", parents=[json_option], help="Reset runtime or filesystem state")
    maintenance.add_argument(
        "action",
        choices=("clear-calibration", "reset-runtime-defaults", "format-keep-settings", "factory-reset"),
    )
    maintenance.add_argument(
        "--confirm", action="store_true", help="Confirm a destructive calibration/filesystem action"
    )
    capture_command = commands.add_parser(
        "capture", parents=[json_option], help="Record the one-shot HID capture stream, or switch and query the mode"
    )
    capture_command.add_argument("action", choices=("status", "enter", "exit", "record"))
    capture_command.add_argument("--seconds", type=float, help="Time limit for 'record' (default: until Ctrl+C)")
    capture_command.add_argument("--out", type=Path, help="CSV file written by 'record'")
    limits_command = commands.add_parser("limits", help="Guided search for the NORMALIZATION_* limits")
    limits_actions = limits_command.add_subparsers(dest="action", required=True)
    record_command = limits_actions.add_parser("record", parents=[json_option], help="Guide through the moves and record them")
    record_command.add_argument("--out", type=Path, help="Session CSV file (default: a new one in ~/cadmouse-recordings)")
    record_command.add_argument(
        "--rounds", type=int, default=limits.ROUNDS,
        help=f"Repetitions of every move (default and minimum: {limits.ROUNDS})",
    )
    suggest_command = limits_actions.add_parser("suggest", parents=[json_option], help="Compute limits from a session")
    suggest_command.add_argument("session", type=Path, help="The session's .csv or .json file")
    limits_apply = limits_actions.add_parser("apply", parents=[json_option], help="Write a session's limits to the device")
    limits_apply.add_argument("session", type=Path, help="The session's .csv or .json file")
    limits_apply.add_argument("--yes", action="store_true", help="Apply without asking")
    commands.add_parser("try", parents=[json_option], help="Move a shape on screen and change the two powers live")
    args = parser.parse_args(argv)

    # The stream lets colorlog drop colors for redirected output and honor NO_COLOR.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(colorlog.ColoredFormatter(LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stderr))
    package_logger = logging.getLogger(__package__)
    previous_level = package_logger.level
    package_logger.addHandler(handler)
    package_logger.setLevel(logging.DEBUG if args.verbose else logging.WARNING)
    try:
        return report(args)
    finally:
        package_logger.removeHandler(handler)
        package_logger.setLevel(previous_level)


def report(args):
    """Run the parsed command, print its outcome and return the exit code."""
    try:
        data, text = run_command(args)
    except (RuntimeError, ValueError, OSError, ProtocolError, TimeoutError, serial.SerialException) as error:
        logger.debug("command failed", exc_info=True)
        if args.json:
            code = (
                "device_error" if isinstance(error, ProtocolError)
                else "timeout" if isinstance(error, TimeoutError)
                else "invalid_input" if isinstance(error, ValueError)
                else "error"
            )
            print(json.dumps({"ok": False, "error": {"code": code, "message": str(error)}}, indent=2))
        else:
            logger.error("%s", error)
        return getattr(error, "exit_code", 1)
    if args.json:
        print(json.dumps({"ok": True, "data": data}, indent=2, sort_keys=True))
    else:
        print(text)
    return 0


class UsageError(ValueError):
    exit_code = 2


def format_pairs(values):
    return "OK " + " ".join(f"{key}={value}" for key, value in values.items())


def format_ports(results, probed):
    if probed:
        return "\n".join(
            f"{result['port']}: {result['status']}" + (f" ({result['detail']})" if result.get("detail") else "")
            for result in results
        ) or "no ports found"
    rows = [("PORT", "VID:PID", "SERIAL", "INTERFACE", "ROLE", "DESCRIPTION")]
    for result in results:
        usb_id = f"{result['vid']:04X}:{result['pid']:04X}" if result.get("vid") is not None else "-"
        rows.append((
            result["device"],
            usb_id,
            result.get("serial_number") or "-",
            result.get("interface") or "-",
            result.get("role") or "-",
            result.get("description") or "-",
        ))
    widths = [max(len(row[column]) for row in rows) for column in range(5)]
    return "\n".join(
        "  ".join(row[column].ljust(widths[column]) for column in range(5)) + "  " + row[5] for row in rows
    )


def confirm_probe(targets):
    if not sys.stdin.isatty():
        raise UsageError("--probe needs confirmation; pass --yes when not running interactively")
    sys.stderr.write("IDENTIFY will be sent to:\n" + "".join(f"  {t['device']}\n" for t in targets))
    sys.stderr.write("This can affect unrelated devices. Continue? [y/N] ")
    sys.stderr.flush()
    if sys.stdin.readline().strip().lower() not in ("y", "yes"):
        raise UsageError("probe cancelled")


def record_csv(args):
    """Record the capture stream into a CSV file and return the summary."""
    if args.out is None:
        raise UsageError("capture record requires --out FILE")
    if args.seconds is not None and args.seconds <= 0:
        raise UsageError("--seconds must be positive")
    manifest_path_for(args.out)
    if not args.out.parent.is_dir():
        sys.stderr.write(f"Creating folder {args.out.parent}\n")
    limit = "until Ctrl+C" if args.seconds is None else f"for {args.seconds:g} s; Ctrl+C stops early"
    sys.stderr.write(f"Recording to {args.out} {limit}.\n")
    summary = record_to_csv(args.out, args.seconds, port=args.port, serial_number=args.serial_number)
    return summary, "\n".join(f"{name}={value}" for name, value in summary.items())


def format_limits(rows):
    table = [("SETTING", "MOVE", "CURRENT", "SUGGESTED", "HELD PER ROUND", "NOTES")]
    for row in rows:
        table.append((
            row["setting"],
            row["move"].replace("_", " "),
            "-" if row["current"] is None else f"{row['current']:g}",
            "-" if row["suggested"] is None else f"{row['suggested']:g}",
            " ".join(f"{value:.2f}" for value in row["held"]) or "-",
            "; ".join(row["notes"]),
        ))
    widths = [max(len(line[column]) for line in table) for column in range(5)]
    return "\n".join(
        "  ".join(line[column].ljust(widths[column]) for column in range(5)) + "  " + line[5] for line in table
    )


def say(text):
    """Show progress on stderr, so that --json output stays parseable."""
    print(text, file=sys.stderr, flush=True)


def interactive(args):
    return not args.json and sys.stdin.isatty() and sys.stderr.isatty()


def ask(question, read_line):
    """Return True if the user answers yes; no answer or Ctrl+C means no."""
    sys.stderr.write(f"{question} [y/N] ")
    sys.stderr.flush()
    try:
        answer = read_line()
    except KeyboardInterrupt:
        sys.stderr.write("\n")
        return False
    return (answer or "").strip().lower() in ("y", "yes")


def symbols():
    """Line, bullet, move and success marks, with ASCII stand-ins for limited consoles."""
    fancy = ("\u2500", "\u2022", "\u25b6", "\u2713")
    try:
        "".join(fancy).encode(sys.stderr.encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        return "-", "-", ">", "ok:"
    return fancy


def styled(text, style):
    if not sys.stderr.isatty() or "NO_COLOR" in os.environ:
        return text
    codes = colorlog.escape_codes.escape_codes
    return f"{codes[style]}{text}{codes['reset']}"


def describe_intro(rounds):
    line, bullet, _, _ = symbols()
    rule = line * 62
    moves = len(limits.MOVES)
    minutes = math.ceil(moves * rounds * 4 / 60)  # a move takes about four seconds

    def bullets(*items):
        return [f"  {bullet} {item}" for item in items]

    return "\n".join([
        rule, styled("  FIND YOUR LIMITS", "bold"), rule,
        "Measures how far you move the knob in each direction, so that",
        f"full speed matches your hand. {moves} moves, {rounds} rounds, about {minutes} min.",
        "", styled("How to move", "bold"),
        *bullets("Start from rest, hold for about a second, then let go.",
                 "Go only as far as you would for full speed.",
                 "Never force the twist or the lift: don't break the"),
        "    3D-printed spring.",
        "", styled("Keys", "bold"),
        *bullets("r        redo the previous move", "s        skip this move", "Ctrl+C   stop early"),
        "", styled("Before you start", "bold"),
        *bullets("Close other programs that use the device.",
                 "The pointer will not move during the session.",
                 "The device reboots; don't touch the knob until the first move."),
        rule,
    ])


def describe_event(event):
    """Return the text shown for one session event."""
    _, _, arrow, check = symbols()
    if event.kind == "prompt":
        hint = "r = redo previous, s = skip" if event.index else "s = skip"
        move = styled(f"{arrow} {limits.MOVES[event.move][0]}", "bold_cyan")
        return f"\n[{event.index + 1:2}/{event.total}]  round {event.round}        ({hint})\n  {move}"
    if event.kind == "accepted":
        return "\a  " + styled(f"{check} ok, let go", "green")
    if event.kind == "repeat":
        names = ", ".join(name.replace("_", " ") for name in event.move)
        return "\n" + styled(f"These varied a lot and are asked again: {names}", "yellow")
    if event.kind == "wrong_move":
        seen = event.seen.replace("_", " ")
        return styled(f"  that looked like '{seen}', please try again", "yellow")
    return {
        "too_weak": styled("  too small, please go a little further", "yellow"),
        "too_short": styled("  too short, hold it for about a second", "yellow"),
        "redo": "  redoing the previous move",
        "skipped": "  skipped",
        "review": "\nAll moves recorded. Press Enter to finish, or r to redo the last move.",
        "finished": "Finishing.",
    }[event.kind]


def record_limits(args):
    """Run a guided session and return the suggestion made from it."""
    if args.rounds < limits.ROUNDS:
        raise UsageError(f"--rounds must be at least {limits.ROUNDS}")
    path = args.out or Path.home() / "cadmouse-recordings" / f"limits-{datetime.now():%Y%m%d-%H%M%S}.csv"
    manifest = manifest_path_for(path)
    existed = path.exists()
    guided = interactive(args)

    say(describe_intro(args.rounds))
    if guided:
        sys.stderr.write("Press Enter to start... ")
        sys.stderr.flush()
        try:
            started = bool(sys.stdin.readline())
        except KeyboardInterrupt:
            started = False
        if not started:
            raise RuntimeError("stopped before the session started")
    say("Starting the capture...")
    session = limits.Session(
        random.randrange(10000), lambda event: say(describe_event(event)), rounds=args.rounds, confirm=guided
    )
    stop = threading.Event()
    rows = 0

    def on_frame(frame):
        nonlocal rows
        for key in pressed():
            if key == "r":
                session.redo()
            elif key == "s":
                session.skip()
            elif key == "" and session.reviewing:
                session.finish()
        session.feed(rows, frame["timestamp_us"] / 1e6, frame["pose"])
        rows += 1
        if session.done:
            stop.set()

    try:
        with single_keys(sys.stdin) as pressed:
            summary = record_to_csv(
                path, None, port=args.port, serial_number=args.serial_number, stop=stop, on_frame=on_frame
            )
    except BaseException:
        if not rows and not existed:  # leave no empty file behind when the capture never started
            path.unlink(missing_ok=True)
        raise
    description = json.loads(manifest.read_text(encoding="utf-8"))
    description.update(seed=session.seed, rounds=session.rounds, moves=session.records)
    manifest.write_text(json.dumps(description, indent=2) + "\n", encoding="utf-8")
    if not session.records:
        raise RuntimeError(f"no moves were recorded ({summary['end']}); see {path}")
    _, suggestion = limits.load_session(path)
    complete = session.done or session.reviewing
    data = {"session": str(path), "complete": complete, "lost_frames": summary["lost_frames"], "limits": suggestion}
    text = [format_limits(suggestion), "", f"Session saved to {path}"]
    if not complete:
        text.append(f"The session ended early ({summary['end']}); the suggestion covers only the recorded moves.")
    if summary["lost_frames"]:
        text.append(f"{summary['lost_frames']} frames were lost.")
    text.append(f"Apply later with: cadmouse limits apply {path}")
    text = "\n".join(text)
    if guided and summary.get("returned_to_normal", True):
        return offer_apply(args, path, data, text, sys.stdin.readline)
    return data, text


def offer_apply(args, path, data, text, read_line):
    """Show a suggestion and write it to the device if the user wants that now."""
    print(text, flush=True)
    if not ask("\nApply these limits to the device now?", read_line):
        return data, "Nothing applied."
    connection, _ = connect_settings_port(args.port, args.serial_number)
    suggestion = data["limits"] if isinstance(data, dict) else data
    with connection:
        _, result = apply_limits(connection, suggestion, path)
    return data, result


def apply_limits(connection, suggestion, session_path, confirm=None):
    """Back up the device settings, then write the suggested limits.

    confirm, if given, is called with the number of changes and must return True to go ahead.
    """
    current = fetch_settings(connection)
    changes = {}
    for row in suggestion:
        row["current"] = current[row["setting"]]
        if row["suggested"] is not None and abs(row["suggested"] - row["current"]) > 1e-4:
            changes[row["setting"]] = row["suggested"]
    if not changes:
        return {"applied": {}, "backup": None}, "Nothing to change."
    if confirm is not None and not confirm(len(changes)):
        return {"applied": {}, "backup": None}, "Nothing applied."
    backup = session_path.with_name(f"{session_path.stem}-backup-{datetime.now():%Y%m%d-%H%M%S}.json")
    return write_changes(connection, changes, current, backup)


def write_changes(connection, changes, current, backup):
    """Save the current settings to backup, then write the changed ones."""
    backup.parent.mkdir(parents=True, exist_ok=True)
    write_snapshot(backup, current)
    assignments, _ = prepare_patch(changes, current)
    applied = {}
    for name, expected, wire_value in assignments:
        response = exchange(connection, f"SET_PARAMETER {name}={wire_value}")
        applied[name] = verify_set_response(name, expected, response)
    text = "\n".join(f"OK {name}={value}" for name, value in applied.items())
    text += f"\nPrevious settings saved to {backup}; restore them with: cadmouse apply {backup}"
    return {"applied": applied, "backup": str(backup)}, text


TRIED = ("ISOLATION_POWER", "RESPONSE_CURVE_POWER")
POWER_KEYS = {"1": (TRIED[0], -0.5), "2": (TRIED[0], 0.5), "3": (TRIED[1], -0.5), "4": (TRIED[1], 0.5)}
FRAME_PERIOD_S = 1 / 30


def draw_try(output, values, device, comparing, braille, motion=None, speed=1.0):
    """Return the whole screen of the try view; motion selects speed mode."""
    def power(label, name, keys):
        return f"{label} {values[name]:<4g} (device {device[name]:g})   [{keys[0]}] less  [{keys[1]}] more"

    showing = styled("SHOWING THE DEVICE'S VALUES", "yellow") if comparing else "showing your values"
    if motion is None:
        mode = "position mode   [m] speed mode"
    else:
        mode = f"speed mode x{speed:g}   [m] position mode   [5] slower  [6] faster  [space] recentre"
    return [
        styled("TRY SETTINGS", "bold") + "   " + showing,
        power("isolation     ", TRIED[0], "12"),
        power("response curve", TRIED[1], "34"),
        "[c] compare with device   [r] reset powers   [q] quit",
        mode,
        "",
        *view.scene(output, braille=braille, motion=motion, color="NO_COLOR" not in os.environ),
    ]


def open_during_capture(port, serial_number, timeout=10):
    """Open the settings port while the capture stream runs; it may appear shortly after the HID interface."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            connection, _ = connect_settings_port(port, serial_number)
            return connection
        except (RuntimeError, ProtocolError, TimeoutError, serial.SerialException):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)


def try_settings(args):
    """Show the live pose with adjustable powers; offer to write them at the end."""
    if args.json or not interactive(args):
        raise UsageError("try needs a terminal and does not support --json")
    try:
        "\u2800\u2588".encode(sys.stderr.encoding or "ascii")
        braille = True
    except (UnicodeEncodeError, LookupError):
        braille = False
    say("The device reboots into capture mode; the pointer will not move.")
    stop = threading.Event()
    device, values = {}, {}
    comparing = False
    drawn_at = 0.0
    connection = None
    motion = view.Motion()
    speed_mode, speed, last_us = True, 1.0, None

    def send(settings):
        """Make the device filter with these powers, without saving them."""
        for name in TRIED:
            assignments, _ = prepare_patch({name: settings[name]}, device)
            _, expected, wire_value = assignments[0]
            response = exchange(connection, f"TRY_PARAMETER {name}={wire_value}")
            verify_set_response(name, expected, response)

    def on_start(context):
        nonlocal connection, screen
        device.update(context["settings"])
        values.update({name: device[name] for name in TRIED})
        connection = open_during_capture(args.port, args.serial_number)
        try:
            send(values)  # fails here, before the screen changes, if the firmware is too old
        except ProtocolError as error:
            raise RuntimeError(f"the device rejected TRY_PARAMETER ({error}); is the firmware current?") from error
        sys.stderr.write("\x1b[?1049h\x1b[?25l\x1b[2J")  # alternate screen, no cursor
        screen = True

    def on_frame(frame):
        nonlocal comparing, drawn_at, speed_mode, speed, last_us
        for key in pressed():
            if key == "q":
                stop.set()
            elif key == "m":
                speed_mode = not speed_mode
            elif key == " ":
                motion.recentre()
            elif key in ("5", "6"):
                speed = min(max(speed * (2 if key == "6" else 0.5), 0.25), 4.0)
            elif key == "c":
                comparing = not comparing
                send(device if comparing else values)
            elif key == "r":
                values.update({name: device[name] for name in TRIED})
                send(device if comparing else values)
            elif key in POWER_KEYS:
                name, step = POWER_KEYS[key]
                values[name] = min(max(values[name] + step, 0.5), 5.0)
                comparing = False
                send(values)
            else:
                continue
            drawn_at = 0.0
        # Device time, so that speed does not depend on when the computer handles a frame.
        seconds = 0.0 if last_us is None else min((frame["timestamp_us"] - last_us) / 1e6, 0.1)
        last_us = frame["timestamp_us"]
        if speed_mode:
            motion.advance(frame["output"], seconds, speed)
        now = time.monotonic()
        if now - drawn_at < FRAME_PERIOD_S:
            return
        drawn_at = now
        lines = draw_try(
            frame["output"], values, device, comparing, braille, motion if speed_mode else None, speed
        )
        sys.stderr.write("\x1b[H" + "".join(f"{line}\x1b[K\n" for line in lines))
        sys.stderr.flush()

    def on_end():
        if connection is not None:
            connection.close()  # leaving capture mode needs the port

    screen = False
    try:
        with single_keys(sys.stdin) as pressed:
            summary = record(
                None, on_frame, port=args.port, serial_number=args.serial_number, stop=stop,
                on_start=on_start, on_end=on_end,
            )
    finally:
        if screen:
            sys.stderr.write("\x1b[?25h\x1b[?1049l")
            sys.stderr.flush()

    changes = {name: value for name, value in values.items() if abs(value - device[name]) > 1e-4}
    chosen = ", ".join(f"{name}={value:g}" for name, value in values.items())
    if not changes or not summary.get("returned_to_normal", True):
        return dict(values), f"Ended with {chosen or 'no frames'}; the device is unchanged."
    if not ask(f"Write {chosen} to the device?", sys.stdin.readline):
        return dict(values), f"Ended with {chosen}; nothing written."
    connection, _ = connect_settings_port(args.port, args.serial_number)
    backup = Path.home() / "cadmouse-recordings" / f"try-backup-{datetime.now():%Y%m%d-%H%M%S}.json"
    with connection:
        _, text = write_changes(connection, changes, fetch_settings(connection), backup)
    return dict(values), text


def run_command(args):
    """Execute one CLI command; return (JSON-serializable data, human-readable text)."""
    if args.command == "limits":
        if args.action == "record":
            return record_limits(args)
        _, suggestion = limits.load_session(args.session)
        if args.action == "suggest":
            if interactive(args):
                return offer_apply(args, args.session, suggestion, format_limits(suggestion), sys.stdin.readline)
            return suggestion, format_limits(suggestion)
        if not args.yes and not sys.stdin.isatty():
            raise UsageError("applying needs confirmation; pass --yes when not running interactively")

    if args.command == "ports":
        if (args.yes or args.all) and not args.probe:
            raise UsageError("--yes and --all require --probe")
        if not args.probe:
            results = list_candidate_ports()
            return results, format_ports(results, False)
        targets = list_candidate_ports()
        if not args.all:
            targets = usb_ports(targets)
        if not args.yes:
            confirm_probe(targets)
        results = probe_ports(targets)
        return results, format_ports(results, True)

    if args.command == "try":
        return try_settings(args)

    if args.command == "capture" and args.action == "record":
        return record_csv(args)

    connection, _ = connect_settings_port(args.port, args.serial_number)
    with connection:
        if args.command == "limits":
            def confirm(count):
                say(format_limits(suggestion))
                return ask(f"Apply {count} limits?", sys.stdin.readline)

            return apply_limits(connection, suggestion, args.session, None if args.yes else confirm)
        if args.command == "get":
            settings = fetch_settings(connection)
            return settings, "\n".join(f"{name}={json.dumps(value)}" for name, value in settings.items())
        if args.command == "export":
            snapshot = fetch_settings(connection)
            path = args.path or user_config_path()
            write_snapshot(path, snapshot)
            return (
                {"count": len(snapshot), "path": str(path)},
                f"Exported {len(snapshot)} settings to {path}",
            )
        if args.command == "apply":
            path = args.path or user_config_path()
            patch = load_config(path)
            current = fetch_settings(connection)
            assignments, unknown = prepare_patch(patch, current)
            for name in unknown:
                logger.warning("ignoring unknown setting %s", name)
            applied = {}
            for name, expected, wire_value in assignments:
                response = exchange(connection, f"SET_PARAMETER {name}={wire_value}")
                applied[name] = verify_set_response(name, expected, response)
            text = "\n".join(f"OK {name}={value}" for name, value in applied.items())
            return {"applied": applied, "ignored": list(unknown)}, text
        if args.command == "set":
            current = fetch_settings(connection)
            value = parse_cli_value(args.name, args.value)
            assignments, _ = prepare_patch({args.name: value}, current)
            _, expected, wire_value = assignments[0]
            response = exchange(connection, f"SET_PARAMETER {args.name}={wire_value}")
            actual = verify_set_response(args.name, expected, response)
            return {args.name: actual}, f"OK {args.name}={actual}"
        if args.command == "telemetry":
            command = "GET_SENSOR_DATA" if args.source == "sensor" else "GET_HID_DATA"
        elif args.command == "maintenance":
            command = maintenance_request(args.action, args.confirm)
        elif args.command == "capture":
            command = {"status": "GET_CAPTURE_STATUS", "enter": "ENTER_CAPTURE_MODE", "exit": "EXIT_CAPTURE_MODE"}[args.action]
        elif args.action == "start":
            command = "START_CALIBRATION"
        else:
            command = "GET_CALIBRATION_STATUS" if args.action == "status" else "GET_CALIBRATION_DATA"
        response = exchange(connection, command)
        return response, format_pairs(response)

