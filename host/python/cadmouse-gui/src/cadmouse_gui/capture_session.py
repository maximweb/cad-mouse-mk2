"""Background HID capture recording for the dashboard."""

from collections import deque
from datetime import datetime
import multiprocessing
from pathlib import Path
import queue
import threading
import time

from cadmouse import limits
from cadmouse.recorder import manifest_path_for, record, record_to_csv

from .capture_worker import run_recording, run_try
from .limits_view import event_message

# About six seconds at the RP2350 frame rate; the plots only show the recent past.
BUFFER_FRAMES = 4096
DEFAULT_FOLDER = Path.home() / "cadmouse-recordings"


def default_path(prefix="capture"):
    """Return a new timestamped recording path."""
    return DEFAULT_FOLDER / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S}.csv"


def _new_state(kind="capture", state="idle", path=None):
    return {"kind": kind, "state": state, "path": path, "frames": 0, "lost": 0, "summary": None, "error": None,
            "suggestion": None, "trial": None, "scene": None, "run": 0,
            "guide": {"move": None, "index": 0, "total": 0, "round": None, "message": "",
                      "reviewing": False, "complete": False}}


class CaptureSession:
    """Run one recording at a time in its own process, so that plotting never paces it.

    The serial worker releases its port for the duration of a recording and reconnects afterwards.
    """

    def __init__(self, controller, recorder=record_to_csv, context=None, live_recorder=record):
        # "spawn" starts a clean interpreter, without the dashboard's threads and open handles.
        self._context = context or multiprocessing.get_context("spawn")
        self._controller = controller
        self._recorder = recorder
        self._live_recorder = live_recorder
        self._runs = 0
        self._lock = threading.Lock()
        self._frames = deque(maxlen=BUFFER_FRAMES)
        self._stop = None
        self._thread = None
        self._state = _new_state()
        self._commands = None
        self._started = None

    def start(self, path=None, duration=None):
        """Start recording.

        Args:
            path: CSV file to create; a timestamped file in the default folder when empty.
            duration: Optional time limit in seconds.

        Raises:
            RuntimeError: A recording is already running.
            ValueError: The path or the time limit is not usable.
        """
        self._start("capture", path, duration, None)

    def start_limits(self, rounds=limits.ROUNDS, path=None):
        """Start a guided limit session, recorded like any other capture.

        Args:
            rounds: Repetitions of every move.
            path: CSV file to create; a timestamped file in the default folder when empty.

        Raises:
            RuntimeError: A recording is already running.
            ValueError: The path or the number of rounds is not usable.
        """
        if rounds is None or rounds < limits.ROUNDS or rounds != int(rounds):
            raise ValueError(f"Rounds must be a whole number of at least {limits.ROUNDS}")
        self._start("limits", path, None, int(rounds))

    def start_try(self):
        """Start trying powers live; nothing is written to a file or saved on the device.

        Raises:
            RuntimeError: A recording is already running.
        """
        with self._lock:
            if self._running():
                raise RuntimeError("A recording is already running")
            self._begin("try", None, None, None)

    def command(self, name):
        """Send a command to a running limit session ("redo", ...) or trial (("set", ...), ...)."""
        with self._lock:
            if self._running() and self._commands is not None:
                self._commands.put(name)

    def live(self):
        """Return the latest scene of a trial; cheap enough to ask for many times a second."""
        with self._lock:
            running = self._state["kind"] == "try" and self._state["state"] in ("starting", "recording", "stopping")
            return {"running": running, "scene": self._state["scene"]}

    def prompted_move(self):
        """Return the move a limit session is asking for, or None."""
        with self._lock:
            guided = self._state["kind"] == "limits" and self._state["state"] == "recording"
            return self._state["guide"]["move"] if guided and not self._state["guide"]["reviewing"] else None

    def _start(self, kind, path, duration, rounds):
        path = Path(path).expanduser() if path else default_path(kind)
        if path.suffix.lower() != ".csv":
            raise ValueError("The recording file must end in .csv")
        manifest = manifest_path_for(path)
        if path.exists() or manifest.exists():
            raise ValueError(f"{path} or its description already exists; choose another name")
        if duration is not None and duration <= 0:
            raise ValueError("The time limit must be positive")
        with self._lock:
            if self._running():
                raise RuntimeError("A recording is already running")
            self._begin(kind, path, duration, rounds)

    def _begin(self, kind, path, duration, rounds):
        """Start the background thread; the caller holds the lock."""
        self._frames.clear()
        self._stop = self._context.Event()
        self._runs += 1
        self._state = {**_new_state(kind, "starting", path), "run": self._runs}
        self._commands = self._context.Queue() if kind != "capture" else None
        self._started = None
        self._thread = threading.Thread(
            target=self._run, args=(kind, path, duration, rounds), name="cadmouse-capture"
        )
        self._thread.start()

    def _running(self):
        return self._thread is not None and self._thread.is_alive()

    def last_recording(self):
        """Return the file of the recording that just ended, or None; limit sessions are not offered."""
        with self._lock:
            path = self._state["path"]
            ended = self._state["kind"] == "capture" and self._state["state"] in ("finished", "failed")
            return path if ended and not self._running() and path.exists() else None

    def discard(self):
        """Delete the recording that just ended, with its description.

        Returns:
            The path of the deleted CSV file.

        Raises:
            RuntimeError: There is no finished recording to delete.
        """
        path = self.last_recording()
        if path is None:
            raise RuntimeError("There is no finished recording to delete")
        path.unlink()
        manifest_path_for(path).unlink(missing_ok=True)
        with self._lock:
            self._frames.clear()
            self._state = _new_state()
        return path

    def stop(self):
        """Ask a running recording to end; the device then returns to normal mode."""
        with self._lock:
            if self._running():
                self._stop.set()
                self._state["state"] = "stopping"

    def close(self):
        """Stop and wait, so that the device is not left in capture mode."""
        self.stop()
        if self._thread is not None:
            self._thread.join()

    def snapshot(self):
        """Return the current status and a copy of the most recent frames."""
        with self._lock:
            state = dict(self._state)
            state["guide"] = dict(state["guide"])
            state["recent"] = list(self._frames)
            state["elapsed_s"] = time.monotonic() - self._started if self._started else 0.0
        path = state["path"]
        state.pop("scene")
        state["bytes"] = path.stat().st_size if path and path.exists() else 0
        return state

    def _on_frames(self, frames, total, lost):
        with self._lock:
            if total and self._started is None:
                self._started = time.monotonic()
                if self._state["state"] == "starting":
                    self._state["state"] = "recording"
            self._frames.extend(frames)
            self._state.update(frames=total, lost=lost)

    def _on_event(self, event):
        with self._lock:
            guide = self._state["guide"]
            kind = event["kind"]
            guide["total"] = event["total"]
            guide["reviewing"] = kind == "review"
            if kind in ("review", "finished"):
                guide["complete"] = True
                return
            if kind == "prompt":
                # Feedback on a rejected move stays while the same move is asked again.
                if event["index"] != guide["index"]:
                    guide["message"] = ""
                guide.update(move=event["move"], index=event["index"], round=event["round"])
                return
            guide["message"] = event_message(event)
            if kind == "redo":
                guide["index"] = event["index"]
                guide["complete"] = False

    def _on_live(self, kind, value):
        with self._lock:
            self._state[kind] = value
            if self._state["state"] == "starting":
                self._state["state"] = "recording"

    def _record(self, kind, path, duration, rounds):
        """Start the recording process and collect its messages until it has finished."""
        messages = self._context.Queue(maxsize=100)
        if kind == "try":
            target, args = run_try, (self._live_recorder, self._stop, messages, self._commands)
        else:
            target, args = run_recording, (
                self._recorder, path, duration, self._stop, messages, self._commands, rounds
            )
        process = self._context.Process(target=target, args=args)
        process.start()
        try:
            while True:
                try:
                    message = messages.get(timeout=0.2)
                except queue.Empty:
                    if process.is_alive():
                        continue
                    raise RuntimeError(
                        "the recording process ended unexpectedly; "
                        "run 'cadmouse capture exit' or unplug the device"
                    )
                if message[0] == "frames":
                    self._on_frames(*message[1:])
                    continue
                if message[0] in ("trial", "scene"):
                    self._on_live(*message)
                    continue
                if message[0] == "log":
                    activity = getattr(self._controller, "activity", None)
                    if activity is not None:
                        activity.add(*message[1:])
                    continue
                if message[0] == "event":
                    self._on_event(message[1])
                    continue
                _, summary, error = message
                if error:
                    raise RuntimeError(error)
                return summary
        finally:
            process.join()

    def _run(self, kind, path, duration, rounds):
        summary = error = port = suggestion = None
        try:
            port = self._controller.call("suspend")
            summary = self._record(kind, path, duration, rounds)
        except Exception as failure:  # shown in the dashboard; a thread must not die silently
            error = str(failure)
        try:
            self._controller.call("resume", port)
        except Exception as failure:
            error = error or f"recording finished, but reconnecting failed: {failure}"
        if rounds is not None and not error:
            try:
                _, suggestion = limits.load_session(path)
            except ValueError as failure:  # for example a session that was stopped before its first move
                error = str(failure)
        with self._lock:
            self._state.update(
                state="failed" if error else "finished", summary=summary, error=error, suggestion=suggestion
            )
            self._started = None
