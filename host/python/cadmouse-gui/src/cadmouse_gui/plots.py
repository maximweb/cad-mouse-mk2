"""One look for every plot, and the live snapshot plots and values."""

from datetime import datetime, timedelta, timezone
import math

from dash import html
import plotly.graph_objects as go
from plotly.subplots import make_subplots

FONT_SIZE = 11
_COLORS = {
    "light": {"text": "#1c232b", "plot": "#ffffff", "grid": "#e4e8ec", "series": ("#0b63b6", "#c25400", "#146c2e")},
    "dark": {"text": "#e6eaf0", "plot": "#1b2026", "grid": "#343d47", "series": ("#7cbcff", "#ffab66", "#7ed492")},
}


# One color for each motion axis, the same in every plot that shows pose or output.
_AXIS_COLORS = {
    "light": ("#0b63b6", "#c25400", "#146c2e", "#7b3fb5", "#c2255c", "#6b5b00"),
    "dark": ("#7cbcff", "#ffab66", "#7ed492", "#c79bff", "#ff8fb1", "#d9c65c"),
}
# One hue for each sensor; its x, y and z share it and differ in line style.
_SENSOR_COLORS = {
    "light": ("#6a3d9a", "#00707a", "#8c510a"),
    "dark": ("#c2a5e8", "#5fd0d8", "#dfa35f"),
}
_SENSOR_DASHES = ("solid", "dash", "dot")


def axis_line(theme, index):
    """Return the line of a motion axis (x, y, z, rx, ry, rz); rotations are dotted."""
    colors = _AXIS_COLORS["dark" if theme == "dark" else "light"]
    return {"color": colors[index], "width": 1.2, "dash": "dot" if index >= 3 else "solid"}


