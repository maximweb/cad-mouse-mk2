"""Port enumeration, identification, probing and session handling."""

import json
import logging
import plistlib
import re
import subprocess
import sys
import threading
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError as error:
    raise SystemExit("Missing dependency pyserial; run: python -m pip install pyserial") from error

from .transport import DEVICE_ID, PROTOCOL_VERSION, ProtocolError, exchange, open_port
from .settings import parse_settings, prepare_patch, verify_set_response
from .maintenance import maintenance_request

logger = logging.getLogger(__name__)


def matching_ports(serial_number=None):
    ports = [
        port
        for port in list_ports.comports()
        if getattr(port, "vid", None) is not None
    ]
    if serial_number is not None:
        ports = [port for port in ports if port.serial_number == serial_number]
    return ports


SETTINGS_INTERFACE = "Settings CLI"

# Windows keeps the USB interface name as the "bus reported device description" of each port.
_WINDOWS_NAME_QUERY = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "Get-PnpDevice -PresentOnly -Class Ports | Where-Object InstanceId -like 'USB*' | ForEach-Object { "
    "[pscustomobject]@{ Port = $_.FriendlyName; Name = (Get-PnpDeviceProperty -InstanceId $_.InstanceId "
    "-KeyName DEVPKEY_Device_BusReportedDeviceDesc).Data } } | ConvertTo-Json"
)


def _macos_interfaces():
    """Map callout devices to (interface name, interface number) read from the I/O Registry."""
    # pyserial searches the legacy IOUSBInterface class and so reports no names on current macOS.
    try:
        output = subprocess.run(
            ["ioreg", "-r", "-c", "IOUSBHostInterface", "-a", "-l"], capture_output=True, check=True, timeout=5
        ).stdout
        roots = plistlib.loads(output)
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException, ValueError) as error:
        logger.warning("macOS: ioreg lookup of interface names failed: %s", error)
        return {}

    names = {}
    callouts = []

    def walk(node, interface):
        if "bInterfaceNumber" in node:
            interface = (node.get("locationID"), node["bInterfaceNumber"], node.get("bInterfaceClass"))
            names[interface[:2]] = node.get("kUSBString") or node.get("USB Interface Name")
        if interface and "IOCalloutDevice" in node:
            callouts.append((node["IOCalloutDevice"], interface))
        for child in node.get("IORegistryEntryChildren", []):
            walk(child, interface)

    for root in roots:
        walk(root, None)

    interfaces = {}
    for device, (location, number, usb_class) in callouts:
        # A CDC port hangs off the data interface (class 10); the name belongs to the control interface before it.
        if usb_class == 10:
            number -= 1
        interfaces[device] = (names.get((location, number)), number)
    return interfaces


def _windows_interface_names():
    """Map COM port names to USB interface names using PowerShell."""
    try:
        output = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_NAME_QUERY],
            capture_output=True,
            check=True,
            timeout=15,
        ).stdout
        entries = json.loads(output.decode("utf-8-sig"))
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        logger.warning("Windows: PowerShell lookup of interface names failed: %s", error)
        return {}

    names = {}
    # ConvertTo-Json emits a bare object when there is only one port.
    for entry in entries if isinstance(entries, list) else [entries]:
        match = re.search(r"\((COM\d+)\)", entry.get("Port") or "")
        if match and entry.get("Name"):
            names[match.group(1)] = entry["Name"]
    return names


def _interface_details(ports):
    """Map device paths to (interface name, interface number); unknown values are None.

    pyserial is used where it has the information. The OS is only asked for names it left out.
    """
    details = {}
    for port in ports:
        # Linux and Windows locations end in ":<configuration>.<interface number>".
        number = re.search(r":[^.:]+\.(\d+)$", getattr(port, "location", None) or "")
        details[port.device] = (getattr(port, "interface", None), int(number.group(1)) if number else None)

    unnamed = [
        port.device
        for port in ports
        if getattr(port, "vid", None) is not None and not details[port.device][0]
    ]
    if not unnamed:
        return details
    missing = ", ".join(unnamed)

    if sys.platform == "darwin":
        logger.debug("macOS: pyserial gave no interface name for %s, trying ioreg", missing)
        found = _macos_interfaces()
    elif sys.platform == "win32":
        logger.debug("Windows: pyserial gave no interface name for %s, trying PowerShell", missing)
        found = {device: (name, None) for device, name in _windows_interface_names().items()}
    else:
        system = "Linux" if sys.platform.startswith("linux") else sys.platform
        logger.debug("%s: pyserial gave no interface name for %s and there is no further lookup", system, missing)
        found = {}

    for device in unnamed:
        name, number = found.get(device, (None, None))
        details[device] = (name, details[device][1] if number is None else number)
    return details


def _group_by_device(ports):
    """Group ports by the physical USB device they belong to."""
    groups = {}
    for port in ports:
        key = _usb_device_key(port)
        if key is None:
            logger.debug("%s has neither location nor serial number and cannot be paired", port.device)
        else:
            groups.setdefault(key, []).append(port)
    return groups


