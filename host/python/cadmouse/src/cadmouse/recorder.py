"""Record the HID capture stream: switch modes, read frames and summarize their timing."""

from collections import Counter
import csv
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time

from serial.tools import list_ports

from . import capture
from .discovery import connect_settings_port
from .settings import fetch_settings
from .transport import ProtocolError, exchange

logger = logging.getLogger(__name__)

VENDOR_USAGE_PAGE = 0xFF00
# Frames queued before the host started reading say nothing about the running stream.
WARMUP_S = 0.5
# The device streams continuously, even at rest, so a silence this long means it stopped.
SILENCE_LIMIT_S = 2.0
_PORT_ERRORS = (RuntimeError, OSError, ProtocolError, TimeoutError)


class CaptureError(RuntimeError):
    """Raised when the capture stream cannot be set up."""


def _load_hid():
    try:
        import hid
    except ImportError as error:
        raise CaptureError('recording needs hidapi: python -m pip install "cadmouse[capture]"') from error
    return hid


def _usb_identity(port_name):
    """Return (vid, pid, serial number) of the USB device behind a serial port."""
    for port in list_ports.comports():
        if port.device == port_name and port.vid is not None:
            return port.vid, port.pid, port.serial_number
    raise CaptureError(f"no USB information for {port_name}")


def _device_context(connection):
    """Read what is needed to interpret a recording later."""
    context = {"protocol_version": exchange(connection, "HELLO").get("PROTOCOL_VERSION")}
    context["settings"] = fetch_settings(connection)
    try:
        context["calibration"] = exchange(connection, "GET_CALIBRATION_DATA")
    except ProtocolError as error:
        logger.warning("calibration data is not available: %s", error)
        context["calibration"] = None
    return context


def enter_capture_mode(port=None, serial_number=None):
    """Read the device context, then put the device into capture mode, which reboots it.

    A device that is already in capture mode is returned to normal mode first, so that the context
    is never read while frames are streaming.

    Returns:
        A tuple of the (vid, pid, serial number) needed to find the HID interface, and a dictionary
        with protocol version, settings and calibration.

    Raises:
        CaptureError: The device could not be returned to normal mode first.
    """
    connection, port_name = connect_settings_port(port, serial_number)
    if exchange(connection, "GET_CAPTURE_STATUS").get("mode") == "CAPTURE":
        connection.close()
        if not exit_capture_mode(port, serial_number):
            raise CaptureError("the device did not leave capture mode; unplug it and retry")
        connection, port_name = connect_settings_port(port, serial_number)
    with connection:
        identity = _usb_identity(port_name)
        context = _device_context(connection)
        logger.info("entering capture mode, the device reboots")
        exchange(connection, "ENTER_CAPTURE_MODE")
    return identity, context


def exit_capture_mode(port=None, serial_number=None, timeout=15):
    """Return the device to normal mode and wait until it has finished rebooting.

    Returns:
        True once the settings port reports normal mode, False if that did not happen in time.
    """
    deadline = time.monotonic() + timeout
    problem = "still in capture mode"
    while True:
        try:
            connection, _ = connect_settings_port(port, serial_number)
            with connection:
                if exchange(connection, "GET_CAPTURE_STATUS").get("mode") == "NORMAL":
                    return True
                exchange(connection, "EXIT_CAPTURE_MODE")
        except _PORT_ERRORS as error:  # expected while the device re-enumerates
            problem = error
        if time.monotonic() >= deadline:
            logger.warning("could not leave capture mode (%s); unplug the device to reset it", problem)
            return False
        time.sleep(0.5)


def open_capture_device(identity, hid_module, timeout=15):
    """Wait for the vendor HID collection that only exists in capture mode and open it."""
    vid, pid, serial_number = identity
    deadline = time.monotonic() + timeout
    while True:
        for entry in hid_module.enumerate(vid, pid):
            same_device = not serial_number or (entry.get("serial_number") or "").lower() == serial_number.lower()
            if same_device and entry.get("usage_page") == VENDOR_USAGE_PAGE:
                device = hid_module.device()
                try:
                    device.open_path(entry["path"])
                except OSError as error:
                    raise CaptureError(
                        f"cannot open the HID device ({error}); another program such as a driver may hold it"
                    ) from error
                return device
        if time.monotonic() >= deadline:
            raise CaptureError("the capture HID report did not appear; is the firmware current?")
        time.sleep(0.25)


def _percentile(histogram, fraction):
    """Return the value at a fraction of a {value: count} histogram, or None when empty."""
    total = sum(histogram.values())
    remaining = min(total - 1, int(fraction * total))
    for value in sorted(histogram):
        remaining -= histogram[value]
        if remaining < 0:
            return value
    return None


