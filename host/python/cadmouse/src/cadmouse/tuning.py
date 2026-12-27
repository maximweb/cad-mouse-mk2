"""Writing settings with a backup, and trying them in capture mode without saving."""

import time

from .discovery import connect_settings_port
from .settings import prepare_patch, verify_set_response, write_snapshot
from .transport import ProtocolError, exchange, serial


def write_changes(connection, changes, current, backup):
    """Save the current settings to a file, then write the changed ones.

    Args:
        connection: Open settings port.
        changes: Mapping of setting name to new value.
        current: All settings as read from the device.
        backup: File that receives the current settings.

    Returns:
        The values the device confirmed, by name.
    """
    backup.parent.mkdir(parents=True, exist_ok=True)
    write_snapshot(backup, current)
    assignments, _ = prepare_patch(changes, current)
    applied = {}
    for name, expected, wire_value in assignments:
        response = exchange(connection, f"SET_PARAMETER {name}={wire_value}")
        applied[name] = verify_set_response(name, expected, response)
    return applied


def try_parameters(connection, values, current):
    """Make a device in capture mode filter with these values, without saving them.

    Args:
        connection: Open settings port.
        values: Mapping of motion setting name to value.
        current: All settings as read from the device, needed to validate the values.

    Raises:
        ProtocolError: The device rejected a value, for example because it is not in capture mode.
    """
    for name, value in values.items():
        assignments, _ = prepare_patch({name: value}, current)
        _, expected, wire_value = assignments[0]
        response = exchange(connection, f"TRY_PARAMETER {name}={wire_value}")
        verify_set_response(name, expected, response)


def open_during_capture(port=None, serial_number=None, timeout=10):
    """Open the settings port while the capture stream runs.

    Args:
        port: Settings CLI port; found automatically when omitted.
        serial_number: USB serial number to select one of several devices.
        timeout: Seconds to retry, as the port may appear shortly after the HID interface.
    """
    deadline = time.monotonic() + timeout
    while True:
        try:
            connection, _ = connect_settings_port(port, serial_number)
            return connection
        except (RuntimeError, ProtocolError, TimeoutError, serial.SerialException):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)
