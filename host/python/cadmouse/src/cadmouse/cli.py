"""Command-line interface; the only module that prints."""

import argparse
import csv
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
import sys

try:
    import colorlog
    import serial
except ImportError as error:
    raise SystemExit(f"Missing dependency ({error.name}); run: python -m pip install -e host/python/cadmouse") from error

from .discovery import connect_settings_port, list_candidate_ports, probe_ports, usb_ports
from .capture import OUTPUT_NAMES, POSE_NAMES, RAW_NAMES
from .maintenance import maintenance_request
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
from .recorder import record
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
    capture_command.add_argument("--seconds", type=float, default=60, help="Recording length for 'record' (default: 60)")
    capture_command.add_argument("--out", type=Path, help="CSV file written by 'record'")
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
            print(f"error: {error}", file=sys.stderr)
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
    if args.seconds <= 0:
        raise UsageError("--seconds must be positive")
    manifest_path = args.out.with_suffix(".json")
    if manifest_path == args.out:
        raise UsageError("--out must not end in .json, which is used for the recording's description")
    columns = ("counter", "seq", "timestamp_us", "flags", *RAW_NAMES, *POSE_NAMES, *OUTPUT_NAMES)
    if not args.out.parent.is_dir():
        sys.stderr.write(f"Creating folder {args.out.parent}\n")
        args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)

        def write(frame):
            writer.writerow([
                frame["counter"], frame["seq"], frame["timestamp_us"], frame["flags"],
                *frame["raw_mT"], *frame["pose"], *frame["output"],
            ])

        sys.stderr.write(f"Recording {args.seconds:g} s to {args.out}; Ctrl+C stops early.\n")
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        summary = record(args.seconds, write, port=args.port, serial_number=args.serial_number)

    # No USB identity or port names here: recordings may be shared.
    manifest = {
        "recorded_at": started,
        "csv": args.out.name,
        "columns": list(columns),
        "device": summary.pop("device"),
        "summary": summary,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = {**summary, "manifest": str(manifest_path)}
    return summary, "\n".join(f"{name}={value}" for name, value in summary.items())


def run_command(args):
    """Execute one CLI command; return (JSON-serializable data, human-readable text)."""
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

    if args.command == "capture" and args.action == "record":
        return record_csv(args)

    connection, _ = connect_settings_port(args.port, args.serial_number)
    with connection:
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