def sensor_line(theme, index):
    """Return the line of a raw value, counted x, y, z of sensor 1, then of sensors 2 and 3."""
    colors = _SENSOR_COLORS["dark" if theme == "dark" else "light"]
    return {"color": colors[index // 3], "width": 1, "dash": _SENSOR_DASHES[index % 3]}


def plot_colors(theme):
    """Return the colors of a resolved theme."""
    return _COLORS["dark" if theme == "dark" else "light"]


def axis_style(theme):
    """Frame the data area and point major and minor ticks inwards."""
    colors = plot_colors(theme)
    return {
        "showline": True, "mirror": True, "linewidth": 1, "linecolor": colors["text"],
        "ticks": "inside", "ticklen": 6, "tickwidth": 1, "tickcolor": colors["text"],
        "tickfont": {"size": FONT_SIZE}, "gridcolor": colors["grid"], "zerolinecolor": colors["grid"],
        "minor": {"ticks": "inside", "ticklen": 3, "tickcolor": colors["text"], "showgrid": False},
    }


def modebar(theme):
    """Color Plotly's toolbar; left alone it derives a grey box from the transparent paper."""
    text = plot_colors(theme)["text"]
    muted = "rgba(230, 234, 240, 0.45)" if theme == "dark" else "rgba(28, 35, 43, 0.4)"
    return {"bgcolor": "rgba(0,0,0,0)", "color": muted, "activecolor": text}


def graph(history, source, theme="light", hid_source="filtered"):
    """Create a plot of sampled snapshots without treating missing axes as zero."""
    colors = plot_colors(theme)
    if source == "sensor":
        keys = [f"s{index}_{axis}" for index in (1, 2, 3) for axis in "xyz"]
        units = "Field (mT)"
        figure = make_subplots(rows=1, cols=3, shared_yaxes=True, horizontal_spacing=0.07,
                               subplot_titles=("Sensor 1", "Sensor 2", "Sensor 3"))
    else:
        keys = [f"{hid_source}_{axis}" for axis in ("x", "y", "z", "rx", "ry", "rz")]
        units = "Value (-)" if hid_source == "filtered" else "HID value (-)"
        figure = go.Figure()
    shown_axes = set()
    plotted_sensor_columns = set()
    sample_times = [sample["time"] for _, sample in history]
    for key in keys:
        points = []
        for _, sample in history:
            values = sample["values"]
            age_key = "sample_age_ms" if source == "sensor" else (
                "hid_age_ms" if key.startswith("hid_") else "filtered_age_ms"
            )
            try:
                value = (
                    float(values[key])
                    if not key.startswith("hid_") or values.get("hid_valid") == "1"
                    else None
                )
                if value is not None and not math.isfinite(value):
                    value = None
            except (KeyError, TypeError, ValueError):
                value = None
            points.append((sample["time"], value, [
                values.get(age_key, "unknown"), values.get("state", "unknown"),
                values.get("sensor_status", "n/a"),
            ]))
        if any(point[1] is not None for point in points):
            trace = go.Scattergl(
                x=[point[0] for point in points], y=[point[1] for point in points],
                customdata=[point[2] for point in points],
                hovertemplate="%{x}<br>%{y}<br>age: %{customdata[0]} ms"
                              "<br>state: %{customdata[1]}<br>sensor status: %{customdata[2]}<extra>%{fullData.name}</extra>",
                name=key, uid=key, mode="lines", connectgaps=False,
            )
            if source == "sensor":
                axis = key[-1]
                trace.update(name=axis.upper(), legendgroup=axis, showlegend=axis not in shown_axes,
                             line={"color": colors["series"]["xyz".index(axis)], "width": 1.3})
                shown_axes.add(axis)
                column = int(key[1])
                figure.add_trace(trace, row=1, col=column)
                plotted_sensor_columns.add(column)
            else:
                axis = key.rsplit("_", 1)[1]
                trace.update(name=axis.upper() if len(axis) == 1 else axis.title(),
                             line=axis_line(theme, ("x", "y", "z", "rx", "ry", "rz").index(axis)))
                figure.add_trace(trace)
    if source == "sensor":
        for column in (1, 2, 3):
            if column not in plotted_sensor_columns:
                figure.add_trace(go.Scattergl(
                    x=sample_times, y=[None] * len(sample_times), mode="lines",
                    showlegend=False, hoverinfo="skip",
                ), row=1, col=column)
    elif not figure.data:
        figure.add_trace(go.Scattergl(
            x=sample_times, y=[None] * len(sample_times), mode="lines",
            showlegend=False, hoverinfo="skip",
        ))
    empty_range_end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    empty_time_range = [
        (empty_range_end - timedelta(minutes=1)).isoformat(),
        empty_range_end.isoformat(),
    ]
    figure.update_layout(
        template="plotly_dark" if theme == "dark" else "plotly_white",
        height=215,
        # The sensor plots have titles, which need room below the toolbar.
        margin={"l": 55, "r": 10, "t": 42 if source == "sensor" else 30, "b": 40},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor=colors["plot"],
        font={"color": colors["text"], "size": FONT_SIZE},
        modebar=modebar(theme),
        # Above the data, so that it never covers a trace.
        legend={"orientation": "h", "x": 1, "xanchor": "right", "y": 1.02, "yanchor": "bottom"},
        uirevision=f"{source}-{hid_source}-{'data' if history else 'empty'}",
    )
    figure.update_annotations(font_size=FONT_SIZE + 1)
    figure.update_xaxes(
        type="date", range=empty_time_range if not history else None,
        tickformat="%H:%M:%S", tickangle=0, nticks=6 if source != "sensor" else 3,
        automargin=True, **axis_style(theme),
    )
    title = {"text": "Time", "font": {"size": FONT_SIZE + 1}}
    if source == "sensor":
        figure.update_xaxes(title=title, row=1, col=2)
    else:
        figure.update_xaxes(title=title)
    figure.update_yaxes(automargin=True, **axis_style(theme))
    figure.update_yaxes(title={"text": units, "font": {"size": FONT_SIZE + 1}}, col=1 if source == "sensor" else None,
                        row=1 if source == "sensor" else None)
    return figure


def live_values(latest, latest_at):
    """Render compact readings while distinguishing missing data from zero."""
    sensor = latest.get("sensor", {})
    hid = latest.get("hid", {})
    missing = "—"

    def row(label, values):
        return html.Tr([html.Th(label)] + [html.Td(value) for value in values])

    def table(headers, rows):
        return html.Table([
            html.Thead(row("", headers)),
            html.Tbody([row(label, values) for label, values in rows]),
        ], className="data-table")

    raw_table = table(("X", "Y", "Z"), [
        (f"Sensor {index}", [sensor.get(f"s{index}_{axis}", missing) for axis in "xyz"])
        for index in (1, 2, 3)
    ])
    axes = ("x", "y", "z", "rx", "ry", "rz")
    hid_valid = hid.get("hid_valid") == "1"
    axes_table = table(tuple(axis.upper() for axis in axes), [
        ("Filtered", [hid.get(f"filtered_{axis}", missing) for axis in axes]),
        ("HID", [hid.get(f"hid_{axis}", missing) if hid_valid else missing for axis in axes]),
    ])
    raw_meta = (
        f"State: {sensor.get('state', missing)} · "
        f"sample age: {sensor.get('sample_age_ms', missing)} ms · "
        f"read age: {sensor.get('read_age_ms', missing)} ms · "
        f"sensor status: {sensor.get('sensor_status', missing)} · "
        f"polled: {latest_at.get('sensor', missing)}"
    )
    hid_meta = (
        f"State: {hid.get('state', missing)} · "
        f"filtered age: {hid.get('filtered_age_ms', missing)} ms · "
        f"HID age: {hid.get('hid_age_ms', missing) if hid_valid else missing} ms · "
        f"HID: {'queued' if hid_valid else 'no report' if hid.get('hid_valid') == '0' else 'unknown'} · "
        f"polled: {latest_at.get('hid', missing)}"
    )
    return [
        html.Div([html.Strong("Raw sensors (mT)"), raw_table, html.Small(raw_meta)]),
        html.Div([html.Strong("Filtered and last queued HID"), axes_table, html.Small(hid_meta)]),
    ]
