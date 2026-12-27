"""Single key presses without waiting for Enter, polled so that no input thread is needed."""

from contextlib import contextmanager
import os
import select

try:
    import termios
    import tty
except ImportError:  # Windows
    termios = tty = None
    import msvcrt


def _poll_posix(fd):
    pressed = []
    while select.select([fd], [], [], 0)[0]:
        data = os.read(fd, 1)
        if not data:
            break
        pressed.append(data.decode("ascii", "ignore"))
    return pressed


def _poll_windows():
    pressed = []
    while msvcrt.kbhit():
        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            # Arrow and function keys send a second code, which would otherwise read as a letter.
            msvcrt.getwch()
        else:
            pressed.append(key)
    return pressed


def _normalize(pressed):
    return ["" if key in ("\r", "\n") else key.lower() for key in pressed]


@contextmanager
def single_keys(stream):
    """Read keys of a terminal one at a time while the block runs.

    Args:
        stream: Input stream, usually sys.stdin. Nothing is read unless it is a terminal.

    Yields:
        A function returning the keys pressed since its last call, in lower case, with Enter as "".
        It never waits.
    """
    if not stream.isatty():
        yield lambda: []
    elif termios is None:
        yield lambda: _normalize(_poll_windows())
    else:
        fd = stream.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)  # keeps Ctrl+C working
            yield lambda: _normalize(_poll_posix(fd))
        finally:
            # FLUSH drops unread keys, so they cannot answer a later question.
            termios.tcsetattr(fd, termios.TCSAFLUSH, saved)
