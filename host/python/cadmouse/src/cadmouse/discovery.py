"""Port enumeration, identification, probing and session handling."""

import threading
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError as error:
    raise SystemExit("Install pyserial in the project venv: python -m pip install pyserial") from error

from .transport import DEVICE_ID, PROTOCOL_VERSION, ProtocolError, exchange, open_port
from .settings import parse_settings, prepare_patch, verify_set_response
from .maintenance import maintenance_request

PRODUCT_NAME = "SpaceMouse Compact"
USB_VID = 0x256F
USB_PID = 0xC635


def matching_ports(serial_number=None):
    ports = [
        port
        for port in list_ports.comports()
        if (port.vid == USB_VID and port.pid == USB_PID) or port.product == PRODUCT_NAME
    ]
    if serial_number is not None:
        ports = [port for port in ports if port.serial_number == serial_number]
    return ports


def list_candidate_ports():
    return [
        {
            "device": port.device,
            "vid": getattr(port, "vid", None),
            "pid": getattr(port, "pid", None),
            "serial_number": getattr(port, "serial_number", None),
            "product": getattr(port, "product", None),
            "description": getattr(port, "description", None),
        }
        for port in list_ports.comports()
    ]


def identify_port(port_name, timeout=0.6):
    try:
        connection = open_port(port_name)
    except Exception as error:  # busy, permission, vanished port; never abort a scan
        return {"port": port_name, "status": "busy", "detail": str(error)}
    try:
        try:
            response = exchange(connection, "IDENTIFY", timeout=timeout)
        except ProtocolError:
            return {"port": port_name, "status": "mismatch"}
        except TimeoutError:
            return {"port": port_name, "status": "timeout"}
        except serial.SerialException as error:
            return {"port": port_name, "status": "error", "detail": str(error)}
        status = (
            "match"
            if response == {"DEVICE": DEVICE_ID, "PROTOCOL_VERSION": PROTOCOL_VERSION}
            else "mismatch"
        )
        return {"port": port_name, "status": status}
    finally:
        try:
            connection.close()
        except Exception:
            pass


def usb_ports(ports):
    return [port for port in ports if port.get("vid") is not None]


def probe_ports(ports=None, per_port_timeout=0.6, overall_timeout=15, progress=None, usb_only=True):
    if ports is None:
        ports = list_candidate_ports()
        if usb_only:
            ports = usb_ports(ports)
    deadline = time.monotonic() + overall_timeout
    results = []
    for candidate in ports:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        port_name = candidate["device"] if isinstance(candidate, dict) else str(candidate)
        result = identify_port(port_name, timeout=min(per_port_timeout, remaining))
        results.append(result)
        if progress is not None:
            progress(port_name, result["status"])
    return results


def is_settings_port(port_name):
    try:
        connection = open_port(port_name)
    except serial.SerialException:
        return False
    try:
        return exchange(connection, "HELLO", timeout=0.6) == {"PROTOCOL_VERSION": PROTOCOL_VERSION}
    except (ProtocolError, TimeoutError, serial.SerialException):
        return False
    finally:
        connection.close()


def identify_device_ports(serial_number=None):
    candidates = matching_ports(serial_number)
    if len(candidates) != 2:
        details = ", ".join(f"{port.device} ({port.serial_number or 'no serial'})" for port in candidates)
        raise RuntimeError(f"expected exactly two SpaceMouse CDC ports; found {len(candidates)}: {details or 'none'}")
    settings_ports = [port.device for port in candidates if is_settings_port(port.device)]
    if len(settings_ports) != 1:
        raise RuntimeError(
            f"could not uniquely identify Settings CLI port among: {', '.join(port.device for port in candidates)}"
        )
    settings_port = settings_ports[0]
    primary_port = next(port.device for port in candidates if port.device != settings_port)
    return primary_port, settings_port


