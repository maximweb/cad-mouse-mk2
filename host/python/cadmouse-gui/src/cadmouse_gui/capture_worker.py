"""Entry point of the recording process.

Recording runs outside the dashboard process so that building plots can never delay reading the HID
device, whose queue on the host only holds a few reports.
"""

import multiprocessing
import queue
import signal
import threading
import time

from cadmouse.capture import lost_frames

BATCH_SECONDS = 0.05


def run_recording(recorder, path, duration, stop, messages):
    """Record and report to the dashboard without ever waiting for it.

    Messages are ("frames", recent frames, total frames, total lost) while recording, followed by
    one ("done", summary, error). Totals are counted here, so that a dashboard that falls behind and
    misses a batch for its plots still shows correct numbers.

    Args:
        recorder: Function with the signature of cadmouse.recorder.record_to_csv().
        path: CSV file to write.
        duration: Time limit in seconds, or None.
        stop: Event that ends the recording when set.
        messages: Bounded queue read by the dashboard.
    """
    if threading.current_thread() is threading.main_thread():
        # Ctrl+C reaches every process of the terminal. The dashboard stops the recording through the
        # event instead, so that the device is not interrupted while returning to normal mode.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    parent = multiprocessing.parent_process()
    if parent is not None:
        # Without this, a killed dashboard would leave an open-ended recording running.
        def stop_with_parent():
            parent.join()
            stop.set()

        threading.Thread(target=stop_with_parent, daemon=True).start()

    batch = []
    frames = lost = 0
    previous = None
    sent_at = time.monotonic()

    def on_frame(frame):
        nonlocal frames, lost, previous, sent_at
        if previous is not None:
            lost += lost_frames([previous, frame["counter"]])
        previous = frame["counter"]
        frames += 1
        batch.append(frame)
        if time.monotonic() - sent_at >= BATCH_SECONDS:
            try:
                messages.put_nowait(("frames", list(batch), frames, lost))
            except queue.Full:
                pass  # only the plots miss these; the file has them
            batch.clear()
            sent_at = time.monotonic()

    summary = error = None
    try:
        summary = recorder(path, duration, stop=stop, on_frame=on_frame)
    except Exception as failure:  # reported to the dashboard instead of dying silently
        error = str(failure)
    messages.put(("frames", batch, frames, lost))
    messages.put(("done", summary, error))
