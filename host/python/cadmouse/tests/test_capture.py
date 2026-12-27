import struct

import pytest

from cadmouse import capture


def build_payload(seq=2, timestamp_us=1000, flags=0, raw=None, pose=None, output=None):
    raw = raw if raw is not None else [0] * 9
    pose = pose if pose is not None else [0.0] * 6
    output = output if output is not None else [0] * 6
    return struct.pack("<IIB9h6f6h", seq, timestamp_us, flags, *raw, *pose, *output)


def test_decode_frame_reads_little_endian_fields_and_scales_values():
    payload = build_payload(
        seq=7,
        timestamp_us=123456,
        flags=capture.FLAG_FIRST_SAMPLE,
        raw=[77, 0, -77, 0, 0, 0, 0, 0, 0],
        pose=[1.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        output=[32767, -32767, 0, 0, 0, 0],
    )
    frame = capture.decode_frame(payload)

    assert frame["seq"] == 7
    assert frame["timestamp_us"] == 123456
    assert frame["flags"] == capture.FLAG_FIRST_SAMPLE
    assert frame["raw_counts"][0] == 77
    assert frame["raw_mT"][0] == pytest.approx(10.0)
    assert frame["pose"][0] == pytest.approx(1.0)
    assert frame["output"][0] == pytest.approx(1.0)
    assert frame["output"][1] == pytest.approx(-1.0)
    assert capture.is_finite_frame(frame)


def test_decode_frame_rejects_wrong_length():
    with pytest.raises(capture.CaptureFrameError):
        capture.decode_frame(bytes(62))


def test_unwrap_timestamps_handles_the_32_bit_wrap():
    raw = [4294967000, 4294967290, 100, 300]
    assert capture.unwrap_timestamps(raw) == [4294967000, 4294967290, 4294967296 + 100, 4294967296 + 300]


def test_skipped_samples_counts_missing_publications_only():
    assert capture.skipped_samples([1, 2, 3]) == 0
    assert capture.skipped_samples([1, 2, 5, 6]) == 2


def test_lost_frames_follows_the_wrapping_counter():
    assert capture.lost_frames([30, 31, 0, 1]) == 0
    assert capture.lost_frames([31, 2]) == 2


def test_decode_frame_separates_counter_and_flags():
    payload = bytearray(capture.FRAME_SIZE)
    payload[8] = (17 << capture.COUNTER_SHIFT) | capture.FLAG_OVERFLOW
    frame = capture.decode_frame(payload)
    assert (frame["counter"], frame["flags"]) == (17, capture.FLAG_OVERFLOW)


def test_dt_uses_the_firmware_fallback_flag():
    dts = capture.sample_interval_dt([0, 2000, 2500], [0, 0, capture.FLAG_DT_FALLBACK])
    assert dts[0] == 0.0
    assert dts[1] == pytest.approx(0.002)
    assert dts[2] == pytest.approx(0.001)
