"""Serial transport: connection setup, line protocol exchange and response parsing."""

import logging
import time

try:
    import serial
except ImportError as error:
    raise SystemExit("Missing dependency pyserial; run: python -m pip install pyserial") from error


PROTOCOL_VERSION = "1"
DEVICE_ID = "CADMOUSE_MK2"


logger = logging.getLogger(__name__)


class ProtocolError(RuntimeError):
    pass


def open_port(port_name):
    connection = serial.Serial(port=None, baudrate=115200, timeout=0.1, write_timeout=1)
    connection.port = port_name
    connection.dtr = True
    connection.rts = False
    connection.open()
    return connection


def parse_response(line):
    fields = line.strip().split()
    if not fields:
        return None
    if fields[0] == "ERR":
        raise ProtocolError(" ".join(fields[1:]) or "device returned ERR")
    if fields[0] != "OK":
        return None
    values = {}
    for field in fields[1:]:
        key, separator, value = field.partition("=")
        if not separator:
            if not field or "action" in values:
                raise ProtocolError(f"malformed response field: {field!r}")
            values["action"] = field
            continue
        if not key or not value or key in values:
            raise ProtocolError(f"malformed response field: {field!r}")
        values[key] = value
    return values


def exchange(connection, command, timeout=3):
    logger.debug("> %s", command)
    try:
        connection.reset_input_buffer()
        connection.write((command + "\n").encode("ascii"))
        connection.flush()
    except serial.SerialException:
        raise
    except Exception as error:  # platform-specific I/O errors, e.g. termios.error on POSIX
        raise serial.SerialException(f"serial I/O failed: {error}") from error
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            line = connection.readline().decode("ascii", errors="replace")
        except serial.SerialException:
            raise
        except Exception as error:
            raise serial.SerialException(f"serial I/O failed: {error}") from error
        if not line:
            continue
        logger.debug("< %s", line.strip())
        response = parse_response(line)
        if response is not None:
            return response
    raise TimeoutError(f"no response to {command!r}")