def read_frames(device, duration, on_frame, clock=time.monotonic, stop=None):
    """Read capture frames until the time is up, a stop is requested or the stream ends.

    Args:
        device: Open hidapi device.
        duration: Seconds to record after the warm-up, or None for no limit.
        on_frame: Called with each decoded frame; its timestamp_us is already unwrapped.
        clock: Monotonic time source in seconds.
        stop: Optional threading.Event that ends the recording when set.

    Returns:
        A summary dictionary. ``end`` is "duration", "stopped", "silence", "read_error" or "interrupted".
    """
    frames = lost = skipped = overflows = invalid = 0
    # A histogram keeps memory flat in open-ended recordings.
    intervals = Counter()
    previous = first_timestamp = None
    offset = last_raw_timestamp = 0
    end = "duration"
    start = last_frame_at = clock()
    longest_silence = 0.0
    try:
        while True:
            now = clock()
            if stop is not None and stop.is_set():
                end = "stopped"
                break
            if duration is not None and now - start >= WARMUP_S + duration:
                break
            if now - last_frame_at >= SILENCE_LIMIT_S:
                end = "silence"
                break
            report = device.read(1 + capture.FRAME_SIZE, 100)
            if not report or report[0] != capture.CAPTURE_REPORT_ID:
                continue
            now = clock()
            silence, last_frame_at = now - last_frame_at, now
            try:
                frame = capture.decode_frame(bytes(report[1:]))
            except capture.CaptureFrameError:
                invalid += 1
                continue
            if now - start < WARMUP_S:
                continue
            # Before the first counted frame there is only the delay of starting to read.
            if previous is not None:
                longest_silence = max(longest_silence, silence)
            if frame["timestamp_us"] < last_raw_timestamp:
                offset += capture.TIMESTAMP_WRAP_US
            last_raw_timestamp = frame["timestamp_us"]
            frame["timestamp_us"] += offset
            if previous is None:
                first_timestamp = frame["timestamp_us"]
            else:
                lost += capture.lost_frames([previous["counter"], frame["counter"]])
                skipped += capture.skipped_samples([previous["seq"], frame["seq"]])
                intervals[frame["timestamp_us"] - previous["timestamp_us"]] += 1
            overflows += bool(frame["flags"] & capture.FLAG_OVERFLOW)
            frames += 1
            previous = frame
            on_frame(frame)
    except KeyboardInterrupt:
        end = "interrupted"
    except (OSError, ValueError) as error:
        logger.warning("reading the HID device failed: %s", error)
        end = "read_error"
    if end == "silence":
        longest_silence = max(longest_silence, clock() - last_frame_at)

    span_s = (previous["timestamp_us"] - first_timestamp) / 1e6 if frames > 1 else 0.0
    milliseconds = lambda value: None if value is None else round(value / 1000, 3)
    return {
        "end": end,
        "frames": frames,
        "duration_s": round(span_s, 3),
        "rate_hz": round((frames - 1) / span_s, 1) if span_s else 0.0,
        "interval_ms_median": milliseconds(_percentile(intervals, 0.5)),
        "interval_ms_p95": milliseconds(_percentile(intervals, 0.95)),
        "interval_ms_max": milliseconds(max(intervals, default=None)),
        "longest_silence_s": round(longest_silence, 3),
        "lost_frames": lost,
        "overflow_frames": overflows,
        "skipped_samples": skipped,
        "invalid_reports": invalid,
    }


def record(duration, on_frame, port=None, serial_number=None, hid_module=None, stop=None, on_start=None, on_end=None):
    """Record the capture stream and leave the device in normal mode afterwards.

    Args:
        duration: Seconds to record, or None until stopped.
        on_frame: Called with each decoded frame.
        port: Settings CLI port; found automatically when omitted.
        serial_number: USB serial number to select one of several devices.
        hid_module: Replacement for the hidapi module.
        stop: Optional threading.Event that ends the recording when set.
        on_start: Optional callback that receives the device context before the first frame.
        on_end: Optional callback run after the last frame, while still in capture mode. It also
            runs when on_start or the reading fails.

    Returns:
        The summary of read_frames() plus ``returned_to_normal`` and ``device``, the context
        read by enter_capture_mode().

    Raises:
        CaptureError: The capture stream could not be opened.
    """
    hid_module = hid_module or _load_hid()
    identity, context = enter_capture_mode(port, serial_number)
    try:
        device = open_capture_device(identity, hid_module)
        try:
            if on_start is not None:
                on_start(context)
            summary = read_frames(device, duration, on_frame, stop=stop)
        finally:
            if on_end is not None:
                on_end()
            device.close()
    finally:
        # Port names can change across the reboot, so only an explicit port is reused.
        returned = exit_capture_mode(port, identity[2])
    summary["returned_to_normal"] = returned
    summary["device"] = context
    return summary


CSV_COLUMNS = (
    "counter", "seq", "timestamp_us", "flags",
    *capture.RAW_NAMES, *capture.POSE_NAMES, *capture.OUTPUT_NAMES,
)


def manifest_path_for(csv_path):
    """Return the description file belonging to a recording.

    Raises:
        ValueError: The recording path would be overwritten by its own description.
    """
    csv_path = Path(csv_path)
    manifest_path = csv_path.with_suffix(".json")
    if manifest_path == csv_path:
        raise ValueError("the recording must not end in .json, which is used for its description")
    return manifest_path


def record_to_csv(path, duration=None, port=None, serial_number=None, stop=None, on_frame=None):
    """Record into a CSV file and describe the run in a JSON file next to it.

    Args:
        path: CSV file to write; missing folders are created.
        duration: Seconds to record, or None until stopped or interrupted.
        port: Settings CLI port; found automatically when omitted.
        serial_number: USB serial number to select one of several devices.
        stop: Optional threading.Event that ends the recording when set.
        on_frame: Optional callback that also receives each decoded frame.

    Returns:
        The summary of record() without ``device``, plus ``manifest``.

    Raises:
        CaptureError: The capture stream could not be opened.
        ValueError: The path ends in .json.
    """
    path = Path(path)
    manifest_path = manifest_path_for(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_COLUMNS)

        def write(frame):
            writer.writerow([
                frame["counter"], frame["seq"], frame["timestamp_us"], frame["flags"],
                *frame["raw_mT"], *frame["pose"], *frame["output"],
            ])
            if on_frame is not None:
                on_frame(frame)

        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        summary = record(duration, write, port=port, serial_number=serial_number, stop=stop)

    # No USB identity or port names here: recordings may be shared.
    manifest = {
        "recorded_at": started,
        "csv": path.name,
        "columns": list(CSV_COLUMNS),
        "device": summary.pop("device"),
        "summary": summary,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {**summary, "manifest": str(manifest_path)}
