"""Local Dash dashboard for settings, calibration, and diagnostic snapshots."""

import base64
import binascii
import json
from pathlib import Path
import math
from datetime import datetime, timedelta, timezone

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update
from flask import jsonify
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from werkzeug.serving import WSGIRequestHandler

from cadmouse import limits
from cadmouse.settings import PARAMETER_TYPES
from .capture_session import DEFAULT_FOLDER, CaptureSession
from .capture_view import capture_figure, capture_section, capture_status
from .controller import DeviceController, MAX_POLL_INTERVAL_SECONDS, MIN_POLL_INTERVAL_SECONDS
from .limits_view import guide_text, limits_section, suggestion_table
from .try_view import changed_powers, try_section, try_status


SETTING_METADATA = {
    "LED_BRIGHTNESS": (
        "Steady LED brightness",
        "Base brightness for permanent LED effects (0–255).",
    ),
    "LED_USE_INPUT_GLOW_EFFECT": (
        "Motion glow",
        "Enable movement-based brightness feedback during normal running.",
    ),
    "LED_MASTER_ENABLED": (
        "LED output",
        "Enable permanent LED colors and motion glow. Status indications remain dim; HID reports can also change this setting.",
    ),
    "LED_STATUS_DIM_BRIGHTNESS": (
        "Dim status brightness",
        "Brightness for status indications and temporary animations when LED output is disabled (0–255).",
    ),
    "LED_RUNNING_COLOR": (
        "Calibrated running color",
        "LED color while running with calibration.",
    ),
    "LED_RUNNING_WITHOUT_CALIBRATION_COLOR": (
        "Uncalibrated running color",
        "LED color while running without calibration.",
    ),
    "LED_INPUT_GLOW_COLOR": (
        "Single Glow color",
        "Shared color used when Glow color mode is set to Single color.",
    ),
    "LED_INPUT_GLOW_USE_AXIS_COLORS": (
        "Glow color mode",
        "Choose one shared Glow color or the 12 signed-axis colors. Contributions always blend in axis-color mode.",
    ),
    **{
        f"LED_INPUT_GLOW_{axis}_{direction}_COLOR": (
            f"{axis}{'+' if direction == 'POS' else '-'} motion color",
            f"Color used for normalized {('positive' if direction == 'POS' else 'negative')} {axis} motion.",
        )
        for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
        for direction in ("POS", "NEG")
    },
    "LED_INPUT_GLOW_MIN_BRIGHTNESS": (
        "Motion glow minimum",
        "Lowest brightness during motion glow (0–255).",
    ),
    "LED_INPUT_GLOW_MAX_BRIGHTNESS": (
        "Motion glow maximum",
        "Highest brightness during motion glow (0–255).",
    ),
    "DEADZONE_TRANSLATION_THRESHOLD": (
        "Translation deadzone",
        "Ignore small normalized X/Y/Z movement below this magnitude (0–0.95).",
    ),
    "DEADZONE_ROTATION_THRESHOLD": (
        "Rotation deadzone",
        "Ignore small normalized Rx/Ry/Rz movement below this magnitude (0–0.95).",
    ),
    "ISOLATION_POWER": (
        "Motion isolation",
        "Emphasize dominant motion and suppress smaller secondary axes (0.5–5 in steps of 0.5; 1 is off).",
    ),
    "RESPONSE_CURVE_POWER": (
        "Response curve",
        "How output rises with deflection (0.5–5 in steps of 0.5; 1 is linear, higher is flatter near the center).",
    ),
    "EKF_PROCESS_NOISE_STD": (
        "EKF process noise",
        "Higher values respond faster to model changes but add noise.",
    ),
    "EKF_SENSOR_NOISE_STD": (
        "EKF sensor noise",
        "Higher values make output smoother and reduce trust in sensor readings.",
    ),
    "RUNNING_STATE_INACTIVITY_TIMEOUT_MS": (
        "Inactivity sleep timeout",
        "Milliseconds of inactivity before sleep; 0 disables inactivity sleep.",
    ),
    "AXIS_LIMIT": (
        "HID axis limit",
        "Clamp each HID output axis to this magnitude (1–350).",
    ),
    **{
        f"NORMALIZATION_{axis}_{bound}": (
            f"{axis.title()}{'+' if bound == 'MAX' else '−'} "
            f"{'translation' if axis in 'XYZ' else 'rotation'} range",
            f"{'Positive' if bound == 'MAX' else 'Negative'} {axis.title()} "
            f"{'travel' if axis in 'XYZ' else 'rotation'} needed to reach normalized "
            f"{'+1' if bound == 'MAX' else '-1'} ({'mm' if axis in 'XYZ' else 'degrees'}).",
        )
        for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
        for bound in ("MAX", "MIN")
    },
}
MOTION_AXIS_GROUPS = (
    ("Translation", (("X", "X"), ("Y", "Y"), ("Z", "Z"))),
    ("Rotation", (("RX", "Rx"), ("RY", "Ry"), ("RZ", "Rz"))),
)


class DashboardRequestHandler(WSGIRequestHandler):
    """Keep HTTP failures visible without logging successful dashboard requests."""

    def log_request(self, code="-", size="-"):
        if not str(code).startswith(("2", "3")):
            super().log_request(code, size)


def setting_group(name):
    """Return a display group for a runtime setting."""
    if name.startswith("LED_"):
        return "LED"
    if name.startswith(("NORMALIZATION_", "DEADZONE_", "ISOLATION_", "RESPONSE_", "EKF_", "AXIS_")):
        return "Motion and filtering"
    return "Power"


