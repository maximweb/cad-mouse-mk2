"""Trying the two powers live: the state behind "cadmouse try" and the dashboard's try view."""

import threading

from .recorder import record
from .transport import ProtocolError
from .tuning import open_during_capture, try_parameters
from .view import Motion

TRIED = ("ISOLATION_POWER", "RESPONSE_CURVE_POWER")
POWER_RANGE = (0.5, 5.0)
POWER_STEP = 0.5
SPEED_RANGE = (0.25, 4.0)


class Trial:
    """Tried values, what the device filters with, and where the cube has moved."""

    def __init__(self, device, send):
        """Start with the device's values.

        Args:
            device: All settings as read from the device.
            send: Called with {name: value} whenever the device has to filter differently.
        """
        self.device = device
        self.values = {name: device[name] for name in TRIED}
        self.comparing = False
        self.speed_mode = True
        self.speed = 1.0
        self.motion = Motion()
        self.output = [0.0] * 6
        self._send = send
        self._last_us = None
        send(dict(self.values))

    def command(self, name, *args):
        """Carry out a command; return False if the name is unknown.

        "set" (setting, value) and "step" (setting, delta) change a power, "compare" toggles the
        device's values, "reset" returns to them, "mode" toggles speed and position mode (or
        takes True for speed mode), "faster"
        and "slower" change the speed, "speed" (factor) sets it and "recentre" resets the cube.
        """
        if name in ("set", "step"):
            setting, value = args
            if setting not in TRIED:
                return False
            if name == "step":
                value += self.values[setting]
            value = min(max(value, POWER_RANGE[0]), POWER_RANGE[1])
            if value != self.values[setting] or self.comparing:
                self.values[setting] = value
                self.comparing = False
                self._apply()
        elif name == "compare":
            self.comparing = not self.comparing
            self._apply()
        elif name == "reset":
            self.values = {setting: self.device[setting] for setting in TRIED}
            self._apply()
        elif name == "mode":
            self.speed_mode = args[0] if args else not self.speed_mode
        elif name in ("faster", "slower", "speed"):
            factor = args[0] if name == "speed" else self.speed * (2 if name == "faster" else 0.5)
            self.speed = min(max(factor, SPEED_RANGE[0]), SPEED_RANGE[1])
        elif name == "recentre":
            self.motion.recentre()
        else:
            return False
        return True

    def _apply(self):
        source = self.device if self.comparing else self.values
        self._send({name: source[name] for name in TRIED})

    def add_frame(self, frame):
        """Take the device's output from the next capture frame."""
        # Device time, so that speed does not depend on when the computer handles a frame.
        seconds = 0.0 if self._last_us is None else min((frame["timestamp_us"] - self._last_us) / 1e6, 0.1)
        self._last_us = frame["timestamp_us"]
        self.output = frame["output"]
        if self.speed_mode:
            self.motion.advance(self.output, seconds, self.speed)

    def changes(self):
        """Return the tried values that differ from the device's."""
        return {name: value for name, value in self.values.items() if abs(value - self.device[name]) > 1e-4}


def run_trial(on_frame, commands=lambda: (), on_ready=None, port=None, serial_number=None, stop=None,
              recorder=record):
    """Run the capture stream with tried values until stopped; nothing is saved.

    Args:
        on_frame: Called with the Trial after each frame.
        commands: Called with every frame; returns pending Trial.command() argument tuples. A
            ("quit",) tuple ends the trial.
        on_ready: Optional callback that receives the Trial once the device accepts tried values.
        port: Settings CLI port; found automatically when omitted.
        serial_number: USB serial number to select one of several devices.
        stop: Optional threading.Event that ends the trial when set.
        recorder: Replacement for cadmouse.recorder.record().

    Returns:
        (trial, summary): the Trial, None if no device was reached, and the recorder's summary.

    Raises:
        RuntimeError: The device rejected TRY_PARAMETER.
    """
    stop = stop or threading.Event()
    connection = trial = None

    def start(context):
        nonlocal connection, trial
        settings = context["settings"]
        connection = open_during_capture(port, serial_number)
        try:
            trial = Trial(settings, lambda values: try_parameters(connection, values, settings))
        except ProtocolError as error:
            raise RuntimeError(f"the device rejected TRY_PARAMETER ({error}); is the firmware current?") from error
        if on_ready is not None:
            on_ready(trial)

    def frame(data):
        for command in commands():
            if command[0] == "quit":
                stop.set()
            else:
                trial.command(*command)
        trial.add_frame(data)
        on_frame(trial)

    def end():
        if connection is not None:
            connection.close()  # leaving capture mode needs the port

    summary = recorder(None, frame, port=port, serial_number=serial_number, stop=stop, on_start=start, on_end=end)
    return trial, summary
