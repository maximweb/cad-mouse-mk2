"""Single-owner serial worker and bounded diagnostic history."""

from collections import deque
from concurrent.futures import Future
from datetime import datetime, timezone
import queue
import threading
import time

from cadmouse import DeviceSession, limits, list_candidate_ports, probe_ports
from cadmouse.discovery import identify_device_ports, usb_ports
from cadmouse.transport import ProtocolError, serial, logger as transport_logger
from cadmouse.tuning import write_changes

from .activity import ActivityLog, follow_transport


MIN_POLL_INTERVAL_SECONDS = 0.1
MAX_POLL_INTERVAL_SECONDS = 10.0


class DeviceController:
    """Own a device session on a worker thread and collect telemetry snapshots."""

    def __init__(self, session_factory=DeviceSession):
        self._session_factory = session_factory
        self._session = None
        self._suspended = False
        self._commands = queue.Queue()
        self._lock = threading.Lock()
        self._status = "Disconnected"
        self._port = None
        self._monitoring = False
        self._interval = 1.0
        self._window = 60.0
        self._latest = {}
        self._latest_at = {}
        self._errors = {}
        self._history = {"sensor": deque(maxlen=18000), "hid": deque(maxlen=18000)}
        self._thread = threading.Thread(target=self._run, name="cadmouse-serial", daemon=True)
        self.activity = ActivityLog()
        self._thread.start()
        self._log_handler = follow_transport(self._thread.ident, self.activity.add)

    def call(self, operation, *args):
        """Run an operation on the serial owner and return its result."""
        future = Future()
        self._commands.put((future, operation, args))
        return future.result()

    def snapshot(self):
        """Return a thread-safe copy of the current status and plot history."""
        with self._lock:
            return {
                "status": self._status,
                "port": self._port,
                "monitoring": self._monitoring,
                "interval": self._interval,
                "latest": {name: dict(value) for name, value in self._latest.items()},
                "latest_at": dict(self._latest_at),
                "errors": dict(self._errors),
                "history": {name: list(values) for name, values in self._history.items()},
            }

    def connection(self):
        """Return (port, monitoring); much cheaper than a snapshot with its history."""
        with self._lock:
            return self._port, self._monitoring

    def close(self):
        """Stop the worker and close its device connection."""
        if self._thread.is_alive():
            self.call("shutdown")
            self._thread.join()
        transport_logger.removeHandler(self._log_handler)

    def _run(self):
        next_poll = time.monotonic()
        while True:
            timeout = max(0, next_poll - time.monotonic()) if self._monitoring else None
            try:
                future, operation, args = self._commands.get(timeout=timeout)
            except queue.Empty:
                self._poll()
                next_poll = time.monotonic() + self._interval
                continue
            try:
                result = self._execute(operation, *args)
            except Exception as error:
                future.set_exception(error)
            else:
                future.set_result(result)
            if operation == "shutdown":
                return
            if operation == "monitor":
                next_poll = time.monotonic()

    def _disconnect(self):
        if self._session is not None:
            self._session.close()
        self._session = None
        with self._lock:
            self._monitoring = False
            self._port = None
            self._status = "Disconnected"
            self._latest.clear()
            self._latest_at.clear()
            self._errors.clear()
            for history in self._history.values():
                history.clear()

    def _require_session(self):
        if self._session is None or self._session.connection is None:
            raise RuntimeError("Not connected. Select a port and connect first.")
        return self._session

    def _execute(self, operation, *args):
        if operation == "ports":
            return list_candidate_ports()
        if operation == "suspend":
            port = self._port
            self._disconnect()
            self._suspended = True
            with self._lock:
                self._status = "Recording: settings port released"
            return port
        if operation == "resume":
            self._suspended = False
            self._disconnect()
            return self._execute("connect", args[0]) if args[0] else "Disconnected"
        # Settings traffic during a capture could stall the device.
        if self._suspended and operation not in ("disconnect", "shutdown"):
            raise RuntimeError("A recording is running; stop it first.")
        if operation == "probe":
            if self._session is not None:
                raise RuntimeError("Disconnect before probing ports.")
            return probe_ports()
        if operation == "discover":
            if self._session is not None:
                raise RuntimeError("Disconnect before auto-connecting.")
            # Opens no port when the interface name is known, otherwise only that one device's port.
            try:
                return {"port": identify_device_ports()[1], "reason": None}
            except RuntimeError as error:
                return {"port": None, "reason": str(error)}
        if operation == "auto-connect":
            if self._session is not None:
                raise RuntimeError("Disconnect before auto-connecting.")
            candidates = list({port["device"]: port for port in usb_ports(list_candidate_ports())}.values())
            results = probe_ports(candidates)
            if len(results) != len(candidates):
                raise RuntimeError("USB probe did not finish. Select the settings port manually.")
            matches = [result["port"] for result in results if result["status"] == "match"]
            if not matches:
                raise RuntimeError("No compatible device found. Select the settings port manually.")
            if len(matches) != 1:
                raise RuntimeError(
                    f"Multiple compatible ports found: {', '.join(matches)}. Select one manually."
                )
            self._execute("connect", matches[0])
            return {"port": matches[0], "results": results}
        if operation == "connect":
            port = args[0]
            if not port:
                raise ValueError("Select a serial port first.")
            self._disconnect()
            session = self._session_factory(port)
            session.connect()
            self._session = session
            with self._lock:
                self._port = port
                self._status = f"Connected: {port}"
            return self._status
        if operation in ("disconnect", "shutdown"):
            self._disconnect()
            return "Disconnected"
        if operation == "monitor":
            enabled, interval, minutes = args
            if not enabled:
                with self._lock:
                    self._monitoring = False
                return "Monitoring stopped"
            self._require_session()
            interval, minutes = float(interval), float(minutes)
            if not MIN_POLL_INTERVAL_SECONDS <= interval <= MAX_POLL_INTERVAL_SECONDS or not 1 <= minutes <= 60:
                raise ValueError("Polling interval must be 0.1–10 seconds and history 1–60 minutes.")
            with self._lock:
                self._interval = interval
                self._window = minutes * 60
                self._monitoring = bool(enabled)
            return "Monitoring started"
        session = self._require_session()
        try:
            if operation == "settings":
                return session.get_settings()
            if operation == "apply":
                return session.apply_settings(args[0])
            if operation == "apply-backed-up":
                changes, backup = args
                current = session.get_settings()
                changes = {name: value for name, value in changes.items() if abs(value - current[name]) > 1e-4}
                if not changes:
                    return {"applied": {}, "backup": None}
                applied = write_changes(session.connection, changes, current, backup)
                return {"applied": applied, "backup": str(backup)}
            if operation == "apply-limits":
                suggestion, session_path = args
                current = session.get_settings()
                changes = limits.limit_changes(suggestion, current)
                if not changes:
                    return {"applied": {}, "backup": None}
                backup = limits.backup_path(session_path)
                applied = write_changes(session.connection, changes, current, backup)
                return {"applied": applied, "backup": str(backup)}
            if operation == "calibration":
                return session.calibration(args[0])
            if operation == "maintenance":
                return session.maintenance(args[0], args[1])
            raise ValueError(f"Unknown operation: {operation}")
        finally:
            if session.connection is None:
                self._disconnect()

    def _poll(self):
        session = self._session
        if session is None:
            return
        for source in ("sensor", "hid"):
            try:
                values = session.telemetry(source)
            except (ProtocolError, TimeoutError, serial.SerialException, OSError) as error:
                with self._lock:
                    self._errors[source] = str(error)
                    self._append_history(source, {})
                if session.connection is None:
                    self._disconnect()
                    with self._lock:
                        self._status = f"Disconnected: {error}"
                    return
                continue
            now = time.time()
            with self._lock:
                self._latest[source] = values
                self._latest_at[source] = self._append_history(source, values, now)
                self._errors.pop(source, None)

    def _append_history(self, source, values, now=None):
        now = time.time() if now is None else now
        sample = {"time": datetime.fromtimestamp(now, timezone.utc).isoformat(), "values": values}
        self._history[source].append((now, sample))
        cutoff = now - self._window
        for history in self._history.values():
            while history and history[0][0] < cutoff:
                history.popleft()
        return sample["time"]