def setting_control(name, kind):
    """Create a setting input using its device type."""
    identifier = {"type": "setting", "name": name}
    if name == "LED_INPUT_GLOW_USE_AXIS_COLORS":
        return dcc.RadioItems(
            id=identifier,
            options=[
                {"label": "Single color", "value": False},
                {"label": "12 axis colors", "value": True},
            ],
            inline=True, className="boolean-toggle color-mode-toggle",
        )
    if kind == "bool":
        return dcc.RadioItems(
            id=identifier, options=[{"label": "Off", "value": False}, {"label": "On", "value": True}],
            inline=True, className="boolean-toggle",
        )
    if kind == "rgb24":
        return dcc.Input(
            id=identifier, type="color", value="#000000", className="color-picker",
        )
    return dcc.Input(id=identifier, type="number", debounce=True)


def setting_tooltip(name):
    """Return a concise description and the matching wire-protocol commands."""
    _, description = SETTING_METADATA[name]
    return (
        f"{description}\n"
        f"GET_PARAMETER {name}\n"
        f"SET_PARAMETER {name}=<value>"
    )


def setting_help(name):
    """Create the existing description and protocol-command tooltip for a setting."""
    _, description = SETTING_METADATA[name]
    return html.Details([
        html.Summary("?", title="Show setting details", **{"aria-label": "Setting details"}),
        html.Div([
            html.P(description),
            html.Code(f"GET_PARAMETER {name}"),
            html.Code(f"SET_PARAMETER {name}=<value>"),
        ], className="setting-tooltip-content"),
    ], className="setting-help")


def setting_field(name, kind):
    """Create one labeled setting control with protocol details on hover."""
    label, _ = SETTING_METADATA[name]
    return html.Div([
        html.Div([
            html.Label(label),
            setting_help(name),
        ], className="setting-heading"),
        setting_control(name, kind),
    ], className="setting-field")


def normalization_control_cell(name):
    """Create a compact, accessibly labeled normalization input with its tooltip."""
    label, _ = SETTING_METADATA[name]
    return html.Div([
        html.Label([
            setting_control(name, PARAMETER_TYPES[name]),
            html.Span(label, className="visually-hidden"),
        ], className="normalization-input-label"),
        setting_help(name),
    ], className="normalization-setting")


def motion_settings_fields():
    """Group directional normalization values into compact translation and rotation tables."""
    normalization_groups = []
    normalization_names = set()
    for title, axes in MOTION_AXIS_GROUPS:
        rows = []
        for axis, label in axes:
            positive = f"NORMALIZATION_{axis}_MAX"
            negative = f"NORMALIZATION_{axis}_MIN"
            normalization_names.update((positive, negative))
            rows.append(html.Tr([
                html.Th(label, scope="row"),
                html.Td(normalization_control_cell(positive)),
                html.Td(normalization_control_cell(negative)),
            ]))
        normalization_groups.append(html.Div([
            html.H3(title),
            html.Table([
                html.Thead(html.Tr([
                    html.Th("Axis", scope="col"),
                    html.Th("Positive (+)", scope="col"),
                    html.Th("Negative (−)", scope="col"),
                ])),
                html.Tbody(rows),
            ], className="normalization-table"),
        ], className="normalization-group"))

    other_fields = [
        setting_field(name, kind)
        for name, kind in PARAMETER_TYPES.items()
        if setting_group(name) == "Motion and filtering" and name not in normalization_names
    ]
    return [
        html.Div(normalization_groups, className="normalization-groups"),
        html.Div(other_fields, className="motion-extra-settings"),
    ]


def led_palette_control_cell(name):
    """Create a compact, accessibly labeled palette picker with protocol details."""
    label, _ = SETTING_METADATA[name]
    return html.Div([
        html.Label([
            setting_control(name, PARAMETER_TYPES[name]),
            html.Span(label, className="visually-hidden"),
        ], className="led-palette-input-label"),
        setting_help(name),
    ], className="led-palette-control")


def led_palette_group(title, axes):
    """Create a plus/minus color table for one motion family."""
    rows = []
    for axis, label in axes:
        positive = f"LED_INPUT_GLOW_{axis}_POS_COLOR"
        negative = f"LED_INPUT_GLOW_{axis}_NEG_COLOR"
        rows.append(html.Tr([
            html.Th(label, scope="row"),
            html.Td(led_palette_control_cell(positive)),
            html.Td(led_palette_control_cell(negative)),
        ]))
    return html.Div([
        html.H4(title),
        html.Table([
            html.Thead(html.Tr([
                html.Th("Axis", scope="col"),
                html.Th("Positive (+)", scope="col"),
                html.Th("Negative (−)", scope="col"),
            ])),
            html.Tbody(rows),
        ], className="led-axis-color-table"),
    ], className="led-axis-palette-group")


