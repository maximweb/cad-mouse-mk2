"""Background HID capture recording for the dashboard."""

from collections import deque
from datetime import datetime
import multiprocessing
from pathlib import Path
import queue
import threading
import time

from cadmouse.recorder import manifest_path_for, record_to_csv

from .capture_worker import run_recording

# About six seconds at the RP2350 frame rate; the plots only show the recent past.
BUFFER_FRAMES = 4096
DEFAULT_FOLDER = Path.home() / "cadmouse-recordings"


def default_path():
    """Return a new timestamped recording path."""
    return DEFAULT_FOLDER / f"capture-{datetime.now():%Y%m%d-%H%M%S}.csv"


class CaptureSession:
    """Run one recording at a time in its own process, so that plotting never paces it.

    The serial worker releases its port for the duration of a recording and reconnects afterwards.
    """

    def __init__(self, controller, recorder=record_to_csv, context=None):
        # "spawn" starts a clean interpreter, without the dashboard's threads and open handles.
        self._context = context or multiprocessing.get_context("spawn")
        self._controller = controller
        self._recorder = recorder
        self._lock = threading.Lock()
        self._frames = deque(maxlen=BUFFER_FRAMES)
        self._stop = None
        self._thread = None
        self._state = {"state": "idle", "path": None, "frames": 0, "lost": 0, "summary": None, "error": None}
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
        path = Path(path).expanduser() if path else default_path()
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
            self._frames.clear()
            self._stop = self._context.Event()
            self._state = {"state": "starting", "path": path, "frames": 0, "lost": 0, "summary": None, "error": None}
            self._started = None
            self._thread = threading.Thread(target=self._run, args=(path, duration), name="cadmouse-capture")
            self._thread.start()

    def _running(self):
        return self._thread is not None and self._thread.is_alive()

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
            state["recent"] = list(self._frames)
            state["elapsed_s"] = time.monotonic() - self._started if self._started else 0.0
        path = state["path"]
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

    def _record(self, path, duration):
        """Start the recording process and collect its messages until it has finished."""
        messages = self._context.Queue(maxsize=100)
        process = self._context.Process(
            target=run_recording, args=(self._recorder, path, duration, self._stop, messages)
        )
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
                _, summary, error = message
                if error:
                    raise RuntimeError(error)
                return summary
        finally:
            process.join()

    def _run(self, path, duration):
        summary = error = port = None
        try:
            port = self._controller.call("suspend")
            summary = self._record(path, duration)
        except Exception as failure:  # shown in the dashboard; a thread must not die silently
            error = str(failure)
        try:
            self._controller.call("resume", port)
        except Exception as failure:
            error = error or f"recording finished, but reconnecting failed: {failure}"
        with self._lock:
            self._state.update(state="failed" if error else "finished", summary=summary, error=error)
            self._started = None