def connect_settings_port(explicit_port=None, serial_number=None):
    if explicit_port is None:
        _, port_name = identify_device_ports(serial_number)
        try:
            connection = open_port(port_name)
            hello = exchange(connection, "HELLO", timeout=1)
        except (serial.SerialException, ProtocolError, TimeoutError) as error:
            raise RuntimeError(f"Settings CLI handshake failed on {port_name}: {error}") from error
        if hello != {"PROTOCOL_VERSION": PROTOCOL_VERSION}:
            connection.close()
            raise RuntimeError(f"unexpected protocol handshake on {port_name}: {hello}")
        return connection, port_name

    port_name = explicit_port
    try:
        connection = open_port(port_name)
        identity = exchange(connection, "IDENTIFY", timeout=1)
        if identity != {"DEVICE": DEVICE_ID, "PROTOCOL_VERSION": PROTOCOL_VERSION}:
            raise RuntimeError(f"unexpected protocol identity on {port_name}: {identity}")
        return connection, port_name
    except (serial.SerialException, ProtocolError, TimeoutError, RuntimeError) as error:
        if "connection" in locals():
            connection.close()
        raise RuntimeError(f"Settings CLI handshake failed on {port_name}: {error}") from error


class DeviceSession:
    def __init__(self, port):
        self.port = port
        self.connection = None
        self._lock = threading.RLock()

    def connect(self):
        with self._lock:
            if self.connection is None:
                self.connection, _ = connect_settings_port(explicit_port=self.port)
        return self

    def close(self):
        with self._lock:
            self._close_connection()

    def _close_connection(self):
        if self.connection is not None:
            connection, self.connection = self.connection, None
            connection.close()

    def request(self, command):
        with self._lock:
            if self.connection is None:
                raise RuntimeError("device session is not connected")
            try:
                return exchange(self.connection, command)
            except (TimeoutError, serial.SerialException):
                self._close_connection()
                raise

    def get_settings(self):
        """Return the device's current runtime settings as Python values."""
        return parse_settings(self.request("GET_SETTINGS"))

    def apply_settings(self, patch):
        """Validate and apply a settings patch without interleaving requests.

        Raises:
            PartialApplyError: A write failed or its result could not be verified.
            ValueError: The patch is invalid before any write is attempted.
        """
        with self._lock:
            current = self.get_settings()
            assignments, unknown = prepare_patch(patch, current)
            if unknown:
                raise ValueError(f"unknown settings: {', '.join(unknown)}")
            applied = {}
            for name, expected, wire_value in assignments:
                try:
                    response = self.request(f"SET_PARAMETER {name}={wire_value}")
                    verify_set_response(name, expected, response)
                    applied[name] = response[name]
                except (ProtocolError, TimeoutError, serial.SerialException, OSError) as error:
                    raise PartialApplyError(name, applied, error) from error
            return applied

    def telemetry(self, source):
        """Return a raw sensor or filtered/HID diagnostic snapshot."""
        commands = {"sensor": "GET_SENSOR_DATA", "hid": "GET_HID_DATA"}
        if source not in commands:
            raise ValueError(f"unknown telemetry source: {source}")
        return self.request(commands[source])

    def calibration(self, action):
        """Start calibration or return its status or data."""
        commands = {
            "start": "START_CALIBRATION",
            "status": "GET_CALIBRATION_STATUS",
            "data": "GET_CALIBRATION_DATA",
        }
        if action not in commands:
            raise ValueError(f"unknown calibration action: {action}")
        return self.request(commands[action])

    def maintenance(self, action, confirmed=False):
        """Run a maintenance action, requiring confirmation when destructive."""
        return self.request(maintenance_request(action, confirmed))

    def __enter__(self):
        return self.connect()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


class PartialApplyError(RuntimeError):
    """A settings write failed after zero or more earlier writes succeeded."""

    def __init__(self, name, applied, cause):
        self.name = name
        self.applied = dict(applied)
        super().__init__(
            f"failed to apply {name}; previously applied: {', '.join(applied) or 'none'}; "
            f"the failed setting may have changed: {cause}"
        )
