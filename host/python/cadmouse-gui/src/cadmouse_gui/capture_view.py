"""Layout and plots of the extended capture section."""

import math

from dash import dcc, html

from cadmouse.capture import OUTPUT_NAMES, POSE_NAMES, RAW_NAMES

PLOT_SECONDS = 5.0
# Each bucket keeps its minimum and maximum, which bounds a trace to twice this many points.
PLOT_BUCKETS = 400
# The three panels use y, y2 and y3; this one overlays the pose panel.
_ROTATION_AXIS = "y4"
# Half-height of the pose axes (mm and degrees) when the knob is at rest.
_MIN_POSE_RANGE = 0.1
_PANELS = (
    ("Raw sensors (mT)", "raw_mT", RAW_NAMES),
    ("Filter pose, before normalization (left: mm, right: degrees)", "pose", POSE_NAMES),
    ("Final output (full scale = 1)", "output", OUTPUT_NAMES),
)


def decimate(times, values, buckets=PLOT_BUCKETS):
    """Thin a series without hiding spikes, keeping the extremes of every bucket."""
    if len(values) <= 2 * buckets:
        return list(times), list(values)
    thinned_times, thinned_values = [], []
    for bucket in range(buckets):
        start = bucket * len(values) // buckets
        stop = (bucket + 1) * len(values) // buckets
        low = min(range(start, stop), key=values.__getitem__)
        high = max(range(start, stop), key=values.__getitem__)
        for index in sorted({low, high}):
            thinned_times.append(times[index])
            thinned_values.append(values[index])
    return thinned_times, thinned_values


def _split_pose_axis(layout, translation_axis, traces, grid_color):
    """Give rotation its own right-hand axis, with both zeros on the same line."""
    translation = layout[translation_axis]
    translation["title"] = {"text": "mm"}
    rotation = {"overlaying": translation_axis.replace("axis", ""), "side": "right", "showgrid": False,
                "title": {"text": "degrees"}, "gridcolor": grid_color}
    layout["yaxis" + _ROTATION_AXIS[1:]] = rotation
    for axis, group in ((translation, traces[:3]), (rotation, traces[3:])):
        peak = max((abs(value) for trace in group for value in trace["y"]), default=0.0)
        # A floor keeps sensor noise at rest from filling the whole panel.
        limit = max(peak * 1.1, _MIN_POSE_RANGE)
        axis["range"] = [-limit, limit]


def capture_figure(frames, theme="light"):
    """Plot the last few seconds of the capture stream.

    Args:
        frames: Decoded frames in capture order.
        theme: "light" or "dark".

    Returns:
        A Plotly figure as plain dictionaries, which is much cheaper to build than graph objects.
    """
    if frames:
        newest = frames[-1]["timestamp_us"]
        frames = [frame for frame in frames if newest - frame["timestamp_us"] <= PLOT_SECONDS * 1e6]
    times = [(frame["timestamp_us"] - frames[-1]["timestamp_us"]) / 1e6 for frame in frames]
    text_color = "#e8e8e8" if theme == "dark" else "#222222"
    grid_color = "#444444" if theme == "dark" else "#dddddd"
    traces = []
    layout = {
        "height": 720,
        "margin": {"l": 50, "r": 10, "t": 30, "b": 40},
        # Keeps the legend clear of the rotation axis.
        "legend": {"x": 1.08},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"color": text_color},
        "uirevision": "capture",
        "xaxis": {"title": {"text": "Seconds before the newest frame"}, "anchor": "y3",
                  "range": [-PLOT_SECONDS, 0], "gridcolor": grid_color},
        "annotations": [],
    }
    height = 1 / len(_PANELS)
    for row, (title, key, names) in enumerate(_PANELS, start=1):
        axis = "" if row == 1 else str(row)
        top = 1 - (row - 1) * height
        layout[f"yaxis{axis}"] = {"domain": [top - height + 0.05, top - 0.03], "gridcolor": grid_color}
        layout["annotations"].append({
            "text": title, "x": 0, "y": top, "xref": "paper", "yref": "paper",
            "xanchor": "left", "yanchor": "bottom", "showarrow": False,
        })
        for channel, name in enumerate(names):
            values = [frame[key][channel] for frame in frames]
            trace_axis, line, label = f"y{axis}", {"width": 1}, name
            if key == "pose":
                if channel >= 3:
                    values = [math.degrees(value) for value in values]
                    trace_axis, line, label = _ROTATION_AXIS, {"width": 1, "dash": "dot"}, f"{name} (°)"
                else:
                    label = f"{name} (mm)"
            x, y = decimate(times, values)
            traces.append({"type": "scatter", "mode": "lines", "name": label, "x": x, "y": y,
                           "yaxis": trace_axis, "line": line})
        if key == "pose":
            _split_pose_axis(layout, f"yaxis{axis}", traces[-len(names):], grid_color)
    return {"data": traces, "layout": layout}


def capture_status(state):
    """Describe a capture session snapshot in one or two lines."""
    if state["state"] == "idle" or state.get("kind") == "try":
        return "Not recording."
    lines = [
        f"{state['state'].capitalize()}: {state['path']}",
        f"{state['frames']} frames · {state['lost']} lost · {state['bytes'] / 1e6:.1f} MB"
        + (f" · {state['elapsed_s']:.0f} s" if state["elapsed_s"] else ""),
    ]
    if state["summary"]:
        summary = state["summary"]
        lines.append(f"Ended by {summary['end']} at {summary['rate_hz']} Hz, "
                     f"longest interval {summary['interval_ms_max']} ms, "
                     f"{summary['overflow_frames']} overflows.")
        if not summary["returned_to_normal"]:
            lines.append("The device did not return to normal mode; unplug it to reset it.")
    if state["error"]:
        lines.append(f"Error: {state['error']}")
    return "\n".join(lines)


def capture_section():
    """Build the collapsible capture section."""
    return html.Details([
        html.Summary("Extended capture (HID recording)", className="settings-panel-heading"),
        html.P("Records every filter sample to a CSV file. The device reboots into capture mode and back, "
               "the pointer stops working meanwhile, and a vendor driver that holds the device must be off. "
               "The plots show the last few seconds and do not affect what is recorded."),
        html.Div([
            html.Div([
                html.Label("CSV file (empty: new file in your cadmouse-recordings folder)"),
                dcc.Input(id="capture-path", type="text", style={"width": "28rem", "maxWidth": "100%"}),
            ], className="monitoring-field"),
            html.Div([
                html.Label("Time limit (seconds, optional)"),
                dcc.Input(id="capture-limit", type="number", min=1),
            ], className="monitoring-field"),
            html.Div([
                html.Button("Start recording", id="capture-start", className="primary-action"),
                html.Button("Stop recording", id="capture-stop", disabled=True),
            ], className="monitoring-actions"),
        ], className="monitoring-controls"),
        html.Pre(id="capture-message"),
        html.Pre("Not recording.", id="capture-status"),
        dcc.Graph(id="capture-graph", figure=capture_figure([])),
        dcc.Interval(id="capture-tick", interval=250),
    ], className="settings-panel")
