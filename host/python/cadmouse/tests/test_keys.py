import io
import os
import time
from types import SimpleNamespace

import pytest

from cadmouse import keys


def test_nothing_is_read_from_a_pipe():
    with keys.single_keys(io.StringIO("r\n")) as pressed:
        assert pressed() == []


@pytest.mark.skipif(keys.termios is None, reason="needs a POSIX terminal")
def test_keys_arrive_without_enter_and_the_terminal_is_restored():
    master, slave = os.openpty()
    try:
        with os.fdopen(os.dup(slave)) as stream:
            before = keys.termios.tcgetattr(slave)
            with pytest.raises(RuntimeError):
                with keys.single_keys(stream) as pressed:
                    assert pressed() == []
                    os.write(master, b"R")
                    received = []
                    deadline = time.monotonic() + 2
                    while not received and time.monotonic() < deadline:
                        received = pressed()
                    assert received == ["r"]
                    raise RuntimeError("interrupted")
            assert keys.termios.tcgetattr(slave)[3] == before[3]  # local modes: line input and echo
    finally:
        os.close(master)
        os.close(slave)


def test_windows_keys_skip_arrow_codes(monkeypatch):
    typed = list("S\xe0Rr\r")
    fake = SimpleNamespace(kbhit=lambda: bool(typed), getwch=lambda: typed.pop(0))
    monkeypatch.setattr(keys, "msvcrt", fake, raising=False)
    monkeypatch.setattr(keys, "termios", None)
    with keys.single_keys(SimpleNamespace(isatty=lambda: True)) as pressed:
        assert pressed() == ["s", "r", ""]
