"""Recent protocol traffic, collected from the transport's debug messages."""

from collections import deque
from datetime import datetime
import logging
import threading

from cadmouse import transport

ENTRIES = 50
# Sent many times a second while monitoring, so they are kept apart to not push everything else out.
POLLING = ("GET_SENSOR_DATA", "GET_HID_DATA")


class LineHandler(logging.Handler):
    """Pass the protocol lines that one thread exchanges to a function."""

    def __init__(self, thread_id, receive):
        super().__init__(logging.DEBUG)
        self._thread_id = thread_id
        self._receive = receive

    def emit(self, record):
        if record.thread == self._thread_id and record.msg in ("> %s", "< %s"):
            self._receive(record.msg[0], str(record.args[0]))


def follow_transport(thread_id, receive):
    """Start passing one thread's protocol lines to `receive(direction, line)`; returns the handler."""
    handler = LineHandler(thread_id, receive)
    transport.logger.addHandler(handler)
    transport.logger.setLevel(logging.DEBUG)
    return handler


class ActivityLog:
    """Keep the last commands and replies, thread safe."""

    def __init__(self):
        self._lock = threading.Lock()
        self._entries = deque(maxlen=ENTRIES)
        self._polls = deque(maxlen=ENTRIES)
        self._open = None
        self._sequence = 0

    def add(self, direction, line):
        """Record a sent (">") or received ("<") line."""
        with self._lock:
            if direction == ">":
                self._sequence += 1
                self._open = {"order": self._sequence, "time": datetime.now().strftime("%H:%M:%S"),
                              "sent": line, "received": ""}
                (self._polls if line in POLLING else self._entries).append(self._open)
            elif self._open is not None:
                self._open["received"] = line

    def entries(self, polling=False):
        """Return the newest entries first, with polling only when asked for."""
        with self._lock:
            entries = [dict(entry) for entry in self._entries]
            if polling:
                entries += [dict(entry) for entry in self._polls]
        return sorted(entries, key=lambda entry: entry["order"], reverse=True)[:ENTRIES]
