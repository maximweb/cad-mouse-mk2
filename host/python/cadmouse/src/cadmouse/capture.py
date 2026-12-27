"""Decoder for the 63-byte capture frame sent on HID input report 0x20.

The layout must match firmware/include/hid_capture_frame.h and protocol/PROTOCOL.md.
"""

import math
import struct

CAPTURE_REPORT_ID = 0x20
FRAME_SIZE = 63
RAW_COUNTS_PER_MT = 7.7
TIMESTAMP_WRAP_US = 2**32

FLAG_DT_FALLBACK = 0x01
FLAG_FIRST_SAMPLE = 0x02
FLAG_OVERFLOW = 0x04
FLAG_MASK = 0x07
COUNTER_SHIFT = 3
COUNTER_MODULO = 32

RAW_NAMES = (
    "s1_x", "s1_y", "s1_z",
    "s2_x", "s2_y", "s2_z",
    "s3_x", "s3_y", "s3_z",
)  # fmt: skip
POSE_NAMES = ("x", "y", "z", "rx", "ry", "rz")
OUTPUT_NAMES = ("out_x", "out_y", "out_z", "out_rx", "out_ry", "out_rz")

_LAYOUT = struct.Struct("<IIB9h6f6h")
assert _LAYOUT.size == FRAME_SIZE


class CaptureFrameError(ValueError):
    """Raised when a capture report cannot be decoded."""


def decode_frame(payload):
    """Decode one capture frame.

    Args:
        payload: Bytes after the report ID, exactly 63 bytes long.

    Returns:
        dict with seq, timestamp_us, flags, counter, raw (mT), pose, and output lists.

    Raises:
        CaptureFrameError: If the payload has the wrong length.
    """
    if len(payload) != FRAME_SIZE:
        raise CaptureFrameError(f"capture frame must be {FRAME_SIZE} bytes, got {len(payload)}")
    fields = _LAYOUT.unpack(bytes(payload))
    seq, timestamp_us, flags = fields[0], fields[1], fields[2]
    raw_counts = fields[3:12]
    pose = fields[12:18]
    output = fields[18:24]
    return {
        "seq": seq,
        "timestamp_us": timestamp_us,
        "flags": flags & FLAG_MASK,
        "counter": flags >> COUNTER_SHIFT,
        "raw_mT": [count / RAW_COUNTS_PER_MT for count in raw_counts],
        "raw_counts": list(raw_counts),
        "pose": list(pose),
        "output": [value / 32767.0 for value in output],
        "output_counts": list(output),
    }


def unwrap_timestamps(timestamps):
    """Return monotonic microsecond timestamps from values that wrap at 2**32.

    Args:
        timestamps: Iterable of raw uint32 timestamp_us values in capture order.

    Returns:
        List of unwrapped integers, starting at the first raw value.
    """
    unwrapped = []
    offset = 0
    previous = None
    for value in timestamps:
        if previous is not None and value < previous:
            offset += TIMESTAMP_WRAP_US
        unwrapped.append(value + offset)
        previous = value
    return unwrapped


def skipped_samples(sequences):
    """Count sensor samples that the filter never consumed.

    This is expected, because the filter is slower than the sensor and takes the latest sample.
    It does not indicate lost frames; use lost_frames() for that.

    Args:
        sequences: Iterable of seq values in capture order.

    Returns:
        Number of publications skipped (a difference of 1 is no gap).
    """
    missing = 0
    previous = None
    for value in sequences:
        if previous is not None and value > previous + 1:
            missing += value - previous - 1
        previous = value
    return missing


def lost_frames(counters):
    """Count frames that were produced but not received.

    Args:
        counters: Iterable of frame counters (modulo 32) in capture order.

    Returns:
        Number of missing frames. A run of 32 or more is undercounted.
    """
    missing = 0
    previous = None
    for value in counters:
        if previous is not None:
            missing += (value - previous - 1) % COUNTER_MODULO
        previous = value
    return missing


def sample_interval_dt(unwrapped_us, flags):
    """Recompute dt in seconds from unwrapped timestamps, mirroring the firmware fallback.

    Args:
        unwrapped_us: Monotonic timestamps from unwrap_timestamps().
        flags: Per-frame flags, same length as unwrapped_us.

    Returns:
        List of dt values; the first entry is 0.0. Frames flagged dt fallback get 0.001.
    """
    dts = []
    for index, (current, frame_flags) in enumerate(zip(unwrapped_us, flags)):
        if index == 0:
            dts.append(0.0)
            continue
        if frame_flags & FLAG_DT_FALLBACK:
            dts.append(0.001)
            continue
        dts.append((current - unwrapped_us[index - 1]) * 1e-6)
    return dts


def is_finite_frame(frame):
    """Return True when every decoded value is a finite number."""
    values = frame["raw_mT"] + frame["pose"] + frame["output"]
    return all(math.isfinite(value) for value in values)