def led_settings_fields():
    """Arrange LED controls by master output, running colors, and Motion Glow."""
    palette_groups = [
        led_palette_group(title, axes)
        for title, axes in MOTION_AXIS_GROUPS
    ]
    return [
        html.Div([
            html.H3("LED output"),
            html.Div([
                setting_field("LED_MASTER_ENABLED", PARAMETER_TYPES["LED_MASTER_ENABLED"]),
                setting_field("LED_BRIGHTNESS", PARAMETER_TYPES["LED_BRIGHTNESS"]),
                setting_field("LED_STATUS_DIM_BRIGHTNESS", PARAMETER_TYPES["LED_STATUS_DIM_BRIGHTNESS"]),
            ], className="led-output-controls"),
            html.Div([
                html.H4("Running colors"),
                setting_field("LED_RUNNING_COLOR", PARAMETER_TYPES["LED_RUNNING_COLOR"]),
                setting_field(
                    "LED_RUNNING_WITHOUT_CALIBRATION_COLOR",
                    PARAMETER_TYPES["LED_RUNNING_WITHOUT_CALIBRATION_COLOR"],
                ),
            ], className="led-running-colors"),
        ], className="led-hierarchy-section"),
        html.Div([
            html.H3("Motion Glow"),
            html.Div([
                setting_field("LED_USE_INPUT_GLOW_EFFECT", PARAMETER_TYPES["LED_USE_INPUT_GLOW_EFFECT"]),
            ], className="led-glow-controls"),
            html.Div([
                html.H4("Shared brightness"),
                html.Div([
                    setting_field(
                        "LED_INPUT_GLOW_MIN_BRIGHTNESS",
                        PARAMETER_TYPES["LED_INPUT_GLOW_MIN_BRIGHTNESS"],
                    ),
                    setting_field(
                        "LED_INPUT_GLOW_MAX_BRIGHTNESS",
                        PARAMETER_TYPES["LED_INPUT_GLOW_MAX_BRIGHTNESS"],
                    ),
                ], className="led-glow-brightness-controls"),
            ], className="led-glow-brightness"),
            html.Div([
                html.H4("Glow colors"),
                html.P("The selected mode is active; values in the other mode are retained."),
                setting_field(
                    "LED_INPUT_GLOW_USE_AXIS_COLORS",
                    PARAMETER_TYPES["LED_INPUT_GLOW_USE_AXIS_COLORS"],
                ),
                html.Div([
                    html.Div([
                        html.H5("Single-color mode"),
                        setting_field("LED_INPUT_GLOW_COLOR", PARAMETER_TYPES["LED_INPUT_GLOW_COLOR"]),
                    ], className="led-color-option"),
                    html.Div([
                        html.H5("Signed-axis palette"),
                        html.Div(palette_groups, className="led-axis-palette-groups"),
                    ], className="led-color-option"),
                ], className="led-color-options"),
            ], className="led-glow-colors"),
        ], className="led-hierarchy-section led-motion-glow"),
    ]


def setting_value_from_control(name, value):
    """Convert a dashboard control value to the device's setting representation."""
    if PARAMETER_TYPES[name] != "rgb24" or value is None:
        return value
    digits = value[1:] if isinstance(value, str) and value.startswith("#") else ""
    if len(digits) != 6 or any(character not in "0123456789abcdefABCDEF" for character in digits):
        raise ValueError(f"{name} must be a six-digit color.")
    return digits.upper()


def setting_value_to_control(name, value):
    """Convert a device setting value to the dashboard control representation."""
    if PARAMETER_TYPES[name] == "rgb24" and value is not None:
        digits = value if isinstance(value, str) else ""
        if len(digits) != 6 or any(character not in "0123456789abcdefABCDEF" for character in digits):
            raise ValueError(f"{name} must be six hexadecimal characters (RRGGBB).")
        return f"#{digits.upper()}"
    return value


def graph(history, source, theme="light", hid_source="filtered"):
    """Create a plot of sampled snapshots without treating missing axes as zero."""
    plot_colors = {
        "light": {
            "paper": "#f4f6f8", "plot": "#ffffff", "text": "#26313d",
            "muted": "#657382", "frame": "#9aa6b2", "grid": "#e1e6eb",
            "series": {"x": "#527f9f", "y": "#b86f69", "z": "#638873"},
        },
        "dark": {
            "paper": "#20262e", "plot": "#292f38", "text": "#e6eaf0",
            "muted": "#a9b4c0", "frame": "#697684", "grid": "#39434e",
            "series": {"x": "#83afd0", "y": "#d18c85", "z": "#8bb79a"},
        },
    }["dark" if theme == "dark" else "light"]
    if source == "sensor":
        keys = [f"s{index}_{axis}" for index in (1, 2, 3) for axis in "xyz"]
        title, units = "Raw sensors", "mT"
        figure = make_subplots(rows=1, cols=3, shared_yaxes=True,
                               subplot_titles=("Sensor 1", "Sensor 2", "Sensor 3"))
    else:
        keys = [f"{hid_source}_{axis}" for axis in ("x", "y", "z", "rx", "ry", "rz")]
        title, units = (
            ("Filtered axes", "normalized value")
            if hid_source == "filtered"
            else ("Queued HID axes", "HID report value")
        )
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
                             line={"color": plot_colors["series"][axis]})
                shown_axes.add(axis)
                column = int(key[1])
                figure.add_trace(trace, row=1, col=column)
                plotted_sensor_columns.add(column)
            else:
                axis = key.rsplit("_", 1)[1]
                trace.update(name=axis.upper() if len(axis) == 1 else axis.title())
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
        title=title, yaxis_title=units,
        paper_bgcolor=plot_colors["paper"], plot_bgcolor=plot_colors["plot"],
        font={"color": plot_colors["text"]},
        legend={
            "font": {"color": plot_colors["text"]},
            "bgcolor": plot_colors["plot"],
            "bordercolor": plot_colors["frame"],
            "borderwidth": 1,
            "orientation": "h", "x": 0, "xanchor": "left",
            "y": 1, "yanchor": "top",
        },
        uirevision=f"{source}-{hid_source}-{'data' if history else 'empty'}",
        template="plotly_dark" if theme == "dark" else "plotly_white",
    )
    axis_style = {
        "showline": True,
        "mirror": True,
        "linewidth": 1,
        "linecolor": plot_colors["frame"],
        "ticks": "inside",
        "ticklen": 6,
        "tickwidth": 1,
        "tickcolor": plot_colors["frame"],
        "tickfont": {"color": plot_colors["muted"]},
        "gridcolor": plot_colors["grid"],
        "zerolinecolor": plot_colors["grid"],
        "minor": {
            "ticks": "inside", "ticklen": 3, "tickcolor": plot_colors["frame"],
            "showgrid": False,
        },
    }
    figure.update_xaxes(
        type="date",
        range=empty_time_range if not history else None,
        tickformat="%H:%M:%S", tickangle=0, nticks=6,
        automargin=True, **axis_style,
    )
    if source == "sensor":
        figure.update_xaxes(title_text="Time", row=1, col=2)
    else:
        figure.update_xaxes(title_text="Time")
    figure.update_yaxes(automargin=True, **axis_style)
    return figure


