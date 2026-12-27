"""Layout and plots of the extended capture section."""

import math

from dash import dcc, html

from cadmouse import limits
from cadmouse.capture import OUTPUT_NAMES, POSE_NAMES, RAW_NAMES

from .common import card, heading, tip
from .plots import FONT_SIZE, axis_line, axis_style, modebar, plot_colors, sensor_line

PLOT_SECONDS = 5.0
# Each bucket keeps its minimum and maximum, which bounds a trace to twice this many points.
PLOT_BUCKETS = 400
# The three panels use y, y2 and y3; this one overlays the pose panel.
_ROTATION_AXIS = "y4"
# Room above the largest value, so that a line at the limit does not vanish into the frame.
_HEADROOM = 1.05
_PANELS = (
    ("Raw sensors", "raw_mT", RAW_NAMES),
    ("Filter pose, before normalization", "pose", POSE_NAMES),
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


def _pose_limits(settings):
    """Return the largest translation (mm) and rotation (degrees) normalization limits."""
    values = {**limits.DEFAULT_LIMITS, **(settings or {})}
    return [max(values[f"NORMALIZATION_{axis}_{bound}"] for axis in axes for bound in ("MIN", "MAX"))
            for axes in (("X", "Y", "Z"), ("RX", "RY", "RZ"))]


def _split_pose_axis(layout, translation_axis, traces, style, settings):
    """Give rotation its own right-hand axis, with both zeros on the same line.

    Both axes span their largest limit and grow by one common factor, so that equal heights
    always mean equal shares of the limits.
    """
    translation = layout[translation_axis]
    translation["title"] = {"text": "Translation (mm)"}
    rotation = {**style, "overlaying": translation_axis.replace("axis", ""), "side": "right", "showgrid": False,
                "mirror": False, "title": {"text": "Rotation (deg)"}}
    layout["yaxis" + _ROTATION_AXIS[1:]] = rotation
    bounds = _pose_limits(settings)
    shares = (abs(value) / bound for bound, group in zip(bounds, (traces[:3], traces[3:]))
              for trace in group for value in trace["y"])
    factor = max(1.0, max(shares, default=0.0))
    for axis, bound in zip((translation, rotation), bounds):
        axis["range"] = [-bound * factor * _HEADROOM, bound * factor * _HEADROOM]


def capture_figure(frames, theme="light", settings=None):
    """Plot the last few seconds of the capture stream.

    Args:
        frames: Decoded frames in capture order.
        theme: "light" or "dark".
        settings: Device settings, whose normalization limits scale the pose axes;
            the firmware defaults without them.

    Returns:
        A Plotly figure as plain dictionaries, which is much cheaper to build than graph objects.
    """
    if frames:
        newest = frames[-1]["timestamp_us"]
        frames = [frame for frame in frames if newest - frame["timestamp_us"] <= PLOT_SECONDS * 1e6]
    times = [(frame["timestamp_us"] - frames[-1]["timestamp_us"]) / 1e6 for frame in frames]
    colors = plot_colors(theme)
    style = axis_style(theme)
    traces = []
    layout = {
        "height": 600,
        "margin": {"l": 55, "r": 55, "t": 22, "b": 40},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": colors["plot"],
        "font": {"color": colors["text"], "size": FONT_SIZE},
        "uirevision": "capture",
        "modebar": modebar(theme),
        "xaxis": {**style, "mirror": "allticks", "title": {"text": "Time before the newest frame (s)"}, "anchor": "y3",
                  "range": [-PLOT_SECONDS, 0]},
        "annotations": [],
    }
    height = 1 / len(_PANELS)
    for row, (title, key, names) in enumerate(_PANELS, start=1):
        axis = "" if row == 1 else str(row)
        top = 1 - (row - 1) * height
        layout[f"yaxis{axis}"] = {**style, "domain": [top - height + 0.03, top - 0.05],
                                  "title": {"text": "Field (mT)" if key == "raw_mT" else "Value (-)"}}
        # A legend beside each panel, clear of the rotation axis.
        layout[f"legend{'' if row == 1 else row}"] = {"x": 1.08, "y": top - 0.05, "yanchor": "top"}
        layout["annotations"].append({
            "text": title, "x": 0, "y": top - 0.05, "xref": "paper", "yref": "paper",
            "xanchor": "left", "yanchor": "bottom", "showarrow": False,
        })
        for channel, name in enumerate(names):
            values = [frame[key][channel] for frame in frames]
            trace_axis, label = f"y{axis}", name
            line = sensor_line(theme, channel) if key == "raw_mT" else axis_line(theme, channel)
            if key == "pose":
                if channel >= 3:
                    values = [math.degrees(value) for value in values]
                    trace_axis, label = _ROTATION_AXIS, f"{name} (°)"
                else:
                    label = f"{name} (mm)"
            x, y = decimate(times, values)
            traces.append({"type": "scatter", "mode": "lines", "name": label, "x": x, "y": y,
                           "yaxis": trace_axis, "line": line, "legend": f"legend{'' if row == 1 else row}"})
        if key == "pose":
            _split_pose_axis(layout, f"yaxis{axis}", traces[-len(names):], style, settings)
        elif key == "output":
            layout[f"yaxis{axis}"]["range"] = [-_HEADROOM, _HEADROOM]  # the output is clamped to 1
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
    """Build the extended recording card."""
    return card(
        heading("Extended recording", tip(
            "Records every filter sample to a CSV file with a description next to it. The device reboots into "
            "capture mode and back, the pointer stops working meanwhile, and a vendor driver that holds the "
            "device must be off. The plots show the last few seconds and do not affect what is recorded.",
            ("ENTER_CAPTURE_MODE", "GET_CAPTURE_STATUS", "EXIT_CAPTURE_MODE"),
            ("cadmouse capture record --out <file>.csv",
             "cadmouse capture record --seconds <seconds> --out <file>.csv",
             "cadmouse capture status", "cadmouse capture enter", "cadmouse capture exit"),
        )),
        html.Div([
            html.Label([html.Span("File (empty: a new one in cadmouse-recordings)"),
                        dcc.Input(id="capture-path", type="text")], className="field wide"),
            html.Label([html.Span("Time limit (s)"),
                        dcc.Input(id="capture-limit", type="number", min=1)], className="field"),
            html.Button("Start recording", id="capture-start", className="primary-action"),
            html.Button("Stop recording", id="capture-stop", disabled=True),
            html.Button("Delete last recording", id="capture-discard", className="danger", disabled=True),
        ], className="row bottom"),
        dcc.ConfirmDialog(id="confirm-discard"),
        html.P(id="capture-message", className="muted"),
        html.Pre("Not recording.", id="capture-status", className="status-text"),
        dcc.Graph(id="capture-graph", figure=capture_figure([])),
        dcc.Interval(id="capture-tick", interval=250),
    )