def _named_devices(ports, details):
    """Return (primary port or None, settings port) for every port named as Settings CLI."""
    groups = _group_by_device(ports)
    devices = []
    for settings_port in ports:
        if details[settings_port.device][0] != SETTINGS_INTERFACE:
            continue
        group = next((group for group in groups.values() if settings_port in group), [])
        primary_port = None
        if len(group) == 2:
            primary_port = next(port for port in group if port is not settings_port)
        devices.append((primary_port, settings_port))
    return devices


def list_candidate_ports():
    """Describe all serial ports without opening any of them.

    Returns:
        One dictionary per port. ``role`` is "settings" or "upload" for ports identified by
        interface name, otherwise None.
    """
    ports = list_ports.comports()
    details = _interface_details(ports)
    roles = {}
    for primary_port, settings_port in _named_devices(
        [port for port in ports if getattr(port, "vid", None) is not None], details
    ):
        roles[settings_port.device] = "settings"
        if primary_port is not None:
            roles[primary_port.device] = "upload"
    return [
        {
            "device": port.device,
            "vid": getattr(port, "vid", None),
            "pid": getattr(port, "pid", None),
            "serial_number": getattr(port, "serial_number", None),
            "product": getattr(port, "product", None),
            "interface": details[port.device][0],
            "role": roles.get(port.device),
            "location": getattr(port, "location", None),
            "description": getattr(port, "description", None),
        }
        for port in ports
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
    except Exception as error:  # pyserial also leaks platform errors such as termios.error
        logger.warning("cannot open %s (busy or no permission?): %s", port_name, error)
        return False
    try:
        return exchange(connection, "HELLO", timeout=0.6) == {"PROTOCOL_VERSION": PROTOCOL_VERSION}
    except Exception as error:
        logger.debug("no HELLO answer from %s: %s", port_name, error)
        return False
    finally:
        try:
            connection.close()
        except Exception:
            pass


def _usb_device_key(port):
    location = getattr(port, "location", None)
    if location:
        return "location", str(location).split(":", 1)[0]

    serial_number = getattr(port, "serial_number", None)
    if serial_number:
        return "serial_number", serial_number
    return None


def identify_device_ports(serial_number=None):
    """Find the primary and Settings CLI ports of one connected device.

    The interface name decides without opening any port. Only if no port carries it is HELLO sent,
    and then only within a single two-port USB device.

    Args:
        serial_number: Only consider the USB device with this serial number.

    Returns:
        A tuple of (primary port, Settings CLI port).

    Raises:
        RuntimeError: No device could be identified unambiguously.
    """
    candidates = matching_ports(serial_number)
    details = _interface_details(candidates)

    for port in candidates:
        logger.debug(
            "USB port %s: serial=%s location=%s interface=%r number=%s",
            port.device, port.serial_number, port.location, *details[port.device],
        )

    named_devices = _named_devices(candidates, details)
    if len(named_devices) > 1:
        raise RuntimeError(
            "multiple USB CDC ports advertise the Settings CLI interface: "
            + ", ".join(settings.device for _, settings in named_devices)
        )
    if named_devices:
        primary_port, settings_port = named_devices[0]
        if primary_port is None:
            raise RuntimeError(f"could not pair Settings CLI port {settings_port.device} with its primary CDC port")
        logger.info("identified by interface name, no port opened: upload %s, settings %s",
                    primary_port.device, settings_port.device)
        return primary_port.device, settings_port.device

    groups = _group_by_device(candidates)
    paired_groups = [ports for ports in groups.values() if len(ports) == 2]
    if len(paired_groups) != 1:
        details = ", ".join(
            f"{ports[0].device}, {ports[1].device}" for ports in paired_groups
        )
        raise RuntimeError(
            "could not uniquely identify a USB device with exactly two CDC ports; "
            f"found {len(paired_groups)} candidate pairs: {details or 'none'}. "
            "Select the upload port explicitly."
        )

    pair = paired_groups[0]
    probe_targets = pair
    if all(details[port.device][1] is not None for port in pair):
        # The settings interface is registered after the primary one, which therefore stays untouched.
        probe_targets = [max(pair, key=lambda port: details[port.device][1])]
    logger.warning(
        "no port is named %r (older firmware?), sending HELLO to %s",
        SETTINGS_INTERFACE, ", ".join(port.device for port in probe_targets),
    )
    settings_ports = [port for port in probe_targets if is_settings_port(port.device)]
    if len(settings_ports) != 1:
        raise RuntimeError(
            f"could not uniquely identify Settings CLI port among: {', '.join(port.device for port in pair)}"
        )
    settings_port = settings_ports[0]
    primary_port = next(port for port in pair if port is not settings_port)
    logger.info("identified by HELLO: upload %s, settings %s", primary_port.device, settings_port.device)
    return primary_port.device, settings_port.device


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