def live_values(latest, latest_at):
    """Render compact readings while distinguishing missing data from zero."""
    sensor = latest.get("sensor", {})
    hid = latest.get("hid", {})
    missing = "—"
    cell_style = {"padding": "0.15rem 0.6rem", "textAlign": "right", "whiteSpace": "nowrap"}

    def row(label, values):
        return html.Tr([html.Th(label, style={"textAlign": "left", "paddingRight": "0.6rem"})] +
                       [html.Td(value, style=cell_style) for value in values])

    def table(headers, rows):
        return html.Table([
            html.Thead(row("", headers)),
            html.Tbody([row(label, values) for label, values in rows]),
        ], style={"borderCollapse": "collapse", "fontVariantNumeric": "tabular-nums"})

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


def create_app(controller=None, capture=None):
    """Create the local dashboard around a single serial worker and capture session."""
    controller = controller or DeviceController()
    capture = capture or CaptureSession(controller)
    app = Dash(__name__, title="CAD Mouse MK2")
    groups = ("LED", "Motion and filtering", "Power")
    fields = []
    for group in groups:
        motion_group = group == "Motion and filtering"
        if motion_group:
            group_fields = motion_settings_fields()
        elif group == "LED":
            group_fields = led_settings_fields()
        else:
            group_fields = [
                setting_field(name, kind)
                for name, kind in PARAMETER_TYPES.items() if setting_group(name) == group
            ]
        field_class = (
            "settings-group-fields motion-settings-fields" if motion_group
            else "settings-group-fields led-settings-fields" if group == "LED"
            else "settings-group-fields"
        )
        fields.append(html.Details([
            html.Summary(group, className="settings-group-heading"),
            html.Div(group_fields, className=field_class),
        ], className="settings-group", open=False))
    app.layout = html.Main([
        html.Div([
            html.Div([
                html.H1("CAD Mouse MK2"),
                html.P("Local development dashboard. Select the settings CDC port or use auto-connect."),
            ]),
            html.Div([
                html.Button(
                    "◐", id="theme-auto", type="button", title="Auto — follow system preference",
                    className="theme-option", **{"aria-label": "Auto theme", "aria-pressed": True},
                ),
                html.Button(
                    "☼", id="theme-light", type="button", title="Light theme",
                    className="theme-option", **{"aria-label": "Light theme", "aria-pressed": False},
                ),
                html.Button(
                    "☾", id="theme-dark", type="button", title="Dark theme",
                    className="theme-option", **{"aria-label": "Dark theme", "aria-pressed": False},
                ),
            ], className="theme-control", role="group", **{"aria-label": "Color theme"}),
        ], className="dashboard-header"),
        dcc.Store(id="theme-mode", data="auto"),
        dcc.Store(id="resolved-theme", data="light"),
        html.Section([
            html.Div([
                html.Div([
                    html.Details([
                        html.Summary("Connect or change device"),
                        html.Div([
                            html.Button("Refresh ports", id="refresh-ports"),
                            html.Button("Probe USB ports", id="probe-ports"),
                            html.Button("Auto-connect", id="auto-connect", className="primary-action"),
                        ], className="connection-tools"),
                        dcc.ConfirmDialog(
                            id="confirm-probe",
                            message="Open and send IDENTIFY to USB serial ports? This can affect unrelated devices.",
                        ),
                        dcc.ConfirmDialog(
                            id="confirm-auto-connect",
                        ),
                        dcc.Store(id="discovered-port"),
                        html.Div(id="probe-status", className="probe-status"),
                        html.Div([
                            dcc.Dropdown(
                                id="port", placeholder="Select a serial port", searchable=False,
                            ),
                            html.Button("Connect", id="connect", className="primary-action"),
                        ], className="connection-select"),
                    ], id="connection-panel", className="connection-panel", open=True),
                    html.Div([
                        html.Div(id="connection-status", className="connection-status"),
                        html.Button("Disconnect", id="disconnect", disabled=True),
                    ], className="connection-state"),
                ], className="connection-layout"),
                html.Aside([
                    html.H2("Last action"),
                    html.Pre(id="action-status"),
                ], className="action-feedback"),
            ], className="connection-and-feedback"),
        ]),
        dcc.Store(id="connection-status-state"),
        html.Details([
            html.Summary("Runtime settings", className="settings-panel-heading"),
            html.P("Changes are saved to the device only when Apply is pressed. Colors use RRGGBB."),
            html.Div([
                html.Button("Read settings", id="read-settings"),
                html.Button("Apply changes", id="apply-settings", className="primary-action"),
                html.Button("Download settings JSON", id="download-settings"),
                dcc.Upload(html.Button("Load JSON into form"), id="upload-settings", multiple=False),
            ], className="settings-actions"),
            dcc.Download(id="download"),
            dcc.Store(id="loaded-settings"),
            html.Div(fields, className="settings-groups"),
        ], id="settings-panel", className="settings-panel", open=True),
        html.Section([
            html.H2("Calibration and maintenance"),
            html.Button("Calibration status", id="calibration-status"),
            html.Button("Calibration data", id="calibration-data"),
            html.Button("Start calibration", id="calibration-start"),
            dcc.ConfirmDialog(id="confirm-calibration", message="Start calibration and save the result?"),
            dcc.Dropdown(
                id="maintenance-action", placeholder="Select a maintenance action", searchable=False,
                options=[
                    {"label": "Reset runtime defaults", "value": "reset-runtime-defaults"},
                    {"label": "Clear calibration", "value": "clear-calibration"},
                    {"label": "Format, keep settings", "value": "format-keep-settings"},
                    {"label": "Factory reset", "value": "factory-reset"},
                ],
            ),
            html.Button("Run maintenance", id="maintenance"),
            dcc.ConfirmDialog(
                id="confirm-maintenance",
                message="Run the selected maintenance action? This may erase settings or calibration.",
            ),
        ]),
        html.Section([
            html.H2("Live snapshots"),
            html.P("These are polled snapshots, not a stream. Ages are reported at the last poll. "
                   "HID values are the last queued report and can remain unchanged when idle."),
            html.Div(id="telemetry-status"),
            html.Div([
                html.Div([
                    html.Label("Poll interval (seconds, 0.1–10)"),
                    dcc.Input(
                        id="interval", type="number", min=MIN_POLL_INTERVAL_SECONDS,
                        max=MAX_POLL_INTERVAL_SECONDS, step=0.1, value=1,
                    ),
                ], className="monitoring-field"),
                html.Div([
                    html.Label("Rolling window (minutes, 1–60)"),
                    dcc.Input(id="window", type="number", min=1, max=60, step=1, value=1),
                ], className="monitoring-field"),
                html.Div([
                    html.Button("Start / update monitoring", id="monitor-start"),
                    html.Button("Stop monitoring", id="monitor-stop"),
                ], className="monitoring-actions"),
            ], className="monitoring-controls"),
            dcc.Graph(id="sensor-graph", figure=graph([], "sensor")),
            html.Div([
                html.Label("Display"),
                dcc.RadioItems(
                    id="hid-source",
                    options=[
                        {"label": "Filtered", "value": "filtered"},
                        {"label": "HID", "value": "hid"},
                    ],
                    value="filtered", inline=True, className="plot-source-toggle",
                ),
            ], className="plot-source-control"),
            dcc.Graph(id="hid-graph", figure=graph([], "hid")),
                html.Div(id="latest-values", style={
                    "display": "flex", "flexWrap": "wrap", "gap": "1rem 2rem",
                    "overflowX": "auto",
                }),
            dcc.Interval(id="display-tick", interval=1000),
        ]),
        limits_section(),
        try_section(),
        capture_section(),
    ], id="dashboard", className="theme-auto")

    @app.callback(
        Output("theme-mode", "data"),
        Input("theme-auto", "n_clicks"),
        Input("theme-light", "n_clicks"),
        Input("theme-dark", "n_clicks"),
        prevent_initial_call=True,
    )
    def choose_theme(_auto, _light, _dark):
        return {"theme-auto": "auto", "theme-light": "light", "theme-dark": "dark"}[ctx.triggered_id]

    app.clientside_callback(
        """function(mode) {
            const preference = window.matchMedia("(prefers-color-scheme: dark)");
            window.cadmouseThemeMode = mode;
            if (!window.cadmouseThemeListenerInstalled) {
                preference.addEventListener("change", function(event) {
                    if (window.cadmouseThemeMode === "auto") {
                        window.dash_clientside.set_props("resolved-theme", {
                            data: event.matches ? "dark" : "light"
                        });
                    }
                });
                window.cadmouseThemeListenerInstalled = true;
            }
            return mode === "auto" ? (preference.matches ? "dark" : "light") : mode;
        }""",
        Output("resolved-theme", "data"),
        Input("theme-mode", "data"),
    )

    @app.callback(
        Output("dashboard", "className"),
        Output("theme-auto", "className"),
        Output("theme-light", "className"),
        Output("theme-dark", "className"),
        Output("theme-auto", "aria-pressed"),
        Output("theme-light", "aria-pressed"),
        Output("theme-dark", "aria-pressed"),
        Input("theme-mode", "data"),
    )
    def set_theme_class(mode):
        classes = {
            theme: "theme-option active" if mode == theme else "theme-option"
            for theme in ("auto", "light", "dark")
        }
        return (
            f"theme-{mode}", classes["auto"], classes["light"], classes["dark"],
            mode == "auto", mode == "light", mode == "dark",
        )

    @app.callback(
        Output("connection-panel", "open"),
        Output("connection-status-state", "data"),
        Input("connection-status", "children"),
        State("connection-panel", "open"),
        State("connection-status-state", "data"),
    )
    def update_connection_panel(status, is_open, previous_status):
        if not isinstance(status, str):
            return no_update, previous_status
        if status == previous_status:
            return no_update, previous_status
        if status == "Disconnected" or status.startswith("Disconnected:"):
            return True, status
        if status.startswith("Connected:"):
            return False, status
        return no_update, status

    @app.callback(
        Output("confirm-calibration", "displayed"), Input("calibration-start", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_calibration(_clicks):
        return True

    @app.callback(
        Output("confirm-maintenance", "displayed"), Output("confirm-maintenance", "message"),
        Input("maintenance", "n_clicks"),
        State("maintenance-action", "value"), prevent_initial_call=True,
    )
    def confirm_maintenance(_clicks, action):
        if not action:
            return False, no_update
        return True, f"Run {action}? This may erase settings or calibration."

    @app.callback(
        Output("confirm-probe", "displayed"), Input("probe-ports", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_probe(_clicks):
        return True

    @app.callback(
        Output("discovered-port", "data"),
        Output("confirm-auto-connect", "displayed"), Output("confirm-auto-connect", "message"),
        Output("probe-status", "children", allow_duplicate=True),
        Input("auto-connect", "n_clicks"),
        prevent_initial_call=True,
    )
    def discover(clicks):
        """Connect directly when the device is identified; otherwise ask before probing broadly."""
        try:
            found = controller.call("discover")
        except (RuntimeError, OSError) as error:
            return no_update, False, no_update, f"Error: {error}"
        if found["port"]:
            # The click count makes a repeated discovery of the same port a new value.
            return {"port": found["port"], "click": clicks}, False, no_update, f"Identified {found['port']}."
        message = (f"The device could not be identified: {found['reason']}\n\n"
                   "Probe all USB serial ports and connect to a unique match? This can affect unrelated devices.")
        return no_update, True, message, no_update

    @app.callback(
        Output("port", "options"), Output("probe-status", "children"),
        Input("refresh-ports", "n_clicks"), Input("confirm-probe", "submit_n_clicks"),
        Input("confirm-auto-connect", "submit_n_clicks"),
        Input("discovered-port", "data"),
        prevent_initial_call=True,
    )
    def refresh_ports(_refresh, _probe, _auto_connect, _discovered):
        try:
            if ctx.triggered_id == "confirm-probe":
                results = controller.call("probe")
                options = [{"label": result["port"], "value": result["port"]}
                           for result in results if result["status"] == "match"]
                return options, "Results (the scan may end early when its time budget is exhausted): " + json.dumps(results)
            ports = controller.call("ports")
            return [{"label": f"{port['device']} — {port.get('description') or 'unknown'}",
                     "value": port["device"]} for port in ports], "Ports listed without opening them."
        except (RuntimeError, OSError) as error:
            return no_update, f"Error: {error}"

    @app.callback(
        Output("action-status", "children"),
        Output("loaded-settings", "data"),
        Output({"type": "setting", "name": ALL}, "value"),
        Output("download", "data"),
        Output("port", "value"),
        Input("connect", "n_clicks"), Input("disconnect", "n_clicks"),
        Input("confirm-auto-connect", "submit_n_clicks"),
        Input("read-settings", "n_clicks"), Input("apply-settings", "n_clicks"),
        Input("calibration-status", "n_clicks"), Input("calibration-data", "n_clicks"),
        Input("confirm-calibration", "submit_n_clicks"), Input("confirm-maintenance", "submit_n_clicks"),
        Input("monitor-start", "n_clicks"), Input("monitor-stop", "n_clicks"),
        Input("upload-settings", "contents"), Input("download-settings", "n_clicks"),
        Input("discovered-port", "data"),
        State("port", "value"), State("maintenance-action", "value"),
        State("interval", "value"), State("window", "value"),
        State("loaded-settings", "data"),
        State({"type": "setting", "name": ALL}, "id"),
        State({"type": "setting", "name": ALL}, "value"),
        prevent_initial_call=True,
    )
    def action(_connect, _disconnect, _auto_connect, _read, _apply, _status, _data, _calibrate,
               _maintenance, _start, _stop, upload, _download, discovered, port, maintenance,
               interval, window, loaded, ids, values):
        trigger = ctx.triggered_id
        connection_succeeded = False
        connection_port = None
        try:
            form_values = {identifier["name"]: value for identifier, value in zip(ids, values)}
            setting_values = {
                name: setting_value_from_control(name, value) for name, value in form_values.items()
            }
            if trigger in ("connect", "discovered-port"):
                target = port if trigger == "connect" else discovered["port"]
                result = controller.call("connect", target)
                connection_succeeded = True
                connection_port = target
                settings = controller.call("settings")
                return (f"{result}\nSettings loaded.", settings, [
                    setting_value_to_control(item["name"], settings.get(item["name"])) for item in ids
                ], no_update, no_update if trigger == "connect" else target)
            if trigger == "confirm-auto-connect":
                result = controller.call("auto-connect")
                connection_succeeded = True
                connection_port = result["port"]
                settings = controller.call("settings")
                return (f"Connected: {connection_port}\nSettings loaded.\n"
                        f"Probe results: {json.dumps(result['results'])}", settings, [
                            setting_value_to_control(item["name"], settings.get(item["name"]))
                            for item in ids
                        ], no_update, connection_port)
            if trigger == "disconnect":
                return controller.call("disconnect"), None, [None] * len(ids), no_update, no_update
            if trigger == "read-settings":
                settings = controller.call("settings")
                return ("Settings read from device.", settings,
                        [setting_value_to_control(item["name"], settings.get(item["name"]))
                         for item in ids], no_update, no_update)
            if trigger == "apply-settings":
                if loaded is None:
                    raise ValueError("Read settings before applying changes.")
                patch = {
                    key: value for key, value in setting_values.items()
                    if key in loaded and value != loaded[key]
                }
                if not patch:
                    raise ValueError("No settings have changed.")
                applied = controller.call("apply", patch)
                try:
                    settings = controller.call("settings")
                except (RuntimeError, ValueError, OSError) as error:
                    raise RuntimeError(f"Settings applied: {json.dumps(applied)}; readback failed: {error}") from error
                return f"Applied and read back: {json.dumps(applied)}", settings, [
                    setting_value_to_control(item["name"], settings.get(item["name"])) for item in ids
                ], no_update, no_update
            if trigger in ("calibration-status", "calibration-data", "confirm-calibration"):
                name = {"calibration-status": "status", "calibration-data": "data",
                        "confirm-calibration": "start"}[trigger]
                result = controller.call("calibration", name)
            elif trigger == "confirm-maintenance":
                if not maintenance:
                    raise ValueError("Select a maintenance action.")
                result = controller.call("maintenance", maintenance, True)
                return json.dumps(result, indent=2), None, [None] * len(ids), no_update, no_update
            elif trigger in ("monitor-start", "monitor-stop"):
                result = controller.call("monitor", trigger == "monitor-start", interval, window)
            elif trigger == "upload-settings":
                if not upload or loaded is None:
                    raise ValueError("Read device settings before loading a JSON patch.")
                _, encoded = upload.split(",", 1)
                patch = json.loads(base64.b64decode(encoded, validate=True))
                if not isinstance(patch, dict):
                    raise ValueError("Settings JSON must be an object.")
                unknown = set(patch) - set(PARAMETER_TYPES)
                if unknown:
                    raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
                form_values.update({
                    key: setting_value_to_control(key, value) for key, value in patch.items()
                })
                return "Loaded into form; press Apply to write.", no_update, [
                    form_values.get(item["name"]) for item in ids
                ], no_update, no_update
            elif trigger == "download-settings":
                settings = controller.call("settings")
                return ("Downloaded current device settings.", no_update, [no_update] * len(ids),
                        dcc.send_string(json.dumps(settings, indent=2, sort_keys=True) + "\n",
                                        "cadmouse-settings.json"), no_update)
            else:
                raise ValueError("Unknown action.")
            return (json.dumps(result, indent=2) if isinstance(result, dict) else result,
                    no_update, [no_update] * len(ids), no_update, no_update)
        except (RuntimeError, ValueError, OSError, TypeError, binascii.Error) as error:
            if connection_succeeded:
                status = f"Connected to {connection_port}, but settings could not be read: {error}"
                port_value = connection_port if trigger != "connect" else no_update
                return status, None, [None] * len(ids), no_update, port_value
            if trigger in ("connect", "discovered-port") and controller.snapshot()["port"] is None:
                return f"Error: {error}", None, [None] * len(ids), no_update, no_update
            return (f"Error: {error}", None if trigger == "apply-settings" else no_update,
                    [no_update] * len(ids), no_update, no_update)

    @app.callback(
        Output("action-status", "children", allow_duplicate=True),
        Output("loaded-settings", "data", allow_duplicate=True),
        Output({"type": "setting", "name": ALL}, "value", allow_duplicate=True),
        Input("limits-apply", "n_clicks"),
        State("limits-suggestion", "data"),
        State({"type": "setting", "name": ALL}, "id"),
        prevent_initial_call=True,
    )
    def apply_limits(_clicks, suggestion, ids):
        unchanged = [no_update] * len(ids)
        try:
            if not suggestion:
                raise ValueError("Run a session or show a saved one first.")
            result = controller.call("apply-limits", suggestion["rows"], suggestion["path"])
            if not result["applied"]:
                return "The device already has these limits.", no_update, unchanged
            settings = controller.call("settings")
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}", no_update, unchanged
        message = f"Applied: {json.dumps(result['applied'])}\nPrevious settings saved to {result['backup']}"
        return message, settings, [
            setting_value_to_control(item["name"], settings.get(item["name"])) for item in ids
        ]

    app.server.add_url_rule("/try/scene", "try_scene", lambda: jsonify(capture.live()))

    @app.callback(
        Output("try-message", "children"),
        Input("try-start", "n_clicks"), Input("try-stop", "n_clicks"),
        Input("try-compare", "n_clicks"), Input("try-recentre", "n_clicks"),
        Input("try-isolation", "value"), Input("try-curve", "value"),
        Input("try-mode", "value"), Input("try-speed", "value"),
        prevent_initial_call=True,
    )
    def control_try(_start, _stop, _compare, _recentre, isolation, curve, mode, speed):
        trigger = ctx.triggered_id
        try:
            if trigger == "try-start":
                capture.start_try()
                return "Starting; the device reboots first."
            if trigger == "try-stop":
                capture.stop()
                return "Stopping."
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}"
        if capture.snapshot()["kind"] != "try":
            return ""
        command = {
            "try-compare": ("compare",),
            "try-recentre": ("recentre",),
            "try-isolation": ("set", "ISOLATION_POWER", isolation),
            "try-curve": ("set", "RESPONSE_CURVE_POWER", curve),
            "try-mode": ("mode", mode == "speed"),
            "try-speed": ("speed", speed),
        }[trigger]
        capture.command(command)
        return ""

    @app.callback(
        Output("try-status", "children"),
        Output("try-start", "disabled"), Output("try-stop", "disabled"),
        Output("try-compare", "disabled"), Output("try-recentre", "disabled"), Output("try-save", "disabled"),
        Output("try-isolation", "value"), Output("try-curve", "value"),
        Output("try-mode", "value"), Output("try-speed", "value"), Output("try-synced", "data"),
        Input("capture-tick", "n_intervals"),
        State("try-synced", "data"),
    )
    def display_try(_tick, synced):
        state = capture.snapshot()
        running = state["state"] in ("starting", "recording", "stopping")
        live = state["kind"] == "try" and state["state"] == "recording"
        trial = state["trial"]
        # The controls take the device's values once per run; afterwards they belong to the user.
        if trial and synced != state["run"]:
            controls = (trial["values"]["ISOLATION_POWER"], trial["values"]["RESPONSE_CURVE_POWER"],
                        "speed" if trial["speed_mode"] else "position", trial["speed"], state["run"])
        else:
            controls = (no_update,) * 5
        return (
            try_status(state), running, not (running and state["kind"] == "try"), not live, not live,
            running or not changed_powers(state), *controls,
        )

    @app.callback(
        Output("action-status", "children", allow_duplicate=True),
        Output("loaded-settings", "data", allow_duplicate=True),
        Output({"type": "setting", "name": ALL}, "value", allow_duplicate=True),
        Input("try-save", "n_clicks"),
        State({"type": "setting", "name": ALL}, "id"),
        prevent_initial_call=True,
    )
    def save_powers(_clicks, ids):
        unchanged = [no_update] * len(ids)
        try:
            changes = changed_powers(capture.snapshot())
            if not changes:
                raise ValueError("Nothing to save.")
            backup = DEFAULT_FOLDER / f"try-backup-{datetime.now():%Y%m%d-%H%M%S}.json"
            result = controller.call("apply-backed-up", changes, backup)
            if not result["applied"]:
                return "The device already has these values.", no_update, unchanged
            settings = controller.call("settings")
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}", no_update, unchanged
        message = f"Saved: {json.dumps(result['applied'])}\nPrevious settings saved to {result['backup']}"
        return message, settings, [
            setting_value_to_control(item["name"], settings.get(item["name"])) for item in ids
        ]

    @app.callback(
        Output("connection-status", "children"), Output("telemetry-status", "children"),
        Output("latest-values", "children"), Output("sensor-graph", "figure"),
        Output("hid-graph", "figure"), Output("display-tick", "interval"),
        Output("disconnect", "disabled"), Output("disconnect", "style"),
        Input("display-tick", "n_intervals"), Input("action-status", "children"),
        Input("resolved-theme", "data"),
        Input("hid-source", "value"),
    )
    def display(_tick, _action, resolved_theme, hid_source):
        state = controller.snapshot()
        errors = "; ".join(f"{key}: {value}" for key, value in state["errors"].items())
        status = "Monitoring" if state["monitoring"] else "Monitoring stopped"
        if errors:
            status += f" — {errors}"
        return (
            state["status"], status, live_values(state["latest"], state["latest_at"]),
            graph(state["history"]["sensor"], "sensor", resolved_theme),
            graph(state["history"]["hid"], "hid", resolved_theme, hid_source),
            round(state["interval"] * 1000) if state["monitoring"] else 1000,
            state["port"] is None, {"display": "none"} if state["port"] is None else {},
        )

    @app.callback(
        Output("capture-message", "children"),
        Input("capture-start", "n_clicks"), Input("capture-stop", "n_clicks"),
        State("capture-path", "value"), State("capture-limit", "value"),
        prevent_initial_call=True,
    )
    def control_capture(_start, _stop, path, limit):
        try:
            if ctx.triggered_id == "capture-stop":
                capture.stop()
                return "Stopping."
            capture.start(path, limit)
            return "Starting; the device reboots first."
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}"

    @app.callback(
        Output("limits-message", "children"),
        Input("limits-start", "n_clicks"), Input("limits-stop", "n_clicks"),
        Input("limits-redo", "n_clicks"), Input("limits-skip", "n_clicks"), Input("limits-finish", "n_clicks"),
        State("limits-rounds", "value"),
        prevent_initial_call=True,
    )
    def control_limits(_start, _stop, _redo, _skip, _finish, rounds):
        action = ctx.triggered_id.removeprefix("limits-")
        try:
            if action == "start":
                capture.start_limits(rounds)
                return "Starting; the device reboots first."
            if action == "stop":
                capture.stop()
                return "Stopping."
            capture.command(action)
            return ""
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}"

    @app.callback(
        Output("limits-move", "children"), Output("limits-detail", "children"),
        Output("limits-start", "disabled"), Output("limits-redo", "disabled"),
        Output("limits-skip", "disabled"), Output("limits-finish", "disabled"),
        Output("limits-stop", "disabled"), Output("limits-session", "value"),
        Input("capture-tick", "n_intervals"),
        State("limits-session", "value"),
    )
    def display_limits(_tick, session_path):
        state = capture.snapshot()
        running = state["state"] in ("starting", "recording", "stopping")
        guided = state["kind"] == "limits" and state["state"] == "recording"
        reviewing = guided and state["guide"]["reviewing"]
        # A finished session fills the file field once, which then shows its suggestion.
        finished = state["kind"] == "limits" and state["state"] == "finished"
        path = str(state["path"]) if finished else None
        return (
            *guide_text(state), running, not guided, not guided or reviewing, not reviewing,
            not (running and state["kind"] == "limits"),
            path if path and path != session_path else no_update,
        )

    @app.callback(
        Output("limits-result", "children"), Output("limits-suggestion", "data"),
        Output("limits-apply", "disabled"),
        Input("limits-show", "n_clicks"), Input("limits-session", "value"),
        prevent_initial_call=True,
    )
    def show_suggestion(_clicks, path):
        if not path:
            return None, None, True
        # Typing a path changes the value on every key; read it once the button is pressed or it names a file.
        if ctx.triggered_id == "limits-session" and not Path(path).expanduser().is_file():
            return None, None, True
        path = Path(path).expanduser()
        try:
            _, rows = limits.load_session(path)
        except ValueError as error:
            return f"Error: {error}", None, True
        return suggestion_table(rows), {"path": str(path), "rows": rows}, False

    @app.callback(
        Output("capture-status", "children"), Output("capture-graph", "figure"),
        Output("capture-start", "disabled"), Output("capture-stop", "disabled"),
        Input("capture-tick", "n_intervals"), Input("resolved-theme", "data"),
    )
    def display_capture(_tick, resolved_theme):
        state = capture.snapshot()
        running = state["state"] in ("starting", "recording", "stopping")
        # An idle or finished plot stays as it is, so it can be zoomed without being redrawn.
        redraw = running or ctx.triggered_id != "capture-tick"
        figure = capture_figure(state["recent"], resolved_theme) if redraw else no_update
        return capture_status(state), figure, running, state["state"] not in ("starting", "recording")

    return app


def main():
    """Run the dashboard on localhost and close its serial worker on exit."""
    controller = DeviceController()
    capture = CaptureSession(controller)
    try:
        create_app(controller, capture).run(host="127.0.0.1", port=8050, debug=False,
                                   request_handler=DashboardRequestHandler)
    finally:
        # The recording hands the port back to the controller, so it has to end first.
        capture.close()
        controller.close()


if __name__ == "__main__":
    main()
